"""人物の絵の中の両目の瞳を、丸い形と色で探す（体の点は当たりに使うだけ）。phase_tools.eyes_on が使う。

暗い塊で探す前のやり方は、色の明るい瞳や、まつ毛とつながった瞳で塊が取れず、点のある人物の絵 71 枚の半分より多くで目を見つけられなかった
（B-717）。ここでは次の順で探す。
1. 目の周りを、体の点の目の間が UNIT 画素になる大きさに縮め、肌と白からの遠さの絵にする（瞳・まつ毛・髪が遠く、肌と白目が近い）。
2. 円を当て、縁の内と外の差が大きい所を瞳の候補にする。
3. 横に並んだ 2 つの円の組ごとに、瞳らしさ（中の濃淡と色の変わり方、上のまぶたと下の頬の肌、上のまつ毛、縦の長さ）と、
   組の形（離れ、体の点とのずれ、大きさ）の点数を付け、一番の組を採る。SURE に届かない組は、見つからなかったとする。
4. 見つけた目ごとに、開いた目か（open_score）を別に決める。閉じた目の線は、目の並ぶ所にあるので組の点数では外れない。
5. 光を置く・色を測る・色をそろえる所は、丸ではなく、肌でも白でもない画素の塊（iris_weight）にする。
組の点数の重みは、本物の絵 164 枚（目の場所を目で見て印を付け、体の点を 6 通りにずらし、目の間を 14・18・22 画素に縮めた）で、正しい組が
一番になるように当てはめた。目の間の広い絵 71 枚だけに当てはめた前の重みは、小さな目で前髪の先を選んだ。開いた目らしさの重みは、
同じ絵と、閉じた目・ウインクの絵 2 枚の変形と、目を閉じた線を描いた絵に当てはめた。数は docs/reports/bugs.md の B-717。"""
from __future__ import annotations

import hashlib
import math

UNIT = 36.0                                     # 体の点の目の間を、この画素数に縮めて探す
RADII = tuple(3.0 * 1.22 ** k for k in range(8))   # 当てる円の半径（縮めた絵の画素）
SKIN_FAR = 14.0                                 # 肌・白とみる、肌と白からの遠さ（Lab）
SURE = 1.0                                      # 両目とみる組の点数の下限（正しい組の割合で選んだ。下げると前髪の先と眉が混ざる）
MOST_PAIRS = 6                                  # 暗い塊の探し方と合わせて選び直す組の数
PAIR_ROOM = 2.5                                 # 一番の組からこの点数までの組を残す（塊が両目で合ったときに足す点数と同じ）
KEEP = 100                                      # 点数を付ける組の数
# 組の点数の重み。円の特徴は 2 つの目の悪い方の値を使う（片方だけ瞳らしい組は、もう片方が前髪の先か眉）
WEIGHTS = {"shade": 19.35, "tones": 12.75, "bottom": 0.15, "side": 0.1, "lid": -1.26, "lid_row": 3.15, "cheek": 3.17, "lash": 2.21, "tall": 3.04,
           "apart": -3.66, "middle": -1.77, "below": -0.08, "above": -5.71, "turn": -3.97, "size": -6.11}
BIAS = -14.84
EYE = 80.0            # 1 つの目を見るときは、両目の離れをこの画素数に広げる（縮める）
EYE_WIN = 33          # そのときに見る、目の真ん中からの広さ（画素）
# 1 つの目の、開いた目らしさの重み（open_marks と _marks）
OPEN_WEIGHTS = {"non": -1.02, "black": -4.13, "tall": 11.52, "side": 0.1, "lid": -0.07, "lash": 3.26,
                "low": 9.22, "run": 1.05, "mid": -6.15, "tint": 4.2, "span": -2.59}
