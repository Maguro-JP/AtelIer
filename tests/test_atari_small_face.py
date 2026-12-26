"""Pro は、裏で、小さく写った顔と髪を元の絵より良く描き込む。正しかった所は変えない。

前の Pro は元の絵をそのまま写したので、うまく写せても一発で描いた絵（Plus）と同じ止まりだった（F183）。
"""
import math
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps  # noqa: E402

from atelier import without_parts  # noqa: E402
from atelier.ai import face_shift, mouth_place, phases  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import CLEAN_HAND, Clean, Rec  # noqa: E402

SIZE = (256, 384)
SKIN = (240, 200, 180)
FACE = {"nose": (128, 90), "left_eye": (148, 75), "right_eye": (108, 75), "left_ear": (165, 80), "right_ear": (91, 80)}


def tint(image):
    """模型の色ずれ（青みが 20 増える）"""
    return Image.merge("RGB", [c.point(lambda v: min(255, v + 20)) if n == 2 else c for n, c in enumerate(image.split())])


def drawn_at(image, x, y):
    """顔のそこに、描き込んだ細部があるか（色みは元の絵に戻るので、肌との明るさの差で見る）"""
    return sum(SKIN) - sum(image.getpixel((x, y))) > 60


def eyes(draw, moved=0):
    """両目（白目と瞳）。moved は右へのずれ"""
    for x, y in (FACE["left_eye"], FACE["right_eye"]):
        draw.ellipse((x + moved - 10, y - 7, x + moved + 10, y + 7), fill=(250, 250, 250), outline=(50, 30, 30), width=2)
        draw.ellipse((x + moved - 4, y - 5, x + moved + 4, y + 5), fill=(120, 40, 30))


