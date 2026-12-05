"""色の手本（塗りの工程の絵）を、1 色ずつの塗りのストローク（tool_ops.Op）に分ける。

- 手本と下の見え方（below）の差の画素を、色の近い画素ごとに 1 色にまとめる（stroke_marks.split の面の跡。差 24 以内を 1 色）
- 色は明るい色から暗い色の順に塗る（水彩で明るい色から重ねる描き方。暗い色の縁が明るい色のはみ出しを覆う）。
  1 色の所を全部塗り終えてから、道具を上げて次の色に替える（1 本のストロークが置く色は 1 つ）
- 1 色の中は、つながった塊ごとに、今の位置から近い順。広い塊は長い向きに往復する帯（stroke_paths.sweep）、
  筆の幅に収まる細い塊は真ん中をなぞる 1 本（stroke_paths.trace）、1 升の塊は点を置く 1 手
- 筆の太さは塊の太さに合わせ、実物の筆の幅（tool_motion.BRUSH_MM、2〜20 mm）の中に収める。size_cap で上限を下げられる
  （描き足しの回で、細い筆に持ち替える）
"""
from __future__ import annotations

import numpy as np

from atelier.paint import tool_motion
from atelier.paint.stroke_marks import lum, split
from atelier.paint.stroke_paths import cell_size, dot, pieces, sweep, trace
from atelier.paint.tool_ops import order_near, rgb_on_white, stroke_to_op


def fill_ops(sample, below, tool: str = "brush", start=(0.0, 0.0), size_cap: float | None = None, only=None) -> list:
    """sample（手本）と below（いま見えている絵）から、塗りの操作の列。only を渡すと、その画素だけを塗る"""
    A = rgb_on_white(sample).copy()
    B = rgb_on_white(below)
    h, w = A.shape[:2]
    if only is not None:
        m = ~np.asarray(only, bool)
        A[m] = B[m]
    px_mm = tool_motion.px_per_mm((w, h))
    marks = split(A, B, px_mm)
    if marks.mode == "none":
        return []
    cell = cell_size((w, h))
    lo, hi = (0.5 * v * px_mm for v in tool_motion.BRUSH_MM)
    if size_cap is not None:
        hi = max(0.5, min(hi, size_cap / 2.0))
        lo = min(lo, hi)
    by_color: dict = {}
    for pc in pieces(marks.key, marks.kinds, cell):
        kind = marks.kinds[pc.key]
        c = marks.colors[pc.key]
        by_color.setdefault((kind, c), []).append(pc)
    # 消す所が先（消してから描く）、次に明るい色から暗い色へ
    order = sorted(by_color, key=lambda kc: (kc[0] != "erase", -float(lum(np.array(kc[1], np.float32)))))
    ops = []
    cur = np.asarray(start, np.float64)
    for kind, c in order:
        use = "eraser" if kind == "erase" else tool
        for pc in order_near(by_color[(kind, c)], cur):
            thick = pc.thickness_px()
            if len(pc.cells) == 1:
                sts, cap = dot(pc), max(1.0, min(2 * hi, thick + cell))
            elif thick <= 2 * lo + cell:
                sts, cap = trace(pc, w, thick / 2.0), 2 * hi
            else:
                r = float(min(hi, max(lo, thick / 2.0)))
                sts, cap = sweep(pc, r, cur, w), 2 * r * 1.15
            for st in sts:
                op = stroke_to_op(st, use, c, "erase" if kind == "erase" else "fill", w, size_cap=cap)
                if kind != "erase" and len(st.path) > 1:
                    op.pressures[:] = 1.0   # 塗りは押し付けて同じ太さで運ぶ（入り抜きで細くすると帯の端に塗り残しが出た）
                ops.append(op)
                cur = op.points[-1]
    return ops
