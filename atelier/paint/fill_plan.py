"""Pro の塗りの工程の筆の通り道を、Plus の塗り（plus_reveal.ColorReplay）と同じ決め方で作る。

Pro の塗りは前は、色ごとの塊を縁からの帯に分けて運び（fill_ops の bands）、穂先が隣の色に掛からないよう縁で細くしたので、
1 回目で塗る所の 2 割ほどが塗り残った。残りを比べたあとの描き足し（refine_ops）が、十数回にわたって絵じゅうの色へ戻り、
細い筆で点を打つように埋めた（320×240 の下塗りで 8,467 本、色へ戻った回数 126）。見ていると塗り方が汚く、Plus の方が
人が塗っているように見えた。

Plus の決め方は、色を広い順に 1 つずつ、色の中は形ごとに今の位置から近い順、形の中は縁から内への帯に沿って筆の幅で埋め、
筆の幅で届かない隙間はその形を離れる前に細い筆で埋める。ここでは ColorReplay の計画（_groups・_paint）をそのまま動かし、
出てきた筆先の並び（筆を上げるまで、または色が替わるまで）を、アプリの筆の操作（tool_ops.Op）にする。
Plus は画素を形の中にだけ置くが、Pro は本物の筆で描くので、はみ出さない所は fill_ops と同じく fit_ops で合わせる。
ColorReplay そのものは変えない（Plus の振る舞いはそのまま）。窓の絵（QImage）を作る __init__ は通らず、計画に要る物だけを置く。
"""
from __future__ import annotations

import threading

import numpy as np


def plan(before_rgb: np.ndarray, goal_rgb: np.ndarray, radius: int | None = None) -> tuple:
    """before から goal へ塗る筆の通り道。返すのは ([(色, [(x, y, 半径), ...]), ...], 画素ごとの色の番号, 色の番号ごとの芯の色, 塗る順の色の番号)"""
    from PIL import Image
    from atelier.paint.plus_reveal import ColorReplay
    rp = ColorReplay.__new__(ColorReplay)
    rp.before = Image.fromarray(np.ascontiguousarray(before_rgb, np.uint8), "RGB")
    rp.after = Image.fromarray(np.ascontiguousarray(goal_rgb, np.uint8), "RGB")
    rp._now = np.array(before_rgb, dtype=np.uint8)
    rp._goal = np.asarray(goal_rgb, dtype=np.uint8)
    rp._left = (rp._now != rp._goal).any(axis=2)
    rp.repaired = False
    rp.radius = max(2, round(min(rp.after.size) / 15)) if radius is None else max(1, int(radius))
    rp.visual_rate = 1
    rp.color = rp.stage = rp._tip = rp._glide = rp.last_capsule = rp._fit = rp._held = None
    grouped = rp._groups()
    # ColorReplay._paint は (key, seeds, order, strips) の 4 つを読む。Pro の筆は色ごとの整え（refine_group）で
    # 境目を直すので、筋を隣の色の筆で置く Plus の動き（strips）は使わない（使うと筆の向きのそろいが下がった）
    rp._grouped = {"value": (*grouped, np.zeros(grouped[0].shape, bool))}
    # 縁と筋へさらに届かせる筆、筋のために広げる色の箱、最後の 1 画素の筆も使わない（0.1.266 で Plus に入れたもの。
    # Pro で使うと筆の向きのそろいが 0.146 から 0.131 に下がった。Pro の残りは比べたあとの描き足しが埋める）
    rp.rim_reach, rp.sweep_left, rp.box_margin = 0.0, False, 0
    rp.slide_visible = False   # 筆を滑らせて見せる点（Plus の B-190 の直し）は、Pro の計画の点に入れない
    rp._ready = threading.Event()
    rp._ready.set()
    strokes, cur, col = [], [], None
    for tip in rp._paint():
        if tip is None or (col is not None and rp.color != col):
            if cur:
                strokes.append((col, cur))
            cur = []
            if tip is None:
                continue
        col = rp.color
        cur.append(tuple(float(v) for v in tip[:3]))
    if cur:
        strokes.append((col, cur))
    key, seeds, order = grouped
    return strokes, key, seeds, order
