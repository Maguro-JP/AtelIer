"""人物と、その後ろ（壁、空、床）を分ける。外の輪郭を 1 本につなぎ、中の線より太く引くために使う。画面も模型も使わない。

体の骨と頭を人物の種、絵の縁に続く平らな所と、骨から遠い縁を後ろの種にして、色の境まで両方から広げる。
部位分けの番号があれば（部位分けの模型が手元にあるとき）、それを使う。
値はどれも私の推測。
"""
from __future__ import annotations

import math

import numpy as np

BONE = 0.16      # 骨の半分の太さ（肩の幅の倍）
ARM = 0.07       # 腕と脚の先の、骨の半分の太さ（同じ）
TIP = 0.25       # 手首から手のひら、足首からかかとまで（前腕・すねの倍）
HEAD = 1.15      # 頭とみる丸の半径（2 つの目の間の倍。目の少し上を真ん中とする）
FAR = 1.1        # 骨からこれより遠い所は後ろとみる（肩の幅の倍）
NOTCH = 0.45     # 頭の縁に食い込んだ所を埋める半径（2 つの目の間の倍）
SNAP = 4         # 縁を、色が一番急に変わる所へ寄せる幅（元の絵の画素）
STEEP = 2.0      # 縁に線を引いてよい、色の変わり方の下限（Lab／画素）
COVERED = (2.6, 9.0)   # もう線のある所とみる距離と、線の抜けた所とみる距離（元の絵の画素。間の所は、縁の読みがずれただけのことがある）
LONGEST = 640    # 分けるときの絵の長い辺


def figure(picture, points, labels=None):
    """人物の画素（真偽の配列）。目の点が足りなければ None"""
    from PIL import Image, ImageDraw
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    from skimage.segmentation import watershed
    from atelier.dev.pro_flow.line_borders import broad_plain
    size = picture.size
    if labels is not None:
        got = np.asarray(Image.fromarray((np.asarray(labels) > 0).astype(np.uint8)).resize(size, 0)) > 0
        return got if 0.01 < got.mean() < 0.97 else None
    p = {k: np.array(v[:2], float) for k, v in (points or {}).items()}
    eyes = [p[n] for n in ("left_eye", "right_eye") if n in p]
    one, two = p.get("left_shoulder"), p.get("right_shoulder")
    if len(eyes) != 2:
        return None
    if one is None or two is None:   # 顔だけの絵は、肩を目の幅から置く
        along = eyes[0] - eyes[1]
        down = np.array([-along[1], along[0]])
        down = down if down[1] > 0 else -down
        one, two = (sum(eyes) / 2 + 1.7 * down + k * along for k in (1.2, -1.2))
    k = min(1.0, LONGEST / max(size))
    small = picture.convert("RGB").resize((max(1, round(size[0] * k)), max(1, round(size[1] * k))), 4)   # 4 = BOX
    p = {n: v * k for n, v in p.items()}
    one, two, eyes = one * k, two * k, [e * k for e in eyes]
    wide = max(math.dist(one, two), 1.6 * math.dist(*eyes))
    sheet = Image.new("L", small.size, 0)
    pen = ImageDraw.Draw(sheet)

    def bone(a, b, r):
        pen.line([tuple(a), tuple(b)], fill=255, width=max(1, round(2 * r * wide)))
    low = [p.get(f"{side}_hip") for side in ("right", "left")]
    down = np.array([0, 1.2 * wide])
    trunk = [two, one, low[1] if low[1] is not None else one + down, low[0] if low[0] is not None else two + down]
    middle = sum(trunk) / 4
    pen.polygon([tuple(middle + 0.8 * (q - middle)) for q in trunk], fill=255)
    for side in ("left", "right"):
        for chain in (("shoulder", "elbow", "wrist"), ("hip", "knee", "ankle")):
            for i, (a, b) in enumerate(zip(chain, chain[1:])):
                a, b = p.get(f"{side}_{a}"), p.get(f"{side}_{b}")
                if a is not None and b is not None:
                    bone(a, b if i == 0 else b + TIP * (b - a), (BONE, ARM)[i] * 0.6)
    gap = math.dist(*eyes)
    face = sum(eyes) / 2
    up = face - (one + two) / 2
    up = up / max(float(np.hypot(*up)), 1e-6)
    x, y = face + 0.25 * gap * up
    pen.ellipse([x - HEAD * gap, y - HEAD * gap, x + HEAD * gap, y + HEAD * gap], fill=255)
    bone(face, (one + two) / 2, 0.1)
    body = np.asarray(sheet) > 0
    lab = rgb2lab(np.asarray(small)).astype(np.float32)
    away = nd.distance_transform_edt(~body)
    back = broad_plain(lab, nd.binary_dilation(body, iterations=2)) & (away > 0.12 * wide)
    marks, n = nd.label(back)
    frame = np.unique(np.concatenate([marks[0], marks[:, 0], marks[:, -1]]))
    back = np.isin(marks, frame[frame > 0]) | (away > FAR * wide)
    rim = np.zeros(body.shape, bool)
    rim[0] = rim[:, 0] = rim[:, -1] = True
    back |= rim & (away > 0.5 * wide)
    if not back.any():
        return None
    steep = np.sqrt(sum(nd.gaussian_gradient_magnitude(lab[..., c], 1.0) ** 2 for c in range(3)))
    got = watershed(steep, np.where(body, 1, np.where(back, 2, 0))) == 1
    got = nd.binary_opening(got, iterations=2)
    rows, cols = np.ogrid[:got.shape[0], :got.shape[1]]
    head = np.hypot(rows - y, cols - x)
    far = nd.distance_transform_edt(~got) > NOTCH * gap
    whole = nd.distance_transform_edt(~far) > NOTCH * gap   # 髪のつやで頭に食い込んだ所を埋める
    got = nd.binary_fill_holes(got | whole & (head < 2 * HEAD * gap))
    return np.asarray(Image.fromarray(got.astype(np.uint8) * 255).resize(size, 2)) > 127   # 2 = BILINEAR


