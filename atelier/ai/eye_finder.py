"""人物の絵の中の両目の瞳を、丸い形と色で探す（体の点は当たりに使うだけ）。phase_tools.eyes_on が使う。

暗い塊で探す前のやり方は、色の明るい瞳や、まつ毛とつながった瞳で塊が取れず、点のある人物の絵 71 枚の半分より多くで目を見つけられなかった
（B-717）。ここでは次の順で探す。
1. 目の周りを、体の点の目の間が UNIT 画素になる大きさに縮め、肌と白からの遠さの絵にする（瞳・まつ毛・髪が遠く、肌と白目が近い）。
2. 円を当て、縁の内と外の差が大きい所を瞳の候補にする。
3. 横に並んだ 2 つの円の組ごとに、瞳らしさ（中の濃淡と色の変わり方、上のまぶたと下の頬の肌、上のまつ毛、縦の長さ）と、
   組の形（離れ、体の点とのずれ、大きさ）の点数を付け、一番の組を採る。SURE に届かない組は、見つからなかったとする。
点数の重みは、本物の絵 71 枚（目の場所を目で見て印を付け、体の点を 4 通りにずらした）に当てはめた。当てはめに使わない絵で測ると、
SURE 以上の組は 196 組のうち 181 組が両目とも正しい（数は docs/reports/bugs.md の B-717）。"""
from __future__ import annotations

import math

UNIT = 36.0                                     # 体の点の目の間を、この画素数に縮めて探す
RADII = tuple(3.0 * 1.22 ** k for k in range(8))   # 当てる円の半径（縮めた絵の画素）
SKIN_FAR = 14.0                                 # 肌・白とみる、肌と白からの遠さ（Lab）
SURE = 2.0                                      # 両目とみる組の点数の下限（正しい組の割合で選んだ。下げると前髪の先と眉が混ざる）
KEEP = 100                                      # 点数を付ける組の数
# 組の点数の重み。円の特徴は 2 つの目の悪い方の値を使う（片方だけ瞳らしい組は、もう片方が前髪の先か眉）
WEIGHTS = {"shade": 13.33, "tones": 11.74, "bottom": 0.06, "side": 0.04, "lid": -1.56, "lid_row": 2.14, "cheek": 3.84, "lash": 1.56, "tall": 2.38,
           "apart": -2.48, "middle": -1.03, "below": 1.93, "above": -2.82, "turn": -2.71, "size": 0.5}
BIAS = -9.73


def _lab(image):
    """絵の Lab（sRGB・D65）。scikit-image は入っていないことがある部品なので、使わずに計算する"""
    import numpy as np
    c = np.asarray(image.convert("RGB")) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ np.array([[0.412453, 0.212671, 0.019334], [0.357580, 0.715160, 0.119193], [0.180423, 0.072169, 0.950227]]) / (0.95047, 1.0, 1.08883)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def _view(image, left, right):
    """目の周りを縮めた絵の (肌と白からの遠さ, Lab, 切り出しの左上, 縮めた倍率, 体の点の真ん中（縮めた絵の座標）, 肌の色)"""
    import numpy as np
    from PIL import Image
    z = UNIT / math.dist(left, right)
    mx, my = (left[0] + right[0]) / 2, (left[1] + right[1]) / 2
    side, up, down = int(1.9 * UNIT), int(1.4 * UNIT), int(2.2 * UNIT)
    x0, y0 = mx - side / z, my - up / z
    size = (2 * side, up + down)
    if z >= 1:
        cut = image.transform(size, Image.AFFINE, (1 / z, 0, x0, 0, 1 / z, y0), Image.BILINEAR)
    else:
        x0, y0 = int(round(x0)), int(round(y0))
        cut = image.crop((x0, y0, int(round(mx + side / z)), int(round(my + down / z)))).resize(size, Image.BOX)
    lab = _lab(cut)
    # 肌の色は、両目の間から下（鼻の所）で取る。体の点が眉の高さでも目の高さでも、ここは肌
    skin = np.median(lab[int(up + 0.45 * UNIT):int(up + 0.9 * UNIT), int(side - 0.2 * UNIT):int(side + 0.2 * UNIT)].reshape(-1, 3), 0)
    way = np.array([97.0, 0, 0]) - skin
    t = np.clip(((lab - skin) @ way) / max(float(way @ way), 1e-6), 0, 1)
    far = np.minimum(np.linalg.norm(lab - (skin + t[..., None] * way), axis=-1), 60)
    return far, lab, (x0, y0), z, (side, up), skin


