"""開いた手の、崩れた 4 本の指を、正しい形で描き直す。親指・手のひら・手首は、元の絵の画素のまま残す。

指が足りない・地に溶けている手をそのまま模型に描き直させると、今ある指をなぞるか、縁の線が薄く途切れた。
4 本の付け根・向き・長さは、読めている人差し指と小指から決めて扇の形に置き、縁の線と塗りは、その絵の手から測った色で引く。"""
from __future__ import annotations

from dataclasses import dataclass

LONG = (1.0, 1.13, 1.06, 0.82)      # 指の長さの、人差し指に対する割合。人差し指から小指
REACH = 0.95, 1.18  # 人差し指の長さ（付け根の関節から先まで）の、手のひらの長さ（手首から中指の付け根）に対する割合の範囲
STEPS = (0.0, 0.31, 0.62, 1.0)      # 人差し指の向きから小指の向きまでの、4 本の向きの配り方
WIDE = (0.126, 0.130, 0.126, 0.112)  # 指の付け根の太さの半分（同じ割合）
WEB = 0.26        # 指の股の高さ（同じ割合）
FANNED = 20.0, 62.0      # 人差し指と小指の向きの開き（度）の範囲
FINE = 4


@dataclass
class Fan:
    image: object
    back: object       # 指の無い地（RGB の配列）
    old: object        # 古い指を消した所
    whole: object      # 新しい手の画素
    changed: object    # 描き変えてよい所
    ink: object
    points: object     # 描いた指を含む、関節 21 点


def _flesh(rgb, mine, palm: float):
    """手の画素のうち、周りの地より手のひらの色に近い所。手の画素には、指の隙間の地が入ることがある"""
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab
    lab = rgb2lab(rgb)
    skin = np.median(lab[ndimage.binary_erosion(mine, iterations=max(2, round(0.15 * palm)))], 0)
    off = (~ndimage.binary_dilation(mine, iterations=max(2, round(0.05 * palm)))).astype(float)
    share = ndimage.gaussian_filter(off, 0.25 * palm)
    ground = np.stack([ndimage.gaussian_filter(lab[..., c] * off, 0.25 * palm) for c in range(3)], 2) / np.maximum(share, 1e-3)[..., None]
    soft = np.stack([ndimage.gaussian_filter(lab[..., c], 0.8) for c in range(3)], 2)
    return mine & (np.linalg.norm(soft - skin, axis=2) < np.linalg.norm(soft - ground, axis=2))


def fingers(p, palm: float, side: float = 0.0):
    """指ごとの、付け根から先までの点と太さ（絵の座標）。side は、小指の付け根の関節から、残す手のひらの縁までの長さ（分かれば）"""
    import numpy as np
    first, last = p[8] - p[5], p[20] - p[17]
    a, b = np.arctan2(first[1], first[0]), np.arctan2(last[1], last[0])
    turn = (b - a + np.pi) % (2 * np.pi) - np.pi
    wide = np.radians(np.clip(abs(np.degrees(turn)), *FANNED)) * (1 if turn >= 0 else -1)
    row = p[17] - p[5]
    if turn * (row[0] * first[1] - row[1] * first[0]) > 0:      # 指どうしが交わる向きに読まれた
        return None
    a += (turn - wide) / 2
    up = (p[9] - p[0]) / palm
    index = float(np.clip(1.14 * np.linalg.norm(first) / palm, *REACH))      # 関節の点は、指の先より内にある
    out = []
    for n, (long, share, radius) in enumerate(zip(LONG, STEPS, WIDE)):
        root = p[5] + row * (0, 0.34, 0.68, 1)[n]
        root = root + up * palm * (0.0, 0.05, 0.03, 0.0)[n]
        if side and n == 3:      # 小指の外の縁を、残す手のひらの縁へ続ける。ずれると、そこに段が付いた
            root = root + row / np.linalg.norm(row) * float(np.clip(side - radius * palm, -0.08 * palm, 0.08 * palm))
        angle = a + wide * share
        way = np.array([np.cos(angle), np.sin(angle)])
        bend = np.array([-way[1], way[0]]) * (1 if wide > 0 else -1) * (0.5 - share)      # 先を、真ん中の指の側へわずかに曲げる
        reach = long * index * palm - 0.6 * radius * palm
        points = [root + way * reach * t + bend * palm * 0.05 * t * t for t in (0.0, 0.4, 0.75, 1.0)]
        out.append((points, [radius * palm * k for k in (1.0, 0.95, 0.84, 0.62)]))
    return out


