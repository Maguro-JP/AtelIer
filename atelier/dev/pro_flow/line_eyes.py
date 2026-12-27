"""まつ毛と瞳のように塗りつぶす濃い形を読み、筆でなぞって塗る道にする。

値はどれも私の推測。
"""
from __future__ import annotations

import math

import numpy as np

from atelier.dev.pro_flow.line_borders import like_face
from atelier.dev.pro_flow.line_paths import chains, headings, length_of, no_spurs, pair_up, resample, smooth, spans
from atelier.dev.pro_flow.line_pens import INK

DARK = 0.25           # まつ毛と瞳の濃い所とみる暗さ（一番暗い所から肌までの、暗い側のこの割合）
BOTH = 12.0           # 両目で同じ境を使ってよい、まわりの肌の明るさの違い（片目だけが影の中にある絵では分ける）
TINY = 0.11           # 目の中の切れ端とみる長さ（2 つの目の間の倍）
BROW = (0.17, 0.62)   # 眉のある高さ（目を結ぶ線から上へ、2 つの目の間の倍）
DOT_SHINE = 45.0      # 黒い目の中の光とみる明るさの下限
DOT_DARK = 13.0       # 黒い目とみる明るさの上限（0〜100）
EYE = (0.36, 0.29)    # 目のまわりとみる楕円の半径（2 つの目の間の倍。横、縦）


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
    eyes = [np.array((points or {})[n][:2], float) for n in ("right_eye", "left_eye") if n in (points or {})]
    if len(eyes) != 2:
        return None
    way = eyes[1] - eyes[0]
    way = way if way[0] >= 0 else -way
    x, y = ((eyes[0] + eyes[1]) / 2 + 0.55 * np.array([-way[1], way[0]]) + 0.5) * z   # 目を結ぶ線の真下
    return np.array([y, x]), 0.42 * float(np.hypot(*way)) * z


