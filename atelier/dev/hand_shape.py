"""手の形の囲み。手を描き直すとき、四角や丸の囲みでは、持っている物の絵柄と袖まで描き変わったので、手そのものと、指が動く分の周りだけを囲む。"""
from __future__ import annotations

FINGERS = ((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15, 16), (17, 18, 19, 20))
PALM = (0, 1, 5, 9, 13, 17)
FAR = 26.0        # 手の色とみる、手のひらの色からの Lab の隔たり（明るさは半分で数える。影の指は暗い）。私の推測
ROOM = 0.3        # 指が動く分として足す周り（手首から中指の付け根までの長さに対する割合）。私の推測
CUFF = 0.12       # 手首から腕の側へ、囲みに入れてよい長さ（同じ割合）
WRIST = 0.45      # 手首の縁から手の側へ、強さを 0 からなだらかに上げる長さ（同じ割合）。私の推測


def _lab(rgb):
    from skimage.color import rgb2lab
    return rgb2lab(rgb)


def hand(image, points, labels=None):
    """手の画素（真偽の配列、image と同じ大きさ）と、囲みに入れてはいけない画素（袖・服・髪・顔と、手首より腕の側）。
    points は手の関節 21 点（絵の座標）。labels は部位分けの番号（無ければ、手首の向きと色だけで分ける）"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    from skimage.segmentation import watershed
    w, h = image.size
    p = np.asarray(points, float)[:, :2]
    palm = float(np.linalg.norm(p[9] - p[0])) or 1.0
    lo, hi = p.min(0) - 0.8 * palm, p.max(0) + 0.8 * palm
    x0, y0, x1, y1 = max(0, int(lo[0])), max(0, int(lo[1])), min(w, int(hi[0]) + 1), min(h, int(hi[1]) + 1)
    lab = _lab(np.asarray(image.convert("RGB").crop((x0, y0, x1, y1))))
    q = p - (x0, y0)
    yy, xx = np.mgrid[0:y1 - y0, 0:x1 - x0].astype(float)

    def drawn(fn):
        m = Image.new("L", (x1 - x0, y1 - y0))
        fn(ImageDraw.Draw(m))
        return np.asarray(m) > 0
    inner = q[list(PALM)] + (q[list(PALM)].mean(0) - q[list(PALM)]) * 0.35   # 手のひらの真ん中寄り。袖口や背景に乗らない
    core = drawn(lambda d: d.polygon([tuple(v) for v in inner], fill=255))
    if not core.any():
        core[tuple(np.clip(np.rint(q[9][::-1]).astype(int), 0, np.array(core.shape) - 1))] = True
    # 手首（0）から腕の側。向きは、手のひらの真ん中から手首へ
    way = q[0] - q[[5, 9, 13, 17]].mean(0)
    way /= np.linalg.norm(way) or 1.0
    past = (xx - q[0][0]) * way[0] + (yy - q[0][1]) * way[1]
    arm = past > CUFF * palm
    part = np.zeros(arm.shape, bool) if labels is None else ~np.isin(np.asarray(labels)[y0:y1, x0:x1], (0, 14, 15))
    skin = np.median(lab[core], axis=0)
    away = np.linalg.norm((lab - skin) * (0.5, 1, 1), axis=2)
    near = ndimage.gaussian_filter(away, 1.0) < FAR
    bones = drawn(lambda d: [d.line([tuple(q[k]) for k in f], fill=255, width=max(1, round(palm * 0.05))) for f in FINGERS]) & near
    # 袖の縁の部位分けは手に数画素かぶるので、手の種に近い所は袖としない
    part &= ~ndimage.binary_dilation(core | bones, iterations=max(1, round(palm * 0.05)))
    edge = ndimage.gaussian_gradient_magnitude(lab[..., 0], 1.0) + ndimage.gaussian_gradient_magnitude(lab[..., 1], 1.0) + ndimage.gaussian_gradient_magnitude(lab[..., 2], 1.0)
    rim = np.zeros(arm.shape, bool)
    rim[[0, -1]] = rim[:, [0, -1]] = True
    reach = ndimage.distance_transform_edt(~(core | bones)) > 0.45 * palm    # 骨から遠い所は手ではない
    seeds = np.where(core | bones, 1, 0)
    seeds[(rim | reach | arm | part) & (seeds == 0)] = 2
    seeds[arm] = 2
    mine = watershed(edge, seeds) == 1
    out, bar = np.zeros((h, w), bool), np.zeros((h, w), bool)
    out[y0:y1, x0:x1], bar[y0:y1, x0:x1] = mine, (arm | part) & ~mine
    return out, bar


def soft_mask(image, points, labels=None, things=(), room: float = ROOM):
    """手と、指が動く分の周りの濃さ（0〜1 の配列）。袖と、手が触れている物（things の枠）の中では、手の画素から外へ広げない。
    縁はなだらかに 0 へ落とす"""
    import numpy as np
    from scipy import ndimage
    p = np.asarray(points, float)[:, :2]
    palm = float(np.linalg.norm(p[9] - p[0])) or 1.0
    mine, bar = hand(image, points, labels)
    bar = bar.copy()
    for x0, y0, x1, y1 in things:
        bar[max(0, int(y0)):int(y1) + 1, max(0, int(x0)):int(x1) + 1] = True
    bar &= ~mine
    grown = ndimage.binary_dilation(mine, iterations=max(2, round(room * palm))) & ~bar
    soft = max(1.5, 0.06 * palm)
    a = np.clip(ndimage.distance_transform_edt(grown) / (2 * soft), 0, 1)
    way = p[0] - p[[5, 9, 13, 17]].mean(0)
    way /= np.linalg.norm(way) or 1.0
    yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]]
    inside = CUFF * palm - ((xx - p[0][0]) * way[0] + (yy - p[0][1]) * way[1])
    return (a * np.clip(inside / (WRIST * palm), 0, 1)).astype(np.float32)
