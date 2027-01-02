"""手・足・顔の囲みの中で、下塗りの面を細かく分ける。

囲みの中も外と同じ広さにまとめると、指の光る側と陰の側、目の中の色が 1 つの面になり、指の間が埋まった。
"""
from __future__ import annotations

FINER = 5.0             # 囲みの中で、面をまとめにくくする倍数（指の光る側と陰の側、目の中の色を 1 つの面にしない。私の推測）


def hold(size, boxes):
    """手・足・顔の囲み boxes の中で、下塗りの面をまとめにくくする倍数（(高さ, 幅) の配列。囲みの外は 1）。
    塗った後に崩れた画素だけを塗り直すと、直した所の形（ひし形の点や塊）が絵に残った。面を分ける時に細かくすれば、
    面はどれも元の絵の縁で終わる。倍数は囲みの縁へ向けてなだらかに 1 へ戻し、囲みの四角を絵に出さない"""
    import numpy as np
    w, h = size
    out = np.ones((h, w), np.float32)
    for x0, y0, x1, y1 in boxes or ():
        bw, bh = max(1.0, x1 - x0), max(1.0, y1 - y0)
        yy, xx = np.ogrid[:h, :w]
        away = np.maximum(np.abs(xx - (x0 + x1) / 2) / bw, np.abs(yy - (y0 + y1) / 2) / bh)
        out = np.maximum(out, 1 + (FINER - 1) * np.clip((0.75 - away) / 0.25, 0, 1))
    return out.astype(np.float32)
