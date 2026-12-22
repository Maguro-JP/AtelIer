"""Pro の色の工程の筆（human_paint.plan）が、塗る場所の幅に合わせて筆の太さを選ぶことを確かめる試験。

人は広い面を太い筆で塗り、狭い所・細い所・境目を細い筆で塗る。前の運びは太い筆 2 段（基の半径の 1 倍と 0.55 倍）と
縁の筆（0.3 倍）の 3 つの太さだけで、一番細い筆でも基の半径の 0.3 倍だった（832×1216 で半径 16 画素。幅 4〜6 画素の
帯も、その太さの丸でなぞった）。ここでは次を見る。
- 幅 4〜6 画素の帯の画素は、どれも幅 8 画素より細い筆（半径 4 以下）で置き、帯の画素の筆の半径の平均は帯の半幅 + 1 以下
- 広い面の画素の半分以上は、基の半径の半分より太い筆で置く（広い所まで細い筆で塗らない）
- 筆の太さは場所で変わる（太い筆と細い筆の両方を使う）、塗り残しが無い
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.paint import human_paint  # noqa: E402

W, H = 256, 384
STRIPS = ((40, 4, (40, 60, 160)), (80, 5, (180, 40, 40)), (120, 6, (30, 130, 60)))   # (左の x, 幅, 色) の縦の帯
WIDE = (150, 40, 240, 340)   # 広い面（91×301 画素）
LEFT = 16


def _target():
    im = Image.new("RGB", (W, H), (240, 236, 228))
    d = ImageDraw.Draw(im)
    d.rectangle(WIDE, fill=(230, 190, 150))
    for x, wd, color in STRIPS:
        d.rectangle((x, 30, x + wd - 1, 350), fill=color)
    return im


class ProPaintBrushSizeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        target = _target()
        cls.goal = np.asarray(target, np.int16)
        cur = np.full((H, W, 3), 255, np.uint8)
        flat = cur.reshape(-1, 3)
        rad = np.zeros(W * H, np.float32)
        radius = max(2, round(min(W, H) / 15))
        for e in human_paint.plan(Image.new("RGB", (W, H), "white"), target, radius, cover=True):
            if e[0] == "lift" or not len(e[2]):
                continue
            flat[e[2]] = e[4][:3]
            rad[e[2]] = e[3][0][2] if e[3] else e[1][2]
        cls.cur, cls.rad, cls.radius = cur, rad.reshape(H, W), radius

    def test_thin_strips_use_thin_brush(self):
        for x, wd, _color in STRIPS:
            r = self.rad[30:351, x:x + wd]
            with self.subTest(width=wd):
                self.assertLessEqual(float(r.max()), 4.0, f"幅 {wd} の帯を幅 8 画素より太い筆で塗った")
                self.assertLessEqual(float(r.mean()), wd / 2 + 1, f"幅 {wd} の帯の筆が太い")

    def test_wide_face_uses_thick_brush(self):
        x0, y0, x1, y1 = WIDE
        r = self.rad[y0 + 1:y1, x0 + 1:x1]
        self.assertGreaterEqual(float(np.median(r)), self.radius / 2, "広い面まで細い筆で塗っている")

    def test_size_changes_by_place(self):
        used = self.rad[self.rad > 0]
        self.assertGreater(float(used.max()), 3 * float(used.min()), "筆の太さが場所で変わっていない")
        left = int((np.abs(self.cur.astype(np.int16) - self.goal).max(axis=2) > LEFT).sum())
        self.assertEqual(0, left, "塗り残した画素")


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    unittest.main()