OPEN_BIAS = -12.2
IRIS_FAR = 14.0       # 瞳の画素とみる、肌と白からの遠さ
IRIS_WIDE = 0.185     # 瞳の画素を探す円の半径（両目の離れに対する割合。体の点の当たりではなく、見つけた瞳の真ん中から）
IRIS_DEEP = 0.26      # 同じく、真ん中から下の広さ（下は頬の肌で切れるので、広く見ても瞳でない物が入りにくい）
IRIS_CORE = 0.1       # 瞳の塊が必ず掛かる、真ん中の円の半径（同じ割合）
IRIS_AGAIN = 3        # 塊の真ん中から取り直す回数
IRIS_MOVE = 0.12      # 取り直すとき、囲みの真ん中から離れてよい幅（両目の離れに対する割合）
LASH_DARK = 0.3       # 上のまつ毛とみる明るさ: 列の一番暗い所から肌までの、この割合まで
_PAIRS: dict = {}     # 前に見つけた組（縮めた絵と体の点ごと）。検品は絵のほかの所が変わっても走り、光と色の両方がここを呼ぶ


def _lab(image):
    """絵の Lab（sRGB・D65）。scikit-image は入っていないことがある部品なので、使わずに計算する"""
    import numpy as np
    c = np.asarray(image.convert("RGB")) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ np.array([[0.412453, 0.212671, 0.019334], [0.357580, 0.715160, 0.119193], [0.180423, 0.072169, 0.950227]]) / (0.95047, 1.0, 1.08883)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def _far(lab, skin):
    """肌からも白からも遠い度合い（Lab の離れ。肌と白の間の色は、肌の明るい所とみて小さく数える）"""
    import numpy as np
    way = np.array([97.0, 0, 0]) - skin
    t = np.clip(((lab - skin) @ way) / max(float(way @ way), 1e-6), 0, 1)
    return np.minimum(np.linalg.norm(lab - (skin + t[..., None] * way), axis=-1), 60)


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
    return _far(lab, skin), lab, (x0, y0), z, (side, up), skin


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


def find_pairs(image, left, right) -> list:
    """両目の瞳の円の組を、点数の高い順に MOST_PAIRS 組まで。1 つは (両目の [(x, y, 半径)]（画面の左から、絵の座標）, 点数,
    円ごとの特徴（_marks と、開いた目らしさ open、肌の色 skin）)。同じ所を指す組は、点数の一番高い物だけにする。
    一番の組だけにしないのは、点数の近い組が、暗い塊の探し方と合わせると入れ替わるため（前髪の先と片目の組が、
    両目の組より 1 点足らず高い絵があった）。left と right は体の点の目（どちらが画面の左でもよい）"""
    from scipy import ndimage
    if math.dist(left, right) < 6:
        return []
    left, right = sorted((tuple(map(float, left[:2])), tuple(map(float, right[:2]))))
    far, lab, (x0, y0), z, middle, skin = _view(image, left, right)
    slope = (right[1] - left[1]) / (right[0] - left[0]) if right[0] - left[0] > 1 / z else 0.0
    key = hashlib.sha1(lab.tobytes()).digest(), round(slope, 6), z, x0, y0
    if key in _PAIRS:
        return _PAIRS[key]
    soft = ndimage.gaussian_filter(far, 0.5)
    known, scored = {}, []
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
        scored.append((BIAS + sum(w * (shape[k] if k in shape else min(a[k], b[k])) for k, w in WEIGHTS.items()), pair, apart))
    scored.sort(key=lambda t: -t[0])
    kept = []
    for score, pair, apart in scored:
        if score < scored[0][0] - PAIR_ROOM or len(kept) >= MOST_PAIRS:
            break
        if not any(all(math.dist(e[:2], f[:2]) < 0.15 * apart for e, f in zip(pair, other)) for _s, other, _a in kept):
            kept.append((score, pair, apart))
    got = []
    for score, pair, apart in kept:
        eyes = [(x0 + (x + 0.5) / z, y0 + (y + 0.5) / z, r / z) for x, y, r in pair]
        got.append((eyes, score, [dict(known[e], open=open_score(image, c[0], c[1], apart / z, skin, known[e]), skin=skin)
                                  for e, c in zip(pair, eyes)]))
    if len(_PAIRS) >= 16:
        _PAIRS.clear()
    _PAIRS[key] = got
    return got


def find_pair(image, left, right):
    """点数の一番高い組（find_pairs の始め）。候補が無ければ None"""
    got = find_pairs(image, left, right)
    return got[0] if got else None


