"""1 本のストロークの通り道・筆圧・跡の計算（coats が使う）。画面も絵の模型も使わない。

- trace: 色のまとまりの真ん中を、形の向きにたどる通り道と、その場の幅
- press: 幅を筆圧にして、入りと抜きを付けた太さ（stroke_pressure と brush.pressure_width を通す）
- mark: 通り道と太さから、筆が置く画素と濃さと、筆が着く区切り
"""
from __future__ import annotations

import math

import numpy as np

STEP = 0.5        # 通り道の点の間（筆の半径に対する割合）
STEP_LEAST = 0.7  # 同じく下限（画素）
TURN = 0.7        # 1 歩で曲がってよい角度の上限（ラジアン）。ジグザグに折り返さない
EVEN = 3          # 通り道の手の震えをならす回数
ENTER = 0.45      # 薄いストロークの、入りと抜きの筆圧
SWELL = 0.0       # 途中の強弱。太さはまとまりの幅で決まるので、重ねて波を付けない
RISE, FALL = 0.7, 0.9   # 入りと抜きの長さ（太さの何倍か）
THINNEST = 0.35   # 1 本の中で一番細い所（一番太い所に対する割合）
SOFT = 0.5 * math.pi


def at(field, x, y):
    """field（h, w または h, w, c）の、画素の間の点 (x, y) の値"""
    h, w = field.shape[:2]
    x, y = np.clip(x, 0, w - 1), np.clip(y, 0, h - 1)
    x0, y0 = np.minimum(x.astype(np.int64), max(w - 2, 0)), np.minimum(y.astype(np.int64), max(h - 2, 0))
    x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
    fx, fy = (x - x0).astype(np.float32), (y - y0).astype(np.float32)
    if field.ndim == 3:
        fx, fy = fx[..., None], fy[..., None]
    return (field[y0, x0] * (1 - fx) + field[y0, x1] * fx) * (1 - fy) + (field[y1, x0] * (1 - fx) + field[y1, x1] * fx) * fy


def press(pts, wide, r):
    """通り道 pts（(n, 2)）の点ごとの (半径, 筆圧の濃さ 0〜1)。wide はその場の幅の半分、r は筆の一番太い半径。
    広い所は強く押して太く、狭い所と先は力を抜いて細くする"""
    from atelier.paint import stroke_pressure
    from atelier.paint.human_paint import _width
    n = len(pts)
    want = np.clip(np.asarray(wide, np.float64) / r, THINNEST, 1.0)
    if n > 2:   # 太さはなめらかに変える
        for _ in range(2):
            want[1:-1] = 0.25 * want[:-2] + 0.5 * want[1:-1] + 0.25 * want[2:]
    u, total = stroke_pressure.along(pts)
    hand = stroke_pressure.human(u, ENTER, 1.0, total, 2 * r, swell=SWELL, rise=RISE, fall=FALL) if n > 2 else np.ones(n)
    size = np.array([_width(p) for p in hand]) * want
    return np.maximum(np.maximum(size, THINNEST) * r, 0.6), np.asarray(hand, np.float32)


