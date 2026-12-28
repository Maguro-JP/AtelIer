"""描き直した手が、肌の手のままか。

手の描き直しは、指の形の良し悪しだけで採ると、肌の手を白い手袋に変えた絵も「指が整った」として採ってしまう。
手の関節の点の色を前と後で比べ、頼んでいないのに肌の色が消えた描き直しを見分ける。
"""
from __future__ import annotations

import re

import numpy as np

WARM = 24      # 肌とみる、関節の点の赤と青の差（0〜255）の下限。実物の絵の肌の手は 40〜60、白い手袋は 16
KEPT = 0.5     # 描き直したあとに残っていてほしい、その差の割合。正しく直った手は 0.75 より上、手袋になった手は 0.27
COVERED = re.compile(r"\b(?:gloves?|mittens?|gauntlets?)\b")   # 手を覆う物の頼みがあれば、色が変わってよい


def _warmth(image, points):
    """点の所の、赤と青の差の中央値。前と後の同じ所を比べるので、照らす光の強さでは変わりにくい"""
    a = np.asarray(image.convert("RGB"), np.int16)
    p = np.round(np.asarray(points, float)[:, :2]).astype(int).clip(0, (a.shape[1] - 1, a.shape[0] - 1))
    c = a[p[:, 1], p[:, 0]]
    return float(np.median(c[:, 0] - c[:, 2]))


def _inside(hands, box):
    """囲み box に入っている手の点（無ければ None）"""
    x0, y0, x1, y1 = box
    for h in hands:
        x, y = np.asarray(h, float)[:, :2].mean(0)
        if x0 <= x <= x1 and y0 <= y <= y1:
            return h
    return None


def skin_lost(before, after, hands_before, hands_after, box, prompt="") -> bool:
    """囲み box の手が、肌の色でなくなったか。手の点を前後とも読めないときは、色を比べられないので偽"""
    if COVERED.search(prompt.lower()):
        return False
    old, new = _inside(hands_before, box), _inside(hands_after, box)
    if old is None or new is None:
        return False
    was = _warmth(before, old)
    return was >= WARM and _warmth(after, new) < KEPT * was