def _near(image, x, y, apart, skin=None):
    """1 つの目（真ん中 x, y）の周りを、両目の離れ apart が EYE 画素になる大きさにした (肌と白からの遠さ, Lab, 肌の色)。
    肌の色（skin）が無ければ、その目のすぐ下の頬で取る（顔の半分が影の絵では、左右で肌の色が違う）。絵の外は、縁の色が続くとみる"""
    import numpy as np
    from PIL import Image
    z, size = EYE / apart, (2 * EYE_WIN, 2 * EYE_WIN)
    left, top, wide = x - EYE_WIN / z, y - EYE_WIN / z, 2 * EYE_WIN / z
    cols = np.arange(math.floor(left) - 2, math.ceil(left + wide) + 3)
    rows = np.arange(math.floor(top) - 2, math.ceil(top + wide) + 3)
    cx, cy = np.clip(cols, 0, image.width - 1), np.clip(rows, 0, image.height - 1)
    part = np.asarray(image.crop((int(cx[0]), int(cy[0]), int(cx[-1]) + 1, int(cy[-1]) + 1)).convert("RGB"))
    cut = Image.fromarray(part[np.ix_(cy - cy[0], cx - cx[0])])
    left, top = left - cols[0], top - rows[0]
    if z >= 0.9:
        cut = cut.transform(size, Image.AFFINE, (1 / z, 0, left, 0, 1 / z, top), Image.BICUBIC)
    else:
        cut = cut.resize(size, Image.BOX, box=(left, top, left + wide, top + wide))
    lab = _lab(cut)
    if skin is None:
        skin = np.median(lab[int(EYE_WIN + 0.27 * EYE):, int(EYE_WIN - 0.14 * EYE):int(EYE_WIN + 0.14 * EYE)].reshape(-1, 3), 0)
    return _far(lab, skin), lab, skin


def open_marks(image, x, y, apart, skin):
    """目の周りの、開いた目らしさの特徴（open_score が使う）。閉じた目は、横に長い細い線の上下がすぐ肌になる"""
    import numpy as np
    from scipy import ndimage
    far, lab, skin = _near(image, x, y, apart, skin)
    soft, s = ndimage.gaussian_filter(far, 0.7), EYE_WIN
    runs = []
    for dx in np.arange(-0.08, 0.0801, 0.02) * EYE:   # 縦の列ごとに、真ん中の近くを通る、肌でない所の続きの長さ
        parts, n = ndimage.label(soft[:, int(s + dx)] > 22)
        ends = [np.nonzero(parts == j)[0][[0, -1]] for j in range(1, n + 1)]
        runs.append(min(max([b - a + 1 for a, b in ends if b >= s - 0.1 * EYE and a <= s + 0.1 * EYE], default=0) / EYE, 0.4))
    yy, xx = np.mgrid[:2 * s, :2 * s] + 0.5 - s
    disk, non = np.hypot(xx, yy) < 0.14 * EYE, soft > IRIS_FAR
    base = max(float(skin[0]), 20.0)
    light, tint = lab[..., 0] / base, np.hypot(lab[..., 1] - skin[1], lab[..., 2] - skin[2]) / base
    inside = disk & non
    enough = inside.sum() > 5
    return {"run": float(np.median(runs)), "non": float(non[disk].mean()), "low": float(non[disk & (yy > 0)].mean()),
            "mid": float((non & (light > 0.35) & (light < 0.9))[disk].mean()), "black": float((light < 0.35)[disk].mean()),
            "tint": float(np.percentile(tint[inside], 75)) if enough else 0.0,
            "span": float(np.percentile(light[inside], 85) - np.percentile(light[inside], 10)) if enough else 0.0}


def open_score(image, x, y, apart, skin, marks) -> float:
    """開いた目らしさ（0 より上なら開いている）。skin は鼻の所の肌の色、marks は同じ円の _marks"""
    seen = {**marks, **open_marks(image, x, y, apart, skin)}
    return OPEN_BIAS + sum(w * seen[k] for k, w in OPEN_WEIGHTS.items())


