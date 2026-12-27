"""下ろした手の下描き。言葉と種を替えるだけでは、下ろした手の指は何度描いても崩れたので、正しい形の手を先に薄く置き、その上から描かせる。

形は、力を抜いて下ろした手を甲の側から見た物（4 本の指が横に並び、親指が体の側に付く）。大きさと向きは、その絵の手首と腕に合わせ、
色は、その絵の手から取る。下描きはそのまま見せず、描く模型が線と塗りを仕上げる土台にだけ使う。"""
from __future__ import annotations

import math
from dataclasses import dataclass

# 手首が原点、下（指先の側）が +y、親指の側が +x。長さは、手首から中指の付け根までが 1
# 指ごとの、付け根・第 2 関節・第 1 関節・先と、その太さ（半径）。人差し指から小指
FINGERS = (
    (((0.27, 0.92), (0.33, 1.28), (0.30, 1.52), (0.24, 1.70)), (0.145, 0.135, 0.12, 0.095)),
    (((0.05, 0.98), (0.07, 1.40), (0.05, 1.66), (0.01, 1.85)), (0.145, 0.138, 0.122, 0.095)),
    (((-0.17, 0.94), (-0.18, 1.33), (-0.18, 1.58), (-0.19, 1.76)), (0.14, 0.13, 0.115, 0.09)),
    (((-0.36, 0.84), (-0.39, 1.14), (-0.38, 1.34), (-0.36, 1.49)), (0.125, 0.115, 0.10, 0.08)),
)
THUMB = (((0.20, 0.22), (0.42, 0.55), (0.52, 0.84), (0.49, 1.08)), (0.17, 0.155, 0.125, 0.09))
PALM = ((-0.27, -0.7), (0.27, -0.7), (0.27, -0.25), (0.31, 0.20), (0.40, 0.55), (0.41, 0.92), (0.05, 1.02), (-0.30, 0.96), (-0.47, 0.84), (-0.40, 0.40), (-0.29, 0.10), (-0.27, -0.25))
LINE = 0.035      # 線の太さ


@dataclass
class Rough:
    image: object         # 下描きを置いた絵
    whole: object         # 下描きの手の画素
    old: object           # 古い手の画素
    sleeve: object        # 触らない袖の濃さ（0〜1）
    put: object           # 手の座標を絵へ移す関数
    length: float
    back: object = None   # 手の後ろの地だけの絵

    def joints(self):
        """手の関節 21 点（並びは hand_shape と同じ）"""
        import numpy as np
        return self.put(np.array([(0.0, 0.0), *THUMB[0], *(q for points, _w in FINGERS for q in points)]))

    def grid(self):
        """描き直す所の濃さ（0〜1）。古い手と下描きの手と、線の太さ分の周り"""
        import numpy as np
        from scipy import ndimage
        area = (ndimage.distance_transform_edt(~(self.old | self.whole)) <= 0.16 * self.length) & (self.sleeve < 0.5)
        return np.clip(ndimage.distance_transform_edt(area) / (0.12 * self.length), 0, 1).astype(np.float32)


def _smooth(points, n: int = 12):
    """点をなめらかにつないだ曲線（Catmull-Rom）"""
    import numpy as np
    p = np.asarray(points, float)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = np.linspace(0, 1, n, endpoint=False)[:, None]
    rows = [0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(p, p[1:], p[2:], p[3:])]
    return np.vstack([*rows, p[-2:-1]])


def place(wrist, way, length: float, thumb: int):
    """手の座標から絵の座標へ移す関数。way は指先の向き、length は手首から中指の付け根まで、thumb は親指の側（絵の右なら 1）"""
    import numpy as np
    y = np.asarray(way, float) / (np.linalg.norm(way) or 1.0)
    x = np.array([y[1], -y[0]])
    x *= 1 if x[0] * thumb > 0 or (x[0] == 0 and thumb > 0) else -1
    return lambda p: np.asarray(wrist, float) + length * (np.asarray(p, float)[..., :1] * x + np.asarray(p, float)[..., 1:2] * y)


