"""指が 1 本足りない開いた手に、4 本の指の下描きを置く。

そのまま描き直させると、模型は今ある 3 本をなぞる。人差し指と小指は残し、間の 1 本を地の色で消して、同じ幅の中に 2 本を扇の形に置く。
"""
from __future__ import annotations

LONG = {"middle": 1.18, "ring": 1.1}      # 人差し指の関節の長さに対する割合。関節は指先より内にある（私の推測）
WIDE = 0.94      # 指の付け根の太さ。付け根どうしの間隔に対する割合（私の推測）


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


def _between(mine, p, palm: float):
    """手の画素のうち、人差し指と小指の間の指。親指の外が 3 本に分かれて見える高さが無ければ None"""
    import numpy as np
    from scipy import ndimage
    base = p[[5, 9, 13, 17]].mean(0)
    way = (base - p[0]) / (np.linalg.norm(base - p[0]) or 1.0)
    row = (p[17] - p[5]) / (np.linalg.norm(p[17] - p[5]) or 1.0)
    yy, xx = np.mgrid[0:mine.shape[0], 0:mine.shape[1]]
    ahead = (xx - base[0]) * way[0] + (yy - base[1]) * way[1]
    across = (xx - p[5][0]) * row[0] + (yy - p[5][1]) * row[1]
    thumb = min(across[tuple(np.clip(np.rint(p[4][::-1]).astype(int), 0, np.array(mine.shape) - 1))], 0)
    for cut in np.arange(0, 0.7, 0.04) * palm:
        part, n = ndimage.label(mine & (ahead > cut))
        each = [(float(across[part == i].mean()), i) for i in range(1, n + 1) if (part == i).sum() > 0.02 * palm * palm]
        each = sorted(t for t in each if t[0] > 0.6 * thumb or not thumb)      # 親指は、人差し指の外の側へ離れる
        if len(each) == 3:
            return part == each[1][1]
    return None


def start(big, points, mine):
    """指を置いた絵と、新しい手の画素、描き直す所（真偽）。置けなければ None。points は big の座標の関節、mine は手の画素"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    from atelier.dev import hand_rough
    p = np.asarray(points, float)[:, :2]
    palm = float(np.linalg.norm(p[9] - p[0])) or 1.0
    x0, y0 = (max(0, int(v)) for v in p.min(0) - palm)
    x1, y1 = (int(v) for v in p.max(0) + palm)
    cut = (slice(y0, y1), slice(x0, x1))
    rgb = np.asarray(big.convert("RGB"))
    flesh = _flesh(rgb[cut], mine[cut], palm)
    old = _between(flesh, p - (x0, y0), palm)
    if old is None:
        return None
    gone = np.zeros(mine.shape, bool)
    gone[cut] = ndimage.binary_dilation(old, iterations=max(2, round(0.09 * palm)))      # 縁の線とにじみまで消す
    keep = mine.copy()
    keep[cut] = ndimage.binary_opening(flesh & ~gone[cut], iterations=2)
    gone &= ~keep
    back = hand_rough.ground(big, gone, keep, palm)
    inner = ndimage.binary_erosion(mine[cut], iterations=max(2, round(0.04 * palm)))
    rim = mine[cut] & ~ndimage.binary_erosion(mine[cut], iterations=max(1, round(0.02 * palm)))
    own = ndimage.binary_erosion(old, iterations=max(2, round(0.05 * palm)))
    skin, edge = np.median(rgb[cut][own if own.sum() > 30 else inner], 0), rgb[cut][rim]
    ink = np.median(edge[edge.sum(1) <= np.percentile(edge.sum(1), 25)], 0)
    first, last = p[8] - p[5], p[20] - p[17]
    a, b = np.arctan2(first[1], first[0]), np.arctan2(last[1], last[0])
    turn = (b - a + np.pi) % (2 * np.pi) - np.pi
    wide, z = WIDE * float(np.linalg.norm(p[17] - p[5])) / 3, 4
    size = (big.width if x1 > big.width else x1) - x0, (big.height if y1 > big.height else y1) - y0
    body, line = (Image.new("L", (size[0] * z, size[1] * z)) for _ in range(2))

    def finger(image, root, tip, grow):
        pen = ImageDraw.Draw(image)
        for t in np.linspace(0, 1, 60):
            q, r = (root + (tip - root) * t - (x0, y0)) * z, (wide * (1 - 0.32 * t) / 2 + grow) * z
            pen.ellipse((q[0] - r, q[1] - r, q[0] + r, q[1] + r), fill=255)
    shade = np.zeros(size[::-1], np.float32)
    whole = np.zeros(size[::-1], np.float32)
    for n, (name, joint) in enumerate((("middle", 9), ("ring", 13)), 1):
        angle, root = a + turn * n / 3, p[5] + (p[17] - p[5]) * n / 3
        root = root + ((p[joint] - root) @ (p[9] - p[0])) * (p[9] - p[0]) / palm ** 2      # 付け根の並びの丸み
        way = np.array([np.cos(angle), np.sin(angle)])
        tip = root + way * (LONG[name] * float(np.linalg.norm(first)) - wide * 0.34)
        body, line = (Image.new("L", (size[0] * z, size[1] * z)) for _ in range(2))
        finger(body, root, tip, 0)
        finger(line, root, tip, max(1.0, 0.012 * palm))
        one, out = (np.asarray(i.resize(size, Image.Resampling.BOX), np.float32) / 255 for i in (body, line))
        shade, whole = np.maximum(shade * (1 - one), out - one), np.maximum(whole, out)
    part = back[cut]
    part = part + (skin - part) * whole[..., None]
    clear = ~ndimage.binary_dilation(keep[cut], iterations=max(1, round(0.02 * palm)))      # 残した手のひらと指の上には、線を引かない
    part = part + (ink - part) * (shade * clear)[..., None]
    part = np.where((keep[cut] & (whole < 0.5))[..., None], rgb[cut], part)
    done = rgb.copy()
    done[cut] = np.uint8(np.clip(np.rint(part), 0, 255))
    new = keep.copy()
    new[cut] |= whole > 0.5
    fresh = gone.copy()
    fresh[cut] |= whole > 0.5
    return Image.fromarray(done), new, fresh


def grid(area, fresh, palm: float):
    """描き直す濃さ。手の囲み（area、0〜1）に、置いた指と消した指の周りを足す"""
    import numpy as np
    from scipy import ndimage
    near = np.clip(1.6 - ndimage.distance_transform_edt(~fresh) / (0.14 * palm), 0, 1)
    return np.maximum(area, near.astype(np.float32))
