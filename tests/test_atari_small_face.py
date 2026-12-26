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
    """描き込んだ顔から、目だけを元の絵に入れる。絵は本物の模型の描き直し（強さ 0.3）"""
    POINTS = {"left_eye": (140, 95), "right_eye": (83, 105)}
    EYE = (120, 75, 160, 115)   # 画面の右の目

    def setUp(self):
        self.before, self.after, self.soft = (Image.open(Path(__file__).parent / "fixtures" / f"small-face-{n}.png").convert("RGB") for n in ("before", "after", "soft"))
        self.mask = Image.new("L", self.before.size, 0)
        ImageDraw.Draw(self.mask).ellipse((20, 20, 205, 175), fill=255)

    def take(self, after):
        return face_ink.take_eyes(self.before, after, self.mask, self.POINTS, True)

    def spoiled(self, change):
        """描き直した絵の、画面の右の目だけを change で壊した絵"""
        out, eye = self.after.copy(), self.after.crop(self.EYE)
        soft = Image.new("L", eye.size, 0)
        ImageDraw.Draw(soft).ellipse((1, 1, eye.width - 2, eye.height - 2), fill=255)
        out.paste(change(eye), self.EYE[:2], soft.filter(ImageFilter.GaussianBlur(2)))
        return out

    def test_the_eyes_are_taken_and_the_other_lines_stay(self):
        out, worse = self.take(self.after)
        self.assertEqual(worse, [])
        a, b, c = (np.asarray(i).astype(float) for i in (self.before, self.after, out))
        self.assertFalse((a != c).any(2)[np.asarray(self.mask) == 0].any())   # 囲みの外は 1 画素も変えない
        eye = np.s_[86:104, 132:148]
        self.assertGreater(np.abs(a - c)[eye].mean(), 8)                      # 目は描き直した形
        self.assertLess(np.abs(b - c)[eye].mean(), np.abs(a - c)[eye].mean())
        # 髪の筋・鼻・口・マフラーの縁の線は、元の絵の濃さのまま（円い囲みを全部入れると薄くなった。B-805）
        away = np.asarray(self.mask) > 0
        away[60:128, 55:168] = False
        light = np.array(face_ink.LIGHT, np.float32)
        old, drawn, new = (face_ink._lines(v.astype(np.float32) @ light, 7) for v in (a, b, c))
        lost = [int(((old > 30) & (v < 0.5 * old) & away).sum()) for v in (drawn, new)]
        self.assertGreater(lost[0], 100, lost)
        self.assertLess(lost[1], 0.1 * lost[0], lost)
        self.assertLess(face_shift.moved(self.after, out, self.POINTS), phases.FACE_MOVED / 2)
        # 瞳は元の絵の色合いのまま
        from atelier.ai import iris_color, iris_shape
        irises = [iris_shape.irises(i, *self.POINTS.values()) for i in (self.before, self.after, out)]
        for k in (0, 1):
            tints = [iris_color.tint(i, e[k]) for i, e in zip((self.before, self.after, out), irises)]
            self.assertLess(np.hypot(*(tints[2] - tints[0])), np.hypot(*(tints[1] - tints[0])), tints)

    def test_a_blurred_lid_is_found(self):
        self.assertTrue(any("まぶた" in w for w in self.take(self.soft)[1]))

    def test_spoiled_eyes_are_found(self):
        def crush(eye):
            g = np.asarray(eye.convert("L"))
            return Image.composite(Image.new("RGB", eye.size, (25, 20, 25)), eye, Image.fromarray(((g < 150) * 255).astype(np.uint8)))

        def small(eye):
            out = Image.new("RGB", eye.size, self.after.getpixel((112, 100)))
            out.paste(eye.resize((24, 24)), (8, 8))
            return out

        for name, change in {"鏡写し": ImageOps.mirror, "0.6 倍": small, "1.5 倍": lambda e: e.resize((60, 60)).crop((10, 10, 50, 50)),
                             "40 度": lambda e: e.rotate(40, Image.BICUBIC, fillcolor=self.after.getpixel((112, 100))), "黒く潰れた": crush,
                             "溶けた": lambda e: e.filter(ImageFilter.GaussianBlur(5)), "ぼけた": lambda e: e.filter(ImageFilter.GaussianBlur(2))}.items():
            with self.subTest(name):
                self.assertTrue(self.take(self.spoiled(change))[1])

    def test_a_spoiled_mouth_or_iris_color_does_not_enter(self):
        """口は元の絵のまま、瞳の色は元の絵の色合いに戻るので、描き直しで崩れても絵に入らない"""
        def kept(picture):
            return phases.keep_base_color(self.before, picture)   # 描き込みの流れと同じく、囲みの色を先に戻す

        good = np.asarray(self.take(kept(self.after))[0]).astype(int)
        mouth = self.after.copy()
        mouth.paste(mouth.crop((85, 125, 135, 160)).filter(ImageFilter.GaussianBlur(6)), (85, 125))
        blue = self.spoiled(lambda e: Image.fromarray(np.asarray(e)[..., ::-1].copy()))
        for name, picture in {"口": mouth, "青い瞳": blue}.items():
            with self.subTest(name):
                out = np.asarray(self.take(kept(picture))[0]).astype(int)
                self.assertLess(int((np.abs(out - good).max(2) > 24).sum()), 40)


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
