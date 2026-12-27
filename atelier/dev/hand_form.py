"""力を抜いて下ろした手の形。甲の側から見た 4 本の指と親指を、曲線で描く。

模型の描いた手は、同じ下描きから描かせても、指が付いたり短くなったりした。形は決まった曲線で持ち、手首は袖口の両端から曲線でつなぐので、
どの絵でも指の数・長さ・つながりが崩れない。"""
from __future__ import annotations

from dataclasses import dataclass
from functools import partial

# 手首が原点、下（指先の側）が +y、親指の側が +x。長さは、手首から中指の付け根までが 1
# 指ごとの、付け根・第 2 関節・第 1 関節・先と、その太さ（半径）。人差し指から小指
FINGERS = (
    (((0.25, 0.86), (0.335, 1.24), (0.32, 1.47), (0.265, 1.67)), (0.135, 0.126, 0.110, 0.080)),
    (((0.04, 0.90), (0.10, 1.36), (0.09, 1.63), (0.045, 1.85)), (0.138, 0.130, 0.114, 0.080)),
    (((-0.17, 0.88), (-0.145, 1.32), (-0.15, 1.57), (-0.175, 1.77)), (0.134, 0.124, 0.108, 0.076)),
    (((-0.36, 0.78), (-0.365, 1.13), (-0.365, 1.33), (-0.36, 1.49)), (0.116, 0.106, 0.093, 0.068)),
)
THUMB = (((0.20, 0.22), (0.40, 0.50), (0.50, 0.80), (0.47, 1.05)), (0.16, 0.145, 0.118, 0.080))
# 手のひらの、小指の側と親指の側の輪郭（手首から付け根へ）
PINKY_SIDE = ((-0.37, 0.36), (-0.42, 0.52), (-0.465, 0.70), (-0.475, 0.86))
THUMB_SIDE = ((0.385, 0.29), (0.46, 0.40), (0.38, 0.70), (0.36, 0.92))
JOIN = 0.30       # 袖口から手のひらへつなぐ曲線の、両端の向きの強さ（つなぐ長さに対する割合）
FINE = 4          # 描く細かさ（画素の何分の 1 か）


@dataclass
class Form:
    """手の絵。どれも絵と同じ大きさの配列"""
    depth: object      # 輪郭からの深さ（画素。中が +）
    line: object       # 指の間と親指の線（0〜1）
    shade: object      # 陰（0〜1）
    reach: object      # 手首から指先への位置（手のひらの長さに対する割合）


def smooth(points, n: int = 12):
    """点をなめらかにつないだ曲線（Catmull-Rom）"""
    import numpy as np
    p = np.asarray(points, float)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = np.linspace(0, 1, n, endpoint=False)[:, None]
    rows = [0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(p, p[1:], p[2:], p[3:])]
    return np.vstack([*rows, p[-2:-1]])


def _put(wrist, length, x, y, p):
    import numpy as np
    p = np.asarray(p, float)
    return wrist + length * (p[..., :1] * x + p[..., 1:2] * y)


def place(wrist, way, length: float, thumb: int):
    """手の座標から絵の座標へ移す関数。way は指先の向き、length は手首から中指の付け根まで、thumb は親指の側（絵の右なら 1）"""
    import numpy as np
    y = np.asarray(way, float) / (np.linalg.norm(way) or 1.0)
    x = np.array([y[1], -y[0]])
    x *= 1 if x[0] * thumb > 0 or (x[0] == 0 and thumb > 0) else -1
    return partial(_put, np.asarray(wrist, float), length, x, y)


def _bridge(a, way, b, lean, n: int = 24):
    """点 a から way の向きに出て、点 b へ lean の向きで着く曲線"""
    import numpy as np
    far = JOIN * 2 * np.linalg.norm(b - a)
    t = np.linspace(0, 1, n)[:, None]
    u, v = way / np.linalg.norm(way) * far, lean / (np.linalg.norm(lean) or 1.0) * far
    return (2 * t ** 3 - 3 * t ** 2 + 1) * a + (t ** 3 - 2 * t ** 2 + t) * u + (3 * t ** 2 - 2 * t ** 3) * b + (t ** 3 - t ** 2) * v


def signed(mask):
    import numpy as np
    from scipy import ndimage
    return np.where(mask, ndimage.distance_transform_edt(mask) - 0.5, 0.5 - ndimage.distance_transform_edt(~mask)).astype(np.float32)


