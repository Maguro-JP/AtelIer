"""線の手本（ラフ画・アタリ・線画・清書の工程の絵）を、1 本ずつのストローク（tool_ops.Op）に分ける。

- 手本の暗い所（インク）を、インクの色の系統ごとに分ける（stroke_marks.split。白い紙からの差として読む）
- 系統ごとに、つながった線を、いちばん長い道 → 枝の順に 1 本ずつのストロークにする（stroke_paths.trace）。
  1 本は始めから終わりまで続けて引き、線と線の間は道具を上げて移る
- 太さは線の太さ（道が受け持つ画素までの距離）から、筆圧は点ごとの太さの割合と入り抜きから決める
- 線より太い所（塗った瞳など）は、同じ道具・同じ色で往復して塗る（線の道具の工程では持ち替えない）。往復の帯の幅は
  道具の実物の太さ（細いペンなら 0.3 mm）で、道具を太らせて塗らない
- 太さは道具の実物の太さの範囲に収める（tool_motion.size_range_px）。手本の線の方が太い所は、比べたあとに並べて描き足す
- はみ出さない: 手本の線（とその 1 画素のまわり）の外には穂先を掛けない（tool_fit.fit_ops）
- 色: 指定（color）があれば全部その 1 色（1 本の色鉛筆・1 本のペン）。無ければ系統ごとの手本のインクの色で、
  系統が替わるときが持ち替え。系統は多い順に描き終えてから次へ移る
使うのは numpy と Pillow だけ（配る版に scipy は入っていない）。
"""
from __future__ import annotations

import numpy as np

from atelier.paint import tool_motion
from atelier.paint.stroke_marks import dilate, line_half, split
from atelier.paint.stroke_paths import cell_size, dot, pieces, sweep, trace
from atelier.paint.tool_fit import distance_to, fit_ops, solid_share
from atelier.paint.tool_ops import ink_mask, order_near, rgb_on_white, stroke_to_op


def line_ops(sample, tool: str = "pen", color=None, start=(0.0, 0.0), size_cap: float | None = None,
             only=None) -> list:
    """sample（PIL の絵か RGB の配列）から、線の道具 tool の操作の列。only を渡すと、その画素（bool の配列）だけを描く"""
    from atelier.paint.brush import PRESETS
    from atelier.paint.tool_ops import BRUSH_OF
    A = rgb_on_white(sample).copy()
    h, w = A.shape[:2]
    allowed = dilate(ink_mask(A), 1)   # 穂先を掛けてよい所（手本の線と、その 1 画素のまわり。描き足しの回でも手本の線全部）
    if only is not None:
        A[~np.asarray(only, bool)] = 255
    # 線とみるのは十分に暗い所だけ（描き足しの比べ refine_ops と同じ物差し）。紙のトーンや線の縁のごく薄い灰色まで線の道具で
    # 描くと、線が手本の何倍もの太さになり、紙のトーンを色鉛筆の色で塗った
    A[~ink_mask(A)] = 255
    B = np.full_like(A, 255)
    px_mm = tool_motion.px_per_mm((w, h))
    marks = split(A, B, px_mm)
    if marks.mode == "none":
        return []
    ink = marks.key >= 0
    half = float(line_half(ink)) if ink.any() else 1.0
    cell = cell_size((w, h))
    groups: dict = {}
    for pc in pieces(marks.key, marks.kinds, cell):
        groups.setdefault(pc.key, []).append(pc)
    # 色ごとにまとめる（同じ色の線と太い所は続けて描き、持ち替えない）
    by_color: dict = {}
    for k, pcs in groups.items():
        c = tuple(color) if color is not None else marks.colors[k]
        by_color.setdefault(c, []).extend(pcs)
    order = sorted(by_color, key=lambda c: -sum(p.area for p in by_color[c]))
    ops = []
    cur = np.asarray(start, np.float64)
    _lo, hi = tool_motion.size_range_px(tool, px_mm)
    brush = next((b for b in PRESETS if b.name == BRUSH_OF.get(tool, "")), None)
    lane = hi * (solid_share(brush) if brush is not None else 1.0)
    for c in order:
        for pc in order_near(by_color[c], cur):
            if len(pc.cells) == 1:
                sts = dot(pc)
            elif pc.thickness_px() > max(2.0 * hi, 2.0 * cell, 4 * max(half, 1.0) if pc.kind == "fill" else 3.0 * hi):
                # 道具より太い所: 道具の太さの帯で往復して埋める（道具を太らせない）
                sts = sweep(pc, hi / 2.0, cur, w, lane=lane)
            else:
                sts = trace(pc, w, half)
            cap = max(1.0, 2.0 * half) if pc.kind != "fill" else None   # 線の太さを、この絵の線の太さより太くしない
            if size_cap is not None:
                cap = size_cap if cap is None else min(cap, size_cap)
            for st in sts:
                op = stroke_to_op(st, tool, c, "line", w, size_cap=cap, px_mm=px_mm)
                ops.append(op)
                cur = op.points[-1]
    if ops:
        room = distance_to(~allowed, hi / 2.0 + 3)
        ops = fit_ops(ops, room, {b.name: b for b in PRESETS})
    return ops
