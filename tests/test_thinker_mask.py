"""考える役の台の直しの囲み: 崩れの場所だけを囲めないとき（人物の無い風景など）は、絵全体を描き直さない"""
import unittest

from PIL import Image, ImageDraw

from atelier.bench.thinker_bench import mask_for


class ThinkerMaskTest(unittest.TestCase):
    def test_landscape_without_a_subject_is_not_redrawn_whole(self):
        im = Image.new("RGB", (64, 64), (90, 140, 200))   # 全面の風景（紙が無い）
        ImageDraw.Draw(im).rectangle([0, 40, 64, 64], fill=(60, 120, 60))
        self.assertIsNone(mask_for(im, "background"))
        self.assertIsNone(mask_for(im, "person"))

    def test_small_subject_is_masked(self):
        im = Image.new("RGB", (64, 64), "white")
        ImageDraw.Draw(im).ellipse([20, 20, 40, 40], fill=(200, 60, 60))
        m = mask_for(im, "person")
        self.assertIsNotNone(m)
        self.assertLess(sum(1 for v in m.getdata() if v) / (64 * 64), 0.5)


if __name__ == "__main__":
    unittest.main()