def _below_lash(mask, light, base):
    """縦の列ごとに、上のまつ毛より上の、まつ毛ほど暗くない所（まぶたの影）を外した型"""
    import numpy as np
    out = mask.copy()
    for x in np.nonzero(mask.any(0))[0]:
        rows = np.nonzero(mask[:, x])[0]
        rows = rows[rows <= max(EYE_WIN, rows[0] + 1)]
        v = light[rows, x]
        out[:rows[np.nonzero(v <= v.min() + LASH_DARK * max(base - v.min(), 0))[0][0]], x] = False
    return out


def iris_weight(image, box):
    """瞳を見つけた囲み（phase_tools.eyes_on の found。瞳の真ん中に、両目の離れの 0.3 倍ずつ広げた物）の中の、瞳の画素の重み（0〜1）。
    瞳と確かめられる塊が無ければ None。円や楕円を当てると、傾いた瞳やまぶたに隠れた瞳で、上のまぶたの肌まで瞳に入る（光の点と色が、
    まぶたに乗った。B-717）。肌でも白でもない所の塊をそのまま使えば、肌は初めから入らない"""
    import numpy as np
    from scipy import ndimage
    x0, y0, x1, y1 = (int(v) for v in box)
    side = max(x1 - x0, y1 - y0)
    if side < 3:
        return None
    # 絵の端で切れた囲みは、切れていない側から真ん中を決める
    cx = x1 - side / 2 if x0 <= 0 and x1 - x0 < side else x0 + side / 2 if x1 - x0 < side else (x0 + x1) / 2
    cy = y1 - side / 2 if y0 <= 0 and y1 - y0 < side else y0 + side / 2 if y1 - y0 < side else (y0 + y1) / 2
    apart = side / 0.6
    far, lab, skin = _near(image, cx, cy, apart)
    soft = ndimage.gaussian_filter(far, 0.6)
    yy, xx = np.mgrid[:2 * EYE_WIN, :2 * EYE_WIN] + 0.5 - EYE_WIN
    dark, light = ndimage.binary_fill_holes(soft > IRIS_FAR), ndimage.gaussian_filter(lab[..., 0], 0.6)
    disk = np.hypot(*np.mgrid[-3:4, -3:4]) <= 2.6
    ox, oy, mask = 0.0, 0.0, None
    for _again in range(IRIS_AGAIN):
        # 囲みの真ん中は、瞳の上の暗い所へ寄ることがある。取れた塊の真ん中から取り直して、瞳の下の明るい色まで入れる
        away = np.hypot(xx - ox, yy - oy)
        reach = np.hypot(xx - ox, np.where(yy > oy, (yy - oy) * IRIS_WIDE / IRIS_DEEP, yy - oy)) < IRIS_WIDE * EYE
        parts, n = ndimage.label(ndimage.binary_opening(dark & reach, structure=disk))   # まつ毛を切り離す
        core = np.bincount(parts[away < IRIS_CORE * EYE], minlength=n + 1)
        core[0] = 0
        if not core.max():
            break
        seen = ndimage.binary_opening(_below_lash(parts == core.argmax(), light, float(skin[0])))
        if not seen.any():
            break
        mask = seen
        ox, oy = (float(np.clip(q[mask].mean(), -IRIS_MOVE * EYE, IRIS_MOVE * EYE)) for q in (xx, yy))
    if mask is None:
        return None
    # 縁の肌と混ざった画素は軽くする。瞳の内側は、色が肌に近くても（ピンクや橙の瞳）瞳なので、白目に近い所だけを軽くする
    solid = np.where(ndimage.binary_erosion(mask, iterations=2), np.clip((soft - 3) / 5, 0, 1), np.clip((soft - 8) / 12, 0, 1))
    weight = ndimage.gaussian_filter(mask * solid, max(0.7, 0.4 * EYE / apart))
    ys, xs = np.mgrid[y0:y1, x0:x1]
    return ndimage.map_coordinates(weight, [(ys + 0.5 - cy) * EYE / apart + EYE_WIN - 0.5, (xs + 0.5 - cx) * EYE / apart + EYE_WIN - 0.5],
                                   order=1, cval=0.0)
