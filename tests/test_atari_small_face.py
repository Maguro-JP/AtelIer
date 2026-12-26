"""Pro は、裏で、小さく写った顔と髪を元の絵より良く描き込む。正しかった所は変えない。

前の Pro は元の絵をそのまま写したので、うまく写せても一発で描いた絵（Plus）と同じ止まりだった（F183）。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps  # noqa: E402

from atelier import without_parts  # noqa: E402
from atelier.ai import face_ink, face_shift, phases  # noqa: E402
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
            for x in (108, 148):   # まぶたと瞳の線
                draw.ellipse((x - 9, 66, x + 9, 84), fill=SKIN, outline=(50, 30, 30), width=2)
            return img

        def redraw(self, prompt, seed, image, mask, on_step=None, strength=None, **kw):
            if strength != phases.LIFT:
                return super().redraw(prompt, seed, image, mask, on_step=on_step, strength=strength, **kw)
            masks.append(mask)
            out = tint(image.convert("RGB"))
            draw = ImageDraw.Draw(out)
            for x, y in ((128, 90), (185, 80), (128, 300)):   # 顔、手、胴
                draw.rectangle((x - 9, y - 9, x + 9, y + 9), fill=(120, 130, 240))
            if spoil == "soft":   # 形は同じで、目の線だけがぼけた絵
                out.paste(out.crop((90, 56, 166, 96)).filter(ImageFilter.GaussianBlur(1.5)), (90, 56))
            if spoil == "moved":
                out.paste(out.crop((60, 20, 180, 160)), (72, 20))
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
            moved = 20 if spoil == "swayed reading" and new else 0   # 顔は動いていないのに、体の点の読みだけがずれる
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
        for spoil in ("dirt", "request", "moved", "face", "soft"):
            with self.subTest(spoil):
                bases, masks, said = run(spoil)
                self.assertEqual(len(masks), phases.LIFT_TRIES, said[-5:])   # 種を替えて試す
                self.assertFalse(any(drawn_at(b, 128, 90) for b in bases))

    def test_a_hand_that_was_not_touched_does_not_block(self):
        """触っていない手は、検品の読みが揺れても、描き込みを捨てる理由にしない"""
        bases, masks, said = run("hand reading")
        self.assertTrue(drawn_at(bases[-1], 128, 90), said[-5:])
        self.assertEqual(masks[0].getpixel((200, 80)), 0, "直し終えた手まで描き直している")

    def test_a_swayed_reading_of_the_same_face_does_not_block(self):
        """動いていない顔を、体の点の読みの揺れで捨てない（本物の描き直しを捨て、顔が元の絵のまま残った。B-800）"""
        bases, masks, said = run("swayed reading")
        self.assertEqual(len(masks), 1, said[-5:])
        self.assertTrue(drawn_at(bases[-1], 128, 90), said[-5:])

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


class FaceInkTest(unittest.TestCase):
    """描き込んだ顔に線の濃さと瞳の色を戻し、線のぼけた絵を見つける。絵は本物の模型の描き直し（強さ 0.3）"""
    POINTS = {"left_eye": (140, 95), "right_eye": (83, 105)}
    EYES = [(140, 95), (83, 105)]

    def setUp(self):
        self.before, self.after, self.soft = (Image.open(Path(__file__).parent / "fixtures" / f"small-face-{n}.png").convert("RGB") for n in ("before", "after", "soft"))
        self.mask = Image.new("L", self.before.size, 0)
        self.mask.paste(255, (10, 30, 215, 170))

    def test_dark_lines_and_eye_color_come_back(self):
        """描き直しで薄くなった一番暗い所と、瞳の鮮やかさが、元の絵に近づく。形（位置）は描き直した絵のまま、囲みの外は変えない"""
        out = face_ink.restore(self.before, self.after, self.mask, self.EYES, 58)
        old, drawn, new = (np.asarray(i.crop((60, 70, 165, 130))).astype(float) for i in (self.before, self.after, out))
        dark = [np.percentile(v.mean(2), 3) for v in (old, drawn, new)]
        self.assertGreater(dark[1] - dark[0], 8, dark)
        self.assertLess(dark[2] - dark[0], 0.7 * (dark[1] - dark[0]), dark)
        rich = [np.percentile((v.max(2) - v.min(2)), 95) for v in (old, drawn, new)]
        self.assertGreater(rich[2], rich[1], rich)
        self.assertEqual(face_shift.moved(self.after, out, self.POINTS), 0.0)
        changed = np.asarray(ImageChops.difference(self.after, out)).max(2) > 0
        self.assertTrue(changed.any())
        self.assertFalse(changed[np.asarray(self.mask) == 0].any())
        # 囲みの縁では効かせない（前髪の途中に横の段が出た）
        self.assertLess(np.abs(np.asarray(out).astype(int) - np.asarray(self.after))[30:32, 10:215].max(), 12)

    def test_the_seam_runs_where_the_two_pictures_agree(self):
        """円い囲みの縁で切り替えると、髪の筋が縁で食い違った。似た所をつないだ線で切り替え、囲みの外は変えない"""
        ring = Image.new("L", self.before.size, 0)
        ImageDraw.Draw(ring).ellipse((40, 30, 190, 180), fill=255)
        out, hard = face_ink.put_in(self.before, self.after, ring, 58), Image.composite(self.after, self.before, ring)
        a, b = (np.asarray(i).astype(float) for i in (self.before, self.after))

        def across(image):
            """切り替わる所での、2 枚の絵の色の差"""
            new = np.abs(np.asarray(image) - b).max(2) < np.abs(np.asarray(image) - a).max(2)
            edge = (new[:, 1:] != new[:, :-1])
            gap = np.abs(a - b).max(2)
            return float(np.minimum(gap[:, 1:], gap[:, :-1])[edge].mean())

        self.assertLess(across(out), 0.7 * across(hard))
        self.assertFalse((np.asarray(out) != np.asarray(self.before)).any(2)[np.asarray(ring) == 0].any())
        self.assertEqual(out.getpixel((114, 105)), self.after.getpixel((114, 105)))

    def test_a_face_already_strong_is_not_weakened(self):
        out = face_ink.restore(self.after, self.before, self.mask, self.EYES, 58)
        a, b = (np.asarray(i.crop((60, 70, 165, 130))).astype(float).mean(2) for i in (self.before, out))
        self.assertLess(np.percentile(b, 3), np.percentile(a, 3) + 1.5)

    def test_blurred_lines_are_found(self):
        good, soft = (face_ink.lines_left(self.before, i, self.EYES, self.POINTS) for i in (self.after, self.soft))
        self.assertGreater(good[0], phases.LINES_LEFT, good)
        self.assertGreater(good[1], phases.EYE_LEFT, good)
        self.assertLess(soft[0], phases.LINES_LEFT, soft)
        one = self.after.copy()   # 片目だけが溶けた絵
        one.paste(one.crop((118, 74, 164, 118)).filter(ImageFilter.GaussianBlur(6)), (118, 74))
        self.assertLess(face_ink.lines_left(self.before, one, self.EYES, self.POINTS)[1], phases.EYE_LEFT)


class FaceShiftTest(unittest.TestCase):
    """顔が動いたかを、本物の模型の描き直し（強さ 0.3）の前と後の絵で測る"""
    POINTS = {"left_eye": (141, 95), "right_eye": (83, 105), "nose": (114, 113)}
    EYE = (128, 75, 165, 112)

    def setUp(self):
        self.before, self.after = (Image.open(Path(__file__).parent / "fixtures" / f"small-face-{n}.png").convert("RGB") for n in ("before", "after"))

    def moved_eye(self, down):
        """画面の右の目だけを down 画素下へずらした絵"""
        out = self.after.copy()
        out.paste(self.after.getpixel((112, 130)), self.EYE)
        out.paste(self.after.crop(self.EYE), (self.EYE[0], self.EYE[1] + down))
        return out

    def test_a_redrawn_face_in_the_same_place_is_the_same(self):
        self.assertLess(face_shift.moved(self.before, self.after, self.POINTS), phases.FACE_MOVED)
        # 体の点が、頬や眉に外れて読まれても変わらない
        off = {**self.POINTS, "left_eye": (137, 100), "right_eye": (97, 131)}
        self.assertLess(face_shift.moved(self.before, self.after, off), phases.FACE_MOVED)

    def test_a_moved_eye_a_moved_face_and_another_face_are_found(self):
        self.assertGreater(face_shift.moved(self.before, self.moved_eye(9), self.POINTS), phases.FACE_MOVED)
        self.assertGreater(face_shift.moved(self.before, ImageChops.offset(self.after, 9, 0), self.POINTS), phases.FACE_MOVED)
        self.assertGreater(face_shift.moved(self.before, ImageOps.mirror(self.after), self.POINTS), phases.FACE_MOVED)

    def test_nothing_to_compare(self):
        self.assertIsNone(face_shift.moved(self.before, self.after, {}))
        flat = Image.new("RGB", self.before.size, SKIN)
        self.assertIsNone(face_shift.moved(flat, flat, self.POINTS))


if __name__ == "__main__":
    unittest.main()
