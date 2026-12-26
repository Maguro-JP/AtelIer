"""体の点の模型が無いときに、人物の 2 つの目の場所を、肌の塊の中から探す。

体の点が無い絵を、顔の穴（eye_strokes.find）だけで人物かどうか決めると、前髪が目に触れた絵を「人物の写らない絵」と読み、
風景用の線で描いて片目と口を落とした。ここでは肌の塊の中の暗い所を 2 つずつ組にし、瞳の楕円とまぶたが両目とも当てはまる
（eye_fit）組だけを目とみる。当てはまる組が無いことは、人物が写らないことの証拠にはしない（read_parts）。
値はどれも私の推測。
"""
from __future__ import annotations

import numpy as np

WORK = 640               # 目の候補を探す絵の長い辺（画素）
MASS_LEAST = 0.0015      # 顔とみる肌の塊の、絵に対する広さの下限
MASSES = 6               # 広い順に見る肌の塊の数
BETWEEN = (0.3, 0.8)     # 2 つの目の間の範囲（肌の塊の幅の倍）
LEVEL = 0.35             # 2 つの目の傾きの上限（縦のずれ／横の間）
PUPIL = 0.12             # 瞳の半径（2 つの目の間の倍）
SKIN_ROUND = 0.4         # 目の点のすぐ下に要る肌の割合
TRIES = 3                # 1 つの塊で当てはめてみる組の数の上限
MOVES = (-0.12, -0.06, 0, 0.06, 0.12)   # 当てはめ直す点の動かし方（目の間の倍）
NUDGES = ((0, 0), (0, 0.04), (0, -0.04), (-0.04, 0))   # 読める点を探す動かし方（目の間の倍）
OFTEN = 6                # 目と認める、読めた回数（25 回のうち。人の目は 8 回から、動物の並んだ絵は 5 回まで）


def find(picture, stop=lambda: None):
    """体の点と同じ形の {"right_eye": (x, y), "left_eye": (x, y)}（絵の左が right_eye）。読めなければ空"""
    from PIL import Image
    from scipy import ndimage
    from skimage.color import rgb2lab
    from atelier.ai import subject_shape
    from atelier.person import eye_fit
    picture = picture.convert("RGB")
    small = picture.copy()
    small.thumbnail((WORK, WORK), Image.LANCZOS)
    k = picture.width / small.width
    lab = rgb2lab(np.asarray(small)).astype(np.float32)
    whole, tried = None, set()
    for skin in (subject_shape.skin(small), _warm(small)):
        parts, n = ndimage.label(ndimage.binary_opening(skin))
        size = np.bincount(parts.ravel(), minlength=n + 1)
        size[0] = 0
        for i in np.argsort(-size)[:MASSES]:
            if size[i] < MASS_LEAST * skin.size:
                break
            for a, b in _pairs(lab, skin, parts == i):
                gap = (b[0] - a[0]) * k
                spot = tuple(round(v / 4) for v in (*a, *b))
                if gap < eye_fit.LEAST_GAP or spot in tried:   # 2 通りの肌の色で、同じ組が出る
                    continue
                tried.add(spot)
                stop()
                if whole is None:
                    whole = rgb2lab(np.asarray(picture))
                eyes = _steady(whole, [(x * k, y * k) for x, y in (a, b)], gap, stop)
                if eyes:
                    return _readable(picture, eyes, gap, stop)
    return {}