def _shift(a, dx, dy):
    """絵 a を (dx, dy) だけ先で読んだ絵（端は一番近い画素。間はなだらかにつなぐ）"""
    import numpy as np
    h, w = a.shape
    ix, iy = math.floor(dx), math.floor(dy)
    fx, fy = dx - ix, dy - iy
    cols, rows = np.arange(w), np.arange(h)
    c0, c1 = np.clip(cols + ix, 0, w - 1), np.clip(cols + ix + 1, 0, w - 1)
    r0, r1 = np.clip(rows + iy, 0, h - 1), np.clip(rows + iy + 1, 0, h - 1)
    top, low = a[r0], a[r1]
    return (1 - fy) * ((1 - fx) * top[:, c0] + fx * top[:, c1]) + fy * ((1 - fx) * low[:, c0] + fx * low[:, c1])


def _circles(far):
    """半径ごとの、そこを真ん中にした円の縁の内と外の差。上は、まぶたと前髪に隠れるので見ない"""
    import numpy as np
    from scipy import ndimage
    out_side = ndimage.gaussian_filter(far, 0.7)
    in_side = ndimage.gaussian_filter(ndimage.grey_closing(far, size=(5, 5)), 0.7)   # 瞳の中の白い光を埋める
    ways = [(math.cos(math.radians(a)), math.sin(math.radians(a))) for a in range(-20, 201, 20)]
    layers = []
    for r in RADII:
        near, off = r - max(1.0, 0.2 * r), r + max(1.2, 0.28 * r)
        step = np.clip([_shift(in_side, near * c, near * s) - _shift(out_side, off * c, off * s) for c, s in ways], -15, 25)
        body = np.mean([_shift(in_side, 0.5 * r * c, 0.5 * r * s) for c, s in ways], axis=0)
        right, bottom, left = step[:4].mean(0), step[3:9].mean(0), step[8:].mean(0)
        layers.append(step.mean(0) + 0.5 * np.minimum(np.minimum(right, left), bottom) + 0.25 * body)
    return layers


def _pairs(layers, middle, slope):
    """横に並んだ 2 つの円の組。(x, y, 半径) を画面の左からの順で、見込みの高い順に KEEP 組まで"""
    import numpy as np
    from scipy import ndimage
    peaks = []
    for s, r in zip(layers, RADII):
        ys, xs = np.nonzero((s == ndimage.maximum_filter(s, size=5)) & (s > 4))
        peaks += [(float(s[y, x]), int(x), int(y), r) for y, x in zip(ys, xs)]
    peaks = sorted(peaks, reverse=True)[:160]
    ways = []
    for i, a in enumerate(peaks):
        for b in peaks[i + 1:]:
            p, q = (a, b) if a[1] < b[1] else (b, a)
            dx, dy = q[1] - p[1], q[2] - p[2]
            if dx < 0.6 * UNIT or dx > 2.3 * UNIT or abs(dy) > 0.55 * dx or max(a[3], b[3]) > 1.3 * min(a[3], b[3]):
                continue
            apart = math.hypot(dx, dy)
            size = (a[3] + b[3]) / 2 / apart
            side, drop = ((p[1] + q[1]) / 2 - middle[0]) / apart, ((p[2] + q[2]) / 2 - middle[1]) / apart
            if not 0.07 < size < 0.24 or abs(side) > 0.6 or not -0.35 < drop < 0.75:
                continue
            off = (6 * abs(math.log(apart / UNIT / 1.25)) + 8 * abs(dy / dx - slope) + 8 * abs(side) + 6 * abs(drop - 0.15)
                   + 12 * abs(math.log(size / 0.135)))
            ways.append((min(a[0], b[0]) + 0.3 * max(a[0], b[0]) - off, p[1:], q[1:]))
    return [(p, q) for _s, p, q in sorted(ways, reverse=True)[:KEEP]]


def _ring(r, near, off, start, stop, rows, cols):
    """真ん中から半径 r の near〜off 倍、向き start〜stop 度（0 が右、90 が下）の点の並び"""
    import numpy as np
    out = np.linspace(near, off, rows)[:, None] * r
    a = np.radians(np.linspace(start, stop, cols))
    return (out * np.cos(a)).ravel(), (out * np.sin(a)).ravel()