def run(spoil=None, points=FACE):
    """顔の描き込みが済むまで Pro を流す。spoil は描き込んだ絵を悪くする物。返すのは（元の絵にした絵の一覧, 描き込みの囲みの一覧, 知らせ）"""
    masks, bases, said, new = [], [], [], []

    class Painter(Rec):
        def paint(self, prompt, seed, on_step=None, **kw):
            super().paint(prompt, seed, on_step=on_step, **kw)
            img = Image.new("RGB", SIZE, (238, 236, 230))
            draw = ImageDraw.Draw(img)
            draw.ellipse((70, 30, 186, 150), fill=SKIN, outline=(60, 40, 40), width=3)
            draw.rectangle((80, 150, 176, 380), fill=(90, 120, 190), outline=(40, 40, 60), width=3)
            if spoil in ("shifted reading", "eyes moved", "eye lost"):
                eyes(draw)
            return img

        def redraw(self, prompt, seed, image, mask, on_step=None, strength=None, **kw):
            if strength != phases.LIFT:
                return super().redraw(prompt, seed, image, mask, on_step=on_step, strength=strength, **kw)
            masks.append(mask)
            out = image.convert("RGB")
            if spoil == "eyes moved":
                draw = ImageDraw.Draw(out)
                draw.rectangle((94, 60, 162, 90), fill=SKIN)
                eyes(draw, 20)
            if spoil == "eye lost":
                x, y = FACE["left_eye"]
                ImageDraw.Draw(out).rectangle((x - 12, y - 9, x + 12, y + 9), fill=SKIN)
            out = tint(out)
            draw = ImageDraw.Draw(out)
            for x, y in ((128, 90), (185, 80), (128, 300)):   # 顔、手、胴
                draw.rectangle((x - 9, y - 9, x + 9, y + 9), fill=(120, 130, 240))
            if spoil == "dirt":
                for k in range(40):
                    x, y = 90 + 7 * (k % 10), 112 + 7 * (k // 10)
                    draw.rectangle((x, y, x + 1, y + 1), fill=(5, 5, 5))
            new.append(out)
            return out

    class Checks(Clean):
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": ["red scarf"] if spoil == "request" and new else [], "extra": [], "read": []}

        @staticmethod
        def points(image):
            moved = 20 if spoil in ("shifted reading", "eyes moved") and new else 0
            return {"readable": True, "points": {k: (x + moved, y) for k, (x, y) in points.items()}}

        @staticmethod
        def hands(image, prompt):
            if spoil == "no extension":
                return without_parts._unread_hands()
            shaken = ["左手: 指が 6 本ある"] if spoil == "hand reading" and new else []
            face = ["顔: 目を読めない"] if spoil == "face" and new else []
            return {**CLEAN_HAND, "readable": True, "bad": shaken + face, "hands": [{"box": (190, 60, 230, 100), "seen": True, "bad": shaken}],
                    "faces": [{"box": (90, 40, 166, 140), "seen": True, "bad": face}]}

    painter = Painter()

    def say(message):
        said.append(message)
        if message.startswith("構図ラフ（種"):
            painter.stop = True   # 見たいのは描き込みまで

    with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
        pro_stop.draw(painter, "1girl, solo, red scarf", 7, SIZE, Path(d) / "s", checks=Checks, prefer_quality=True,
                      say=say, on_base=bases.append)
    return bases, masks, said


class SmallFaceTest(unittest.TestCase):
    def test_the_face_is_drawn_further_and_the_rest_is_kept(self):
        bases, masks, said = run()
        self.assertEqual(len(masks), 1, said[-5:])
        self.assertTrue(drawn_at(bases[-1], 128, 90), "顔の描き込みが、先の工程の使う元の絵に入っていない")
        self.assertEqual(bases[-1].getpixel((128, 300)), (90, 120, 190), "正しかった体を変えた")
        self.assertLessEqual(abs(bases[-1].getpixel((100, 60))[2] - 180), 3, "模型の色ずれが残った")

    def test_a_worse_face_is_not_taken(self):
        for spoil in ("dirt", "request", "face"):
            with self.subTest(spoil):
                bases, masks, said = run(spoil)
                self.assertEqual(len(masks), phases.LIFT_TRIES, said[-5:])   # 種を替えて試す
                self.assertFalse(any(drawn_at(b, 128, 90) for b in bases))

    def test_a_face_drawn_in_the_same_place_is_taken_even_when_the_point_reading_shifts(self):
        """体の点の読みは、整った顔に描き直すほど動く。目の画素が同じ所にある顔は、1 回目で採る。前は同じ所の良い顔を
        「顔の位置」で 3 回とも捨て、36 歩を使って溶けた瞳のまま仕上げた（B-781）"""
        bases, masks, said = run("shifted reading")
        self.assertEqual(len(masks), 1, said[-5:])
        self.assertTrue(drawn_at(bases[-1], 128, 90), said[-5:])

    def test_a_face_whose_eyes_really_moved_is_not_taken(self):
        """読みだけでなく、目の画素も動いた顔（別の顔）は、今までどおり採らない"""
        bases, masks, said = run("eyes moved")
        self.assertEqual(len(masks), phases.LIFT_TRIES, said[-5:])
        self.assertFalse(any(drawn_at(b, 128, 90) for b in bases))

    def test_a_face_that_lost_an_eye_is_not_taken_by_the_eyes_alone(self):
        """顔全体の動きが「動いていない」と測れても、目の無い顔は採らない"""
        with patch.object(phases, "_face_moved", return_value=0.0):
            bases, masks, said = run("eye lost")
        self.assertEqual(len(masks), phases.LIFT_TRIES, said[-5:])
        self.assertFalse(any(drawn_at(b, 128, 90) for b in bases))

    def test_a_hand_that_was_not_touched_does_not_block(self):
        """触っていない手は、検品の読みが揺れても、描き込みを捨てる理由にしない"""
        bases, masks, said = run("hand reading")
        self.assertTrue(drawn_at(bases[-1], 128, 90), said[-5:])
        self.assertEqual(masks[0].getpixel((200, 80)), 0, "直し終えた手まで描き直している")

    def test_without_the_person_extension_the_better_face_is_still_taken(self):
        """人物の拡張が無いと手・足・顔を読めないが、読めないことを「悪くなった」と数えない"""
        bases, masks, said = run("no extension")
        self.assertEqual(len(masks), 1, said[-5:])
        self.assertTrue(drawn_at(bases[-1], 128, 90), said[-5:])

    def test_a_large_face_is_left_alone(self):
        """大きく写った顔は、模型が細部まで描けているので触らない"""
        big = {**FACE, "left_eye": (178, 75), "right_eye": (78, 75)}
        _bases, masks, _said = run(points=big)
        self.assertEqual(masks, [])


class FaceShiftTest(unittest.TestCase):
    """顔が動いたかを、本物の模型の描き直し（強さ 0.3）の前と後の絵で測る"""
    POINTS = {"left_eye": (141, 95), "right_eye": (83, 105), "nose": (114, 113)}
    EYE = (128, 75, 165, 112)
    MOUTH = (96, 108, 134, 146)   # 鼻と口
    SWAYS = ((0, 0), (6, 0), (-6, 0), (0, 6), (0, -6))   # 体の点の読みの揺れ

    def setUp(self):
        self.before, self.after = (Image.open(Path(__file__).parent / "fixtures" / f"small-face-{n}.png").convert("RGB") for n in ("before", "after"))
        self.skin = self.after.getpixel((112, 100))

    def put(self, box, right=0, down=0, keep=True):
        """box の中を (right, down) へ動かした絵。keep=False は消した絵"""
        out = self.after.copy()
        out.paste(self.skin, box)
        if keep:
            out.paste(self.after.crop(box), (box[0] + right, box[1] + down))
        return out

    def test_a_redrawn_face_in_the_same_place_is_the_same(self):
        for right, down in self.SWAYS:
            points = {k: (x + right, y + down) for k, (x, y) in self.POINTS.items()}
            with self.subTest(right=right, down=down):
                self.assertLess(face_shift.moved(self.before, self.after, points), phases.FACE_MOVED)
                self.assertGreater(mouth_place.kept(self.before, self.after, points, phases.FACE_MOVED), phases.MOUTH_KEPT)

    def test_a_moved_eye_a_lost_eye_and_another_face_are_found(self):
        for name, face in {"片目が下がった": self.put(self.EYE, down=9), "片目が無い": self.put(self.EYE, keep=False),
                           "顔が横へ動いた": ImageChops.offset(self.after, 9, 0), "鏡写し": ImageOps.mirror(self.after)}.items():
            with self.subTest(name):
                self.assertGreater(face_shift.moved(self.before, face, self.POINTS), phases.FACE_MOVED)

    def test_a_lost_melted_or_closed_eye_is_not_the_same_eye(self):
        """髪と頬が同じままの顔で、目だけが消えた・溶けた・閉じた物を採らない。顔全体の動き（face_shift）は、周りの模様で決まり、見落とす"""
        library = Path(__file__).resolve().parents[1] / "library" / "handqc"
        for name, right, left in (("s1.png", (262, 156), (315, 147)), ("s5.png", (297, 157), (345, 167)), ("x04.jpg", (395, 154), (459, 145))):
            face = Image.open(library / name).convert("RGB")
            points = {"left_eye": left, "right_eye": right, "nose": ((left[0] + right[0]) / 2, (left[1] + right[1]) / 2 + 27)}
            reach = round(math.dist(left, right) * .36)

            def spoiled(eyes, how):
                spot = Image.new("L", face.size)
                for x, y in eyes:
                    ImageDraw.Draw(spot).ellipse((x - reach, y - reach * .8, x + reach, y + reach * .8), fill=255)
                x, y = eyes[0]
                skin = Image.new("RGB", face.size, face.getpixel((x, round(y + reach))))
                out = Image.composite(face.filter(ImageFilter.GaussianBlur(reach / 2.9)) if how == "溶けた" else skin, face, spot.filter(ImageFilter.GaussianBlur(.7)))
                if how == "閉じた":
                    for x, y in eyes:
                        ImageDraw.Draw(out).line((x - reach * .7, y, x + reach * .7, y), fill=(60, 40, 40), width=2)
                return out

            soft = face.filter(ImageFilter.GaussianBlur(.6))
            self.assertTrue(phases._eyes_kept(face, soft, points), name)
            for how, eyes in (("無い", (right,)), ("溶けた", (left, right)), ("閉じた", (left, right))):
                with self.subTest(name, how=how):
                    self.assertFalse(phases._eyes_kept(face, spoiled(eyes, how), points))

    def test_a_moved_or_lost_nose_and_mouth_are_found(self):
        """目は同じ所にあり、鼻と口だけが動いた・消えた顔も採らない"""
        for name, face in {"右下": self.put(self.MOUTH, 20, 10), "左": self.put(self.MOUTH, -16), "下": self.put(self.MOUTH, down=12),
                           "無い": self.put(self.MOUTH, keep=False)}.items():
            for right, down in self.SWAYS:
                points = {k: (x + right, y + down) for k, (x, y) in self.POINTS.items()}
                with self.subTest(name, right=right, down=down):
                    self.assertLess(mouth_place.kept(self.before, face, points, phases.FACE_MOVED), phases.MOUTH_KEPT)

    def test_nothing_to_compare(self):
        self.assertIsNone(face_shift.moved(self.before, self.after, {}))
        self.assertIsNone(mouth_place.kept(self.before, self.after, {}, phases.FACE_MOVED))
        flat = Image.new("RGB", self.before.size, SKIN)
        self.assertIsNone(mouth_place.kept(flat, self.after, self.POINTS, phases.FACE_MOVED))


if __name__ == "__main__":
    unittest.main()