def start(big, points, mine, sleeve=None) -> Fan | None:
    """指を描き直した絵（Fan）。置けなければ None。points は big の座標の関節、mine は手の画素、sleeve は触らない所"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    from atelier.dev import hand_cuff, hand_form, hand_ground
    p = np.asarray(points, float)[:, :2]
    palm = float(np.linalg.norm(p[9] - p[0])) or 1.0
    bones = fingers(p, palm)
    if bones is None or not mine.any():
        return None
    row = p[17] - p[5]
    walk = p[17] - 0.06 * (p[9] - p[0]) + np.outer(np.arange(0, 0.4 * palm, 0.5), row / np.linalg.norm(row))
    out = ~mine[tuple(np.clip(np.rint(walk[:, ::-1]).astype(int), 0, np.array(mine.shape) - 1).T)]
    if out.any() and out.argmax():
        bones = fingers(p, palm, 0.5 * float(out.argmax()))
    size = big.size
    ys, xs = np.nonzero(mine)
    ends = np.vstack([np.vstack([b[0] for b in bones]), [[xs.min(), ys.min()], [xs.max(), ys.max()]]])
    x0, y0 = np.floor(np.maximum(ends.min(0) - 0.5 * palm, 0)).astype(int)
    x1, y1 = np.ceil(np.minimum(ends.max(0) + 0.5 * palm, size)).astype(int)
    at, zero, k = (slice(y0, y1), slice(x0, x1)), np.array([x0, y0]), FINE
    rgb = np.asarray(big.convert("RGB"), np.float32)
    up = (p[[5, 9, 13, 17]].mean(0) - p[0])
    up /= np.linalg.norm(up)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    # 付け根の並びから指先の側へ、どれだけ先か。親指は、人差し指の外へ離れるので入れない
    normal = np.array([-row[1], row[0]]) / np.linalg.norm(row)
    normal *= 1 if normal @ up > 0 else -1
    ahead = ((xx - p[5][0]) * normal[0] + (yy - p[5][1]) * normal[1]) / palm
    beside = ((xx - p[5][0]) * row[0] + (yy - p[5][1]) * row[1]) / (row @ row)
    skin = _flesh(np.uint8(rgb[at]), mine[at], palm)

    def picture(paint):
        m = Image.new("L", ((x1 - x0) * k, (y1 - y0) * k))
        paint(ImageDraw.Draw(m))
        return np.asarray(m) > 0

    def limb(d, one):
        way, r = hand_form.smooth(one[0], 24), hand_form.smooth([(w, 0) for w in one[1]], 24)[:, 0] * k
        for (x, y), a in zip((way - zero) * k, r):
            d.ellipse((x - a, y - a, x + a, y + a), fill=255)
    new = [picture(lambda d, one=one: limb(d, one)) for one in bones]
    web = [p[5] - normal * 0.1 * palm, *(b[0][0] + (b[0][1] - b[0][0]) / np.linalg.norm(b[0][1] - b[0][0]) * WEB * palm for b in bones), p[17] - normal * 0.1 * palm]
    joined = picture(lambda d: d.polygon([tuple(v) for v in (np.array(web) - zero) * k], fill=255))
    for one in new:
        joined |= one
    # 残す所: 付け根の並びより手首の側と、親指
    thumb = picture(lambda d: d.line([tuple(v) for v in (p[1:5] - zero) * k], fill=255, width=max(1, round(0.2 * palm * k)))).reshape(y1 - y0, k, x1 - x0, k).any((1, 3))
    body = ahead < 0.02
    part, _n = ndimage.label(skin & ~body & (beside < 0.02))      # 人差し指より外で、親指の骨につながる塊
    held = np.unique(part[thumb & (part > 0)])
    tip = np.isin(part, held[held > 0]) & (beside < -0.12)
    keep = ndimage.binary_opening(skin & (body | tip), iterations=2)
    ink = hand_cuff.ink(big, mine, sleeve)
    pen = max(1.0, ink.width)
    fresh = np.zeros(mine.shape, bool)
    fresh[at] = ndimage.binary_dilation(skin & ~keep, iterations=2) & ~keep | (mine[at] & ~body & ~tip)
    fresh[at] &= ahead > -0.05
    # 親指とその縁の線は、親指の物。指の描き直しで触ると、線が二重になり、消し跡の点が残った
    joint = joined.reshape(y1 - y0, k, x1 - x0, k).any((1, 3))
    thumb = ndimage.binary_dilation(keep, iterations=round(pen + 5)) & (beside < -0.05) & ~ndimage.binary_dilation(joint, iterations=round(pen + 6))
    fresh[at] &= ~thumb
    old = fresh & ~ndimage.binary_dilation(_full(keep, at, mine.shape), iterations=1)
    bar = np.zeros(mine.shape, bool) if sleeve is None else np.asarray(sleeve).copy()
    bar |= ndimage.binary_dilation(_full(keep, at, mine.shape), iterations=max(2, round(pen + 1)))
    bar[at] |= thumb
    back, gone = hand_ground.without(big, old, bar, ~bar, palm)
    if back is None:
        return None
    whole = np.kron(keep, np.ones((k, k), bool)) | joined
    whole = ndimage.binary_closing(np.pad(whole, 4 * k), iterations=2 * k)[4 * k:-4 * k, 4 * k:-4 * k] | whole
    depth = hand_form.signed(whole)
    # 付け根の並びのあたりは、元の縁と新しい縁の継ぎ目の段を、なだらかにする
    far = np.kron(np.where(beside > 0.88, np.exp(-(ahead / 0.22) ** 2), np.where(beside < 0.12, np.exp(-(ahead / 0.12) ** 2), 0)), np.ones((k, k))).astype(np.float32)
    far = ndimage.gaussian_filter(far, 0.03 * palm * k)
    depth = ndimage.gaussian_filter(depth, 0.8 * k) * (1 - far) + ndimage.gaussian_filter(depth, 0.07 * palm * k) * far
    depth = (depth / k).reshape(y1 - y0, k, x1 - x0, k).mean((1, 3))
    light, tips = _paints(rgb[at], ndimage.binary_erosion(skin, iterations=max(2, round(pen + 1))), ahead)
    t = np.clip(ahead / 0.95, 0, 1)[..., None]
    paint = light + (tips - light) * t
    near = _near(rgb[at], ndimage.binary_erosion(keep, iterations=max(2, round(pen + 1))), palm)      # 付け根では、手のひらの塗りから続ける
    paint = near + (paint - near) * np.clip((ahead + 0.02) / 0.30, 0, 1)[..., None]
    if ink.lined:
        line = np.clip(pen - depth + 0.5, 0, 1)[..., None]
        paint = paint + (np.minimum(ink.color, paint) - paint) * line
    else:      # 線の無い絵は、縁だけをわずかに濃くして形を見せる
        paint = paint * (1 - np.clip(1.8 - depth, 0, 1)[..., None] * (0.02, 0.07, 0.06))
    drawn = back[at] + (paint - back[at]) * np.clip(depth + 0.5, 0, 1)[..., None]
    # 元の画素を残す濃さ。付け根の並びの少し手前から、新しい塗りへ移す
    stay = np.clip((0.0 - ahead) / 0.14, 0, 1)
    stay = np.where(thumb, 1.0, stay)
    done = rgb.copy()
    done[at] = drawn + (rgb[at] - drawn) * stay[..., None]
    hand = np.zeros(mine.shape, bool)
    hand[at] = depth > 0
    changed = np.zeros(mine.shape, bool)
    changed[at] = (stay < 1) & (ndimage.binary_dilation(depth > -1, iterations=1) | gone[at])
    done = np.where(changed[..., None], done, rgb)
    seen = p.copy()
    for n, (line, _r) in enumerate(bones):
        seen[5 + 4 * n:9 + 4 * n] = line
    return Fan(Image.fromarray(np.uint8(np.clip(np.rint(done), 0, 255))), back, gone, hand, changed, ink, seen)


def _full(m, at, shape):
    import numpy as np
    out = np.zeros(shape, bool)
    out[at] = m
    return out


def _paints(rgb, inner, ahead):
    """手のひらの指の側と、指先の、肌の色"""
    import numpy as np

    def tone(m):
        v = rgb[m]
        y = v @ (0.3, 0.59, 0.11)
        return np.median(v[y >= np.percentile(y, 30)], 0)
    low, high = inner & (ahead > -0.4) & (ahead < 0.1), inner & (ahead > 0.4)
    light = tone(low) if low.sum() > 30 else tone(inner)
    return light, tone(high) if high.sum() > 30 else light


def _near(rgb, inner, palm: float):
    """手のひらの塗りを、指の側へなだらかに延ばした色"""
    import numpy as np
    from scipy import ndimage
    out, have = np.zeros_like(rgb), np.zeros(inner.shape, np.float32)
    for s in (0.04 * palm, 0.12 * palm, 0.4 * palm):
        w = ndimage.gaussian_filter(inner.astype(np.float32), s)
        k = np.clip(w / 0.2, 0, 1) * (1 - have)
        out += np.stack([ndimage.gaussian_filter(rgb[..., c] * inner, s) for c in range(3)], 2) / np.maximum(w, 1e-5)[..., None] * k[..., None]
        have += k
    return np.where((have > 1e-3)[..., None], out / np.maximum(have, 1e-3)[..., None], np.median(rgb[inner], 0))
