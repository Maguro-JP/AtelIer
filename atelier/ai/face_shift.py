"""描き直した顔が、元の絵の同じ所にあるかを、絵どうしを直に比べて測る。

前は、描き直す前と後の絵を体の点の模型に 1 回ずつ読ませ、目と鼻の点の離れで見ていた。小さい顔ではその読みが揺れ、
動いていない顔を「顔の位置が悪くなった」と捨てていた（B-800）。
ここでは顔を小さな升に分け、升の模様が描き直した絵のどこにあるかを探す。どちらの絵にも模型の読みを使わないので、読みは揺れない。"""
from __future__ import annotations

import math

SPAN = 1.1      # 見る範囲: 目と鼻の点の真ん中から、両目の間のこの倍まで
STEP = 0.2      # 升を置く間（両目の間に対する割合）
HALF = 0.3      # 升の半分の大きさ（同上）。目 1 つが入る
REACH = 0.45    # 模様を探す範囲（同上）
PLAIN = 18.0    # 升の中の明るさの広がりがこれより小さい升（頬など）は、どこにでも合うので数えない（私の推測）
SAME = 0.1      # 元の所の合い具合が、一番合う所よりこの差の中なら、動いていない（同じ顔の描き直し 4 枚で差は 0.05 まで。私の推測）
GONE = 0.5      # どこに置いても合い具合がこれより低い模様は、描き直した絵に無い（同じ顔の描き直しでは、低い所でも 0.74。別の顔は 0.32。私の推測）
NEIGHBORS = 6   # 隣り合う升のうち、模様のある物がこの数より少ない所は数えない（1 つの升だけでは、髪の筋どうしを取り違える）


def _light(image, box):
    import numpy as np
    from scipy import ndimage
    return ndimage.gaussian_filter(np.asarray(image.convert("L").crop(box), dtype=np.float64), 1.0)


def _found_at(patch, window):
    """patch の模様が window の中の一番よく合う所の、真ん中からの離れ（画素）。どこにも無ければ、探す範囲の端とみる"""
    import numpy as np
    from scipy.signal import fftconvolve
    side, room = patch.shape[0], (window.shape[0] - patch.shape[0]) // 2
    p, w = patch - patch.mean(), window - window.mean()

    def total(a):
        c = np.pad(a.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        return c[side:, side:] - c[:-side, side:] - c[side:, :-side] + c[:-side, :-side]

    spread = np.maximum(total(w * w) - total(w) ** 2 / patch.size, 1e-3)
    fit = fftconvolve(w, p[::-1, ::-1], mode="valid") / np.sqrt(spread)
    fit = fit / max(math.sqrt(float((p * p).sum())), 1e-3)
    y, x = np.unravel_index(fit.argmax(), fit.shape)
    if fit[y, x] < GONE:
        return float(room)
    # 線に沿った升や描き足した髪は、ずらしても同じくらい合う。元の所でもほぼ同じに合えば、動いていない
    return 0.0 if fit[room, room] >= fit[y, x] - SAME else math.hypot(y - room, x - room)


def moved(before, after, points: dict) -> float | None:
    """before の顔のうち一番動いた所の動き（両目の間に対する割合）。points は before の体の点で、見る範囲と大きさにだけ使う。
    隣り合う升の動きの真ん中の値で見るので、描き足した髪の筋 1 本では動いたことにならず、片目だけのずれは出る。
    目の点が無い・模様のある升が足りない絵は、測れないので None"""
    import numpy as np
    if not all(k in points for k in ("left_eye", "right_eye")) or before.size != after.size:
        return None
    face = [points[k][:2] for k in ("left_eye", "right_eye", "nose") if k in points]
    apart = max(8.0, math.dist(face[0], face[1]))
    cx, cy = (sum(p[i] for p in face) / len(face) for i in (0, 1))
    half, room, step, out = max(5, round(HALF * apart)), max(3, round(REACH * apart)), max(3, round(STEP * apart)), round(SPAN * apart)
    edge = half + room
    box = (max(0, int(cx) - out - edge), max(0, int(cy) - out - edge), min(before.width, int(cx) + out + edge), min(before.height, int(cy) + out + edge))
    old, new = _light(before, box), _light(after, box)
    shifts = {}
    for j, y in enumerate(range(edge, old.shape[0] - edge, step)):
        for i, x in enumerate(range(edge, old.shape[1] - edge, step)):
            patch = old[y - half:y + half + 1, x - half:x + half + 1]
            if patch.std() >= PLAIN:
                shifts[j, i] = _found_at(patch, new[y - edge:y + edge + 1, x - edge:x + edge + 1])
    most = None
    for j, i in shifts:
        near = [shifts[q] for q in ((j + b, i + a) for b in (-1, 0, 1) for a in (-1, 0, 1)) if q in shifts]
        if len(near) >= NEIGHBORS:
            most = max(most or 0.0, float(np.median(near)))
    return None if most is None else most / apart
