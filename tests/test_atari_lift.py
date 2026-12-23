"""裏の描き上げ: Pro は、線を引く前に元の絵の全部を描き込み、一発で描いた絵より良くしてから筆で描く。

前の Pro は、一発の絵の崩れだけを直して写したので、うまく写せても Plus と同じ止まりだった（F183）。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import CLEAN_HAND, Clean, Rec  # noqa: E402

SIZE = (256, 384)
FACE = {"nose": (128, 90), "left_eye": (148, 75), "right_eye": (108, 75), "left_ear": (165, 80), "right_ear": (91, 80)}
HAND, FOOT = (30, 250, 80, 300), (100, 330, 140, 370)


def lift(spoil=None):
    """描き上げが済むまで Pro を流す。spoil は描き上げた絵を悪くする物。返すのは（元の絵にした絵の一覧, 描き上げの囲みの一覧, 知らせ）"""
    masks, bases, said, lifted = [], [], [], []

    class Painter(Rec):
        def paint(self, prompt, seed, on_step=None, **kw):
            super().paint(prompt, seed, on_step=on_step, **kw)
            img = Image.new("RGB", SIZE, (238, 236, 230))
            draw = ImageDraw.Draw(img)
            draw.ellipse((70, 30, 186, 150), fill=(240, 200, 180), outline=(60, 40, 40), width=3)
            draw.rectangle((80, 150, 176, 380), fill=(90, 120, 190), outline=(40, 40, 60), width=3)
            return img

        def redraw(self, prompt, seed, image, mask, on_step=None, strength=None, **kw):
            if strength != phases.LIFT:
                return super().redraw(prompt, seed, image, mask, on_step=on_step, strength=strength, **kw)
            masks.append(mask)
            out = Image.merge("RGB", [c.point(lambda v: min(255, v + 9)) if n == 2 else c for n, c in enumerate(image.convert("RGB").split())])
            if spoil == "dirt":
                draw = ImageDraw.Draw(out)
                for k in range(120):
                    x, y = 90 + 14 * (k % 6), 50 + 16 * (k // 6)
                    draw.ellipse((x, y, x + 4, y + 4), fill=(5, 5, 5))
            lifted.append(out)
            return out

    class Checks(Clean):
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": ["red scarf"] if spoil == "request" and lifted else [], "extra": [], "read": []}

        @staticmethod
        def points(image):
            moved = 20 if spoil == "face" and lifted else 0
            return {"readable": True, "points": {k: (x + moved, y) for k, (x, y) in FACE.items()}}

        @staticmethod
        def hands(image, prompt):
            bad = ["左手: 指が 6 本ある"] if spoil == "hand" and lifted else []
            return {**CLEAN_HAND, "readable": True, "bad": bad, "hands": [{"box": HAND, "seen": True, "bad": bad}],
                    "feet": [{"box": FOOT, "seen": True, "bad": ["足: 指が足りない（2 本）"] if spoil == "foot" and image.getpixel((120, 350))[2] == 199 else []}]}

    painter = Painter()

    def say(message):
        said.append(message)
        if "描き込みました" in message or ("描き込んだ顔は" in message and "採りません" in message):
            painter.stop = True   # 見たいのは描き上げまで

    with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
        pro_stop.draw(painter, "1girl, solo, red scarf", 7, SIZE, Path(d) / "s", checks=Checks, prefer_quality=True,
                      say=say, on_base=bases.append)
    return bases, masks, said


class LiftTest(unittest.TestCase):
    def test_the_whole_picture_is_drawn_further_before_any_line(self):
        bases, masks, said = lift()
        self.assertEqual(len(masks), 1, said[-5:])
        self.assertEqual(masks[0].getpixel((128, 200)), 255)
        self.assertEqual(masks[0].getpixel((55, 275)), 0, "直し終えた手まで描き直している")
        self.assertEqual(bases[-1].getpixel((128, 250)), (90, 120, 199))   # 先の工程が使う元の絵が、描き込んだ絵になる

    def test_a_part_that_was_right_stays_as_it_was(self):
        """描き込みで崩れた足の所だけ元の絵のまま残し、ほかは描き込んだ絵を採る"""
        bases, masks, said = lift("foot")
        self.assertEqual(len(masks), 1, said[-5:])
        self.assertEqual(bases[-1].getpixel((120, 350)), (90, 120, 190))
        self.assertEqual(bases[-1].getpixel((128, 250)), (90, 120, 199))

    def test_a_worse_picture_is_not_taken(self):
        for spoil in ("dirt", "request", "face", "hand"):
            with self.subTest(spoil):
                bases, masks, said = lift(spoil)
                self.assertEqual(len(masks), 2, said[-5:])   # 全部で採れなければ、顔だけで試す
                self.assertFalse(any("描き込みました" in m for m in said))
                self.assertTrue(all(b.getpixel((128, 250)) == (90, 120, 190) for b in bases))


if __name__ == "__main__":
    unittest.main()
