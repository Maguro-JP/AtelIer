"""Pro の塗りが、プリンターの印字のように行を上から下へ走査せず、形ごとに太い筆から塗ることを確かめる試験。

直す前（0.1.296）は次の 2 つで、塗りがプリンターのように動き、横の帯が積み重なった跡（積層）が見えた。
- 初めの塗りで、太い筆の区間が筆の太さ（36 画素ほど）より短いと、縁の細い区間にそろえていた（tool_fit.merge_short_runs）。
  320×240 の下塗りで、脚の面（21×32 画素）を 0.8〜2.8 画素の筆だけで塗り、残りを細い筆の描き足しと画素合わせが埋めた
- 仕上げの画素合わせ（refine_ops.finish_pixels）が、横の列だけを、近い順に上から下へ並べて塗っていた
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def scan_steps(ops) -> float:
    """続けて塗った操作の始まりの y が、同じ行か次の行へ進んだ（0 ≤ dy ≤ 1.5）割合。行を走査すると 1 に近い"""
    ys = np.array([op.points[0][1] for op in ops], np.float64)
    if len(ys) < 2:
        return 0.0
    dy = np.diff(ys)
    return float(((dy >= 0) & (dy <= 1.5)).mean())


def order_y_corr(ops) -> float:
    """塗った順と、始まりの y の順位の相関（スピアマン）。上から下へ走査すると 1 に近い"""
    ys = np.array([op.points[0][1] for op in ops], np.float64)
    if len(ys) < 3:
        return 0.0
    r1 = np.argsort(np.argsort(np.arange(len(ys))))
    r2 = np.argsort(np.argsort(ys, kind="stable"))
    return float(np.corrcoef(r1, r2)[0, 1])


def row_banding(img: np.ndarray, sample: np.ndarray, region: np.ndarray) -> float:
    """行ごとの色の差（塗った絵 - 手本の明るさの差の行の平均）の、周期の短い成分の大きさ（9 行の移動平均を引いた残りの標準偏差）。
    横の帯が積み重なると、行ごとに差が揺れて大きくなる"""
    e = img.astype(np.float32).mean(-1) - sample.astype(np.float32).mean(-1)
    cnt = region.sum(axis=1)
    prof = np.where(cnt > 0, (e * region).sum(axis=1) / np.maximum(cnt, 1), 0.0)
    k = 9
    smooth = np.convolve(np.pad(prof, k // 2, mode="edge"), np.ones(k) / k, mode="valid")
    return float(np.std(prof - smooth))


def soft_edges(w=200, h=160):
    """手本（円と縦長の帯の色の面）と、縁を薄く塗り残したレイヤー（画素合わせが拾う画素は縁の輪と帯の縁）"""
    sample = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(sample)
    d.ellipse((30, 20, 130, 120), fill=(200, 60, 60))
    d.rectangle((160, 50, 175, 120), fill=(60, 90, 200))
    sample = np.asarray(sample)
    paint = sample.min(axis=2) < 250
    layer = np.zeros((h, w, 4), np.uint8)
    layer[paint, :3] = sample[paint]
    layer[paint, 3] = 255
    # 縁の 2 画素を薄くする（筆の縁のやわらかい所）
    from atelier.paint.stroke_marks import dilate
    inner = paint & ~dilate(~paint, 2)
    layer[paint & ~inner, 3] = 140
    return sample, layer


class PixelFinishNotScanTest(unittest.TestCase):
    def test_pixel_finish_follows_shapes_not_rows(self):
        """画素合わせは、塊（縁の輪、縦の帯）ごとに、塊の向きの列で塗る。絵全体を上から下へ行の順に走査しない"""
        from atelier.paint.refine_ops import finish_pixels
        sample, layer = soft_edges()
        below = np.full_like(sample, 255)
        sc, ops = finish_pixels(layer, below, sample, "brush")
        self.assertGreater(sc["pixels"], 0)
        # 縦長の所（帯の左右の縁、円の左右）は縦の列で塗る。横の列だけでは塗らない
        moving = [op for op in ops if np.ptp(op.points[:, 0]) + np.ptp(op.points[:, 1]) > 0.5]
        vertical = sum(1 for op in moving if np.ptp(op.points[:, 0]) < 0.1)
        self.assertGreater(vertical / max(1, len(moving)), 0.25, "縦長の所も横の列で塗った")

    def test_pixel_finish_on_gradient_is_not_a_printer(self):
        """上から下へ明るさの変わる面（影のなだらかな所）を、行を 1 本ずつ上から下へ順に塗らない。
        直す前は、続けて塗った操作の 98% が同じ行か次の行へ進み（プリンターの印字）、絵の幅いっぱいの列を 110 本塗った"""
        from atelier.paint.refine_ops import finish_pixels
        w, h = 200, 160
        yy, xx = np.mgrid[0:h, 0:w]
        m = (xx - 90) ** 2 / 70 ** 2 + (yy - 80) ** 2 / 65 ** 2 < 1
        sample = np.full((h, w, 3), 255, np.uint8)
        t = (yy - 15) / 130.0
        sample[m] = np.stack([230 - 90 * t, 190 - 80 * t, 170 - 60 * t], -1)[m].astype(np.uint8)
        layer = np.zeros((h, w, 4), np.uint8)
        layer[m, :3] = sample[m].mean(0).astype(np.uint8)
        layer[m, 3] = 255
        sc, ops = finish_pixels(layer, np.full_like(sample, 255), sample, "brush")
        self.assertGreater(sc["pixels"], 0)
        self.assertLess(scan_steps(ops), 0.8, "行を上から下へ順に塗った")
        self.assertLess(abs(order_y_corr(ops)), 0.5, "上から下へ塗った")

    def test_pixel_finish_paints_the_largest_shape_first(self):
        """大きい塊から塗る（円の縁の輪は、帯の縁より画素が多い）"""
        from atelier.paint.refine_ops import finish_pixels
        sample, layer = soft_edges()
        below = np.full_like(sample, 255)
        _, ops = finish_pixels(layer, below, sample, "brush", start=(170.0, 150.0))   # 帯の近くから始めても
        first = ops[0].color
        self.assertGreater(first[0], first[2], "小さな帯の縁を先に塗った")

    def test_pixel_finish_runs_without_scipy(self):
        """配る版（packaging/build.sh）に scipy は入っていない。画素合わせは numpy だけで動き、scipy が有るときと同じ操作を出す。
        0.1.297 は塊を分けるのに scipy.ndimage.label を使い、配った版の Pro の塗りが ImportError で止まる形だった"""
        from unittest import mock
        from atelier.paint.refine_ops import finish_pixels
        sample, layer = soft_edges()
        below = np.full_like(sample, 255)
        with_scipy = finish_pixels(layer, below, sample, "brush")[1]
        with mock.patch.dict(sys.modules, {"scipy": None, "scipy.ndimage": None}):
            sc, ops = finish_pixels(layer, below, sample, "brush")
        self.assertGreater(sc["pixels"], 0)
        self.assertEqual([(op.color, op.points.tolist()) for op in with_scipy], [(op.color, op.points.tolist()) for op in ops])


class CoatKeepsThickBrushTest(unittest.TestCase):
    def test_leg_is_coated_with_a_thick_brush(self):
        """初めの塗りは、脚の面（21×32 画素）を太い筆で塗る。縁の細い区間に全部そろえない（直す前は 2.8 画素が一番太い）"""
        import test_pro_paint_order as T
        from atelier.paint import tool_motion
        from atelier.paint.fill_ops import shape_ops
        A, B = T.flat_colors(), T.line_art()
        ops = shape_ops(A, B, "brush", tool_motion.px_per_mm((T.W, T.H)))
        leg = [op for op in ops if op.color[2] < 90 and op.color[0] < 70]
        self.assertTrue(leg)
        self.assertGreaterEqual(max(op.size for op in leg), 6.0, [round(op.size, 1) for op in leg])


def paint_shown(sample, below):
    """test_pro_paint_order.paint と同じ回で塗り、(操作の列, 最後の近さ, 下の見え方に重ねた塗り上がり) を返す"""
    import test_pro_paint_order as T
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from atelier.paint.canvas import Canvas
    from atelier.paint.refine_ops import composite
    from atelier.paint.tool_player import ToolJob, ToolPlayer, layer_rgba
    c = Canvas()
    c.resize(640, 640)
    c.new_canvas(T.W, T.H)
    c.add_layer()
    p = ToolPlayer(c, threaded=False)
    p.rate = 50.0
    done = []
    orig = p._next

    def spy():
        orig()
        if p.op is not None:
            done.append(p.op)
    p._next = spy
    p.start(ToolJob(sample, "fill", "brush", below=below), c.current)
    while p.active():
        p.step(0.05)
    return done, p.scores[-1], composite(below, layer_rgba(c, c.current))


class ProPaintNotScanTest(unittest.TestCase):
    """本物の Canvas に ToolPlayer で下塗りを描き、筆の運びと塗り上がりを測る"""

    @classmethod
    def setUpClass(cls):
        import test_pro_paint_order as T
        from atelier.paint.refine_ops import FINISH_SIZE
        cls.T = T
        cls.sample, cls.below = T.flat_colors(), T.line_art()
        cls.ops, cls.score, cls.shown = paint_shown(cls.sample, cls.below)
        cls.pixel_ops = [op for op in cls.ops if op.size == FINISH_SIZE]

    def test_strokes_do_not_scan_rows(self):
        """色ごとの画素合わせの操作の、塗った順と y の相関が低い（行の走査になっていない）"""
        by: dict = {}
        for op in self.pixel_ops:
            by.setdefault(getattr(op, "touch", None), []).append(op)
        corr = [order_y_corr(v) for v in by.values() if len(v) >= 20]
        self.assertTrue(corr)
        self.assertLess(max(corr), 0.6, corr)

    def test_fewer_hair_strokes(self):
        """太い筆で塗るので、1 画素の筆の画素合わせが減る（直す前 2,278 本）。塗り上がりは手本から離れない"""
        self.assertLess(len(self.pixel_ops), 2200, len(self.pixel_ops))
        self.assertGreaterEqual(self.score["close"], 0.9885, self.score)
        self.assertLessEqual(self.score["outside"], 0.002, self.score)

    def test_no_row_bands(self):
        """塗り上がりに横の帯の跡が出ない（行ごとの色の差の周期の短い成分。直す前 0.134）"""
        region = np.abs(self.sample.astype(int) - self.below.astype(int)).max(-1) > 10
        self.assertLess(row_banding(self.shown, self.sample, region), 0.13)


if __name__ == "__main__":
    unittest.main()
