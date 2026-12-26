"""裏で描き込んだ小さい顔に、元の絵の線の濃さと瞳の色を戻し、線がぼけた目の絵を見つける。

弱い描き直しは、目の形を整える代わりに、まぶたの線と瞳の一番暗い所を薄くし、赤い瞳を灰色にした（本物の描き直し 4 枚。黒は 31 から 53 へ、B-802）。
形は描き直した絵のまま、明るさと鮮やかさの並びだけを元の絵にそろえる。画素の位置を元の絵から写さないので、溶けた元の目は戻らない。"""
from __future__ import annotations

import math

LIGHT = (0.299, 0.587, 0.114)
EYE = 0.4          # 瞳の色を戻す円の半径（両目の間に対する割合）
MOST = 3.0         # 鮮やかさを強めるのは、この倍まで
FADE = 0.4         # 囲みの縁から、戻す強さが一杯になるまでの幅（両目の間に対する割合）
SEAM = 0.45        # 囲みの縁から、2 枚を切り替える線を探す帯の幅（同上）
FINE = 1.2         # 細かい明暗とみる大きさ（画素の標準偏差）
CRISP = 1.6        # 細かい明暗を強めるのは、この倍まで
LINE_EYE = 0.35    # 目の線の濃さを見る四角の半分の幅（両目の間に対する割合）
BAND = 0.85        # 線の濃さを見る帯の、両目の真ん中から左右への長さ（同上）
LINE_WIDE = 0.12   # 線とみる太さの上限（同上）。これより広い暗い面は線に数えない


