"""まつ毛と瞳のように塗りつぶす濃い形を、筆でなぞって塗る道にし、目のまわりの線を整える。形は `eye_shape.py` が読む。

値はどれも私の推測。
"""
from __future__ import annotations

import numpy as np

from atelier.dev.pro_flow.eye_shape import EYE, eyes_of
from atelier.dev.pro_flow.line_borders import like_face
from atelier.dev.pro_flow.line_paths import chains, headings, length_of, no_spurs, pair_up, resample, smooth
from atelier.dev.pro_flow.line_pens import INK

DIP = 1.0             # 肌の上の線とみる、両脇より暗い度合い（明るさ、Lab）
SPOT = 0.13           # 小さな鼻の点とみて残す、短い線の長さ（顔の中とみる半径の倍）
MARK = 1.2            # 線にならなかった鼻と口の点とみる、まわりより暗い度合い（明るさ、Lab）
BROW = 0.022          # 眉の線の太さの上限（2 つの目の間の倍）
TINY = 0.11           # 目の中の切れ端とみる長さ（2 つの目の間の倍）


def filled(shape, z, least=0.0):
    """真偽の形を、筆でなぞって塗りつぶす道にする。縁に沿った線を外から内へ重ね、細い先は真ん中の 1 本で抜く。
    形の縁がそのまま線の縁になる。返すのは [(点 (y, x), 太さ)]（形の画素）"""
    from scipy import ndimage as nd
    from skimage.measure import find_contours
    from skimage.morphology import skeletonize
    out = []
    body = nd.gaussian_filter(np.pad(shape.astype(np.float32), 2), 0.25 * z) > 0.5   # 画素の段を取る
    deep = nd.distance_transform_edt(body)
    pen = max(1.0, 0.45 * z)   # 縁をなぞる筆の半分の太さ
    level = pen
    while level < deep.max():
        for q in find_contours(nd.gaussian_filter(deep, 0.5), level):
            if len(q) > 5:
                p = resample(q)
                if np.hypot(*(p[0] - p[-1])) < 2 and len(p) > 12:
                    p = nd.gaussian_filter1d(p[:-1], 0.3 * z, axis=0, mode="wrap")
                    p = np.concatenate([p, p[:1]])
                out.append((p - 2, np.full(len(p), 2 * pen + 0.6)))
        level += 1.7 * pen
    for q in pair_up(no_spurs([np.array(c, float) for c in chains(skeletonize(body))], 0.6 * z), 1.5):
        if length_of(q) < max(least, z):
            continue
        p = smooth(q, 0.5 * z)
        wide = 2 * nd.gaussian_filter1d(nd.map_coordinates(deep, p.T, order=1), 0.4 * z, mode="nearest")
        p, wide = _pointed(p, wide)
        out.append((p - 2, wide))
    return out


def _pointed(p, wide):
    """線の両端を、丸い頭のままにせず、向いている先へ半分の太さだけ伸ばして細く抜く"""
    head = headings(p)
    for end in (0, -1):
        n = max(2, int(wide[end] / 2))
        t = np.arange(1, n + 1)[:, None]
        way = -head[0] if end == 0 else head[-1]
        more = p[end] + way * t
        thin = wide[end] * (1 - t[:, 0] / (n + 1)) ** 0.8
        if end == 0:
            p, wide = np.concatenate([more[::-1], p]), np.concatenate([thin[::-1], wide])
        else:
            p, wide = np.concatenate([p, more]), np.concatenate([wide, thin])
    return p, wide


def nose_and_mouth(points, z):
    """2 つの目の点から見た、鼻と口のある所（真ん中の (y, x), 半径。z 倍の絵の画素）。目の点が無ければ None"""
    eyes = eyes_of(points)
    if not eyes:
        return None
    way = eyes[1] - eyes[0]
    way = way if way[0] >= 0 else -way
    x, y = ((eyes[0] + eyes[1]) / 2 + 0.55 * np.array([-way[1], way[0]]) + 0.5) * z   # 目を結ぶ線の真下
    return np.array([y, x]), 0.42 * float(np.hypot(*way)) * z