def draw(size, put, length: float, wrist: float = 0.27):
    """wrist は手首の半分の幅（長さに対する割合）。(手の画素, 線の濃さ, 影の濃さ) 0〜1 の配列。4 倍の大きさで描いて縮める"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    corner = put(np.array([[-0.9, -0.8], [0.9, -0.8], [0.9, 2.2], [-0.9, 2.2]]))
    x0, y0 = np.floor(np.maximum(corner.min(0) - 4, 0)).astype(int)
    x1, y1 = np.ceil(np.minimum(corner.max(0) + 4, size)).astype(int)
    k = 4

    def limb(points, widths):
        m = Image.new("L", ((x1 - x0) * k, (y1 - y0) * k))
        d = ImageDraw.Draw(m)
        way = _smooth(points)
        r = _smooth([(w, 0) for w in widths])[:, 0] * length * k
        for (x, y), a in zip((put(way) - (x0, y0)) * k, r):
            d.ellipse((x - a, y - a, x + a, y + a), fill=255)
        return np.asarray(m) > 0

    m = Image.new("L", ((x1 - x0) * k, (y1 - y0) * k))
    palm = [(math.copysign(wrist + (abs(x) - wrist) * max(0, y + 0.25) / 0.65 * (y < 0.4), x) if y < 0.4 else x, y) for x, y in PALM]
    ring = np.asarray(palm + palm[:3], float)
    ImageDraw.Draw(m).polygon([tuple(v) for v in (put(_smooth(ring)[12:-12]) - (x0, y0)) * k], fill=255)
    palm = np.asarray(m) > 0
    pen = max(1.0, LINE * length * k)
    whole, line, shade = palm, np.zeros(palm.shape, bool), np.zeros(palm.shape, bool)
    yy, xx = np.mgrid[0:palm.shape[0], 0:palm.shape[1]]
    back = np.stack([xx / k + x0, yy / k + y0], 2) - put(np.zeros(2))
    ax, ay = (put(np.array(v, float)) - put(np.zeros(2)) for v in ((1, 0), (0, 1)))
    along = (back @ ay) / length ** 2      # 手首から指先へ何割か
    across = (back @ ax) / length ** 2
    for points, widths in reversed(FINGERS):        # 小指から重ね、人差し指を手前にする
        f = limb(points, widths)
        rim = f & (ndimage.distance_transform_edt(f) <= pen)
        line = (line & ~f) | (rim & (along > 0.98))   # 指の間の線は、付け根の少し先から
        shade |= f & (along > 1.35)
        whole = whole | f
    t = limb(*THUMB)
    line = (line & ~t) | (t & (ndimage.distance_transform_edt(t) <= pen) & (along > 0.5) & (across < 0.5))
    shade |= palm & ~t & (across > 0.2) & (along > 0.62) & (ndimage.distance_transform_edt(~t) < 0.07 * length * k)
    whole |= t
    line |= whole & (ndimage.distance_transform_edt(np.pad(whole, 1))[1:-1, 1:-1] <= pen) & (along > -0.2)
    out = []
    for v in (whole, line, shade & whole):
        a = np.zeros((size[1], size[0]), np.float32)
        a[y0:y1, x0:x1] = v.reshape(y1 - y0, k, x1 - x0, k).mean((1, 3))
        out.append(a)
    return out


def drawn(made, rough: Rough):
    """下描きの上から描いた手の画素と、手の縁の外の白い縁取りを地に戻した絵と、残った縁取りの割合。

    平らな下描きの上から描くと、模型は切り絵のように、輪郭の外へ白い縁取りを付けることがある。暗い地の上では目立つ"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from skimage.color import rgb2lab
    a, back = np.asarray(made.convert("RGB")).copy(), np.asarray(rough.back)
    reach = max(2, round(0.06 * rough.length))
    ys, xs = np.nonzero(rough.grid() > 0)
    at = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
    x, g, room = a[at].astype(np.float32), back[at].astype(np.float32), rough.grid()[at] > 0
    wrist, knuckle = rough.put(np.array([(0.0, 0.0), (0.0, 1.0)])) - (at[1].start, at[0].start)
    yy, xx = np.mgrid[0:room.shape[0], 0:room.shape[1]]
    along = ((xx - wrist[0]) * (knuckle - wrist)[0] + (yy - wrist[1]) * (knuckle - wrist)[1]) / rough.length ** 2
    light, under = x @ (0.3, 0.59, 0.11), g @ (0.3, 0.59, 0.11)
    differs = room & (np.abs(x - g).max(2) > 14)
    own = ndimage.binary_opening(ndimage.binary_fill_holes(differs | ~room), iterations=1)
    seen, _n = ndimage.label(own & room & (along > -0.2))
    own = (seen == np.argmax(np.bincount(seen[seen > 0]))) if seen.any() else own & False
    # 袖や囲みの縁との境は、手の縁と数えない
    depth = ndimage.distance_transform_edt(own | ~room | (along < -0.1))
    band = own & (along > 0.1)
    steps = [np.median((light - under)[band & (depth > d) & (depth <= d + 1)]) if (band & (depth > d) & (depth <= d + 1)).any() else 0.0 for d in range(2 * reach)]
    top = int(np.argmax(steps[:reach]))
    low = top + int(np.argmin(steps[top:]))
    if steps[top] > 12 and steps[top] - steps[low] > 12:      # 明るい帯の内側に、暗い線がある
        ink = np.median(x[band & (depth > low) & (depth <= low + 1) & (light < np.percentile(light[band], 20))], 0)
        soft = ndimage.gaussian_filter(depth, 1.0) - low      # 0 が線の外の縁、2 ほどで手の面
        way = (np.clip((along + 0.1) / 0.06, 0, 1) * room)[..., None]
        rim = (np.clip(soft + 0.5, 0, 1) * np.clip(2.6 - soft, 0, 1))[..., None] * way
        x = x + (np.minimum(x, ink) - x) * 0.85 * rim
        x = np.rint(x + (g - x) * (np.clip(0.5 - soft, 0, 1) * ndimage.binary_dilation(own, iterations=2))[..., None] * way)
        own &= soft > 0
    a[at] = np.uint8(np.clip(x, 0, 255))
    # 手の外に描かれた物（小石、飾りの切れ端）は、頼んでいないので地に戻す
    skin = rgb2lab(np.uint8(np.clip(x, 0, 255)))
    tone = np.median(skin[own & rough.whole[at]], 0) if (own & rough.whole[at]).any() else np.zeros(3)
    flesh = ndimage.binary_opening(own & (skin[..., 1] > tone[1] - 7) & (skin[..., 2] > tone[2] - 7) & (light > under - 60), iterations=2)
    kept = ndimage.binary_fill_holes(ndimage.binary_dilation(flesh, iterations=max(2, round(0.035 * rough.length))))
    away = np.abs(x - g).max(2)
    parts, n = ndimage.label(room & ~kept & (away > 8) & ((along > 0.3) | ((along > 0.1) & ~rough.whole[at])))
    # 長く続く物は、後ろの建具の線など、描く模型が地をつないだ物なので残す
    long = [i + 1 for i, v in enumerate(ndimage.find_objects(parts)) if max(v[0].stop - v[0].start, v[1].stop - v[1].start) > 0.7 * rough.length]
    loud = np.setdiff1d(np.unique(parts[away > 30]), [0, *long])
    stray = ndimage.binary_dilation(np.isin(parts, loud), iterations=2) & room & ~kept
    x = np.rint(x + (g - x) * ndimage.gaussian_filter(stray.astype(np.float32), 0.7)[..., None] * ~kept[..., None])
    a[at] = np.uint8(np.clip(x, 0, 255))
    own &= kept
    hand = np.zeros(room.shape, bool)
    seen, _n = ndimage.label(ndimage.binary_opening(ndimage.binary_fill_holes(own), iterations=2))
    if seen.any():
        hand = seen == np.argmax(np.bincount(seen[seen > 0]))
    whole = np.zeros(a.shape[:2], bool)
    whole[at] = hand
    # 縁の外側が地より明るく、すぐ内側に暗い線がある所の割合。戻しきれなかった縁取り
    light = ndimage.gaussian_filter(x @ (0.3, 0.59, 0.11), 0.5)
    edge = hand & (ndimage.distance_transform_edt(hand | ~room | (along < 0.1)) <= 2)
    near = ndimage.minimum_filter(np.where(hand, light, 255.0), size=2 * reach + 1)
    rim = float((edge & (light > under + 12) & (light - near > 25)).sum() / max(1, edge.sum()))
    return whole, Image.fromarray(a), round(rim, 2)


