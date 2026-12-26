"""手・足・顔の形が、手本のままかを場所ごとに測り、下塗りで崩れた縁を計算だけで塗り直す。

前は囲みの中の色の差を、囲み全体の明暗の幅で割っていた。紺の袖や赤いマフラーが囲みに入ると幅が 200 を超え、壁とあまり色の違わない肌の
指が 1 本消えても「同じ形」になった（B-780）。ここでは、指の太さほどの広さごとに、手本の縁（肌とすぐ外の境、指の間）が絵にも同じ向き・
同じ強さであるかを見る。縁の強さは手本のその場所の縁と比べるので、囲みの中のほかの物の色に左右されない。
肌の中の陰の境は、平らな塗りでは薄くなってよいので、甘く見る。手・足・顔から離れた所の模様は数えない。
"""
from __future__ import annotations

LOOK = 0.018            # 見比べる広さ（囲みの短い辺に対する割合。指の太さの半分ほど。私の推測）
FLAT = 40.0             # 手本も絵も、色の揺れ（分散）がこれより小さい所は平らで、縁は無いとみる（私の推測）
EDGE_LEAST = 0.715       # 肌とすぐ外の境で、同じ縁とみる近さの下限。手の形を 6 通りに変えた 20 本ずつは、指を 1〜2 画素
                        # 太らせただけの 1 本が 0.710、ほかは 0.61 まで、
                        # 正しく塗れた本物の下塗りの手は 0.720 から（私の推測）
INNER_LEAST = 0.42      # 肌の中で、同じ形とみる近さの下限。陰をまとめた正しい下塗りの手のひらは 0.48 から、
                        # 指の間を埋めた手は 0.34 まで（私の推測）
ROUND = 0.07            # 手・足・顔の肌からこの割合（囲みの短い辺）までを、すぐ外とみる。増えた指はこの中か、増えた肌の周りに出る（私の推測）
KIN = 20.0              # 部位の色の仲間とみる色の差（明るさを 0.6 倍にした Lab。私の推測）
PAINT_EDGE = 0.90       # 塗り直しで目指す、すぐ外との境の近さ。判定の境（EDGE_LEAST）より高くし、後の工程で陰が載っても割らない（私の推測）
PAINT_INNER = 0.54      # 塗り直しで目指す、肌の中の近さ（私の推測）
SPLITS = (24, 10, 4)    # 縁を塗り直すときの、面の分け方の細かさ。粗い方から試す（私の推測）


def _crop(image, box):
    import numpy as np
    w, h = image.size
    x0, y0, x1, y1 = max(0, int(box[0])), max(0, int(box[1])), min(w, int(box[2]) + 1), min(h, int(box[3]) + 1)
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None, None
    return np.asarray(image.convert("RGB").crop((x0, y0, x1, y1)), np.float32), (x0, y0, x1, y1)


def _alike(a, b, reach):
    """場所ごとの、2 枚の縁の似方（1 = 同じ、0 = どちらかにしか縁が無い、負 = 逆向きの縁）"""
    from scipy import ndimage

    def soft(v, s):
        return ndimage.gaussian_filter(v, (s, s, 0))
    a, b = soft(a, 0.8), soft(b, 0.8)
    ma, mb = soft(a, reach), soft(b, reach)
    one, two = (soft(a * a, reach) - ma ** 2).sum(2), (soft(b * b, reach) - mb ** 2).sum(2)
    both = (soft(a * b, reach) - ma * mb).sum(2)
    return ndimage.uniform_filter((2 * both + FLAT) / (one + two + FLAT), 3)


def _lab(a):
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab
    return rgb2lab(ndimage.gaussian_filter(a, (0.8, 0.8, 0)) / 255.0).astype(np.float32) * np.array([0.6, 1.0, 1.0], np.float32)


