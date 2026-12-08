"""描くための道具（draw_tools）の追加の筆の試験: ペンキ・スプレー・特殊な筆（かすれ）と筆圧。

points の3つ目に筆圧（0〜1）を渡せる。筆圧とサイズが全ての筆で効くことを、
絵の実測（帯の太さ・被覆率・濃さ）で確かめる。
"""
import unittest

import numpy as np
from PIL import Image

from atelier.ai import draw_tools as dt


def blank(w=160, h=120):
    return Image.new("RGB", (w, h), (255, 255, 255))


def lum(out):
    return np.asarray(out.convert("L")).astype(float)


def band_height(a, x=80, y0=10, y1=110, thr=128):
    """列 x で暗い画素が続く行数（線の太さの実測）"""
    col = a[y0:y1, x] < thr
    return int(col.sum())


def coverage(a, y0, y1, x0=40, x1=120, thr=128):
    """帯の中の暗い画素の割合"""
    band = a[y0:y1, x0:x1] < thr
    return float(band.mean())


class PaintTest(unittest.TestCase):
    def test_paint_is_wider_than_pen_and_fully_opaque(self):
        pen = dt.stroke(blank(), [(20, 60), (140, 60)], color=(0, 0, 0), width=8, kind="pen")
        paint = dt.stroke(blank(), [(20, 60), (140, 60)], color=(10, 20, 30), width=8, kind="paint")
        pen_h = band_height(lum(pen))
        paint_h = band_height(lum(paint))
        self.assertGreater(paint_h, pen_h * 1.25)            # ペンキの方が太い
        a = np.asarray(paint)
        self.assertEqual(tuple(a[60, 80]), (10, 20, 30))     # 中は不透明にその色
        cov = coverage(lum(paint), 57, 64)                   # 芯の帯は全面覆う
        self.assertGreater(cov, 0.98)


class SprayTest(unittest.TestCase):
    def _spray(self, img, width=12, p=1.0, seed=7):
        pts = [(20, 60, p), (140, 60, p)]
        return dt.stroke(img, pts, color=(0, 0, 0), width=width, kind="spray", seed=seed)

    def test_spray_is_speckled_not_solid(self):
        out = self._spray(blank())
        a = lum(out)
        tinted = float((a[48:73, 40:120] < 245).mean())     # 散布の広がり
        self.assertGreater(tinted, 0.1)
        self.assertLess(tinted, 0.98)                        # ベタではない（点の散布）

    def test_spray_density_follows_pressure(self):
        hi = lum(self._spray(blank(), p=1.0))
        lo = lum(self._spray(blank(), p=0.15))
        dark_hi = float((255 - hi[48:73, 40:120]).mean())
        dark_lo = float((255 - lo[48:73, 40:120]).mean())
        self.assertGreater(dark_hi, dark_lo * 1.4)           # 筆圧が高いほど濃い

    def test_spray_darkens_when_layered(self):
        once = self._spray(blank())
        twice = self._spray(once)
        d1 = float((255 - lum(once)[48:73, 40:120]).mean())
        d2 = float((255 - lum(twice)[48:73, 40:120]).mean())
        self.assertGreater(d2, d1 * 1.15)                    # 重ねると濃くなる

    def test_spray_spread_follows_size(self):
        def extent(width):
            a = lum(self._spray(blank(), width=width))
            rows = (a[:, 40:120] < 245).any(axis=1)
            return int(rows.sum())
        self.assertGreater(extent(24), extent(6) * 1.5)      # サイズが大きいほど広がる

    def test_spray_is_deterministic(self):
        a = np.asarray(self._spray(blank()))
        b = np.asarray(self._spray(blank()))
        self.assertTrue((a == b).all())                      # 同じ種・入力なら同じ結果


class DryBrushTest(unittest.TestCase):
    def _dry(self, p, width=14, seed=11):
        pts = [(20, 60, p), (140, 60, p)]
        return dt.stroke(blank(), pts, color=(0, 0, 0), width=width, kind="drybrush", seed=seed)

    def test_drybrush_coverage_follows_pressure(self):
        cov_hi = coverage(lum(self._dry(1.0)), 53, 68)
        cov_mid = coverage(lum(self._dry(0.5)), 53, 68)
        cov_lo = coverage(lum(self._dry(0.2)), 53, 68)
        self.assertGreater(cov_hi, 0.65)                     # 高筆圧ではほぼ付く
        self.assertLess(cov_mid, cov_hi)                     # 中筆圧でかすれが出る
        self.assertLess(cov_lo, cov_hi * 0.6)                # 低筆圧では被覆が大きく欠ける

    def test_drybrush_is_deterministic(self):
        a = np.asarray(self._dry(0.5))
        b = np.asarray(self._dry(0.5))
        self.assertTrue((a == b).all())


class PressureProfileTest(unittest.TestCase):
    def test_gpen_width_follows_pressure(self):
        hi = dt.stroke(blank(), [(20, 60, 1.0), (140, 60, 1.0)], color=(0, 0, 0), width=12, kind="gpen")
        lo = dt.stroke(blank(), [(20, 60, 0.15), (140, 60, 0.15)], color=(0, 0, 0), width=12, kind="gpen")
        self.assertLess(band_height(lum(lo)), band_height(lum(hi)) * 0.7)

    def test_new_brushes_are_registered(self):
        for kind in ("paint", "spray", "drybrush"):
            self.assertIn(kind, dt.BRUSHES)
        out = dt.apply("stroke", blank(), points=[(20, 60), (140, 60)], kind="spray", seed=1)
        self.assertEqual(out.size, (160, 120))               # 名前で呼んで使える


if __name__ == "__main__":
    unittest.main()
