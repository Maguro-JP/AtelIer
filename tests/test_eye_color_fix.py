"""左右で違う目の色を、違う方の瞳の画素の色合いだけをそろえて直す（純粋な操作。模型で目を描き直さない）。
前は直す手が無く、見つけても「知らせて残します」で残った崩れになっていた"""
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import iris_color, phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.qc import picture_flaws as pf  # noqa: E402

POINTS = {"left_eye": (60, 50), "right_eye": (140, 50)}


def two_eyes(left=(50, 90, 190), right=(170, 60, 40)):
    """肌の地に、左右で色の違う丸い瞳（上側は陰で暗い）"""
    a = np.full((100, 200, 3), 230, np.uint8)
    yy, xx = np.mgrid[:100, :200]
    for cx, col in ((60, left), (140, right)):
        d = (xx - cx) ** 2 + (yy - 50) ** 2
        a[d < 100] = col
        a[(d < 100) & (yy < 46)] = (np.array(col) * 0.6).astype(np.uint8)
    return Image.fromarray(a)


class EyeColorFixTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(pt, "eyes_on", lambda image, points, **_kw: [])   # 体の点のまま見る（作り物の目は瞳の形が単純）
        p.start()
        self.addCleanup(p.stop)

    def test_colors_match_after_fix_and_nothing_outside_changes(self):
        img = two_eyes()
        before = pf.eye_colors(img, POINTS)
        self.assertTrue(before["bad"], before)
        out, n = pt.match_eye_color(img, before["boxes"], "1girl, blue eyes")
        after = pf.eye_colors(out, POINTS)
        self.assertGreater(n, 0)
        self.assertFalse(after["bad"], after)
        self.assertLess(after["diff"], before["diff"] / 3)
        a, b = np.asarray(img).astype(int), np.asarray(out).astype(int)
        moved = (a != b).any(2)
        yy, xx = np.mgrid[:100, :200]
        self.assertEqual(int(moved[np.hypot(xx - 140, yy - 50) >= 10].sum()), 0)   # 直した瞳の外は 1 画素も変えない
        self.assertEqual(int(moved[np.hypot(xx - 60, yy - 50) < 10].sum()), 0)     # 頼んだ色の目には触らない

    def test_same_iris_pigment_with_uneven_lighting_is_not_repainted(self):
        img = two_eyes(left=(112, 64, 80), right=(42, 24, 30))
        result = pf.eye_colors(img, POINTS)
        self.assertTrue(result["readable"], result)
        self.assertFalse(result["bad"], result)

    def test_eyes_in_different_light_are_matched_by_hue(self):
        """片目が影、片目が光の中でも、そろえた後の差は検品の線より小さく、瞳の明るさ（影・線）は変わらない。
        前は暗い目の弱い色をそのまま明るい目へ移して灰色にし、直しで差が開いた（本物の記録で 42.3 から 60.8。B-801）"""
        for left, right in (((49, 11, 29), (165, 105, 60)), ((20, 36, 58), (190, 90, 60)), ((60, 110, 170), (62, 22, 20))):
            with self.subTest(left=left, right=right):
                img = two_eyes(left=left, right=right)
                before = pf.eye_colors(img, POINTS)
                self.assertTrue(before["bad"], before)
                out, _n = pt.match_eye_color(img, before["boxes"], "1girl")
                self.assertLess(pf.eye_colors(out, POINTS)["diff"], 10)
                a, b = (iris_color.to_lab(np.asarray(i))[..., 0] for i in (img, out))
                self.assertLess(np.abs(a - b).max(), 2)

    def test_asked_color_decides_which_eye_is_kept(self):
        img = two_eyes()
        boxes = pf.eye_colors(img, POINTS)["boxes"]
        out, _n = pt.match_eye_color(img, boxes, "1girl, red eyes")
        after = pf.eye_colors(out, POINTS)
        self.assertGreater(after["left"][0], after["left"][2])   # 左の目が赤みに寄る（右の赤い目に合わせた）
        self.assertEqual(np.asarray(out)[50, 140].tolist(), np.asarray(img)[50, 140].tolist())

    def test_eye_color_is_mended_not_reported_only(self):
        self.assertNotIn("目の色", phases.REPORT_ONLY)
        self.assertIn("eye_color", phases.PURE_OPS)


class RealIrisTest(unittest.TestCase):
    """本物の絵の顔。瞳の形を見つけ、その中だけの色をそろえる（B-804）"""

    def setUp(self):
        folder = ROOT / "tests" / "fixtures"
        self.two = Image.open(folder / "eyes-two-colors.png").convert("RGB")     # 画面の左が桃色、右が橙の瞳
        self.same = Image.open(folder / "small-face-before.png").convert("RGB")   # 両目とも同じ赤茶の瞳
        self.points = {"left_eye": (136, 83), "right_eye": (88, 90)}             # 体の点は、目から両目の間の半分ほど外れている

    def test_two_colors_are_found_and_only_the_iris_is_painted(self):
        before = pf.eye_colors(self.two, self.points, person=True)
        self.assertTrue(before["bad"], before)
        out, n = pt.match_eye_color(self.two, before["boxes"], "1girl")
        after = pf.eye_colors(out, self.points, person=True)
        self.assertFalse(after["bad"], after)
        self.assertLess(after["diff"], before["diff"] / 2)
        a, b = (np.asarray(i).astype(float) for i in (self.two, out))
        ys, xs = np.nonzero((a != b).any(2))
        self.assertGreater(n, 100)
        # 変わるのは画面の左の瞳の中だけ。まぶた・眉・目の下の肌・前髪には掛からない
        self.assertTrue(xs.min() >= 64 and xs.max() <= 88 and ys.min() >= 50 and ys.max() <= 86, (xs.min(), xs.max(), ys.min(), ys.max()))
        self.assertLess(np.abs((a - b) @ np.array([0.299, 0.587, 0.114])).max(), 8)   # 陰と光の形は残る

    def test_the_same_color_is_left_alone_wherever_the_points_fall(self):
        for dx, dy in ((0, 0), (6, 4), (-6, 5)):
            points = {"left_eye": (140 + dx, 95 + dy), "right_eye": (83 - dx, 105 + dy)}
            result = pf.eye_colors(self.same, points, person=True)
            self.assertTrue(result["readable"], result)
            self.assertFalse(result["bad"], result)

    def test_a_face_without_two_irises_is_not_painted(self):
        """瞳の形が見つからない所を両目とみて、髪や肌を塗らない（B-803）"""
        self.assertIsNone(iris_color.compare(self.same.crop((60, 0, 180, 60)).resize(self.same.size), (140, 95), (83, 105)))


if __name__ == "__main__":
    unittest.main()
