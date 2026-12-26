"""描き直した顔の鼻と口が、元の絵の同じ所にあるかを、絵どうしを直に比べて測る。

鼻の点と口の線は細く淡い。顔全体の動きを見る測り（face_shift）は、髪や目の濃い模様で決まるので、目が同じ所に残って
鼻と口だけが動いた顔・消えた顔を「動いていない」と読んだ。ここでは、目の下の肌から細い線だけを取り出して見比べる。"""
from __future__ import annotations

import math

DOWN = 0.55     # 見る所: 両目の真ん中から顔の下へ、両目の間のこの倍（鼻と口の間）
HALF = 0.3      # 見る四角の半分の大きさ（両目の間に対する割合）。鼻と口が入り、目は入らない
LINE = 0.12     # これより太い物（頬の色、髪の面）は線に数えない（同上）
FAINT = 8.0     # 線の濃さがこれより薄い顔は、比べる線が無いので測らない（私の推測）


def kept(before, after, points: dict, near: float) -> float | None:
    """before の鼻と口の線が、after の同じ所（両目の間の near 倍まで）にどれだけ残っているか（0〜1）。points は before の体の点で、
    見る範囲と大きさにだけ使う。目の点が無い・線の無い・絵の端で切れる顔は、測れないので None"""
    import numpy as np
    from scipy import ndimage
    if not all(k in points for k in ("left_eye", "right_eye")) or before.size != after.size:
        return None
    (ax, ay), (bx, by) = points["left_eye"][:2], points["right_eye"][:2]
    apart = max(8.0, math.dist((ax, ay), (bx, by)))
    down = (-(ay - by) / apart, (ax - bx) / apart)
    if down[1] < 0:
        down = (-down[0], -down[1])
    x, y = (round(m + DOWN * apart * d) for m, d in zip(((ax + bx) / 2, (ay + by) / 2), down))
    half, room = max(4, round(HALF * apart)), max(1, round(near * apart))
    out = half + room
    if x < out or y < out or x + out >= before.width or y + out >= before.height:
        return None

    def lines(image):
        light = ndimage.gaussian_filter(np.asarray(image.convert("L").crop((x - out, y - out, x + out + 1, y + out + 1)), np.float64), 0.8)
        return np.abs(light - ndimage.median_filter(light, size=2 * max(1, round(LINE * apart)) + 1))

    old, new = lines(before)[room:-room, room:-room], lines(after)
    if old.max() < FAINT:
        return None
    side, size, best = old.shape[0], float((old * old).sum()), 0.0
    for v in range(2 * room + 1):
        for u in range(2 * room + 1):
            if math.hypot(v - room, u - room) <= room:
                part = new[v:v + side, u:u + side]
                best = max(best, float((part * old).sum()) / math.sqrt(max(size * float((part * part).sum()), 1e-6)))
    return best