def mark(line, box, soft=True, dark=None):
    """通り道 line（(n, 3) の x・y・半径）の筆が、四角 box（上, 左, 高さ, 幅）の中に置く (画素の番号, 濃さ 0〜1, 着く区切り)。
    soft なら、濃さは真ん中から縁へなだらかに消える。でなければ、縁の 1 画素だけがぼける。dark は点ごとの筆圧の濃さ"""
    top, left, h, w = box
    x, y, r = line[:, 0] - left, line[:, 1] - top, line[:, 2]
    ax, ay, ar = x[:-1], y[:-1], r[:-1]
    dx, dy, dr = np.diff(x), np.diff(y), np.diff(r)
    long = np.maximum(dx * dx + dy * dy, 1e-9)
    most = float(r.max())
    half = int(math.ceil(most + 0.5 * math.sqrt(float(long.max())))) + 1
    ox, oy = np.meshgrid(np.arange(-half, half + 1), np.arange(-half, half + 1))
    ox, oy = ox.ravel(), oy.ravel()
    near = ox * ox + oy * oy <= (half + 0.5) ** 2
    ox, oy = ox[near], oy[near]
    px = np.round(ax + 0.5 * dx).astype(np.int64)[:, None] + ox
    py = np.round(ay + 0.5 * dy).astype(np.int64)[:, None] + oy
    t = np.clip(((px - ax[:, None]) * dx[:, None] + (py - ay[:, None]) * dy[:, None]) / long[:, None], 0, 1)
    d = np.hypot(px - ax[:, None] - t * dx[:, None], py - ay[:, None] - t * dy[:, None])
    rr = ar[:, None] + t * dr[:, None]
    ok = (d < rr) & (px >= 0) & (px < w) & (py >= 0) & (py < h)
    seg, _k = np.nonzero(ok)
    d, rr, t = d[ok], rr[ok], t[ok]
    got = np.cos(SOFT * d / rr) ** 2 if soft else np.clip(rr - d, 0, 1)
    if dark is not None:
        got = got * (dark[seg] + t * (dark[seg + 1] - dark[seg]))
    idx = py[ok] * w + px[ok]
    one, first, back = np.unique(idx, return_index=True, return_inverse=True)   # nonzero は区切りの順なので、first は最初に着く区切り
    weight = np.zeros(len(one), np.float32)
    np.maximum.at(weight, back, got.astype(np.float32))
    return one, weight, seg[first]