GAPS = ((1.20, 1.32, 1.44), (-0.285, -0.065, 0.185))      # 指の間を確かめる所。指の途中を横に切る 3 本と、その上の指の間の位置（人差し指の側が +）


def follows(image, put, length: float, whole) -> dict:
    """描いた手が、下描きの形に沿っているか。cover は下描きの手の中の肌の割合、gaps は横に切った 3 本ごとの、見つかった指の間の線の数（3 が正しい）、
    lines は 4 本の指の幅の中に見える線の数の最大。曲げた手や下ろした手は、見た目の点と指の数えでは測れないので、形の分かっている所を直に見る"""
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab
    p = put(np.array([[0.0, 0.6]]))[0]
    r = int(1.8 * length)
    y0, x0 = max(0, int(p[1]) - r), max(0, int(p[0]) - r)
    at = (slice(y0, int(p[1]) + r), slice(x0, int(p[0]) + r))
    lab, inner = rgb2lab(np.asarray(image.convert("RGB"))[at]), ndimage.binary_erosion(whole[at], iterations=max(1, round(0.05 * length)))
    skin = np.median(lab[inner], 0)
    like = np.linalg.norm((lab - skin) * (0.35, 1, 1), axis=2) < 16
    light = ndimage.gaussian_filter(lab[..., 0], 0.012 * length)
    seen, extra = [], 0
    for y in GAPS[0]:
        xs = np.linspace(-0.46, 0.37, 120)
        q = put(np.stack([xs, y + 0.12 * xs], 1)) - (x0, y0)
        row = ndimage.map_coordinates(light, [q[:, 1], q[:, 0]], order=1)
        fall = ndimage.percentile_filter(row, 80, 41) - row
        peaks = [i for i in range(3, 117) if fall[i] > 5 and fall[i] == fall[i - 3:i + 4].max()]
        peaks = [i for n, i in enumerate(peaks) if n == 0 or i - peaks[n - 1] > 5]
        mid = [xs[i] for i in peaks if -0.42 < xs[i] < 0.32]
        seen.append(sum(any(abs(x - g) < 0.09 for x in mid) for g in GAPS[1]))
        extra = max(extra, len(mid))
    return {"cover": round(float(like[inner].mean()), 2), "gaps": seen, "lines": extra}


