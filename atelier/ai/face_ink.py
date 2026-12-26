"""裏で描き込んだ小さい顔から、良くなった目だけを元の絵に入れる。

弱い描き直しは、溶けた目の形を整えるが、髪の筋・鼻の線・服の縁の線を溶かし、瞳の赤とまぶたの黒を薄くした（本物の描き直し 5 枚、B-802・B-805）。
だから、目の外では、描き直した絵と元の絵の色が近い所をつないだ線で切り替え、元の絵の線が残る方を採る。
目の中は描き直した絵の形のまま、線の濃さと瞳の色を元の絵にそろえる。画素の位置を元の絵から写さないので、溶けた元の目は戻らない。"""
from __future__ import annotations

import math

LIGHT = (0.299, 0.587, 0.114)
GUESS = (0.16, 0.22)   # 瞳の形が見つからない顔で、瞳とみる楕円の半径（両目の間に対する割合）
ROOM = (0.16, 0.09)    # 描き直した絵を採る目の広さ: 瞳の楕円の外へ、横と縦にこれだけ広げる（同上）。まつ毛とまぶたの線が入る
RIM = 0.3              # 瞳の縁の線を比べる輪の幅（楕円の半径に対する割合）
FADE = 0.12            # 目の縁から、線の濃さを戻す強さが一杯になるまでの幅（同上）
FINER = 1.2            # 細かい明暗とみる大きさ（画素の標準偏差）
QUIET = 2.0            # これより小さい明るさの差は、肌のむらなので強めない（強めると、肌に白い点が出た）
CRISP = 1.6            # 細かい明暗を強めるのは、この倍まで
LOST = 12.0            # 元の絵の線が、描き直した絵でこれより薄くなった所は、線が消えたとみる（明るさの差）
KEEP = 3.0             # 線が消えた所を採るときの重さ（2 枚の色の差に対する倍率）
LINE_EYE = 0.35        # 目の線の濃さを見る四角の半分の幅（両目の間に対する割合）
BAND = 0.85            # 線の濃さを見る帯の、両目の真ん中から左右への長さ（同上）
LINE_WIDE = 0.12       # 線とみる太さの上限（同上）。これより広い暗い面は線に数えない

# 描き直した目を採らない境。良い描き直し 4 枚と、わざと壊した目で決めた（私の推測）
LIKE = 0.87            # 目の模様が元の絵とこれより似ていない（良い絵は 0.89 から。鏡写し・1.5 倍・0.6 倍・40 度回した目は 0.84 まで）
SIZE = 1.35            # 瞳の横の半径が、元の絵のこの倍より変わった（良い絵は 1.10 まで）
TONE = 13.0            # 瞳の明るさの並びが、元の絵からこれより変わった（良い絵は 9 まで。消えた瞳・溶けた瞳は、これより変わる）
SHARP = 0.62           # 目の細かい明暗の強さが、描いたままの絵で、元の絵のこの倍に足りなければ、ぼけている（良い絵は 0.77 から、ぼかした絵は 0.49 まで）
HARSH = 1.2            # 同じく、この倍より強ければ、階調が潰れて黒と白だけになっている（良い絵は 1.0 まで、黒く潰した瞳は 1.37 から）
LID_LEFT = 0.86        # 入れ終えた絵の、上のまぶたの線の濃さが、元の絵のこの倍に足りない（本物の描き直し 5 枚は、良い絵が 0.93 から、まぶたのぼけた絵が 0.77）
LINES_LEFT = 0.85      # 同じく、目の周りの線の全部の濃さ（良い絵は 0.93 から）
EYE_LEFT = 0.7         # 同じく、片目だけの濃さ（良い絵は 0.84 から）


def eyes_apart(points: dict) -> float:
    return max(8.0, math.dist(points["left_eye"][:2], points["right_eye"][:2]))


