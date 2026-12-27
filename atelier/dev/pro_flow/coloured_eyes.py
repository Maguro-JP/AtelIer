"""体の点の無い絵から、色の付いた瞳（猫、狼、兎、梟など）を探す。画面も模型も使わない。

黒い目は `eye_shape.black_dots` が形で探すが、金や緑の瞳は黒くないので、中の瞳孔と光が渦や小さな輪の線になり、目に見えなかった。
瞳は、まわりの毛や肌と色みの違う、丸くまとまった島で、中に暗い瞳孔と小さな光がある。3 つがそろう物だけを瞳とみて、
人物の瞳と同じ描き方（`eye_shape.read_beasts`）で線にする。そろわない物（木の実、灯り、模様）は、これまでどおり線だけで引く。
値はどれも私の推測。長さの割合は絵の短い辺の倍。
"""
from __future__ import annotations

import math

import numpy as np

SIZES = (0.018, 0.09)     # 瞳の半径の範囲
AROUND = 0.12             # まわりの色みを取る広さ
HUES = (14.0, 20.0, 28.0, 38.0)   # まわりとの色みの離れ（この中から、縁が一番はっきりする物を選ぶ）
SOLID, SLIM = 0.86, 0.38  # 丸くまとまっているとみる、凸な形に対する割合と、細長さ（短い方／長い方）
PUPIL = (0.03, 0.7, 0.05)   # 瞳孔とみる暗い所の、瞳に対する割合の範囲と、確かな瞳とみる下限
GLINT = 90.0              # 瞳の中の光とみる明るさの下限
SHARP = (5.5, 3.5)        # 縁の色の変わり方の下限（確かな瞳、もう片方がある瞳）
OFF = (0.55, 0.9)         # 瞳孔が瞳の真ん中からずれてよい幅（瞳の短い方の半径の倍。同じ順）
TWIN = 20.0               # もう片方の目とみる、色みの違い
ALONE = 0.75              # まわりのうち、瞳と違う色みの割合の下限


def find(big):
    """[瞳の形 (左上の (y, x), 真偽の配列)]（big の大きさ）。big は元の絵をはっきり広げた絵"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    from skimage.measure import regionprops
    small = big.resize((big.width // 2, big.height // 2), 4)   # 4 = BOX
    unit = min(small.size)
    lab = nd.gaussian_filter(rgb2lab(np.asarray(small.convert("RGB"))).astype(np.float32), (1.0, 1.0, 0))
    k = max(1, int(unit * AROUND / 12))
    wide = 2 * int(unit * AROUND / k) + 1
    around = [nd.zoom(nd.median_filter(lab[::k, ::k, c], wide, mode="nearest"), [a / b for a, b in zip(lab.shape, lab[::k, ::k, c].shape)], order=1)
              for c in (1, 2)]
    apart = np.hypot(lab[..., 1] - around[0], lab[..., 2] - around[1])
    steep = np.sqrt(sum(nd.gaussian_gradient_magnitude(lab[..., c], 1.5) ** 2 for c in range(3)))
    low, high = SIZES[0] * unit, SIZES[1] * unit
    found = []
    for least in HUES:
        close = max(2, int(0.006 * unit))
        marks, _n = nd.label(nd.binary_opening(apart > least, iterations=close // 2))
        for one in regionprops(marks):
            r = math.sqrt(one.area / math.pi)
            if not low < r < high:
                continue
            pad = int(0.6 * r) + 4
            y0, x0 = max(0, one.bbox[0] - pad), max(0, one.bbox[1] - pad)
            here = np.s_[y0:one.bbox[2] + pad, x0:one.bbox[3] + pad]
            got = _iris(marks[here] == one.label, lab[here], steep[here], apart[here], least)
            if got is not None:
                found.append((*got, (y0, x0)))
    found.sort(key=lambda f: (not f[2], -f[0]))
    out = []
    for _sharp, iris, sure, tone, (y, x) in found:   # 確かな物が先。同じ瞳を違う境で読んだ物は、縁のはっきりした 1 つだけ
        at, r = np.array([y, x]) + np.argwhere(iris).mean(0), math.sqrt(iris.sum() / math.pi)
        if any(math.dist(at, c) < 1.2 * max(r, s) for c, s, _t, _b in out):
            continue
        if sure or any(0.45 < r / s < 2.2 and 3 < math.dist(at, c) / max(r, s) < 16 and np.linalg.norm((tone - t)[1:]) < TWIN for c, s, t, _b in out):
            out.append((at, r, tone, ((2 * y, 2 * x), np.repeat(np.repeat(iris, 2, 0), 2, 1))))
    return [b for *_rest, b in out]


def _iris(island, lab, steep, apart, least):
    """島の形を瞳として読む。(縁のはっきりさ, 形, それだけで瞳と言えるか, 瞳の色)。瞳でなければ None"""
    from scipy import ndimage as nd
    from skimage.measure import regionprops
    from skimage.morphology import convex_hull_image
    shape = nd.binary_fill_holes(nd.binary_opening(nd.binary_fill_holes(island), iterations=max(1, int(0.12 * math.sqrt(island.sum())))))
    marks, n = nd.label(shape)
    if not n:
        return None
    shape = marks == np.bincount(marks[marks > 0]).argmax()
    hull = convex_hull_image(shape)
    rim = regionprops(hull.astype(int))[0]
    if shape.sum() < SOLID * hull.sum() or rim.axis_minor_length < SLIM * rim.axis_major_length:
        return None
    light, tint = lab[..., 0], np.hypot(lab[..., 1], lab[..., 2])
    core = nd.binary_erosion(hull, iterations=max(1, int(0.1 * rim.axis_minor_length)))
    if core.sum() < 20:
        return None
    usual = float(np.percentile(light[core], 65))
    dark = core & (light < 0.6 * usual)
    if not PUPIL[0] < dark.sum() / core.sum() < PUPIL[1]:
        return None
    pupils, _n = nd.label(dark)
    pupil = np.argwhere(pupils == np.bincount(pupils.ravel())[1:].argmax() + 1)
    r = 0.5 * rim.axis_minor_length
    off = math.dist(pupil.mean(0), rim.centroid) / r
    sharp = float(np.percentile(steep[hull & ~nd.binary_erosion(hull, iterations=2)], 30))
    glint = light[hull & (tint < 0.75 * np.median(tint[core]) + 6)]
    lit = 0 < (glint > GLINT).sum() < 0.3 * hull.sum()
    away = nd.distance_transform_edt(~hull)
    ring = (away > 0.25 * r) & (away < 0.5 * r)
    if sharp < SHARP[1] or off > OFF[1] or np.mean(apart[ring] < least) < ALONE:
        return None
    return sharp, hull, sharp > SHARP[0] and off < OFF[0] and lit and len(pupil) > PUPIL[2] * core.sum(), np.median(lab[core & ~dark], 0)