def colors(image, mine):
    """その絵の手の、明るい所・影・線の色"""
    import numpy as np
    a = np.asarray(image.convert("RGB"), np.float32)[mine]
    y = a @ (0.3, 0.59, 0.11)
    lo, mid, hi = np.percentile(y, (4, 30, 75))
    light, dark = np.median(a[y >= np.percentile(y, 50)], 0), a[y <= lo].mean(0)
    shade = np.median(a[(y > (lo + mid) / 2) & (y <= mid)], 0) if hi - lo > 12 else light * 0.88
    if (light - dark) @ (0.3, 0.59, 0.11) < 60:      # 線の無い塊では、線の色が肌と同じになる。指の間が見えるだけ暗くする
        dark = light * (0.6, 0.5, 0.5)
    # 影は、明るい所より少しだけ暗くする。崩れた手の影は濃すぎる物がある
    return light, light + np.clip(shade - light, -45, -12), dark


def cuff(image, mine, arm, length: float, cloth):
    """肌が袖口から出る所の真ん中と、そこの半分の幅と、そこから手にかけて続く肌の画素。arm は肘から手首への向き、cloth は服の画素"""
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab
    ys, xs = np.nonzero(mine)
    r = int(1.6 * length)
    at = (slice(max(0, ys.min() - r), ys.max() + r), slice(max(0, xs.min() - r), xs.max() + r))
    lab, own = rgb2lab(np.asarray(image.convert("RGB"))[at]), mine[at]
    skin = np.median(lab[own & (lab[..., 0] >= np.percentile(lab[..., 0][own], 40))], 0)
    near = np.linalg.norm((ndimage.gaussian_filter(lab, (0.6, 0.6, 0)) - skin) * (0.6, 1, 1), axis=2) < 11
    near &= own | ~cloth[at]
    part, _n = ndimage.label(ndimage.binary_opening(near, iterations=2))
    size = np.bincount(part[own], minlength=part.max() + 1)
    size[0] = 0
    out = np.zeros_like(mine)
    if not size.any():
        return None, 0.0, out
    one = (part == size.argmax()) & (ndimage.distance_transform_edt(~own) < 1.5 * length)     # 手から遠い肌（脚など）は入れない
    out[at] = one
    yy, xx = np.nonzero(out)
    along = xx * arm[0] + yy * arm[1]
    rim = along < np.percentile(along, 1) + 0.2 * length
    side = np.percentile(xx[rim] * -arm[1] + yy[rim] * arm[0], (2, 50, 98))
    mid = along[rim].mean() - 0.1 * length
    at = (side[0] + side[2]) / 2
    return np.array([mid * arm[0] - at * arm[1], mid * arm[1] + at * arm[0]]), (side[2] - side[0]) / 2, out