def find_eyes(image, points: dict, person: bool = False) -> tuple[list, bool]:
    """両目の瞳の楕円（left_eye, right_eye の順）と、絵の中に瞳の形が見つかったか。見つからなければ、目の場所に決まった大きさの楕円を置く"""
    from atelier.ai import iris_shape
    from atelier.ai import phase_tools as pt
    spots = [tuple(points[k][:2]) for k in ("left_eye", "right_eye")]
    found = iris_shape.irises(image, *spots)
    if found:
        return found, True
    boxes = pt.eyes_on(image, points, person=person)
    if len(boxes) == 2 and all(ok for _b, ok in boxes):
        spots = [((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0) for b, _ok in boxes]
    d = max(8.0, math.dist(*spots))
    return [(x, y, GUESS[0] * d, GUESS[1] * d) for x, y in spots], False


def middles(eyes) -> dict:
    """瞳の楕円の真ん中を、体の点と同じ形にした物。体の点の読みは小さい顔で揺れるので、両目の間と向きは瞳から取る"""
    return {"left_eye": eyes[0][:2], "right_eye": eyes[1][:2]}


def _area(size, eyes, apart: float):
    """目（まつ毛とまぶたの線まで）の画素"""
    import numpy as np
    yy, xx = np.mgrid[:size[1], :size[0]]
    out = np.zeros((size[1], size[0]), bool)
    for x, y, rx, ry in eyes:
        out |= ((xx - x) / (rx + ROOM[0] * apart)) ** 2 + ((yy - y) / (ry + ROOM[1] * apart)) ** 2 < 1
    return out


def _core(values):
    """小さい差（QUIET まで）を 0 にして、残りをその分だけ縮めた物"""
    import numpy as np
    return np.sign(values) * np.maximum(np.abs(values) - QUIET, 0)


def _rank_match(values, have, want, steps: int = 64):
    """values を、have の並びで同じ順位にある want の値へ替えた物と、その順位（0〜1）"""
    import numpy as np
    at = np.linspace(0, 100, steps + 1)
    knots = np.maximum.accumulate(np.percentile(have, at)) + np.arange(steps + 1) * 1e-3
    return np.interp(values, knots, np.percentile(want, at)), np.interp(values, knots, at / 100.0)


def restore(before, after, eyes, apart: float):
    """after（描き込んだ絵）の目の、暗い所と白い所の強さ・細かい明暗の強さを before と同じにした絵。色の差は変えない。
    before より濃い線は薄めない。目の外は変えない"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    light = np.array(LIGHT, np.float32)
    a, b = (np.asarray(i.convert("RGB"), np.float32) for i in (before, after))
    la, lb = a @ light, b @ light
    where = _area(after.size, eyes, apart)
    if not where.any():
        return after
    lum = lb.copy()
    # 左右の目は、別々に合わせる（片目だけが陰の中にある顔がある）
    for eye in eyes:
        one = _area(after.size, [eye], apart)
        if not one.any():
            continue
        fade = np.clip(ndimage.distance_transform_edt(one) / max(FADE * apart, 1.0), 0, 1)
        goal, rank = _rank_match(lum, lb[one], la[one])
        gap = _core(goal - lum)
        # 暗い側は暗くするだけ、白い側は明るくするだけ。間（肌など）は動かさない
        lum += np.where(rank < 0.5, np.minimum(gap, 0), np.maximum(gap, 0)) * np.abs(2 * rank - 1) * fade
        # 細い線の際立ち: 描き直しで均された細かい明暗を、目の中の平均の強さが before と同じになるまで強める
        old, fine = (v - ndimage.gaussian_filter(v, FINER) for v in (la, lum))
        power = [float(np.sqrt((v[one] ** 2).mean())) for v in (old, fine)]
        lum += _core(fine) * (min(max(power[0] / max(power[1], 1e-3), 1.0), CRISP) - 1) * fade
    lum = np.clip(lum, 0, 255)
    tint = b - lb[..., None]
    # 0〜255 に収まらない濃さは、明るさを保ったまま薄める
    room = np.where(tint > 0, 255 - lum[..., None], lum[..., None]) / np.maximum(np.abs(tint), 1e-3)
    out = lum[..., None] + tint * np.clip(room.min(2), 0, 1)[..., None]
    return Image.fromarray(np.where(where[..., None], np.clip(np.rint(out), 0, 255), b).astype(np.uint8))


def _lines(lum, wide: int):
    """明るさの絵の、周りより暗い細い線の深さ"""
    from scipy import ndimage
    soft = ndimage.gaussian_filter(lum, 0.6)
    return ndimage.grey_closing(soft, size=wide) - soft


def rim(before, iris, after, onto):
    """after の瞳（onto）の縁の線が、before の瞳（iris）の縁より薄く途切れた所を、同じ濃さまで暗くした絵。
    縁の線は、楕円の中の同じ場所どうしで比べる。写すのは暗さだけで、縁より内と外は変えない"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    x, y, rx, ry = onto
    box = (max(0, int(x - 1.6 * rx - 2)), max(0, int(y - 1.6 * ry - 2)), min(after.width, int(x + 1.6 * rx + 3)), min(after.height, int(y + 1.6 * ry + 3)))
    if box[2] - box[0] < 4 or box[3] - box[1] < 4:
        return after
    light = np.array(LIGHT, np.float32)
    wide = max(3, round(0.6 * rx))
    b = np.asarray(after.crop(box).convert("RGB"), np.float32)
    old, new = _lines(np.asarray(before.convert("RGB"), np.float32) @ light, wide), _lines(b @ light, wide)
    yy, xx = np.mgrid[box[1]:box[3], box[0]:box[2]].astype(np.float32)
    u, v = (xx - x) / rx, (yy - y) / ry
    want = ndimage.map_coordinates(old, [iris[1] + v * iris[3], iris[0] + u * iris[2]], order=1, mode="nearest")
    ring = np.clip((RIM - np.abs(np.hypot(u, v) - 1)) / 0.1, 0, 1) * np.clip(v / 0.2, 0, 1)   # 上の縁は、まぶたとまつ毛に掛かる
    down = np.clip(want - ndimage.maximum_filter(new, 3), 0, None) * ring
    lum = b @ light
    made = np.clip(np.rint(b * ((lum - down).clip(0) / np.maximum(lum, 1))[..., None]), 0, 255).astype(np.uint8)
    out = after.convert("RGB")
    out.paste(Image.fromarray(made), box[:2])
    return out


def _cut(gap, lost, sure, inside):
    """sure（目）を含む一番安い切り口。払うのは、切り口に沿った 2 枚の色の差 gap と、採った所で消える線 lost。返すのは after を採る画素"""
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import breadth_first_order, maximum_flow
    n = gap.size
    node = np.arange(n).reshape(gap.shape)
    rows, cols, costs = [], [], []

    def join(a, b, cost, both):
        cost = np.rint(np.minimum(cost, 1e6) * 4).astype(np.int32)
        on = cost > 0
        rows.extend([a[on], b[on]] if both else [a[on]])
        cols.extend([b[on], a[on]] if both else [b[on]])
        costs.extend([cost[on]] * (2 if both else 1))

    for a, b in (((slice(None), slice(1, None)), (slice(None), slice(None, -1))), ((slice(1, None), slice(None)), (slice(None, -1), slice(None)))):
        join(node[a].ravel(), node[b].ravel(), (gap[a] + gap[b] + 1).ravel(), True)
    join(np.full(n, n), node.ravel(), np.where(sure, 1e5, 0).ravel(), False)
    join(node.ravel(), np.full(n, n + 1), np.where(~inside, 1e5, np.where(sure, 0, KEEP * lost)).ravel(), False)
    graph = coo_matrix((np.concatenate(costs), (np.concatenate(rows), np.concatenate(cols))), shape=(n + 2, n + 2)).tocsr().astype(np.int32)
    left = graph - maximum_flow(graph, n, n + 1).flow
    left.data[left.data < 0] = 0
    left.eliminate_zeros()
    take = np.zeros(n + 2, bool)
    take[breadth_first_order(left, n, return_predecessors=False)] = True
    return take[:n].reshape(gap.shape)


def put_in(before, after, mask, eyes, apart: float):
    """after の目を before に入れた絵。mask の外は 1 画素も変えない。
    目のまわりの切り替えは、2 枚の色が近く、before の線を消さない所を通す。円い囲みの中を全部入れると、
    マフラーに掛かる髪の筋が途中で切れ、鼻とマフラーの縁の線が消えた（B-805）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    where = np.asarray(mask.convert("L")) > 127
    ys, xs = np.nonzero(where)
    if not len(xs):
        return before
    box = tuple(int(v) for v in (max(0, xs.min() - 1), max(0, ys.min() - 1), min(before.width, xs.max() + 2), min(before.height, ys.max() + 2)))
    part = np.s_[box[1]:box[3], box[0]:box[2]]
    inside, sure = where[part], (_area(before.size, eyes, apart) & ndimage.binary_erosion(where, iterations=2, border_value=1))[part]
    a, b = (np.asarray(i.crop(box).convert("RGB"), np.float32) for i in (before, after))
    wide = max(3, round(LINE_WIDE * apart))
    old, new = (_lines(v @ np.array(LIGHT, np.float32), wide) for v in (a, b))
    lost = np.clip(old - ndimage.maximum_filter(new, 5) - LOST, 0, None)   # 線が 2 画素まで動いた所は、消えたとみない
    take = _cut(np.abs(a - b).max(2), lost, sure, inside)
    weight = np.clip(ndimage.gaussian_filter(take.astype(np.float32), 0.7), 0, 1) * inside
    out = before.convert("RGB")
    out.paste(Image.fromarray(np.rint(a + (b - a) * weight[..., None]).astype(np.uint8)), box[:2])
    return out


def _likeness(before, after, eye, apart: float) -> float:
    """before の目の模様が、after の同じ所（ずれは両目の間の 0.1 倍まで）にどれだけ似て残っているか（-1〜1）"""
    import numpy as np
    from scipy import ndimage
    half, room = max(5, round(0.36 * apart)), max(2, round(0.1 * apart))
    x, y = round(eye[0]), round(eye[1])
    a, b = (ndimage.gaussian_filter(np.pad(np.asarray(i.convert("RGB"), np.float32) @ np.array(LIGHT, np.float32), half + room, mode="edge"), 1.0)
            for i in (before, after))
    x, y = x + half + room, y + half + room
    p = a[y - half:y + half + 1, x - half:x + half + 1]
    p = p - p.mean()
    best = -1.0
    for dy in range(-room, room + 1):
        for dx in range(-room, room + 1):
            q = b[y + dy - half:y + dy + half + 1, x + dx - half:x + dx + half + 1]
            q = q - q.mean()
            best = max(best, float((p * q).sum() / math.sqrt(float((p * p).sum() * (q * q).sum()) + 1e-6)))
    return best


def _sharpness(before, after, eye, apart: float) -> float:
    """after の目の細かい明暗の強さが、before の何倍か"""
    import numpy as np
    from scipy import ndimage
    where, power = _area(before.size, [eye], apart), []
    if not where.any():
        return 1.0
    for image in (before, after):
        lum = np.asarray(image.convert("RGB"), np.float32) @ np.array(LIGHT, np.float32)
        power.append(float(np.sqrt(((lum - ndimage.gaussian_filter(lum, FINER))[where] ** 2).mean())))
    return power[1] / power[0] if power[0] >= 1.0 else 1.0


def eye_flaws(before, after, eyes, found, apart: float) -> list[str]:
    """描き直した目の、元の絵より悪くなった所。eyes は before の、found は after の瞳の楕円（形が見つからなければ None）"""
    import numpy as np
    from atelier.ai import iris_color, iris_shape
    out = []
    like = min(_likeness(before, after, e, apart) for e in eyes)
    if like < LIKE:
        out.append(f"目の形（元の目と {like:.2f} しか似ていない）")
    sharp = [_sharpness(before, after, e, apart) for e in eyes]
    if min(sharp) < SHARP:
        out.append(f"目のぼけ（細かい明暗が元の絵の {min(sharp):.2f} 倍）")
    if max(sharp) > HARSH:
        out.append(f"瞳の潰れ（細かい明暗が元の絵の {max(sharp):.2f} 倍）")
    if found is None:
        return out + ["瞳の形（描き直した絵に瞳が見つからない）"]
    size = max(max(a[2] / b[2], b[2] / a[2]) for a, b in zip(eyes, found))
    if size > SIZE:
        out.append(f"瞳の大きさ（{size:.2f} 倍変わった）")
    tone = 0.0
    for a, b in zip(eyes, found):
        rows = []
        for image, iris in ((before, a), (after, b)):
            weight, box = iris_shape.cover(image, iris)
            seen = weight > 0.6
            rows.append(np.percentile(iris_color.to_lab(np.asarray(image.crop(box).convert("RGB")))[seen][:, 0], [10, 25, 50, 75, 90]) if seen.any() else None)
        if rows[0] is not None and rows[1] is not None:
            tone = max(tone, float(np.abs(rows[0] - rows[1]).mean()))
    if tone > TONE:
        out.append(f"瞳の明るさ（元の絵から {tone:.0f} 変わった）")
    return out


def lines_left(before, after, eyes, points: dict) -> tuple[float, float]:
    """目の周りの細い線（まぶた・まつ毛・瞳の縁）の濃さが、before の何倍残っているか。返すのは (両目を通る帯の全部, 弱い方の目だけ)。
    帯は、線が全体に薄い絵を見つける。片目だけが溶けた絵は、目ごとの値に出る。before に線の無い所は 1"""
    import numpy as np
    apart = eyes_apart(points)
    wide = max(3, round(LINE_WIDE * apart))
    (ax, ay), (bx, by) = sorted(tuple(points[k][:2]) for k in ("left_eye", "right_eye"))
    mx, my, ux, uy = (ax + bx) / 2, (ay + by) / 2, (bx - ax) / apart, (by - ay) / apart
    out = 1.5 * apart + wide
    box = (max(0, int(mx - out)), max(0, int(my - out)), min(before.width, int(mx + out)), min(before.height, int(my + out)))
    if box[2] - box[0] < 4 or box[3] - box[1] < 4:
        return 1.0, 1.0
    depth = [_lines(np.asarray(i.crop(box).convert("RGB"), np.float32) @ np.array(LIGHT, np.float32), wide) for i in (before, after)]
    yy, xx = np.mgrid[box[1]:box[3], box[0]:box[2]]

    def share(where) -> float:
        old = float(depth[0][where].mean()) if where.any() else 0.0
        return float(depth[1][where].mean()) / old if old >= 1.0 else 1.0

    side, down = (xx - mx) * ux + (yy - my) * uy, (yy - my) * ux - (xx - mx) * uy
    r = LINE_EYE * apart
    return (share((np.abs(side) < BAND * apart) & (np.abs(down) < r)),
            min(share((np.abs(xx - x) <= r) & (np.abs(yy - y) <= r)) for x, y in (e[:2] for e in eyes)))


def _lid(before, after, eye, apart: float) -> float:
    """上のまぶたの線の濃さが、before の何倍残っているか。瞳の上を扇の形に見て、向きごとに一番濃い所を足して比べる。
    目の周りの線をまとめて数えると、瞳の中の線が濃い絵で、ぼけたまぶたが隠れた"""
    import numpy as np
    from scipy import ndimage
    x, y, rx, ry = eye
    turn, out = np.radians(np.arange(200, 341, 5))[:, None], np.arange(0.8, 1.0 + 0.16 * apart / ry, 0.04)
    at = [y + np.sin(turn) * ry * out, x + np.cos(turn) * rx * out]
    depth = [ndimage.map_coordinates(_lines(np.asarray(i.convert("RGB"), np.float32) @ np.array(LIGHT, np.float32), max(3, round(0.2 * apart))),
                                     at, order=1, mode="nearest").max(1) for i in (before, after)]
    return float(depth[1].sum() / depth[0].sum()) if depth[0].mean() >= 5 else 1.0


def take_eyes(before, after, mask, points: dict, person: bool = False) -> tuple:
    """描き込んだ絵 after の目を before に入れた絵と、採らない理由の並び（無ければ空）。after は囲みの色を戻した、描いたままの絵"""
    from atelier.ai import iris_color, iris_shape
    seen = mask.convert("L").point(lambda v: 255 if v > 127 else 0).getbbox()
    if seen is None:
        return before, []
    # 顔のまわりだけを切り出して測る（絵全体を何度も計算しない）。入れるときも、変わった所は囲みの中だけ
    edge = round(eyes_apart(points))
    box = (max(0, seen[0] - edge), max(0, seen[1] - edge), min(before.width, seen[2] + edge), min(before.height, seen[3] + edge))
    whole_picture, before, after, mask = before, before.crop(box), after.crop(box), mask.crop(box)
    points = {k: (v[0] - box[0], v[1] - box[1]) for k, v in points.items()}
    eyes, sure = find_eyes(before, points, person)
    at = middles(eyes)
    apart = eyes_apart(at)
    found = iris_shape.irises(after, at["left_eye"], at["right_eye"]) if sure else eyes
    worse = eye_flaws(before, after, eyes, found, apart)
    if found is None:
        return whole_picture, worse
    new = after
    if sure:
        for iris, onto in zip(eyes, found):
            new, _n = iris_color.lend(before, iris, new, onto)
            new = rim(before, iris, new, onto)
    # 採る目の広さは、前と後の瞳の両方が入る大きさにする（片方の瞳の縁が、切り口の外に二重に残らないように）
    hull = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, max(a[2], b[2]), max(a[3], b[3])) for a, b in zip(eyes, found)]
    made = put_in(before, restore(before, new, hull, apart), mask, hull, apart)
    band, one = lines_left(before, made, eyes, at)
    lid = min(_lid(before, made, e, apart) for e in eyes)
    if lid < LID_LEFT:
        worse.append(f"まぶたの線（濃さが元の絵の {lid:.2f} 倍）")
    if band < LINES_LEFT or one < EYE_LEFT:
        worse.append(f"目の線の濃さ（元の絵の {band:.2f} 倍、片目は {one:.2f} 倍）")
    out = whole_picture.convert("RGB")
    out.paste(made, box[:2])
    return out, worse
