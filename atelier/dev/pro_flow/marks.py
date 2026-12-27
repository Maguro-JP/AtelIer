"""筆の跡 1 本（Mark）の形の計算。通り道・点ごとの太さ（筆圧）・縁のぼけを持ち、置く色は 1 色。画面も絵の模型も使わない。

濃さは、筆圧（入りと抜き）、筆の縁のぼけ、面の縁で切ることの 3 つだけで決まる。画素ごとの行き先を写した濃さは持たせない
（写すと、太い筆が影と関係の無い所を横切っても影の形だけが浮き出て、人の描いた通り道にならなかった）。
通り道は 2 通りに作る。値はどれも私の推測で、人物・室内・動物の絵で見て決めた。

- trace: 行き先との違いの尾根を、違いの向きが変わるまでなぞる。太さは、その場の違いの幅
- spines: 面の形の真ん中を端から端まで通る。太さは、その場の面の幅
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import ndimage

REACH = 1.6        # 縁の一番ぼけた筆の丸の広さ（太さに対する割合。太さは濃さが半分ほどになる所）
STEPS = 20         # 種から片側へ伸ばす区切りの数の上限
STEP = 0.8         # 1 区切りの長さ（筆の半径に対する割合）
LIKE, STILL = 0.35, 0.12   # 違いが種の所のこの割合を保つ所までを、筆の幅・通り道の続きとみる
TIP = 0.35         # 入りと抜きの先の筆圧
RISE, FALL = 0.6, 1.0     # 入りと抜きの長さ（太さの何倍か）
FINEST = 0.12      # 1 本の中の一番細い所の、一番太い所に対する割合（画材「筆」の min_size と同じ）
LEAST_LONG = 2.05  # 筆を運ぶ長さの、太さ（半径）に対する割合の下限。これより短い跡は点になる


@dataclass(eq=False)
class Mark:
    """筆の跡 1 本。points は通り道の (x, y, 半径)、power は画素ごとの濃さ（0 は置かない）、owner は画素を塗る区切りの番号"""
    color: tuple           # (R, G, B)
    points: np.ndarray     # float32 (n, 3)
    top: int               # 切り出しの上
    left: int              # 切り出しの左
    power: np.ndarray      # uint8 (h, w)
    owner: np.ndarray      # int16 (h, w)

    def events(self, width):
        """replay_job.ReplayJob が画面でたどる運び（("move", (x, y, 半径), 画素の番号, 区切り, 色) の並び）"""
        color = (*self.color, 255, self)
        tips = [tuple(float(v) for v in p) for p in self.points]
        ys, xs = np.nonzero(self.power)
        who = self.owner[ys, xs]
        order = np.argsort(who, kind="stable")
        at, who = ((ys + self.top) * width + xs + self.left)[order], who[order]
        yield "move", tips[0], np.zeros(0, np.int64), [], color
        for i, (a, b) in enumerate(zip(tips, tips[1:])):
            idx = at[np.searchsorted(who, i):np.searchsorted(who, i, "right")]
            yield "move", b, idx, [(a[:2], b[:2], 0.5 * (a[2] + b[2]))] if len(idx) else [], color


def length(path) -> float:
    return float(np.hypot(*np.diff(path[:, :2], axis=0).T).sum()) if len(path) > 1 else 0.0


def raster(points, h, w):
    """筆の丸が通る所の (上, 左, 通り道からの距離, その区切りの太さ, 区切りの番号)。絵の外だけなら None"""
    x, y, r = (points[:, k] for k in range(3))
    m = float(r.max()) * REACH + 2
    x0, y0 = max(0, int(x.min() - m)), max(0, int(y.min() - m))
    x1, y1 = min(w, int(x.max() + m) + 2), min(h, int(y.max() + m) + 2)
    if x1 <= x0 or y1 <= y0:
        return None
    share = np.full((y1 - y0, x1 - x0), 99.0, np.float32)
    dist, wide = share.copy(), np.ones_like(share)
    owner = np.full(share.shape, -1, np.int16)
    for i, (a, b) in enumerate(zip(points, points[1:])):
        q = max(a[2], b[2]) * REACH + 2
        u0, u1 = max(x0, int(min(a[0], b[0]) - q)), min(x1, int(max(a[0], b[0]) + q) + 2)
        v0, v1 = max(y0, int(min(a[1], b[1]) - q)), min(y1, int(max(a[1], b[1]) + q) + 2)
        if u1 <= u0 or v1 <= v0:
            continue
        xx = np.arange(u0, u1, dtype=np.float32)[None, :] - a[0]
        yy = np.arange(v0, v1, dtype=np.float32)[:, None] - a[1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = np.clip((xx * dx + yy * dy) / max(1e-6, float(dx * dx + dy * dy)), 0, 1)
        rad = a[2] + (b[2] - a[2]) * t
        d = np.sqrt((xx - t * dx) ** 2 + (yy - t * dy) ** 2)
        k = d / rad
        cut = np.s_[v0 - y0:v1 - y0, u0 - x0:u1 - x0]
        less = k < share[cut]
        share[cut][less], dist[cut][less], wide[cut][less], owner[cut][less] = k[less], d[less], rad[less], i
    return y0, x0, dist, wide, owner


def tip(dist, wide, soft):
    """筆の丸の中の濃さ（0〜1）。soft は縁のぼけの幅（太さに対する割合）で、1 を超えれば、芯から縁までなだらかに薄れる"""
    if soft > 1:
        t = np.clip(1 - dist / (REACH * wide), 0, 1)
        return t * t * (3 - 2 * t) * wide / wide.max()   # 柔らかい筆は、力を抜いた所ほど薄く付く（先だけ濃く残ると、入りと抜きが点に見えた）
    else:
        t = np.clip(0.5 + (wide - dist) / np.maximum(1.0, soft * wide), 0, 1)
    return t * t * (3 - 2 * t)


def press(path, thin):
    """通り道の太さを、筆圧で付ける。真ん中は塗る所の幅のまま、入りと抜きで細くなる（筆圧の列は atelier/paint/stroke_pressure）"""
    from atelier.paint import stroke_pressure
    from atelier.paint.human_paint import _width
    r = ndimage.gaussian_filter1d(path[:, 2], 1.2, mode="nearest") if len(path) > 3 else path[:, 2]
    u, total = stroke_pressure.along(path)
    most = float(r.max())
    power = r / most * stroke_pressure.human(u, TIP, 1.0, total, 2 * most, swell=0.0, rise=RISE, fall=FALL)
    out = path.copy()
    out[:, 2] = np.maximum([most * _width(p) for p in power], max(0.6 * thin, FINEST * most))
    return out


def off_page(path, h, w):
    """絵の端の近くで終わる通り道を、端の外まで続けた物（端の手前で筆を抜くと、絵の角と縁に塗り足りない所が残った）"""
    ends = []
    for a, b in ((0, 1), (-1, -2)):
        x, y, r = path[a]
        v = path[a, :2] - path[b, :2]
        v = v / max(1e-3, float(np.hypot(*v)))
        near = (v[0] < 0 and x < r) or (v[0] > 0 and x > w - 1 - r) or (v[1] < 0 and y < r) or (v[1] > 0 and y > h - 1 - r)
        ends.append(np.array([[x + v[0] * r, y + v[1] * r, r]], np.float32) if near else path[:0])
    return np.concatenate([ends[0], path, ends[1]])


def shortened(path, thin):
    """長さが太さに足りない通り道を、細い筆に替えた物。それでも点になるなら None"""
    long, need = length(path), LEAST_LONG * 1.08 * float(np.median(path[:, 2]))
    if long >= need:
        return path
    path = path.copy()
    path[:, 2] = np.maximum(path[:, 2] * long / need, 0.6 * thin)
    return path if long >= LEAST_LONG * float(np.median(path[:, 2])) else None


def trace(field, seeds, r, thin):
    """field（(h, w, c)。ならした違い）の尾根を、seeds（(n, 2) の x, y）から両側へなぞった通り道 (x, y, 半径) の並び"""
    h, w, _c = field.shape
    gx, gy = ndimage.sobel(field, 1) / 8, ndimage.sobel(field, 0) / 8
    near = max(0.8, r * 0.7)
    xx, xy, yy = (ndimage.gaussian_filter((a * b).sum(2), near) for a, b in ((gx, gx), (gx, gy), (gy, gy)))
    angle = 0.5 * np.arctan2(2 * xy, xx - yy) + np.pi / 2
    fx, fy = np.cos(angle).astype(np.float32), np.sin(angle).astype(np.float32)
    n, gap = len(seeds), r / 4
    off = np.arange(-10, 11, dtype=np.float32) * gap
    first = field[seeds[:, 1], seeds[:, 0]]
    unit = first / np.maximum((first * first).sum(1, keepdims=True), 1e-6)

    def like(x, y, who):
        ix, iy = np.clip(np.rint(x), 0, w - 1).astype(int), np.clip(np.rint(y), 0, h - 1).astype(int)
        return (field[iy, ix] * (unit[who][:, None] if x.ndim == 2 else unit[who])).sum(-1)
    step = max(1.0, STEP * r)
    sides = []
    for sign in (1, -1):
        x, y = seeds[:, 0].astype(np.float32), seeds[:, 1].astype(np.float32)
        dx, dy = fx[seeds[:, 1], seeds[:, 0]] * sign, fy[seeds[:, 1], seeds[:, 0]] * sign
        go_on = np.arange(n)
        path = np.full((STEPS + 1, n, 3), np.nan, np.float32)
        for k in range(STEPS + 1):
            # 横の広がりを読み、違いの真ん中へ寄せる
            on = like(x[go_on, None] - dy[go_on, None] * off, y[go_on, None] + dx[go_on, None] * off, go_on) >= LIKE
            right, left = np.cumprod(on[:, 10:], 1).sum(1), np.cumprod(on[:, 10::-1], 1).sum(1)
            shift = np.clip((right - left) / 2 * gap, -0.35 * step, 0.35 * step) * ((right < 11) | (left < 11))
            x[go_on] -= dy[go_on] * shift
            y[go_on] += dx[go_on] * shift
            path[k, go_on] = np.stack([x[go_on], y[go_on], np.clip((right + left - 1) / 2 * gap, thin, r)], 1)
            if k == STEPS:
                break
            ix, iy = np.clip(np.rint(x[go_on]), 0, w - 1).astype(int), np.clip(np.rint(y[go_on]), 0, h - 1).astype(int)
            vx, vy = fx[iy, ix], fy[iy, ix]
            turn = np.where(vx * dx[go_on] + vy * dy[go_on] < 0, -1, 1)   # 向きは前の区切りにそろえ、急に曲がらない
            vx, vy = 0.6 * vx * turn + 0.4 * dx[go_on], 0.6 * vy * turn + 0.4 * dy[go_on]
            q = np.maximum(np.hypot(vx, vy), 1e-3)
            dx[go_on], dy[go_on] = vx / q, vy / q
            nx, ny = x[go_on] + dx[go_on] * step, y[go_on] + dy[go_on] * step
            ok = (nx > -0.5) & (ny > -0.5) & (nx < w - 0.5) & (ny < h - 0.5) & (like(nx, ny, go_on) >= STILL)
            x[go_on], y[go_on] = np.where(ok, nx, x[go_on]), np.where(ok, ny, y[go_on])
            go_on = go_on[ok]
            if not len(go_on):
                break
        sides.append(path)
    out = []
    for i in range(n):
        one, two = (p[:, i][~np.isnan(p[:, i, 0])] for p in sides)
        out.append(np.concatenate([two[:0:-1], one]))
    return out


def spines(labels, thin, most=math.inf, stop=lambda: None):
    """面（labels の同じ番号の画素）ごとの、形の真ん中を端から端まで通る道 (面の番号, (x, y, 半径))。枝分かれは枝ごとに 1 本。
    半分の幅が most を超える面は除く"""
    from skimage.morphology import skeletonize
    h, w = labels.shape
    for i, box in enumerate(ndimage.find_objects(labels + 1)):
        if box is None:
            continue
        if i % 200 == 0:
            stop()
        # 絵の端でない縁だけを、面の外とみる
        pad = ((int(box[0].start > 0), int(box[0].stop < h)), (int(box[1].start > 0), int(box[1].stop < w)))
        mine = np.pad(labels[box] == i, pad)
        oy, ox = box[0].start - pad[0][0], box[1].start - pad[1][0]
        dist = ndimage.distance_transform_edt(np.pad(mine, 1, mode="edge"))[1:-1, 1:-1]
        if dist.max() > most:
            continue
        left = set(zip(*(v.tolist() for v in np.nonzero(skeletonize(np.pad(mine, 1))[1:-1, 1:-1]))))
        while left:
            cells = _longest(left)
            left.difference_update(cells)
            if len(cells) < 3:
                continue
            p = np.array(cells)
            q = np.stack([p[:, 1] + ox, p[:, 0] + oy, np.maximum(dist[p[:, 0], p[:, 1]] + 0.3, thin)], 1).astype(np.float32)
            yield i, _ends_out(thinned(q))


def thinned(q):
    """1 画素ずつの道の、画素の段をならして、太さに見合う間の点にした物"""
    q = ndimage.gaussian_filter1d(q, 1.5, axis=0, mode="nearest").astype(np.float32)
    step = max(1, int(STEP * np.median(q[:, 2])))
    return q[np.unique(np.r_[np.arange(0, len(q), step), len(q) - 1])]


def _ends_out(q):
    """骨の道は形の先まで届かないので、両端を先の方へ伸ばす"""
    q = q.copy()
    for a, b in ((0, 1), (-1, -2)):
        v = q[a, :2] - q[b, :2]
        q[a, :2] += v / max(1e-3, float(np.hypot(*v))) * max(0.0, 0.6 * (q[a, 2] - 1))
    return q


def _longest(cells):
    """つながった画素の中で、一番離れた 2 つを結ぶ道"""
    def walk(start):
        back, front, last = {start: None}, [start], start
        while front:
            new = []
            for y, x in front:
                last = y, x
                for q in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1), (y - 1, x - 1), (y - 1, x + 1), (y + 1, x - 1), (y + 1, x + 1)):
                    if q in cells and q not in back:
                        back[q] = y, x
                        new.append(q)
            front = new
        return last, back
    at, back = walk(walk(next(iter(cells)))[0])
    out = []
    while at is not None:
        out.append(at)
        at = back[at]
    return out


def rows(mine, r, thin):
    """広い面 mine（bool）を、縁に沿った太い筆の列で内へ向かって塗る道の並び。列は隣と少し重なる"""
    from skimage.measure import find_contours
    big = np.pad(mine, 1, mode="edge")
    dist = ndimage.distance_transform_edt(big)[1:-1, 1:-1]
    if not big.all():
        dist = ndimage.gaussian_filter(dist, 0.15 * r)   # 縁の小さなでこぼこを、筆の道に写さない
    else:   # 縁の無い面は、上から下への列にする
        dist = np.repeat((np.arange(mine.shape[1]) + 1.0)[None], len(mine), 0)
    level = 0.65 * r
    while level < dist.max():
        for line in find_contours(dist, level):
            many = max(2, int(np.hypot(*np.diff(line, axis=0).T).sum() / (STEP * r)))
            line = line[np.linspace(0, len(line) - 1, many + 1).astype(int)]
            q = np.stack([line[:, 1], line[:, 0], np.full(len(line), r)], 1).astype(np.float32)
            for a in range(0, len(q) - 1, STEPS):   # 長い列は継ぐ。継ぎ目は、前の筆の抜きと次の入りが重なる
                part = q[max(0, a - 1):a + STEPS + 2]
                if length(part) >= LEAST_LONG * r:
                    yield part
        level += 1.5 * r


def in_turn(points, start):
    """点 (n, 2) を、start から近い順にたどる番号"""
    left, at, xy = np.arange(len(points)), np.asarray(start[:2], np.float32), np.asarray(points, np.float32)
    while len(left):
        j = int(np.argmin(((xy[left] - at) ** 2).sum(1)))
        i = int(left[j])
        left[j] = left[-1]
        left = left[:-1]
        at = xy[i]
        yield i