def ink_shapes(shape, z, paths, scale, paper=2.0, color=INK):
    """濃い形（元の絵の z 倍の大きさ）を塗りつぶすストロークと、形の縁に重なる線を外した道を返す"""
    from scipy import ndimage as nd
    if not shape.any():
        return [], paths
    ys, xs = np.where(shape.any(1))[0], np.where(shape.any(0))[0]
    y0, x0 = max(0, ys[0] - 4), max(0, xs[0] - 4)
    out = []
    for p, wide in filled(shape[y0:ys[-1] + 5, x0:xs[-1] + 5], z):
        at, wide = (p + (y0, x0) + 0.5) * paper / z - 0.5, wide * paper / z
        top = max(0.8, float(wide.max()))
        out.append({"tool": "gpen", "color": tuple(color), "width": round(top, 2), "what": "まつ毛",
                    "points": [(round(float(x), 2), round(float(y), 2), round(float(np.clip(v / top, 0.05, 1)), 3)) for (y, x), v in zip(at, wide)]})
    far = nd.distance_transform_edt(~shape) / z   # 形までの距離（元の絵の画素）
    return out, _cut(paths, lambda p: nd.map_coordinates(far, ((p + 0.5) * z / scale - 0.5).T, order=1, mode="nearest") > 0.8, scale)


def without_irises(paths, blobs, z):
    """瞳の中と縁の線を外す。瞳は `iris_strokes` で引き、中の色むらは引かない"""
    for (y, x), iris in blobs:
        pad = max(2, int(0.12 * iris.any(1).sum()))
        near = _grown(np.pad(iris, pad), pad).astype(np.float32)
        paths = _cut(paths, lambda p: _at(near, p - (y - pad, x - pad)) < 0.5, z)
    return paths


def iris_strokes(ways, z, paper=2.0, color=INK):
    """瞳の縁、瞳孔、光の道 [(道, 太さ)]（`eye_lines.lines`）を、同じ太さの線にする。閉じた線なので、入り抜きは付けない"""
    k = paper / z
    return [{"tool": "gpen", "color": tuple(color), "width": round(wide * k, 2), "what": "瞳",
             "points": [(round(float(x), 2), round(float(y), 2), 1.0) for y, x in (q + 0.5) * k - 0.5]} for q, wide in ways]


def without_brows(paths, brows, scale):
    """読んだ眉（`brow_lines.read`）と重なって同じ向きに走る線を外す。眉は `brow_strokes` の 1 本で引く。
    前髪の筋とつながった眉の縁が、箱や枠に見えていた"""
    from scipy.spatial import cKDTree
    for q, wide in brows:
        tree, head = cKDTree(q), headings(q)

        def free(p):
            far, i = tree.query((p + 0.5) / scale - 0.5)
            return (far > 0.7 * wide[i] + 2) | (np.abs((headings(p) * head[i]).sum(1)) < 0.75)
        paths = _cut(paths, free, scale)
    return paths