def slack(a, b, edge=EDGE_LEAST, inner=INNER_LEAST):
    """場所ごとの、形の余り。0 より小さい所が、手本 a と絵 b（同じ囲みを切り出した配列）で形の違う所。数えない所は 9。
    部位の色は、囲みの真ん中に多い色から取る（手の形を決めて当てはめない）"""
    import numpy as np
    from scipy import ndimage
    from scipy.cluster.vq import kmeans2
    h, w = a.shape[:2]
    side = min(h, w)
    reach = max(1.5, side * LOOK)
    near = _alike(a, b, reach)
    one, two = _lab(a), _lab(b)
    yy, xx = np.mgrid[:h, :w]
    away = np.hypot((xx - w / 2) / w, (yy - h / 2) / h)
    step = max(1, int(np.sqrt(h * w / 12000)))
    colors, at = one[::step, ::step].reshape(-1, 3), away[::step, ::step].ravel()
    n = min(14, len(np.unique(colors.round(2), axis=0)))
    if n < 2:
        return np.full((h, w), 9.0, np.float32)
    middle, which = kmeans2(colors, n, seed=0, minit="++")
    inside = np.bincount(which[at < 0.22], minlength=n) / max(1, int((at < 0.22).sum()))
    ring = np.bincount(which[at > 0.42], minlength=n) / max(1, int((at > 0.42).sum()))
    from_main = np.sqrt(((middle - middle[inside.argmax()]) ** 2).sum(1))

    def far(lab):
        return np.stack([np.sqrt(((lab - m) ** 2).sum(-1)) for m in middle], axis=-1)
    d1, d2 = far(one), far(two)
    kin = inside >= 0.05
    count = ndimage.binary_dilation((d1[..., kin].min(-1) < KIN) | (d2[..., kin].min(-1) < KIN), iterations=2)
    own = (inside >= 0.03) & (inside > 3 * ring) & (from_main < 16)   # 真ん中に多く、囲みの縁に少ない色だけを、肌と決める
    s1, s2 = own[d1.argmin(-1)], own[d2.argmin(-1)]
    body = ndimage.binary_opening(s1 | s2)
    marks, _n = ndimage.label(body)
    ids = np.unique(marks[away < 0.22])
    body = np.isin(marks, ids[ids > 0])
    if body.any():
        count &= ndimage.distance_transform_edt(~body) <= max(3.0, ROUND * side)
    count &= (np.abs(xx - w / 2) / w) ** 4 + (np.abs(yy - h / 2) / h) ** 4 < 0.5 ** 4 * 1.3   # 囲みの四隅は部位ではない
    skin = ndimage.binary_erosion(ndimage.binary_opening(s1 & s2), iterations=max(1, round(reach * 0.7)))
    return np.where(count, near - np.where(skin, inner, edge), 9.0).astype(np.float32)


def least(reference, image, box):
    """囲みの中の形の余りの一番小さい値。0 以上なら同じ形。比べられない囲みは None"""
    a, at = _crop(reference, box)
    if a is None:
        return None
    b, _at = _crop(image, box)
    return float(slack(a, b).min())


def _repaint(a, level):
    """手本 a（切り出した配列）を、細かい面に分けて 1 面 1 色で塗った物"""
    import numpy as np
    from scipy import ndimage
    from skimage.segmentation import felzenszwalb
    parts = felzenszwalb(a.astype(np.uint8), scale=level, sigma=0.3, min_size=3)
    n = np.arange(int(parts.max()) + 1)
    color = np.stack([ndimage.mean(a[..., c], parts, n) for c in range(3)], axis=1)
    return color[parts].round().astype(np.float32)


def hold(paint, reference, boxes, stop=lambda: None):
    """平らに塗った絵 paint の、手・足・顔の囲み boxes を手本と見比べ、縁が欠けた・埋まった・にじんだ所だけを、縁を守る細かい面で塗り直す。
    手本の画素は写さず、面ごとに 1 色で塗る。模型は呼ばない。返すのは（絵, 塗り直した画素の数, まだ形の違う囲み）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    if reference is None or paint.size != reference.size:
        return paint, 0, []
    out, touched, left = np.asarray(paint.convert("RGB")).copy(), 0, []
    for box in boxes:
        a, at = _crop(reference, box)
        if a is None:
            continue
        x0, y0, x1, y1 = at
        room = max(2, round(min(a.shape[:2]) * LOOK * 2))   # 見比べる広さの分だけ、違う所の周りまで塗る
        view = out[y0:y1, x0:x1]
        before = view.copy()
        todo = np.zeros(a.shape[:2], bool)
        for level in SPLITS:
            stop()
            weak = slack(a, view.astype(np.float32), PAINT_EDGE, PAINT_INNER) < 0
            if not weak.any():
                break
            todo |= ndimage.binary_dilation(weak, iterations=room)
            view[todo] = _repaint(a, level)[todo].astype(np.uint8)
        touched += int((view != before).any(axis=2).sum())
        if slack(a, view.astype(np.float32)).min() < 0:
            left.append(tuple(box))
    return (Image.fromarray(out) if touched else paint), touched, left
