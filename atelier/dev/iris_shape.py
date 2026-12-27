"""瞳（虹彩と瞳孔）の形を楕円で測る。

目の色の検品と直しは、目のまわりの四角の中の暗い画素を瞳とみていたので、まぶた・目の下の肌・眉の端まで瞳に数えて塗った（B-804）。
ここでは、左右の縁と下の縁で中から外へ明るくなる楕円を、両目で大きさをそろえて探す。上の縁はまぶたとまつ毛に隠れるので見ない。
体の点の目は、横を向いた小さい顔で両目の間の半分もずれたので、顔の真ん中と大きさの当たりにだけ使う。"""
from __future__ import annotations

import math

WORK = 70.0                  # 体の点の両目の間がこの画素数になる大きさで、両目を探す
FINE = 110.0                 # 見つけた両目の間がこの画素数になる大きさで、楕円を合わせ直す
TALL = (1.0, 1.25, 1.5, 1.75)   # 縦の半径が横の半径の何倍か。写真の目は丸く、アニメの目は縦に長い
WIDE = (0.08, 0.25)          # 横の半径の範囲（両目の間に対する割合）。写真の目は 0.1 ほど、アニメの目は 0.2 ほど
APART = (0.65, 1.65)         # 本当の両目の間が、体の点の両目の間の何倍までか（記録の絵で 1.43 倍）
TILT = 25.0                  # 本当の両目を結ぶ線が、体の点の線から傾く上限（度）
SHIFT = 0.5                  # 本当の両目の真ん中が、体の点の真ん中からずれる上限（両目の間に対する割合）
ALIKE = 1.3                  # 両目の半径の違いは、この倍まで
EDGE = 14.0                  # 左右と下の縁の、外と中の明るさの差がこれより小さい楕円は、瞳の縁に乗っていない（私の推測）
STARTS = ((1.0, 0.0), (1.3, 0.0), (1.15, -0.2), (1.15, 0.2))   # 当たりを替えて探す 4 回（両目の間の倍率、縦のずれ）
AGREE = 3                    # 4 回のうち、同じ所を指した回数の下限。髪の先や眉を指した答えは、当たりを替えると変わる（顔 16 枚で確かめた）
WHOLE = 30.0                 # 横の半径が 2 倍の楕円に足す点（縦だけの伸びは半分）。小さい瞳孔の縁より、虹彩の外の縁を採る（私の推測）
LIGHT = (0.299, 0.587, 0.114)


