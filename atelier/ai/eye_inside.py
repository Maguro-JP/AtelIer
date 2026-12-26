"""確かめた目（eye_judge.EyeBox）の、瞳の中だけを扱う。塗ってよい画素を模型の読んだまぶたと瞳の幅で切り、瞳の光と白目を分ける。

色の塊（eye_finder.iris_weight）は、写実の目では、下まぶたの影・目尻・白目まで広がった。そのまま使うと、白目を「もうある光」と読み、
光の無い目を合格にした（B-717 で 12 枚）。まぶたと瞳の読みの無い囲み（ただの 4 つの数）は、切らずに前の形のまま扱う。"""
from __future__ import annotations

SIDE = 1.75     # 瞳の横の広がり: 模型の瞳の半径に対する倍率。アニメの瞳は模型の読みより大きい（本物の絵で 1.5 倍まで）。目尻は 2.1 倍の所
LID = 1.15      # まぶたの輪郭を、瞳の真ん中から広げる倍率。まつ毛の線と読みのずれの分
BELOW = 2.4     # 瞳の下の広がり: 瞳の半径に対する倍率。アニメの縦に長い瞳は、模型の下まぶたの線より下へはみ出す
SHADE = 0.6     # まぶたの線より下で、頬の肌のこの割合より暗い画素は瞳とみる
TINT = 0.045    # まぶたの線より下で、色の向き（3 色の割合）が頬の肌からこれだけ離れた画素は瞳とみる。下まぶたの影は、暗くても肌の色の向き
RIM = 40        # 光とみる明るさの差: 周りの瞳の暗い画素より、これだけ白い所
SPARK_WIDE = 0.95   # もうある光を探す広さ: 模型の瞳の半径に対する倍率。1 より広げると、瞳の隣の白目の切れ端を光と数えた
SPARK_BOX = 0.42    # まぶたと瞳の読みの無い囲みで、もうある光を探す広さ: 囲みの幅に対する割合
LASH_WIDE = 1.2     # 上のまつ毛が付いているとみる、塊の一番広い所の横の長さの、下の半分に対する倍率
LASH_ROWS = 0.22    # まぶたの読みの無い目の塊で、上のまつ毛とみる高さの割合
SPARK_IN = 0.75    # 光とみる、瞳の塊を包む形の中に入る画素の割合
SPARK_CUT = 0.5    # 同じ割合の、まぶたと瞳の読みの無い囲み。色の塊は瞳の縁の光を落とすので、広く認める
SPARK_MOST = 0.3    # 光とみる大きさの上限: 瞳の円の面積に対する割合
SPARK_RIM = 0.8     # 光とみる、暗い画素に囲まれた縁の割合


