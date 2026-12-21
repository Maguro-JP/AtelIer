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

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