def ground(image, hole, avoid, reach: float):
    """hole の中を、周りの地（avoid を除く）の色と細かい模様で埋めた RGB の配列"""
    import numpy as np
    from scipy import ndimage
    a = np.asarray(image.convert("RGB"), np.float32)
    ys, xs = np.nonzero(hole)
    m = int(3 * reach)
    at = (slice(max(0, ys.min() - m), ys.max() + m), slice(max(0, xs.min() - m), xs.max() + m))
    b, h, good = a[at], hole[at], (~(hole | avoid)[at]).astype(np.float32)
    fill, have = np.zeros_like(b), np.zeros(h.shape, np.float32)
    for s in (3, 7, 16, 40):       # 近い地を先に使い、届かない所だけ遠い地で埋める
        w = ndimage.gaussian_filter(good, s)
        now = np.stack([ndimage.gaussian_filter(b[..., c] * good, s) for c in range(3)], 2) / np.maximum(w, 1e-6)[..., None]
        k = np.clip(w / 0.08, 0, 1) * (1 - have)
        fill, have = fill + now * k[..., None], have + k
    fill = np.where((have > 1e-3)[..., None], fill / np.maximum(have, 1e-3)[..., None], b)
    fine = b - np.stack([ndimage.gaussian_filter(b[..., c], 2) for c in range(3)], 2)
    ok = ndimage.binary_erosion(good > 0, iterations=4)
    best = (-1.0, 0, 0)
    for d in range(1, 9):      # 布目や紙の目は、重ならない近くの地から写す
        for v in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            dy, dx = (int(q * d * 0.5 * reach) for q in v)
            rate = np.roll(ok, (dy, dx), (0, 1))[h].mean()
            if rate > best[0] + 0.02:
                best = (rate, dy, dx)
    moved = np.roll(fine * ok[..., None], best[1:], (0, 1))
    fill = fill + np.where((np.abs(moved).max(2) < 5)[..., None], moved, 0)
    out = a.copy()
    out[at] = b + (fill - b) * (np.clip(ndimage.gaussian_filter(h.astype(np.float32), 1.0) * 2, 0, 1) * h)[..., None]
    return out


def join(image, whole, line, arm, along, across_of, pen: float):
    """手首の幅と向きを、元の絵の腕から下描きの手へなだらかにつないだ (手, 線)。つなぎ目が段になると、描く模型がそこに飾りや物を描く"""
    import numpy as np
    from scipy import ndimage
    def ends(mask, at):
        v = across_of[mask & (np.abs(along - at) < 0.03)]
        return (np.percentile(v, 1), np.percentile(v, 99)) if v.size > 5 else None
    top, low = ends(arm, 0.14), ends(whole > 0.5, 0.55)
    if top is None or low is None:
        return whole, line
    # 肌の画素は輪郭の線の内側で止まるので、元の腕の線の真ん中まで広げる
    light = np.asarray(image.convert("L"), np.float32)
    row, reach = np.abs(along - 0.14) < 0.03, max(3, round(2.5 * pen))

    def out(edge, side):
        far = (across_of - edge) * side
        steps = [light[row & (far >= d) & (far < d + 1)] for d in range(reach)]
        steps = [v.mean() if v.size else 255.0 for v in steps]
        return edge + side * (int(np.argmin(steps)) + 0.5 + pen / 2)
    top = out(top[0], -1), out(top[1], 1)
    t = np.clip((along - 0.12) / 0.45, 0, 1)
    ease = t * t * (3 - 2 * t)
    left, right = (top[i] + (low[i] - top[i]) * ease for i in (0, 1))
    zone = (along >= 0.05) & (along < 0.55)
    inside = np.clip(np.minimum(across_of - left, right - across_of) + 0.5, 0, 1)
    whole = np.where(zone, np.where(along < 0.4, inside, np.maximum(inside, whole)), whole)
    rim = (whole > 0.5) & (ndimage.distance_transform_edt(whole > 0.5) <= pen)
    return whole, np.where(zone, np.where(rim, 1.0, np.where(along < 0.45, 0.0, line * (ndimage.distance_transform_edt(whole > 0.5) <= pen))), line)