def _window(image, x, y, half: int, k: float):
    """(x, y) を真ん中に、k 倍に広げた明るさの絵（一辺 2 * half）。絵の外は、縁の画素を伸ばす"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    r = math.ceil(half / k) + 2
    left, top = math.floor(x) - r, math.floor(y) - r
    a = np.asarray(image.convert("RGB"), np.float32)
    rows, cols = (np.clip(np.arange(s, s + 2 * r + 1), 0, n - 1) for s, n in ((top, a.shape[0]), (left, a.shape[1])))
    part = Image.fromarray(a[np.ix_(rows, cols)] @ np.array(LIGHT, np.float32))
    ox, oy = x - left - half / k, y - top - half / k
    return ndimage.gaussian_filter(np.asarray(part.resize((2 * half, 2 * half), Image.BICUBIC, box=(ox, oy, ox + 2 * half / k, oy + 2 * half / k))), 1.3)


def _fit(g, cx, cy, rx: float, ry: float):
    """真ん中 (cx, cy)・半径 (rx, ry) の楕円が、瞳の縁に乗っている度合い。返すのは (点, 左右と下の縁の差の一番小さい物)"""
    import numpy as np
    turn = np.arange(-15, 196, 10.0)
    cos, sin = np.cos(np.radians(turn)), np.sin(np.radians(turn))
    arcs = [np.abs(turn - c) <= s for c, s in ((5, 22), (175, 22), (90, 40))]

    def ring(f):
        return g[np.clip((cy[:, None] + ry * f * sin).astype(int), 0, g.shape[0] - 1), np.clip((cx[:, None] + rx * f * cos).astype(int), 0, g.shape[1] - 1)]

    e = max(2.3 / rx, 0.1)
    outer = np.minimum(ring(1 + e), ring(1 + 1.8 * e))
    step = np.clip(outer - np.minimum(ring(1 - e), ring(1)), -30, 70)
    v, o = (np.stack([q[:, m].mean(1) for m in arcs], 1) for q in (step, outer))
    # 外が明るい（白目か肌）楕円をよいとする。縁の差だけでは、瞳の中の瞳孔の縁に乗る
    return (v.sum(1) + np.minimum(v[:, 0], v[:, 1]) + 0.8 * (o.mean(1) + o.min(1)) - 0.5 * ring(0.75)[:, arcs[0] | arcs[1]].mean(1) - 0.35 * ring(0.4).mean(1),
            v.min(1))


def _alike(a, b):
    import numpy as np
    return (np.maximum(a[..., 3], b[..., 3]) <= ALIKE * np.minimum(a[..., 3], b[..., 3])) & (np.maximum(a[..., 4], b[..., 4]) <= ALIKE * np.minimum(a[..., 4], b[..., 4]))


def _look(image, left, right):
    """体の点の両目（当たり）のまわりで一番よい楕円の組の真ん中 [(x, y), (x, y)]。並びは left, right の順。無ければ None"""
    import numpy as np
    d = math.dist(left, right)
    k, half = WORK / d, round(2.1 * WORK)
    mx, my = (left[0] + right[0]) / 2, (left[1] + right[1]) / 2
    g = _window(image, mx, my, half, k)
    cy, cx = (v.ravel() + half for v in np.meshgrid(np.arange(-0.9 * WORK, 1.0 * WORK, 3), np.arange(-1.35 * WORK, 1.35 * WORK, 3), indexing="ij"))
    found = []
    for rx in np.geomspace(0.07, 0.34, 9) * WORK:
        for tall in (1.0, 1.35, 1.7):
            fit, edge = _fit(g, cx, cy, rx, rx * tall)
            best = np.argsort(np.where(edge < EDGE, -np.inf, fit))[::-1][:25]
            found += [(fit[n], cx[n], cy[n], rx, rx * tall) for n in best if edge[n] >= EDGE]
    if len(found) < 2:
        return None
    c = np.array(found)
    a, b = c[:, None], c[None]
    dx, dy = b[..., 1] - a[..., 1], b[..., 2] - a[..., 2]
    ux, uy = (right[0] - left[0]) / d, (right[1] - left[1]) / d
    apart = np.hypot(dx, dy)
    tilt = np.degrees(np.abs(np.arctan2(dy * ux - dx * uy, dx * ux + dy * uy)))
    wide = (a[..., 3] + b[..., 3]) / 2 / np.maximum(apart, 1)
    shift = np.hypot((a[..., 1] + b[..., 1]) / 2 - half, (a[..., 2] + b[..., 2]) / 2 - half) / WORK
    ok = (apart > APART[0] * WORK) & (apart < APART[1] * WORK) & (tilt < TILT) & _alike(a, b) & (wide > WIDE[0] - 0.01) & (wide < WIDE[1]) & (shift < SHIFT)
    if not ok.any():
        return None
    total = np.where(ok, a[..., 0] + b[..., 0] - 2.6 * np.maximum(tilt - 6, 0) - 60 * shift, -np.inf)
    i, j = np.unravel_index(total.argmax(), total.shape)
    return [(mx + (c[n, 1] - half) / k, my + (c[n, 2] - half) / k) for n in (i, j)]


def _seek(image, left, right):
    """当たりを替えて 4 回探し、3 回が同じ所を指した両目の真ん中。そろわなければ None（目を見つけたと言わない）"""
    import numpy as np
    d = math.dist(left, right)
    mx, my = (left[0] + right[0]) / 2, (left[1] + right[1]) / 2
    # 顔の下の向き（両目を結ぶ線に直角で、絵の下の側）
    sx, sy = (-(right[1] - left[1]) / d, (right[0] - left[0]) / d)
    sx, sy = (sx, sy) if sy > 0 else (-sx, -sy)
    pairs = []
    for wide, down in STARTS:
        ends = [(mx + (x - mx) * wide + sx * down * d, my + (y - my) * wide + sy * down * d) for x, y in (left, right)]
        got = _look(image, *ends)
        if got:
            pairs.append(got)
    same = max(([q for q in pairs if max(math.dist(u, v) for u, v in zip(p, q)) < 0.12 * math.dist(*p)] for p in pairs), key=len, default=[])
    return [tuple(float(v) for v in np.median([q[i] for q in same], 0)) for i in (0, 1)] if len(same) >= AGREE else None


def _around(image, eye, k: float):
    """目 1 つのまわりの、楕円の大きさごとの一番よい置き場所 [(点, x, y, 横の半径, 縦の半径, 縁の差), ...]"""
    import numpy as np
    half, x, y = round(0.6 * FINE), *eye
    g = _window(image, x, y, half, k)
    s = np.arange(-0.14 * FINE, 0.14 * FINE + 1, 2)
    cy, cx = (v.ravel() + half for v in np.meshgrid(s, s, indexing="ij"))
    out = []
    for rx in np.arange(WIDE[0], WIDE[1], 0.012) * FINE:
        for tall in TALL:
            fit, edge = _fit(g, cx, cy, rx, rx * tall)
            n = int(fit.argmax())
            out.append((fit[n] + WHOLE * (math.log2(rx) + 0.5 * math.log2(tall)), x + (cx[n] - half) / k, y + (cy[n] - half) / k, rx / k, rx * tall / k, edge[n]))
    return np.array(out)


def irises(image, left, right) -> list | None:
    """両目の瞳の楕円 [(x, y, 横の半径, 縦の半径), ...]。left, right は体の点の両目で、返す並びも同じ。
    両目がどちらも見つからなければ None（閉じた目、髪に隠れた目、横顔）"""
    import numpy as np
    if math.dist(left, right) < 8:
        return None
    eyes = _seek(image, tuple(left[:2]), tuple(right[:2]))
    if eyes is None:
        return None
    a, b = (_around(image, eye, FINE / math.dist(*eyes)) for eye in eyes)
    total = np.where(_alike(a[:, None], b[None]), a[:, None, 0] + b[None, :, 0], -np.inf)
    i, j = np.unravel_index(total.argmax(), total.shape)
    if min(a[i, 5], b[j, 5]) < EDGE:
        return None
    return [tuple(float(v) for v in p[1:5]) for p in (a[i], b[j])]


def cover(image, iris):
    """瞳の楕円の画素の濃さ（0〜1）と、その四角 (x0, y0, x1, y1)。すぐ外（白目・肌・まぶた）と同じ色の画素は外す"""
    import numpy as np
    from scipy import ndimage
    x, y, rx, ry = iris
    box = (max(0, math.floor(x - 1.3 * rx)), max(0, math.floor(y - 1.3 * ry)), min(image.width, math.ceil(x + 1.3 * rx) + 1), min(image.height, math.ceil(y + 1.3 * ry) + 1))
    a = np.asarray(image.crop(box).convert("RGB"), np.float32)
    yy, xx = np.mgrid[box[1]:box[3], box[0]:box[2]]
    far = np.maximum(np.hypot((xx - x) / rx, (yy - y) / ry), 1e-3)
    soft = max(0.1, 1.0 / rx)
    at = [(yy - y) * 1.2 / far + y - box[1], (xx - x) * 1.2 / far + x - box[0]]
    outer = np.stack([ndimage.map_coordinates(a[..., c], at, order=1, mode="nearest") for c in range(3)], 2)
    unlike = np.clip((np.linalg.norm(a - outer, axis=2) - 12) / 24, 0, 1)
    return np.clip((1 + soft / 2 - far) / soft, 0, 1) * np.where(far < 0.45, 1.0, unlike), box