def _steady(lab, spots, gap, stop):
    """仮の点を動かしながら瞳を当てはめ、OFTEN 回以上読めたときの、瞳の真ん中の中央値。目でない所は、少し動かすと読めなくなる"""
    from atelier.person import eye_fit
    seen = (eye_fit.SOME_SEEN, eye_fit.SOME_RIM, eye_fit.SOME_SIDE)

    def read(moves):
        out = []
        for dx, dy in moves:
            stop()
            got = eye_fit._pair(lab, [(x + dx * gap, y + dy * gap) for x, y in spots], seen)
            if got is not None:
                out.append([eye_fit._place(e, *e["iris"][:2]) for e in got])
        return out
    sure = (eye_fit.SEEN_LEAST, eye_fit.RIM_LEAST, eye_fit.SIDE_LEAST)
    first = [(x, y) for x in (-0.06, 0, 0.06) for y in (-0.06, 0, 0.06)]
    hits = read(first)
    if not hits:
        return {}
    hits += read([(x, y) for x in MOVES for y in MOVES if (x, y) not in first])
    if len(hits) < OFTEN and not any(eye_fit._pair(lab, [(x + dx * gap, y + dy * gap) for x, y in spots], sure) for dx, dy in eye_fit.SHIFTS):
        return {}   # 縁の一部しか見えない目は回数で、はっきり見える目は厳しい方の基準で確かめる
    right, left = np.median(np.asarray(hits), axis=0)
    return dict(right_eye=tuple(map(float, right)), left_eye=tuple(map(float, left)))


def _readable(picture, eyes, gap, stop):
    """線を引く側の測り（eye_fit.measure）で瞳が読める点。瞳のちょうど真ん中でも読めないことがあり、丸の無い目になった"""
    from atelier.person import eye_fit
    for dx, dy in NUDGES:
        stop()
        moved = {name: (x + dx * gap, y + dy * gap) for name, (x, y) in eyes.items()}
        if eye_fit.measure(picture, moved):
            return moved
    return eyes


def _warm(picture):
    """灯りの色に染まった肌（subject_shape.skin より暗く、赤みの強い色まで）"""
    a = np.asarray(picture, np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return (r >= 120) & (r >= g) & (g >= b) & (r - b >= 14) & (r - b <= 170) & (r - g <= 95)


def _pairs(lab, skin, mass):
    """肌の塊 mass の中の、暗い所の組を、目らしい順に返す"""
    from scipy import ndimage
    ys, xs = np.nonzero(mass)
    left, right, top, low = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    wide = right - left
    tone = np.median(lab[mass], axis=0)
    way = np.array([97.0, 0, 0]) - tone
    t = np.clip(((lab - tone) @ way) / max(float(way @ way), 1e-6), 0, 1)
    far = np.minimum(np.linalg.norm(lab - (tone + t[..., None] * way), axis=-1), 60)
    out = []
    for share in (0.35, 0.5, 0.7):   # 顔の広さに対する目の間は、向きと前髪で変わる
        gap = share * wide
        r = PUPIL * gap
        if r < 1:
            continue
        spot = ndimage.gaussian_filter(far, r * 0.6) - ndimage.gaussian_filter(far, r * 2)
        cheek = ndimage.uniform_filter(np.roll(skin, -round(2.8 * r), axis=0).astype(np.float32), max(3, round(1.5 * r)))
        peak = (spot == ndimage.maximum_filter(spot, max(3, round(1.5 * r)))) & (spot > 5) & (cheek > SKIN_ROUND)
        peak[:max(0, top - round(r))] = peak[low:] = False
        peak[:, :max(0, left - round(r))] = peak[:, right + round(r):] = False
        q = np.argwhere(peak)
        q = q[np.argsort(-spot[q[:, 0], q[:, 1]])][:24]
        for y0, x0 in q:
            for y1, x1 in q:
                dx, dy = x1 - x0, y1 - y0
                if dx <= 0 or abs(dy) > LEVEL * dx or not BETWEEN[0] * wide <= dx <= BETWEEN[1] * wide or not 0.75 < dx / gap < 1.33:
                    continue
                one, two = spot[y0, x0], spot[y1, x1]
                out.append((float(min(one, two) - 0.5 * abs(one - two) - 20 * abs(dy / dx)), (float(x0), float(y0)), (float(x1), float(y1))))
    out.sort(key=lambda v: -v[0])
    return [v[1:] for v in out[:TRIES]]