def _middle(box):
    return (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0


def allowed(image, box, weight):
    """囲みの中の座標で、瞳があってよい所の型。weight は瞳の画素の重み（頬の肌の色を、その外から取る）"""
    import numpy as np
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = (int(v) for v in box)
    cx, cy = _middle(box)
    fine = 4   # 小さな目（瞳の幅 5 画素ほど）でも輪郭の丸めで欠けないように、細かい升で塗ってから戻す
    shape = Image.new("L", ((x1 - x0) * fine, (y1 - y0) * fine))
    ImageDraw.Draw(shape).polygon([((cx + (x - cx) * LID - x0) * fine, (cy + (y - cy) * LID - y0) * fine) for x, y in box.lids], fill=255)
    inside = np.asarray(shape.resize((x1 - x0, y1 - y0), Image.BOX)) >= 128
    yy, xx = np.mgrid[y0:y1, x0:x1] + 0.5
    # まぶたの線の下へはみ出す瞳（アニメの縦に長い目）。上のまぶたの肌には広げない
    below = ~inside & (yy > cy) & (np.hypot((xx - cx) / SIDE, (yy - cy) / BELOW) <= box.ring)
    part = np.asarray(image.crop((x0, y0, x1, y1)).convert("RGB"), np.float32) + 1.0
    cheek = (yy > cy + 0.25 * (y1 - y0)) & (weight < 0.05)
    if cheek.any():
        lum, share = part.mean(2), part / part.sum(2, keepdims=True)
        skin = lum[cheek] >= np.median(lum[cheek])
        below &= (lum < SHADE * np.median(lum[cheek][skin])) | (np.linalg.norm(share - np.median(share[cheek][skin], 0), axis=2) > TINT)
    return inside | below


def narrowed(box, weight):
    """瞳の画素の重みを、瞳の幅だけに切る（左右の白目と目尻を落とす）。読みの無い囲みは切らない"""
    import numpy as np
    ring = getattr(box, "ring", None)
    if ring is None:
        return weight
    return weight * (np.abs(np.arange(box[0], box[2]) + 0.5 - _middle(box)[0]) <= max(SIDE * ring, 2.0))


def trimmed(image, box, weight):
    """瞳の画素の重み（囲みの中の座標）を、瞳があってよい所だけに切る。瞳の真ん中に重みが無ければ None（目と合っていない塊）。
    まぶたの読みの無い囲みは切らない"""
    import numpy as np
    if weight is None or getattr(box, "ring", None) is None:
        return weight
    weight = narrowed(box, weight) * allowed(image, box, weight)
    ys, xs = np.nonzero(weight > 0.5)
    if not len(xs):
        return None
    cx, cy = _middle(box)
    off = np.hypot(xs.mean() + 0.5 + box[0] - cx, ys.mean() + 0.5 + box[1] - cy)
    return weight if off <= SIDE * max(box.ring, 1.5) else None


def middle_of(blob, box):
    """光の点を置く狙いに使う、瞳の真ん中寄りの塊。塊の枠で狙うと、目尻まで広がった塊で、点が白目の際に寄った"""
    import numpy as np
    cx, cy = _middle(box)
    yy, xx = np.mgrid[box[1]:box[3], box[0]:box[2]] + 0.5
    core = blob & (np.hypot(xx - cx, yy - cy) <= max(1.2 * box.ring, 2.0))
    return core if core.sum() >= 6 else blob


def under_lash(blob):
    """まぶたの読みの無い目の塊から、上のまつ毛を外した、瞳の塊。まつ毛は瞳より横に長く、上にだけあるので、下の半分にある列だけを残し、
    上の LASH_ROWS を外す（塊のままだと、点がまつ毛の線に乗った）"""
    import numpy as np
    ys, _xs = np.nonzero(blob)
    top, tall = ys.min(), np.ptp(ys) + 1
    wide = blob[top:top + tall].sum(1)
    if wide.max() < LASH_WIDE * np.median(wide[tall // 2:max(tall // 2 + 1, int(0.9 * tall))]):
        return blob   # 下の半分も広い塊に、まつ毛は付いていない（丸い瞳の上を外すと、点が瞳の下側へ寄る）
    low = blob.copy()
    low[:top + int(round(LASH_ROWS * tall))] = False
    low &= low[top + int(round(0.55 * tall)):].any(0)[None]
    return low if low.sum() >= 6 else blob


def radius(box) -> float:
    """瞳の半径の見込み。まぶたと瞳の読みの無い囲みは、囲みの幅（両目の離れの 0.6 倍）から決める"""
    ring = getattr(box, "ring", None)
    return SPARK_WIDE * ring if ring else SPARK_BOX * (box[2] - box[0])


def _hull(m):
    """型を包む一番小さい凸の形（穴と、縁の切れ込みを埋める）"""
    import numpy as np
    from PIL import Image, ImageDraw
    ys, xs = np.nonzero(m)
    if len(xs) < 3 or xs.min() == xs.max() or ys.min() == ys.max():
        return m
    points = sorted({(int(x), int(y)) for y in np.unique(ys) for x in (xs[ys == y].min(), xs[ys == y].max())})

    def half(order):
        out = []
        for q in order:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (q[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(q)
        return out[:-1]
    ring = half(points) + half(points[::-1])
    shape = Image.new("L", (m.shape[1], m.shape[0]))
    if len(ring) > 2:
        ImageDraw.Draw(shape).polygon(ring, fill=1, outline=1)
    return np.asarray(shape, bool) | m


def spark(white, blob, box, light: float) -> int:
    """瞳の中の、もうある光の白さ。無ければ 0。white は絵全体の白さ、blob は瞳の塊（囲みの中の座標）、light は光とみる白さ。
    光は、瞳の塊を包む形の中にあり、瞳より小さく、周りを瞳の暗い画素に囲まれた白い塊。白目は瞳の外へ続くか、片側しか瞳に触れない"""
    import numpy as np
    from scipy import ndimage
    part = white[box[1]:box[3], box[0]:box[2]]
    lab, n = ndimage.label(part >= light, structure=np.ones((3, 3)))
    if not n or not blob.any():
        return 0
    cx, cy = _middle(box)
    r = max(radius(box), 2.0)
    yy, xx = np.mgrid[box[1]:box[3], box[0]:box[2]] + 0.5
    room = _hull(blob & (np.hypot(xx - cx, yy - cy) <= r * 1.5)) & (np.hypot(xx - cx, yy - cy) <= r)
    best, part_in = 0, SPARK_IN if getattr(box, "ring", None) else SPARK_CUT
    for k in range(1, n + 1):
        m = lab == k
        if (m & room).sum() < part_in * m.sum() or m.sum() > SPARK_MOST * np.pi * r * r:
            continue
        rim = ndimage.binary_dilation(m, structure=np.ones((3, 3))) & ~m
        soft = ndimage.binary_dilation(rim | m, structure=np.ones((3, 3))) & ~m   # 光の縁のぼけの分、もう 1 画素外まで見る
        dark = ndimage.binary_dilation((part <= light - RIM) & soft, structure=np.ones((3, 3)))
        if dark[rim].mean() >= SPARK_RIM:
            best = max(best, int(part[m].max()))
    return best


def dull(white, blob, box, light: float) -> int:
    """光の無い瞳の、一番明るい白さ（白目と読めた画素は数えない）"""
    part = white[box[1]:box[3], box[0]:box[2]][blob]
    part = part[part < light]
    return int(part.max()) if part.size else 0