def eye_middles(image, points: dict, person: bool = False) -> list:
    """両目の真ん中。絵の中に瞳が見つかった目は瞳の真ん中、見つからない目は体の点"""
    from atelier.ai import phase_tools as pt
    spots = [tuple(points[k][:2]) for k in ("left_eye", "right_eye")]
    found = pt.eyes_on(image, points, person=person)
    if len(found) == 2 and all(ok for _b, ok in found):
        return [((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0) for b, _ok in found]
    return spots


def eyes_apart(points: dict) -> float:
    return max(8.0, math.dist(points["left_eye"][:2], points["right_eye"][:2]))


def _rank_match(values, have, want, steps: int = 64):
    """values を、have の並びで同じ順位にある want の値へ替えた物と、その順位（0〜1）"""
    import numpy as np
    at = np.linspace(0, 100, steps + 1)
    knots = np.maximum.accumulate(np.percentile(have, at)) + np.arange(steps + 1) * 1e-3
    return np.interp(values, knots, np.percentile(want, at)), np.interp(values, knots, at / 100.0)


def restore(before, after, mask, eyes, apart: float):
    """after（描き込んだ絵）の mask の中の、暗い所と白い所の強さを before と同じにし、目の周りの瞳の色の鮮やかさを戻した絵。
    before より濃い線・鮮やかな色は薄めない。mask の外は変えない"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    where = np.asarray(mask.convert("L")) > 127
    if not where.any():
        return after
    # 囲みの縁から内へなだらかに効かせる（縁まで同じ強さで戻すと、前髪の途中に横の段が出た）
    fade = np.ones(where.shape) if where.all() else np.clip(ndimage.distance_transform_edt(where) / max(FADE * apart, 1.0), 0, 1)
    light = np.array(LIGHT, np.float32)
    a, b = (np.asarray(i.convert("RGB"), np.float32) for i in (before, after))
    la, lb = a @ light, b @ light
    goal, rank = _rank_match(lb, lb[where], la[where])
    gap = goal - lb
    # 暗い側は暗くするだけ、白い側は明るくするだけ。間（肌など）は動かさない
    lum = lb + np.where(rank < 0.5, np.minimum(gap, 0), np.maximum(gap, 0)) * np.abs(2 * rank - 1) * fade
    # 細い線の際立ち: 描き直しで均された細かい明暗を、囲みの中の平均の強さが before と同じになるまで強める
    fine_a, fine = (v - ndimage.gaussian_filter(v, FINE) for v in (la, lum))
    power = [float(np.sqrt((v[where] ** 2).mean())) for v in (fine_a, fine)]
    lum = np.clip(lum + fine * (min(max(power[0] / max(power[1], 1e-3), 1.0), CRISP) - 1) * fade, 0, 255)
    tint = b - lb[..., None]
    r = max(4, round(EYE * apart))
    h, w = lb.shape
    gain = np.ones((h, w), np.float32)
    for x, y in eyes:
        x0, y0, x1, y1 = max(0, int(x) - r), max(0, int(y) - r), min(w, int(x) + r + 1), min(h, int(y) + r + 1)
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        s = np.s_[y0:y1, x0:x1]
        old, new = (np.linalg.norm(c, axis=2) for c in (a[s] - la[s][..., None], tint[s]))
        want, _rank = _rank_match(new, new, old, 32)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        near = np.clip((1 - np.hypot(xx - x, yy - y) / r) * 3, 0, 1)
        gain[s] = np.maximum(gain[s], 1 + (np.clip(want / np.maximum(new, 4), 1, MOST) - 1) * near)
    tint = tint * (1 + (gain - 1) * fade)[..., None]
    # 0〜255 に収まらない濃さは、明るさを保ったまま薄める
    room = np.where(tint > 0, 255 - lum[..., None], lum[..., None]) / np.maximum(np.abs(tint), 1e-3)
    out = lum[..., None] + tint * np.clip(room.min(2), 0, 1)[..., None]
    return Image.fromarray(np.where(where[..., None], np.clip(np.rint(out), 0, 255), b).astype(np.uint8))


def _cut(gap, inside, deep, reach: float):
    """囲みの縁から reach までの帯の中で、gap（2 枚の色の差）の合計が一番小さい切り口。返すのは after を採る画素"""
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import breadth_first_order, maximum_flow
    sure, band = deep > reach, inside & (deep > 1) & (deep <= reach)
    n = int(band.sum())
    node = np.where(sure, n, n + 1).astype(np.int32)   # n は描き込んだ絵、n + 1 は元の絵
    node[band] = np.arange(n)
    rows, cols, costs = [], [], []
    for a, b, ga, gb in ((node[:, 1:], node[:, :-1], gap[:, 1:], gap[:, :-1]), (node[1:], node[:-1], gap[1:], gap[:-1])):
        join = a != b
        cost = np.rint((ga + gb + 1)[join] * 4).astype(np.int32)
        rows += [a[join], b[join]]
        cols += [b[join], a[join]]
        costs += [cost, cost]
    graph = coo_matrix((np.concatenate(costs), (np.concatenate(rows), np.concatenate(cols))), shape=(n + 2, n + 2)).tocsr().astype(np.int32)
    left = graph - maximum_flow(graph, n, n + 1).flow
    left.data[left.data < 0] = 0
    left.eliminate_zeros()
    take = np.zeros(n + 2, bool)
    take[breadth_first_order(left, n, return_predecessors=False)] = True
    return take[node]


def put_in(before, after, mask, apart: float):
    """after の mask の中を before に入れた絵。mask の外は 1 画素も変えない。
    円い囲みの縁でそのまま切り替えると、髪の筋とマフラーの折り目が縁で食い違い、階段の形の継ぎ目が出た（B-802）。
    縁から内側の帯の中で、2 枚の色の差が一番小さい所をつないだ線で切り替える"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    where = np.asarray(mask.convert("L")) > 127
    ys, xs = np.nonzero(where)
    if not len(xs):
        return before
    box = (max(0, int(xs.min()) - 2), max(0, int(ys.min()) - 2), min(before.width, int(xs.max()) + 3), min(before.height, int(ys.max()) + 3))
    inside = where[box[1]:box[3], box[0]:box[2]]
    deep = np.full(inside.shape, np.inf) if inside.all() else ndimage.distance_transform_edt(inside)
    reach = max(3.0, SEAM * apart)
    if not (deep > reach).any() or inside.all():
        return Image.composite(after.convert(before.mode), before, mask.convert("L").point(lambda v: 255 if v > 127 else 0))
    a, b = (np.asarray(i.crop(box).convert("RGB"), np.float32) for i in (before, after))
    take = _cut(np.abs(a - b).max(2), inside, deep, reach)
    weight = np.clip(ndimage.gaussian_filter(take.astype(np.float32), 0.7), 0, 1) * inside
    out = before.convert("RGB")
    out.paste(Image.fromarray(np.rint(a + (b - a) * weight[..., None]).astype(np.uint8)), box[:2])
    return out


def lines_left(before, after, eyes, points: dict) -> tuple[float, float]:
    """目の周りの細い線（まぶた・まつ毛・瞳の縁）の濃さが、before の何倍残っているか。返すのは (両目を通る帯の全部, 弱い方の目だけ)。
    帯は、体の点が少しずれても値が揺れにくいので、線が全体に薄い絵を見つける。片目だけが溶けた絵は、目ごとの値に出る。
    before に線の無い所は 1"""
    import numpy as np
    from scipy import ndimage
    apart = eyes_apart(points)
    wide = max(3, round(LINE_WIDE * apart))
    (ax, ay), (bx, by) = sorted(tuple(points[k][:2]) for k in ("left_eye", "right_eye"))
    mx, my, ux, uy = (ax + bx) / 2, (ay + by) / 2, (bx - ax) / apart, (by - ay) / apart
    out = 1.5 * apart + wide
    box = (max(0, int(mx - out)), max(0, int(my - out)), min(before.width, int(mx + out)), min(before.height, int(my + out)))
    if box[2] - box[0] < 4 or box[3] - box[1] < 4:
        return 1.0, 1.0
    depth = []
    for image in (before, after):
        lum = ndimage.gaussian_filter(np.asarray(image.crop(box).convert("RGB"), np.float32) @ np.array(LIGHT, np.float32), 0.6)
        depth.append(ndimage.grey_closing(lum, size=wide) - lum)
    yy, xx = np.mgrid[box[1]:box[3], box[0]:box[2]]

    def share(where) -> float:
        old = float(depth[0][where].mean()) if where.any() else 0.0
        return float(depth[1][where].mean()) / old if old >= 1.0 else 1.0

    side, down = (xx - mx) * ux + (yy - my) * uy, (yy - my) * ux - (xx - mx) * uy
    r = LINE_EYE * apart
    return (share((np.abs(side) < BAND * apart) & (np.abs(down) < r)),
            min(share((np.abs(xx - x) <= r) & (np.abs(yy - y) <= r)) for x, y in eyes))
