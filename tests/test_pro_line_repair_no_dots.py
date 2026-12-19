"""Pro の線の工程の描き足し（refine_ops.refine_lines）が、線の途切れを点で打たず、手本の線に沿って元の線につながる
ストロークで埋めることを止める試験（#420「線を補正する処理が、途切れを連続線で直さず点を打つ」）。

前は足りない画素だけを line_ops に渡したので、線の途中の小さな抜けが 1 升の塊になり、離れた所へ点を続けて打った。
手本そのものが点の所（模様の点）は点のまま打ってよい。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

W, H = 256, 384
INK = (40, 40, 40)


def broken_lines():
    """3 画素の線の手本と、その線に 2×2 の抜けを 25 か所と 12 画素の切れを 1 か所空けて描いたレイヤー。
    手本には、線から離れた模様の点（3×3）も 1 つ置き、レイヤーでは描いていない"""
    t = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(t)
    d.arc((30, 30, 226, 354), 20, 340, fill=INK, width=3)
    d.line((60, 200, 200, 220), fill=INK, width=3)
    ink = np.asarray(t.convert("L")) < 128
    lay = np.zeros((H, W, 4), np.uint8)
    lay[ink] = INK + (255,)
    d.rectangle((127, 120, 129, 122), fill=INK)   # 模様の点（手本だけ）
    ys, xs = np.nonzero(ink)
    for i in np.random.default_rng(1).choice(len(xs), 25, replace=False):
        lay[ys[i] - 1:ys[i] + 1, xs[i] - 1:xs[i] + 1] = 0
    lay[195:226, 120:132] = 0
    return t, lay


class LineRepairNoDots(unittest.TestCase):
    def test_gaps_are_joined_with_strokes_not_dots(self):
        from atelier.paint import refine_ops
        from atelier.paint.line_ops import SHORT_PX
        from atelier.paint.tool_ops import PENCIL_COLOR
        sample, lay = broken_lines()
        ops = refine_ops.refine_lines(lay, sample, "pencil", PENCIL_COLOR, 1, erase=False)
        self.assertTrue(ops)
        missing = refine_ops.target_ink(sample) & ~refine_ops.covered(lay, sample)
        dot = np.zeros_like(missing)
        dot[120:123, 127:130] = True
        short = [o for o in ops if o.length < SHORT_PX]
        # 点を打ってよいのは、手本の模様の点の所だけ
        stray = [o for o in short if not dot[int(round(o.points[0][1])), int(round(o.points[0][0]))]]
        self.assertEqual([], [(round(float(o.points[0][0])), round(float(o.points[0][1]))) for o in stray],
                         f"線の途切れを点で打った（描き足し {len(ops)} 手のうち {len(stray)} 手）")
        # 線の切れ（12 画素）と模様の点は、どれかのストロークの穂先が通る所にある（描き足しを減らして点を消しただけではない）。
        # 描いた線の中の 2×2 の抜けは点で打たない（線の跡の中の紙の目。refine_ops.HOLE_MOST）
        need = np.zeros_like(missing)
        need[195:226, 120:132] = True
        need = (need & missing) | (dot & missing)
        reach = np.zeros_like(missing)
        yy, xx = np.mgrid[0:H, 0:W]
        for o in ops:
            r = o.size / 2.0 + 1.5
            for x, y in o.points[:, :2]:
                y0, y1, x0, x1 = int(y - r - 1), int(y + r + 2), int(x - r - 1), int(x + r + 2)
                y0, x0 = max(y0, 0), max(x0, 0)
                reach[y0:y1, x0:x1] |= (yy[y0:y1, x0:x1] - y) ** 2 + (xx[y0:y1, x0:x1] - x) ** 2 <= r * r
        self.assertTrue(need[120:123, 127:130].any() and need[195:226, 120:132].any())
        left = int((need & ~reach).sum())
        self.assertEqual(0, left, f"線の切れと模様の点 {int(need.sum())} 画素のうち {left} を描き足していない")
        # 切れは元の線につながる 1 本で埋める（切れの長さより長いストロークがある）
        self.assertTrue(any(o.length >= 12 for o in ops), [round(float(o.length), 1) for o in ops])

if __name__ == "__main__":
    unittest.main()