def with_rim(paths, body, lab, unit=4.0, skin=None):
    """人物の外の輪郭のうち、線の抜けている所に線を足す。背景と明るさの近い髪の縁は、筋も網の図も薄く、途中で切れていた。
    paths は [(点 (y, x), 濃さと太さ)]（元の絵の unit 倍）、body は人物の画素、lab は元の絵の色。色の変わらない縁には足さない。
    skin は肌の割合。両脇とも肌の縁は、手のひらの途中などで人物を分け損ねた所なので、足さない。
    ぼんやりとしか変わらない縁も、布の丸みの陰を人物の縁と分け損ねた所なので、足さない"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    from skimage.measure import find_contours
    from atelier.dev.pro_flow import line_support
    from atelier.dev.pro_flow.line_paths import headings, length_of, resample, spans, steady
    h, w = body.shape
    steep = np.sqrt(sum(nd.gaussian_gradient_magnitude(lab[..., c], 1.2) ** 2 for c in range(3)))
    have = cKDTree((np.concatenate([p for p, _b in paths]) + 0.5) / unit - 0.5) if paths else None
    usual = np.median(np.concatenate([b for _p, b in paths]), 0) if paths else np.array([0.8, 5.0])
    out = list(paths)
    soft = line_support.softened(lab)
    slip = np.arange(-SNAP, SNAP + 0.1, 0.5)
    for q in find_contours(nd.gaussian_filter(body.astype(np.float32), 1.5), 0.5):
        if len(q) < 60:
            continue
        q = resample(q)
        q = nd.gaussian_filter1d(q, 2, axis=0, mode="nearest")
        head = headings(q)
        side = np.stack([-head[:, 1], head[:, 0]], 1)
        at = q[:, None] + slip[None, :, None] * side[:, None]
        seen = nd.map_coordinates(steep, at.reshape(-1, 2).T, order=1, mode="nearest").reshape(len(q), -1)
        best = nd.gaussian_filter1d(seen, 2, axis=0) - 0.04 * np.abs(slip)
        move = nd.gaussian_filter1d(nd.median_filter(slip[best.argmax(1)], 11, mode="nearest"), 3, mode="nearest")
        q = q + move[:, None] * side
        clear = (nd.gaussian_filter1d(seen.max(1), 3) > STEEP) & (q > 3).all(1) & (q < (h - 4, w - 4)).all(1)
        if skin is not None:
            beside = [nd.map_coordinates(skin, (q + r * side).T, order=1, mode="nearest") for r in (6.0, -6.0)]
            clear &= nd.gaussian_filter1d(np.minimum(*beside), 3) < 0.5
        far = have.query(q)[0] if have is not None else np.full(len(q), 99.0)
        clear &= far > COVERED[0]
        for s, e in spans(steady(clear, 2)):
            shut = [v == 0 or v == len(q) or far[max(0, v - 3):v + 3].min() < COVERED[0] + 1 for v in (s, e)]   # 端が、今ある線に届いているか
            size = length_of(q[s:e])
            if size > 18 and all(shut) and far[s:e].max() > COVERED[1] and np.median(line_support.crisp(q[s:e], soft)) > line_support.CRISP:
                piece = q[s:e].copy()
                for end in (0, -1):   # 今ある線の上へ端を寄せ、段にならないようにつなぐ
                    d, j = have.query(piece[end]) if have is not None else (99.0, 0)
                    if d < 2 * COVERED[0]:
                        ramp = np.clip(1 - np.arange(len(piece)) / 14, 0, 1)
                        piece += (ramp if end == 0 else ramp[::-1])[:, None] * (have.data[j] - piece[end])
                p = nd.gaussian_filter1d(resample(piece, 0.25), 6, axis=0, mode="nearest")
                out.append(((p + 0.5) * unit - 0.5, np.tile(np.maximum(usual, (0.8, 5.0)), (len(p), 1))))
    return out
