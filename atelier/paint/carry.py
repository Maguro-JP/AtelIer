"""coats のストロークを、筆の運びにする計算。

運びは replay_job.ReplayJob が画面でたどる形（("lift",) と ("move", (x, y, 半径), 画素の番号, 区切り, 色)）で出す。
色の 5 番目は coats.Patch で、画素ごとの濃さを引くのに使う（patch_job.PatchJob）。
"""
from __future__ import annotations

import math

import numpy as np

HOP = 0.7   # 同じ 1 色の次のストロークの始めが、筆の半径のこの倍より近ければ、筆を上げずに折り返す


def strokes(patch, pos=None, last=None):
    """patch を塗る運び。pos は今の筆の位置、last は前に塗った色"""
    color = (*patch.color, 255, patch)
    none = np.zeros(0, np.int64)
    for line, idx, seg in patch.lines:
        order = np.argsort(seg, kind="stable")
        idx, seg = idx[order], seg[order]
        cuts = np.searchsorted(seg, np.arange(len(line)))
        tips = [tuple(float(v) for v in q) for q in line]
        if pos is not None and not (last is patch and math.dist(pos, tips[0][:2]) <= HOP * tips[0][2]):
            yield ("lift",)
        yield ("move", tips[0], none, [], color)
        for i, (a, b) in enumerate(zip(tips, tips[1:])):
            some = idx[cuts[i]:cuts[i + 1]]
            yield ("move", b, some, [(a[:2], b[:2], max(a[2], b[2]))] if len(some) else [], color)
        pos, last = tips[-1][:2], patch