def lay(big, mine, arm, length: float, thumb: int, cloth, tail=None):
    """広げた絵の古い手を周りの地で埋め、下描きの手を置いた物。
    mine は古い手、arm は肘から手首への向き、thumb は親指の側、cloth は服の種類ごとの番号（0 は服でない所。読めなければ None）、tail は手から外れた指の切れ端。置けなければ None"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    kinds = np.zeros(mine.shape, np.uint8) if cloth is None else np.asarray(cloth)
    start, half, skin = cuff(big, mine, arm, length, kinds > 0)
    if start is None:
        return None
    way = np.asarray(arm, float) + (0, 0.35)      # 力を抜いた手は、腕の向きより少し下へ垂れる
    way /= np.linalg.norm(way) or 1.0
    put = place(start + 0.22 * length * way, way, length, thumb)
    whole, line, shade = draw(big.size, put, length, float(np.clip(half / length, 0.2, 0.42)))
    light, dim, dark = colors(big, mine)
    yy, xx = np.mgrid[0:mine.shape[0], 0:mine.shape[1]]
    along = ((xx - start[0]) * arm[0] + (yy - start[1]) * arm[1]) / length
    # 触らない服は、手の出ている袖だけ。手の後ろのスカートなどは、手が覆ってよい
    across = np.abs((xx - start[0]) * arm[1] - (yy - start[1]) * arm[0]) / length
    here = kinds[(along > -0.5) & (along < 0) & (across < 0.3)]
    cloth = np.isin(kinds, [v for v in np.unique(here) if v and (here == v).mean() > 0.2])
    whole, line = join(big, whole, line, mine | skin, along, across_of=(xx - start[0]) * -arm[1] + (yy - start[1]) * arm[0], pen=max(1.0, LINE * length))
    hand = mine | skin if tail is None else mine | skin | tail
    # 袖と肌の間の線は、手の線として消す（残すと、袖口から古い手の輪郭が伸びて見える）
    near = ndimage.binary_dilation(hand, iterations=max(1, round(0.07 * length)))
    sleeve = (cloth & ~near & (along < 0.6)) | (along < 0.12)      # 袖口と、そこから出る肌の初めは、元の絵のまま
    old = ndimage.binary_dilation(hand, iterations=max(2, round(0.1 * length))) & ~sleeve
    a = ground(big, old, sleeve | hand, length)
    a = np.where((whole > 0.5)[..., None] & (along < 0.3)[..., None], np.asarray(big.convert("RGB"), np.float32), a)      # 手首は、元の肌から下描きへなだらかに移す
    ink = light + (dim - light) * ndimage.gaussian_filter(shade, 0.05 * length)[..., None]
    ink = ink + (dark - ink) * line[..., None]
    k = whole * np.clip((along - 0.1) / 0.12, 0, 1) * (1 - ndimage.gaussian_filter(sleeve.astype(np.float32), 0.7))
    done = np.uint8(np.clip(np.rint(a + (ink - a) * k[..., None]), 0, 255))
    return Rough(Image.fromarray(done), k > 0.5, old, ndimage.gaussian_filter(sleeve.astype(np.float32), 0.7), put, length, np.uint8(np.clip(np.rint(a), 0, 255)))
