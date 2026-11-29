"""左右の目の色の違いに気付く物差し（直せなくても、残った崩れとして出す）"""
import unittest

from PIL import Image, ImageDraw

from atelier.ai import phase_tools as pt


def face(left, right):
    im = Image.new("RGB", (120, 80), (245, 225, 210))
    d = ImageDraw.Draw(im)
    for (x, y), col in (((40, 40), left), ((80, 40), right)):
        d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=col)
        d.ellipse([x - 2, y - 5, x + 1, y - 2], fill=(255, 255, 255))   # 目の光
    return im, {"left_eye": (40, 40), "right_eye": (80, 40)}


class EyeColorTest(unittest.TestCase):
    def test_same_colors_pass(self):
        im, pts = face((120, 60, 40), (118, 62, 42))
        got = pt.eye_colors(im, pts)
        self.assertTrue(got["readable"])
        self.assertLess(got["diff"], pt.EYE_COLOR_MOST)

    def test_different_colors_are_found(self):
        im, pts = face((160, 50, 40), (60, 60, 90))
        got = pt.eye_colors(im, pts)
        self.assertGreater(got["diff"], pt.EYE_COLOR_MOST)

    def test_no_eye_points_is_unreadable(self):
        im, _pts = face((120, 60, 40), (120, 60, 40))
        self.assertFalse(pt.eye_colors(im, {})["readable"])


if __name__ == "__main__":
    unittest.main()
