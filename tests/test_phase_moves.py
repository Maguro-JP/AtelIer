"""アタリのずれを動かして直す道具（atelier/ai/phase_moves.py）を、作りの絵で確かめる（模型を使わない）。

確かめる物:
- changed の外は 1 画素も変わらない（直した所の外を変えない決まり）
- 動かした物の重心が、頼んだ量（ずらす・回す・大きさ）に合う
- 元の所に、動かした物の画素が残らない（消してから描く。上から重ねて二重にしない）
- transform_mask の囲みが、貼った物と重なる（土台とラフに同じ形で記録できる）
"""
import math
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_moves as mv  # noqa: E402

RED = (200, 30, 30)


def scene(size=(96, 96)):
    """縦の縞の背景（模様のある紙）に、赤い四角を 1 つ置いた絵と、その四角の囲み"""
    w, h = size
    a = np.zeros((h, w, 3), np.uint8)
    a[:, :, :] = 235
    a[:, ::6, :] = 200   # 背景の縞（埋めた所が 1 色の塗りつぶしでないことを見る）
    im = Image.fromarray(a)
    d = ImageDraw.Draw(im)
    box = (30, 40, 50, 70)
    d.rectangle(box, fill=RED)
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rectangle(box, fill=255)
    return im, m


def red(im):
    a = np.asarray(im.convert("RGB")).astype(int)
    return (abs(a[..., 0] - RED[0]) < 40) & (a[..., 1] < 90) & (a[..., 2] < 90)


def centroid(b):
    ys, xs = np.nonzero(b)
    return float(xs.mean()), float(ys.mean())


def outside_diff(a, b, changed):
    x = np.asarray(a.convert("RGB")).astype(int)
    y = np.asarray(b.convert("RGB")).astype(int)
    m = np.asarray(changed.convert("L")) > 127
    return int(np.abs(x - y).max(axis=2)[~m].max()) if (~m).any() else 0


class MovesTest(unittest.TestCase):
    def test_shift_moves_the_piece_and_keeps_the_outside(self):
        im, m = scene()
        out, changed = mv.shift_subject(im, m, 14, -6)
        self.assertEqual(outside_diff(im, out, changed), 0)
        cx0, cy0 = centroid(red(im))
        cx1, cy1 = centroid(red(out))
        self.assertLessEqual(abs(cx1 - cx0 - 14), 1.0)
        self.assertLessEqual(abs(cy1 - cy0 + 6), 1.0)
        # 元の所（動かした先と重ならない所）に赤が残らない
        moved = np.asarray(mv.transform_mask(m, 14, -6)) > 127
        old = (np.asarray(m) > 127) & ~moved
        self.assertFalse(red(out)[old].any())
        # 埋めた所は 1 色ではなく、背景の縞が続いている
        filled = np.asarray(out.convert("RGB"))[old]
        self.assertGreater(len({tuple(p) for p in filled.reshape(-1, 3).tolist()}), 1)

    def test_rotate_about_turns_the_piece(self):
        im, m = scene()
        center = (40.0, 70.0)   # 下の辺の中心（足の中心を軸に回すのと同じ）
        out, changed = mv.rotate_about(im, m, 20, center)
        self.assertEqual(outside_diff(im, out, changed), 0)
        b = red(out)
        ys, xs = np.nonzero(b)
        # 回した四角の一番上の点は、軸から見て反時計回りに 20 度の向きへ倒れる（上の辺の中心は左へ動く）
        top = ys.min()
        self.assertLess(float(xs[ys <= top + 1].mean()), 40.0)
        cx, cy = centroid(b)
        ang = math.degrees(math.atan2(-(cy - center[1]), cx - center[0]))
        self.assertAlmostEqual(ang, 90 + 20, delta=3)

    def test_scale_part_changes_the_size(self):
        im, m = scene()
        out, changed = mv.scale_part(im, m, 1.5)
        self.assertEqual(outside_diff(im, out, changed), 0)
        before, after = red(im).sum(), red(out).sum()
        self.assertAlmostEqual(after / before, 1.5 ** 2, delta=0.25)
        c0, c1 = centroid(red(im)), centroid(red(out))
        self.assertLessEqual(abs(c0[0] - c1[0]), 1.0)
        self.assertLessEqual(abs(c0[1] - c1[1]), 1.0)

    def test_transform_mask_covers_the_placed_piece(self):
        im, m = scene()
        out, _changed = mv.cut_place(im, m, dx=-10, dy=12, angle=15)
        mm = np.asarray(mv.transform_mask(m, -10, 12, 15, center=mv.center_of(m))) > 127
        b = red(out)
        self.assertGreater((b & mm).sum() / b.sum(), 0.95)

    def test_rotate_canvas_fills_the_corners(self):
        im, _m = scene()
        out, changed, holes = mv.rotate_canvas(im, 5)
        self.assertEqual(out.size, im.size)
        h = np.asarray(holes) > 127
        self.assertTrue(h.any())
        # 空いた角は黒や 1 色のままにしない（近い外の画素を写す）
        self.assertFalse((np.asarray(out.convert("RGB"))[h] == 0).all())
        self.assertTrue((np.asarray(changed) > 127).all())

    def test_nothing_to_move_changes_nothing(self):
        im, _m = scene()
        out, changed = mv.cut_place(im, Image.new("L", im.size, 0), dx=5)
        self.assertEqual(outside_diff(im, out, Image.new("L", im.size, 0)), 0)
        self.assertFalse((np.asarray(changed) > 0).any())

    def test_seam_band_is_the_edge(self):
        _im, m = scene()
        band = np.asarray(mv.seam_band(m, 3)) > 127
        inner = np.zeros_like(band)
        inner[40 + 4:70 - 3, 30 + 4:50 - 3] = True
        self.assertFalse((band & inner).any())
        self.assertTrue(band[40, 30])


if __name__ == "__main__":
    unittest.main()