def draw(size, put, length: float, pen: float, ends=None, arm=None) -> Form:
    """手を描く。ends は袖口の両端（小指の側、親指の側）の絵の座標、arm は袖口から出る腕の向き。無ければ、手首をまっすぐ延ばす"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    pinky, thumb = (put(smooth(np.array(side, float))) for side in (PINKY_SIDE, THUMB_SIDE))
    up = put(np.zeros(2)) - put(np.array([0.0, 1.0]))
    if ends is None:
        ends, arm = (put(np.array([-0.27, -0.6])), put(np.array([0.27, -0.6]))), -up
    arm = np.asarray(arm, float) / np.linalg.norm(arm)
    low, high = (np.asarray(e, float) for e in ends)
    back = -arm * 0.35 * length      # 袖の中へ隠れる分
    ring = np.vstack([[low + back], _bridge(low, arm, pinky[0], pinky[1] - pinky[0]), pinky, thumb[::-1], _bridge(high, arm, thumb[0], thumb[1] - thumb[0])[::-1], [high + back]])
    corner = np.vstack([ring, put(np.array([[-0.9, 0.0], [0.9, 0.0], [0.9, 2.2], [-0.9, 2.2]]))])
    x0, y0 = np.floor(np.maximum(corner.min(0) - 8, 0)).astype(int)
    x1, y1 = np.ceil(np.minimum(corner.max(0) + 8, size)).astype(int)
    k = FINE
    zero = np.array([x0, y0])

    def limb(points, widths):
        m = Image.new("L", ((x1 - x0) * k, (y1 - y0) * k))
        d = ImageDraw.Draw(m)
        r = smooth([(w, 0) for w in widths], 24)[:, 0] * length * k
        for (x, y), a in zip((put(smooth(points, 24)) - zero) * k, r):
            d.ellipse((x - a, y - a, x + a, y + a), fill=255)
        return np.asarray(m) > 0

    m = Image.new("L", ((x1 - x0) * k, (y1 - y0) * k))
    ImageDraw.Draw(m).polygon([tuple(v) for v in (ring - zero) * k], fill=255)
    palm = np.asarray(m) > 0
    fingers, one = [limb(*f) for f in FINGERS], limb(*THUMB)
    whole = palm | one
    for f in fingers:
        whole = whole | f
    # 指と指の間の、線より細い隙間は、地を見せずに 1 本の線にする
    whole = ndimage.binary_fill_holes(ndimage.binary_closing(np.pad(whole, 3 * k), iterations=max(1, round(0.45 * pen * k)))[3 * k:-3 * k, 3 * k:-3 * k])
    yy, xx = np.mgrid[0:palm.shape[0], 0:palm.shape[1]]
    spot = np.stack([(xx + 0.5) / k + x0, (yy + 0.5) / k + y0], 2) - put(np.zeros(2))
    ax, ay = (put(np.array(v, float)) - put(np.zeros(2)) for v in ((1, 0), (0, 1)))
    along, across = (spot @ ay) / length ** 2, (spot @ ax) / length ** 2

    def ease(v):
        v = np.clip(v, 0, 1)
        return v * v * (3 - 2 * v)
    line, shade = np.zeros(palm.shape, np.float32), (0.55 * ease((along - 1.05) / 0.6)).astype(np.float32)
    thin = 0.8 * pen * k

    def edge(f, begin, room, side=None):
        """指 f の縁の線。付け根では細く始まり、先へ向かって太くなる"""
        far = signed(f)
        wide = thin * (0.25 + 0.75 * ease((along - begin) / room)) * (along > begin)
        if side is not None:
            wide = wide * side
        return far, np.clip(wide / 2 - np.abs(far) + 0.5, 0, 1) * (wide > 0)
    for f in reversed(fingers):        # 小指から重ね、人差し指を手前にする
        far, band = edge(f, 1.0, 0.3)
        line = np.maximum(np.where(far > 0, 0, line), band)
        cast = np.exp(-np.maximum(-far, 0) / (0.05 * length * k)) * (far <= 0) * ease((along - 1.0) / 0.35)      # 手前の指が落とす陰
        shade = np.maximum(np.where(far > 0, 0.55 * ease((along - 1.05) / 0.6), shade), 0.9 * cast)
    far, band = edge(one, 0.45, 0.3, across < 0.47)
    line = np.maximum(np.where((far > 0) & (along > 0.4), 0, line), band)
    cast = np.exp(-np.maximum(-far, 0) / (0.07 * length * k)) * (far <= 0) * ease((along - 0.35) / 0.35) * (across < 0.5)
    shade = np.maximum(np.where(far > 0, 0.35 * ease((along - 0.6) / 0.4), shade), 0.8 * cast)
    depth = signed(whole)
    calm = ease((0.75 - along) / 0.3)      # 手首と親指の付け根の継ぎ目は、角を残さない。指の股は、わずかに丸めるだけにする
    depth = ndimage.gaussian_filter(depth, 0.9 * k) * (1 - calm) + ndimage.gaussian_filter(depth, 0.05 * length * k) * calm
    out = []
    for v, empty in ((depth / k, -99.0), (line * whole, 0.0), (ndimage.gaussian_filter(shade, 0.012 * length * k) * whole, 0.0), (along, -9.0)):
        a = np.full((size[1], size[0]), empty, np.float32)
        a[y0:y1, x0:x1] = v.reshape(y1 - y0, k, x1 - x0, k).mean((1, 3))
        out.append(a)
    return Form(*out)


def joints(put):
    """手の関節 21 点（並びは hand_shape と同じ）"""
    import numpy as np
    return put(np.array([(0.0, 0.0), *THUMB[0], *(q for points, _w in FINGERS for q in points)]))