def eye_shapes(big, z, points):
    """まつ毛・まぶた・瞳の濃い所の形（真偽の配列、big の大きさ）。big は元の絵を z 倍にはっきり広げた絵。
    一番暗い所から肌の明るさまでを目ごとに測り、暗い側だけを取るので、白い光と瞳の明るい所は抜けて残る"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    shape = np.zeros((big.height, big.width), bool)
    eyes = [np.array((points or {})[n][:2], float) for n in ("left_eye", "right_eye") if n in (points or {})]
    if len(eyes) != 2:
        return shape
    gap = float(np.hypot(*(eyes[0] - eyes[1]))) * z
    if gap < 40:
        return shape
    seen = []
    for cx, cy in eyes:
        cx, cy = (cx + 0.5) * z, (cy + 0.5) * z
        x0, y0 = max(0, int(cx - 0.5 * gap)), max(0, int(cy - 0.45 * gap))
        x1, y1 = min(big.width, int(cx + 0.5 * gap)), min(big.height, int(cy + 0.45 * gap))
        light = nd.gaussian_filter(rgb2lab(np.asarray(big.crop((x0, y0, x1, y1)).convert("RGB")))[..., 0], max(0.5, 0.0025 * gap))
        yy, xx = np.mgrid[y0:y1, x0:x1]
        inside = np.hypot((xx - cx) / (EYE[0] * gap), (yy - cy) / (EYE[1] * gap)) < 1
        if inside.any():
            seen.append((cx, cy, np.s_[y0:y1, x0:x1], light, yy, xx, inside, *np.percentile(light[inside], (2, 85))))
    limits = [floor + DARK * (skin - floor) for *_rest, floor, skin in seen]
    if len(limits) == 2 and abs(seen[0][-1] - seen[1][-1]) < BOTH:   # 片目ずつの境で測ると、同じ濃さの瞳が片方だけ黒く塗れた
        limits = [sum(limits) / 2] * 2
    for (cx, cy, box, light, yy, xx, inside, floor, skin), limit in zip(seen, limits):
        y0, x0 = box[0].start, box[1].start
        dark = (light < limit) & inside
        runs = dark.copy()   # 外側で縦に長く続く暗い所は、まつ毛ではなく横の髪
        long = nd.binary_opening(np.pad(dark, 1), np.ones((max(3, int(0.14 * gap)), 1), bool))[1:-1, 1:-1]
        runs[long & (np.abs(xx - cx) > 0.24 * gap)] = False
        dark = nd.binary_opening(runs, iterations=1) if runs.any() else runs
        marks, n = nd.label(dark)
        size = np.bincount(marks.ravel(), minlength=n + 1)
        away = nd.mean(np.hypot((xx - cx) / (EYE[0] * gap), (yy - cy) / (EYE[1] * gap)), marks, np.arange(n + 1))
        keep = (size > (0.02 * gap) ** 2) & (away < 0.8)   # 目の外から入る髪は、線のほうで引く
        keep[0] = False
        dark = keep[marks]
        holes, n = nd.label(~dark)
        dark |= (np.bincount(holes.ravel(), minlength=n + 1) < (0.025 * gap) ** 2)[holes]
        dark |= _pupil(light, floor, (cy - y0, cx - x0), gap)
        dark = nd.gaussian_filter(dark.astype(np.float32), 0.012 * gap) > 0.5   # まつ毛の塊の縁のちぎれをならす
        shape[box] |= dark
    return shape


def _pupil(light, floor, middle, gap):
    """瞳の真ん中の、まわりの虹彩より暗い丸（瞳孔）。大きい目では、まつ毛より明るいので輪だけになっていた。読めなければ空"""
    from scipy import ndimage as nd
    rows, cols = np.ogrid[:light.shape[0], :light.shape[1]]
    away = np.hypot(rows - middle[0], cols - middle[1]) / gap
    none = np.zeros(light.shape, bool)
    core, rim = light[away < 0.045], light[(away > 0.09) & (away < 0.14)]
    if gap < 400 or core.size < 20 or not rim.size:   # 小さい目の瞳孔は、まつ毛と同じ濃さで描いてあり、もう塗れている
        return none
    low, high = np.percentile(core, 25), np.median(rim)
    if high - low < 8:
        return none
    seen = nd.gaussian_filter(light, 0.006 * gap) < (low + high) / 2
    y, x = (v.mean() for v in np.nonzero(seen & (away < 0.06)))
    one = nd.binary_opening(seen & (np.hypot(rows - y, cols - x) < 0.078 * gap), iterations=max(1, int(0.01 * gap)))
    return one if one.sum() > 0.5 * math.pi * (0.078 * gap) ** 2 else none


def black_dots(big, z):
    """動物の黒い目のような、まわりより際立って黒い、丸くまとまった小さい形（真偽の配列、big の大きさ）。
    体の点が無い絵では目の場所が分からないので、形だけで決める。中に小さな光の無い物は、耳や、物の間の暗いすき間と
    見分けられないので塗らず、線だけで引く"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    from skimage.measure import regionprops
    small = big.resize((big.width // z, big.height // z), 1)
    light = nd.gaussian_filter(rgb2lab(np.asarray(small.convert("RGB")))[..., 0], 0.6)
    out = np.zeros((big.height, big.width), bool)
    marks, _n = nd.label(light < DOT_DARK)
    for i, where in enumerate(nd.find_objects(marks), 1):
        y0, x0 = (max(0, w.start - 6) for w in where)
        y1, x1 = where[0].stop + 6, where[1].stop + 6
        one = marks[y0:y1, x0:x1] == i
        holes = nd.binary_fill_holes(one) & ~one
        full = one | (holes & ~nd.binary_opening(holes, iterations=5))   # 目の中の小さな光は、丸さを見るときは埋める
        deep = nd.distance_transform_edt(np.pad(full, 1))[1:-1, 1:-1]
        r = float(deep.max())
        if r < 4 or 3.2 * r * r > 0.006 * light.size:
            continue
        core = nd.distance_transform_edt(deep <= 0.8 * r) <= 0.8 * r + 0.5   # 目につながる影の筋を切り、丸い所だけにする
        got, _n = nd.label(core)
        core = got == got[np.unravel_index(deep.argmax(), deep.shape)]
        shape = regionprops(core.astype(int))[0]
        if (light[y0:y1, x0:x1][core] > DOT_SHINE).sum() < 4:
            continue
        ring = nd.binary_dilation(core, iterations=4) & ~nd.binary_dilation(core, iterations=2)
        if shape.axis_minor_length < 0.72 * shape.axis_major_length or core.sum() < 0.4 * one.sum():
            continue
        if np.mean(light[y0:y1, x0:x1][ring] > DOT_DARK + 8) < 0.65:
            continue
        box = (x0 * z, y0 * z, min(x1, light.shape[1]) * z, min(y1, light.shape[0]) * z)
        fine = nd.gaussian_filter(rgb2lab(np.asarray(big.crop(box).convert("RGB")))[..., 0], 1.0)
        near = np.repeat(np.repeat(nd.binary_dilation(core), z, 0), z, 1)[:fine.shape[0], :fine.shape[1]]
        out[box[1]:box[3], box[0]:box[2]] |= (fine < DOT_DARK + 3) & near
    return out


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


def calm_eyes(paths, picture, points, scale):
    """目のまわりの線を、人が清書した目に近づける。
    - 目の中の短い枝と小さな輪（まつ毛の塊からはみ出した切れ端、瞳の色むらの縁）を外す
    - 前髪の上に透けて見える眉は、髪の所で切る。髪の筋と交わって、箱や網目に見えていた
    scale は道が元の絵の何倍か"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    eyes = [np.array((points or {})[n][:2], float)[::-1] for n in ("left_eye", "right_eye") if n in (points or {})]
    if len(eyes) != 2 or not paths:
        return paths
    gap = float(np.hypot(*(eyes[0] - eyes[1])))
    if gap < 10:
        return paths
    along = (eyes[1] - eyes[0]) / gap
    up = np.array([-along[1], along[0]])
    up = up if up[0] < 0 else -up
    middle = (eyes[0] + eyes[1]) / 2
    lab = nd.gaussian_filter(rgb2lab(np.asarray(picture.convert("RGB"))), (0.7, 0.7, 0))
    skin = like_face(lab, *(middle - 0.35 * gap * up), 0.15 * gap).astype(np.float32)
    kept = []
    for p, band in paths:
        q = (p + 0.5) / scale - 0.5
        size = length_of(q)
        if gap > 40 and size < TINY * gap and any((np.hypot((q - e) @ along / EYE[0], (q - e) @ up / EYE[1]) < 0.9 * gap).all() for e in eyes):
            continue
        high, wide = (q - middle) @ up / gap, np.abs((q - middle) @ along) / gap
        there = (high > BROW[0]) & (high < BROW[1]) & (wide > 0.2) & (wide < 1.0)   # 目の間には眉は無い
        if there.any() and len(q) > 8:
            head = headings(p)
            side = np.stack([-head[:, 1], head[:, 0]], 1)
            one, two = (nd.map_coordinates(skin, (q + k * side).T, order=1, mode="nearest") for k in (2.5, -2.5))
            over = there & (np.abs(head @ along) > 0.75) & (np.maximum(one, two) < 0.35)
            over = nd.binary_opening(over, np.ones(max(3, int(0.05 * gap * scale)), bool))
            if over.any():
                kept += [(p[s:e], band[s:e]) for s, e in spans(~over) if length_of(q[s:e]) > 0.06 * gap]
                continue
        kept.append((p, band))
    return kept