def blur(field, s, truncate=4.0):
    """縦と横のぼかし（(h, w) か (h, w, c)）。幅の広いぼかしは、縮めた絵で掛けて戻す（元の大きさのままでは、計算の半分がここに掛かった）"""
    from scipy.ndimage import gaussian_filter
    field = np.asarray(field, np.float32)
    k = int(s // 3)
    if k < 2 or min(field.shape[:2]) < 4 * k:
        return gaussian_filter(field, (s, s, 0)[:field.ndim], truncate=truncate)
    h, w = field.shape[:2]
    small = np.pad(field, ((0, -h % k), (0, -w % k)) + ((0, 0),) * (field.ndim - 2), mode="edge")
    small = small.reshape(small.shape[0] // k, k, small.shape[1] // k, k, *field.shape[2:]).mean((1, 3))
    small = gaussian_filter(small, (s / k, s / k, 0)[:field.ndim], truncate=truncate)
    for axis, n in ((0, h), (1, w)):
        at_ = np.clip((np.arange(n) + 0.5) / k - 0.5, 0, small.shape[axis] - 1)
        lo = np.minimum(at_.astype(np.int64), max(small.shape[axis] - 2, 0))
        t = (at_ - lo).astype(np.float32).reshape([-1 if a == axis else 1 for a in range(field.ndim)])
        small = np.take(small, lo, axis) * (1 - t) + np.take(small, np.minimum(lo + 1, small.shape[axis] - 1), axis) * t
    return small


def grain(fields, r, goal=None):
    """形の向き（単位の向き (fx, fy)）。色の変わらない方へ。fields は (h, w, c)"""
    out = 0.0
    for f, s, much in ((fields, max(1.0, r), 1.0), (goal, max(1.0, r), 0.3)):
        if f is None:
            continue
        gy, gx = np.gradient(f, axis=(0, 1)) if min(f.shape[:2]) > 1 else (np.zeros_like(f), np.zeros_like(f))
        j = np.stack([(gx * gx).sum(2), (gx * gy).sum(2), (gy * gy).sum(2)], 2)
        j = blur(j, s, 2.5)
        size = j[..., 0] + j[..., 2]
        out = out + much * j / (size + 0.02 * float(size.max()) + 1e-6)[..., None]
    a = 0.5 * np.arctan2(2 * out[..., 1], out[..., 0] - out[..., 2]) + math.pi / 2
    return np.stack([np.cos(a), np.sin(a)], 2).astype(np.float32)


def trace(field, way, seeds, r, inside, keep=0.45, least=1.0, longest=60):
    """seeds（(n, 2) の x・y）から、field（足りない色。(h, w, c)）のまとまりの真ん中を、way（形の向き）に両側へたどる。
    返すのは 1 本ごとの (点 (m, 2), 幅の半分 (m,), 強さ)。まとまりが薄れるか、向きの違う色になるか、inside を出たら終わる"""
    n = len(seeds)
    if not n:
        return []
    h, w = inside.shape
    step = max(STEP_LEAST, STEP * r)
    side = np.linspace(-r, r, 7 if r > 1.6 else 5)
    gap = side[1] - side[0]
    start = np.asarray(seeds, np.float64)
    color = at(field, start[:, 0], start[:, 1])
    power = np.maximum(np.sqrt((color * color).sum(1)), 1e-6)
    unit = color / power[:, None]

    def across(p, v):
        """通り道を横切る向きの、足りない色の強さ (n, 7)"""
        x = p[:, :1] - v[:, 1:] * side
        y = p[:, 1:] + v[:, :1] * side
        got = np.einsum("nkc,nc->nk", at(field, x, y), unit)
        ix, iy = np.round(x).astype(np.int64), np.round(y).astype(np.int64)
        out = (ix < 0) | (iy < 0) | (ix >= w) | (iy >= h)
        got[out | ~inside[np.clip(iy, 0, h - 1), np.clip(ix, 0, w - 1)]] = 0
        return np.maximum(got, 0)

    def center(p, v, much):
        got = across(p, v)
        whole = got.sum(1)
        shift = np.clip((got * side).sum(1) / np.maximum(whole, 1e-6), -much, much)
        p = p + np.stack([-v[:, 1], v[:, 0]], 1) * shift[:, None]
        return p, got

    first = way[np.clip(np.round(start[:, 1]).astype(int), 0, h - 1), np.clip(np.round(start[:, 0]).astype(int), 0, w - 1)].astype(np.float64)
    start, got = center(start, first, 0.5 * r)
    middle = np.maximum(got[:, len(side) // 2], 1e-6)
    wide0 = np.clip(got.sum(1) * gap / np.maximum(got.max(1), 1e-6), 0, r)
    halves = []
    for sign in (1, -1):
        p, v, live = start.copy(), sign * first, np.ones(n, bool)
        run = middle.copy()
        ps, ws, on = [], [], []
        for _ in range(longest):
            q = p + v * step
            f = way[np.clip(np.round(q[:, 1]).astype(int), 0, h - 1), np.clip(np.round(q[:, 0]).astype(int), 0, w - 1)].astype(np.float64)
            f *= np.where((f * v).sum(1) < 0, -1, 1)[:, None]
            turn = np.arctan2(v[:, 0] * f[:, 1] - v[:, 1] * f[:, 0], (v * f).sum(1))
            turn = np.clip(turn, -TURN, TURN) * 0.7
            c, s = np.cos(turn), np.sin(turn)
            v2 = np.stack([v[:, 0] * c - v[:, 1] * s, v[:, 0] * s + v[:, 1] * c], 1)
            q, got = center(p + v2 * step, v2, 0.35 * step)
            now = got.max(1)
            inq = (q[:, 0] > -0.5) & (q[:, 1] > -0.5) & (q[:, 0] < w - 0.5) & (q[:, 1] < h - 0.5)
            live &= inq & (now > keep * run) & (now > least)
            if not live.any():
                break
            run = np.where(live, 0.8 * run + 0.2 * now, run)
            moved = q - p
            size = np.maximum(np.hypot(moved[:, 0], moved[:, 1]), 1e-6)
            v = np.where(live[:, None], 0.5 * v2 + 0.5 * moved / size[:, None], v)
            v /= np.maximum(np.hypot(v[:, 0], v[:, 1]), 1e-6)[:, None]
            p = np.where(live[:, None], q, p)
            ps.append(p.copy())
            ws.append(np.clip(got.sum(1) * gap / np.maximum(got.max(1), 1e-6), 0, r))
            on.append(live.copy())
        halves.append((np.array(ps).reshape(-1, n, 2), np.array(ws).reshape(-1, n), np.array(on).reshape(-1, n).sum(0)))
    out = []
    for i in range(n):
        (pa, wa, ka), (pb, wb, kb) = halves
        a, b = int(ka[i]), int(kb[i])
        pts = np.concatenate([pb[:b, i][::-1], start[i:i + 1], pa[:a, i]])
        for _ in range(EVEN if len(pts) > 2 else 0):
            pts[1:-1] = 0.25 * pts[:-2] + 0.5 * pts[1:-1] + 0.25 * pts[2:]
        out.append((pts, np.concatenate([wb[:b, i][::-1], wide0[i:i + 1], wa[:a, i]]), float(power[i])))
    return out