def lost_marks(picture, points, paths, scale):
    """線にならなかった、鼻と口の点や短い線 [(道 (y, x)、元の絵の画素), 点ごとの太さ]。
    線の筋より小さい点は `model_lines` の読みに出ないので、線から離れた、両脇より暗い点を探す"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    spot = nose_and_mouth(points, 1)
    if spot is None:
        return []
    (y, x), r = spot
    light = rgb2lab(np.asarray(picture.convert("RGB")))[..., 0]
    s = max(0.7, 0.022 * r)
    soft = nd.gaussian_filter(light, s)
    rows, cols = np.mgrid[:light.shape[0], :light.shape[1]]
    deep = np.max([np.minimum(*(nd.shift(soft, side * 2.6 * s * np.array(way), order=1, mode="nearest") for side in (1, -1)))
                   for way in ((0, 1), (1, 0), (0.7, 0.7), (0.7, -0.7))], 0) - soft   # 向かい合う両脇のどちらより暗いか。光の縁は片側だけが明るい
    clear = np.ones(light.shape, bool)
    for p, _band in paths:
        at = np.clip(((p + 0.5) / scale - 0.5).round().astype(int), 0, np.array(light.shape) - 1)
        clear[at[:, 0], at[:, 1]] = False
    free = np.where((np.hypot(rows - y, cols - x) < 0.8 * r) & (nd.distance_transform_edt(clear) > 0.1 * r + 1.5), deep, 0)
    marks, n = nd.label(free > max(MARK, 0.4 * free.max()), np.ones((3, 3), int))
    out = []
    for i in range(1, n + 1):
        on = np.argwhere(marks == i).astype(float)
        power = free[marks == i]
        middle = (on * power[:, None]).sum(0) / power.sum()
        size, axes = np.linalg.eigh(((on - middle).T * power) @ (on - middle) / power.sum() + 0.08 * np.eye(2))
        long, thick = 3.4 * np.sqrt(size[1]), 2.4 * np.sqrt(size[0])
        if not max(1.5, 0.04 * r) < long < 0.45 * r:   # 色のむらの 1 画素と、鼻筋や頬の影の帯は、点ではない
            continue
        way = axes[:, 1] * (1 if axes[1, 1] >= 0 else -1)
        out.append((middle + np.linspace(-0.5, 0.5, 9)[:, None] * long * way, np.full(9, thick)))
    return out


def brow_strokes(brows, gap, paper=2.0, color=INK):
    """眉の道と太さを、両端の細い 1 本の線にする"""
    out = []
    for q, wide in brows:
        t = np.linspace(0, 1, len(q))
        press = np.minimum(wide, BROW * gap) * np.clip(np.minimum(t / 0.25, (1 - t) / 0.5), 0.12, 1) ** 0.7   # 内は丸く、外は長く抜く
        top = max(1.2, float(press.max()) * paper)
        out.append({"tool": "gpen", "color": tuple(color), "width": round(top, 2), "what": "眉",
                    "points": [(round(float(x), 2), round(float(y), 2), round(float(max(0.1, w * paper / top)), 3)) for (y, x), w in zip((q + 0.5) * paper - 0.5, press)]})
    return out


def _grown(shape, r):
    from scipy import ndimage as nd
    return nd.distance_transform_edt(~shape) < r


def _at(a, p):
    from scipy import ndimage as nd
    return nd.map_coordinates(a, p.T, order=1, mode="constant")


def _cut(paths, free, scale, least=4.0):
    """道のうち free が真の区間だけを残す。端が切られた所は、もう線の端ではない"""
    kept = []
    for p, wide in paths:
        ok = free(p)
        if ok.all():
            kept.append((p, wide))
            continue
        for run in np.split(np.arange(len(p)), np.flatnonzero(np.diff(ok.astype(int))) + 1):
            if ok[run[0]] and len(run) >= least * scale:
                kept.append((p[run], wide[run]))
    return kept


def _glow(q, lab, skin, middle, radius):
    """顔の中の、両脇とも肌で、両脇より暗い筋になっていない線か（鼻や頬の光と、ぼけた影の縁。人は線にしない）"""
    from scipy import ndimage as nd
    size = length_of(q)
    if len(q) < 4 or size < SPOT * radius and np.hypot(*(q[0] - q[-1])) > 0.5 * size or (np.hypot(*(q - middle).T) > radius).any():
        return False
    head = headings(q)
    side = np.stack([-head[:, 1], head[:, 0]], 1)

    def seen(a, r):
        return nd.map_coordinates(a, (q + r * side).T, order=1, mode="nearest")
    ring = np.hypot(*(q[0] - q[-1])) < 0.15 * size   # 唇の光のように、小さく閉じた輪は、脇が肌でなくても光の縁
    if not ring and np.mean(np.minimum(seen(skin, 3), seen(skin, -3)) > 0.5) < 0.6:
        return False
    core = np.min([seen(lab[..., 0], r) for r in (-0.8, 0, 0.8)], axis=0)
    return float(np.median(np.minimum(seen(lab[..., 0], 3), seen(lab[..., 0], -3)) - core)) < DIP


def calm_eyes(paths, picture, points, scale):
    """目のまわりの線を、人が清書した目に近づける。
    - 目の中の短い枝と小さな輪（まつ毛の塊からはみ出した切れ端、瞳の色むらの縁）を外す
    - 鼻や頬の光の縁のように、肌の上で暗い筋になっていない線を外す
    scale は道が元の絵の何倍か"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    eyes = [e[::-1] for e in eyes_of(points)]
    if not eyes or not paths:
        return paths
    gap = float(np.hypot(*(eyes[0] - eyes[1])))
    if gap < 10:
        return paths
    along = (eyes[1] - eyes[0]) / gap
    up = np.array([-along[1], along[0]])
    up = up if up[0] < 0 else -up
    middle = (eyes[0] + eyes[1]) / 2
    lab = nd.gaussian_filter(rgb2lab(np.asarray(picture.convert("RGB"))), (0.7, 0.7, 0))
    skin = like_face(lab, *(middle - 0.35 * gap * up), 0.15 * gap)
    shine = (lab[..., 0] > np.median(lab[..., 0][skin]) + 6 if skin.any() else skin).astype(np.float32)   # 鼻筋の光は肌より明るい
    skin = skin.astype(np.float32)
    kept = []
    for p, band in paths:
        q = (p + 0.5) / scale - 0.5
        if _glow(q, lab, np.maximum(skin, shine), middle - 0.5 * gap * up, 0.62 * gap):
            continue
        size = length_of(q)
        if gap > 40 and size < TINY * gap and any((np.hypot((q - e) @ along / EYE[0], (q - e) @ up / EYE[1]) < 0.9 * gap).all() for e in eyes):
            continue
        kept.append((p, band))
    return kept