def _tall(far, eye):
    """円の真ん中を通る暗い所の、縦の長さと、その下寄りの高さの横の長さの比。閉じた目と眉は横に長く、瞳は 1 に近い"""
    import numpy as np
    from scipy import ndimage
    x, y, r = eye

    def run(px, py):
        dark = ndimage.map_coordinates(far, [py, px], order=1) > SKIN_FAR - 1
        a = b = len(dark) // 2
        if not dark[a]:
            return a, a
        while a > 0 and dark[a - 1]:
            a -= 1
        while b < len(dark) - 1 and dark[b + 1]:
            b += 1
        return a, b
    got = []
    for dx in (-0.35 * r, 0, 0.35 * r):
        t = np.arange(-2 * r, 2 * r + 0.01, 0.25)
        a, b = run(np.full(len(t), x + dx), y + t)
        if a == b:
            got.append(0.0)
            continue
        u = np.arange(-3 * r, 3 * r + 0.01, 0.25)
        c, d = run(x + dx + u, np.full(len(u), y + t[a] + 0.7 * (t[b] - t[a])))
        got.append((b - a) / max(d - c, 1))
    return float(np.median(got))


def _marks(far, lab, skin, eye):
    """1 つの円の、瞳らしさの特徴"""
    import numpy as np
    from scipy import ndimage
    x, y, r = eye
    light = max(float(skin[0]), 20.0)

    def at(m, where):
        return ndimage.map_coordinates(m, [y + where[1], x + where[0]], order=1, mode="nearest")
    inside = _ring(r, 0.1, 0.8, 0, 340, 5, 18)
    lum = at(lab[..., 0], inside)
    edge = {}
    for name, (a, b) in {"right": (-20, 40), "bottom": (40, 140), "left": (140, 200)}.items():
        within = at(far, _ring(r, 0.7, 0.9, a, b, 2, 9)).reshape(2, -1).max(0)
        beyond = at(far, _ring(r, 1.25, 1.5, a, b, 2, 9)).reshape(2, -1).min(0)
        edge[name] = float(np.clip(within - beyond, -15, 30).mean())
    lid = at(far, _ring(r, 1.6, 3.6, -125, -55, 7, 7)).reshape(7, 7) < SKIN_FAR
    lash = at(lab[..., 0], _ring(r, 0.8, 1.25, -150, -30, 4, 9)).reshape(4, -1).min(0)
    return {"shade": min(float(np.percentile(lum, 92) - np.percentile(lum, 8)) / light, 0.25),
            "tones": math.hypot(at(lab[..., 1], inside).std(), at(lab[..., 2], inside).std()) / light,
            "bottom": edge["bottom"], "side": min(edge["right"], edge["left"]),
            "lid": float(lid.mean()), "lid_row": float(lid.mean(1).max()),
            "cheek": float((at(far, _ring(r, 1.4, 2.6, 50, 130, 5, 9)) < SKIN_FAR).mean()),
            "lash": (light - float(lash.mean())) / light, "tall": min(_tall(far, eye), 0.8)}


def find_pair(image, left, right):
    """両目の瞳の円 [(x, y, 半径)]（画面の左から、絵の座標）と、その組の点数と、円ごとの特徴（_marks）。
    候補が無ければ None。
    left と right は体の点の目（どちらが画面の左でもよい）"""
    from scipy import ndimage
    if math.dist(left, right) < 6:
        return None
    left, right = sorted((tuple(map(float, left[:2])), tuple(map(float, right[:2]))))
    far, lab, (x0, y0), z, middle, skin = _view(image, left, right)
    slope = (right[1] - left[1]) / (right[0] - left[0]) if right[0] - left[0] > 1 / z else 0.0
    soft = ndimage.gaussian_filter(far, 0.5)
    known, best = {}, None
    for pair in _pairs(_circles(far), middle, slope):
        for eye in pair:
            if eye not in known:
                known[eye] = _marks(soft, lab, skin, eye)
        a, b = (known[e] for e in pair)
        (ax, ay, ar), (bx, by, br) = pair
        apart = math.hypot(bx - ax, by - ay)
        drop = ((ay + by) / 2 - middle[1]) / apart
        shape = {"apart": abs(math.log(apart / UNIT / 1.15)), "middle": abs(((ax + bx) / 2 - middle[0]) / apart),
                 "below": max(0.0, drop - 0.1), "above": max(0.0, -drop), "turn": min(abs((by - ay) / (bx - ax) - slope), 1.0),
                 "size": abs(math.log((ar + br) / 2 / apart / 0.13))}
        score = BIAS + sum(w * (shape[k] if k in shape else min(a[k], b[k])) for k, w in WEIGHTS.items())
        if best is None or score > best[0]:
            best = (score, pair, (a, b))
    if best is None:
        return None
    return [(x0 + (x + 0.5) / z, y0 + (y + 0.5) / z, r / z) for x, y, r in best[1]], best[0], best[2]
