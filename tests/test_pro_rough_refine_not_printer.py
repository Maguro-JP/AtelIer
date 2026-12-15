"""Pro のラフ画の描き足しの回が、プリンターのように絵の左上から右下へ 1 行ずつ点で現れないことの試験。

描き足しの回では、描き残した所の多くが 1 画素ほどの点になる。鉛筆（line_ops.BIG_FIRST）は塊を面積だけで並べ替えていたので、
面積の同じ点は pieces の順（連結成分を左上から行の順に数えた順）のまま引かれ、実寸 768×1152 の窓の経路で、ラフ画の後半の
コマの点が 53 コマ続けて行の順に進んだ（0.1.358）。直したあとは、同じ大きさの段の中を今の筆の位置から近い順に引く。
描く点と線は変えず、順だけを変える
"""
import unittest

import numpy as np
from PIL import Image, ImageDraw


def _figure():
    im = Image.new("RGB", (192, 288), "white")
    d = ImageDraw.Draw(im)
    d.ellipse((40, 20, 150, 130), outline=(40, 40, 40), width=2)
    d.line((95, 130, 95, 260), fill=(40, 40, 40), width=2)
    d.line((95, 170, 30, 220), fill=(40, 40, 40), width=2)
    d.line((95, 170, 160, 220), fill=(40, 40, 40), width=2)
    return im


def _scattered_misses(A, n=60, seed=3):
    """描き足しの回の描き残し: 線の上に散った 1 画素の点"""
    from atelier.paint.tool_ops import ink_mask
    ink = ink_mask(A)
    ys, xs = np.nonzero(ink)
    pick = np.random.default_rng(seed).choice(len(ys), n, replace=False)
    only = np.zeros(ink.shape, bool)
    only[ys[pick], xs[pick]] = True
    return only


def _raster_run(points, width):
    """続けて引いた印の始まりが、行の順（y が増える、同じ行なら x が増える）に進んだ割合と、続いた一番長い所"""
    p = np.asarray(points, np.float64)
    key = np.round(p[:, 1]) * width + p[:, 0]
    fwd = np.diff(key) > 0
    run = best = 0
    for v in fwd:
        run = run + 1 if v else 0
        best = max(best, run)
    return float(fwd.mean()), best


class RoughRefineNotPrinterTest(unittest.TestCase):

    def setUp(self):
        from atelier.paint.tool_ops import rgb_on_white
        self.A = rgb_on_white(_figure())
        self.only = _scattered_misses(self.A)

    def ops(self):
        from atelier.paint.line_ops import line_ops
        from atelier.paint.tool_ops import PENCIL_COLOR
        return line_ops(self.A, "pencil", color=PENCIL_COLOR, only=self.only)

    def test_scattered_dots_are_not_drawn_in_row_order(self):
        """直す前は 56 本の点のうち 55 本が前の点より行の順で後ろにあり、52 本続けて行の順に進んだ"""
        ops = self.ops()
        self.assertGreater(len(ops), 20)
        share, run = _raster_run([o.points[0] for o in ops], self.A.shape[1])
        self.assertLessEqual(share, 0.75, (share, run))
        self.assertLessEqual(run, len(ops) // 2, (share, run))

    def test_big_shapes_still_come_first(self):
        """面積の段の大きい塊から描く順（ラフ画は大きな形から）は変えない"""
        from atelier.paint import line_ops as lo
        from atelier.paint.stroke_paths import cell_size, pieces
        from atelier.paint.stroke_marks import split
        from atelier.paint import tool_motion
        A = self.A
        h, w = A.shape[:2]
        marks = split(A, np.full_like(A, 255), tool_motion.px_per_mm((w, h)))
        found = list(pieces(marks.key, marks.kinds, cell_size((w, h))))
        seq = lo.big_then_near(found, (0.0, 0.0))
        self.assertEqual(sorted(id(p) for p in seq), sorted(id(p) for p in found))
        tiers = [int(np.log2(max(1, p.area))) for p in seq]
        self.assertEqual(tiers, sorted(tiers, reverse=True))

    def test_only_the_order_changes(self):
        """引く点と線の組は、面積だけで並べた前の順と同じ（描き上がりの画素は変わらない）"""
        from unittest import mock
        from atelier.paint import line_ops as lo
        now = self.ops()
        with mock.patch.object(lo, "big_then_near", lambda found, start: sorted(found, key=lambda p: -p.area)):
            before = self.ops()

        def key(o):
            return (o.tool, tuple(o.color), round(float(o.size), 3), np.round(np.asarray(o.points), 3).tobytes())
        self.assertEqual(sorted(map(key, now)), sorted(map(key, before)))


if __name__ == "__main__":
    unittest.main()
