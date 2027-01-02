"""まっすぐな物（窓枠、棚、床、段、柱）の線を、まっすぐ 1 本で端まで引き直す。

読んだ道は、間に影や木目があるたびに切れ、段の角は光の縁と 2 本に割れる。人は定規の線を途中で止めないので、同じ直線に
乗る切れ端をまとめ、両脇の色の違いか暗い筋が続く所まで伸ばし、重なる線は 1 本にする。
値はどれも私の推測。長さは元の絵の画素。
"""
from __future__ import annotations

import numpy as np

from atelier.dev.pro_flow.line_paths import headings, length_of, resample, spans, steady

AWAY = 8              # 人物のそばとみる幅（元の絵の画素）
PIECE = 16.0          # まっすぐな切れ端とみる長さの下限
OFF = 1.3             # まっすぐとみる、直線からのずれ
SHORTEST = 0.07       # 引き直す直線の長さの下限（絵の短い辺の倍）
BESIDE = 2.6          # 同じ直線の切れ端とみる、横のずれ
SAME = 0.9992         # 同じ直線の切れ端とみる、向きの揃い方（cos）
SEEN = (3.0, 1.2)     # 線が続いているとみる、両脇の色の違いと、筋の深さ（Lab）
CORNER = 0.85         # 角とみる、折れた先の向きの揃い方（cos）
HOLE = 9.0            # 続いているとみてよい、途中の見えない長さ
OWN = 0.55            # 直線のうち、読んだ道が乗っている割合の下限（色の違いだけをたどって、本の並びを横切らない）
TRUE = (0.1, 0.006, 0.8)   # まっすぐな物の縁とみる、直線からの縁の揺れ（下限と、長さに掛ける倍率と、上限）。毛や体の縁は、短く見ればまっすぐでも揺れている
FRONT = 10.0          # 途切れた所を手前の物とみる、両脇のどちらの色からも違う度合い（Lab）
MEET = 7.0            # 角と突き当たりで、端を相手の線に合わせる距離
MANY = (12, 0.25)     # まっすぐな物のある絵とみる直線の数と、それより少ない絵でも引き直す長さ（絵の短い辺の倍）。動物の体にも、短く見ればまっすぐな所はある
SURE = 0.8            # 直線のうち、見えている割合の下限


def rule(paths, lab, unit=4.0, body=None):
    """paths [(点 (y, x), 濃さと太さ)] のまっすぐな所を引き直して返す。lab は元の絵の大きさの色、unit は道の座標の倍率。
    body は人物の画素。人物のそばの線は引き直さず、後ろの直線は人物の手前で止める"""
    from scipy import ndimage as nd
    h, w = lab.shape[:2]
    soft = [nd.gaussian_filter(lab[..., c], 0.8) for c in range(3)]
    whole = [(resample((p + 0.5) / unit - 0.5), b) for p, b in paths]
    near = None if body is None else nd.binary_dilation(body, iterations=AWAY)
    pieces = []
    for q, _b in whole:
        for s, e in straight(q):
            one = q[s:e]
            middle = np.rint(one[len(one) // 2]).astype(int).clip(0, (h - 1, w - 1))
            if near is None or not near[tuple(middle)]:
                pieces.append(one)
    pieces.sort(key=lambda q: -length_of(q))
    alive = [True] * len(pieces)
    ends = np.array([(q[0], q[-1]) for q in pieces]) if pieces else np.zeros((0, 2, 2))
    ruled = []
    for i, first in enumerate(pieces):
        if not alive[i]:
            continue
        points = first
        for _again in range(3):   # 乗る切れ端が増えると向きが確かになるので、もう一度集める
            middle, way = _fit(points)
            side = np.array([-way[1], way[0]])
            head = ends[:, 1] - ends[:, 0]
            head = head / np.maximum(np.hypot(*head.T), 1e-6)[:, None]
            off = np.abs((ends - middle) @ side).max(1)
            mine = [j for j in range(len(pieces)) if (alive[j] or j == i) and off[j] < BESIDE and abs(head[j] @ way) > SAME - 0.02 / length_of(pieces[j])]
            points = np.concatenate([pieces[j] for j in mine] or [first])
        size = _shown(points, sorted((first[[0, -1]] - middle) @ way), middle, way, side, soft, (h, w), body)
        if size is None or size[1] - size[0] < SHORTEST * min(h, w):
            continue
        if any(abs((middle + way * t - m) @ np.array([-d[1], d[0]])) < BESIDE for m, d, lo, hi in ruled if abs(way @ d) > 0.998
               for t in (np.mean(size),) if lo - 4 < (middle + way * t - m) @ d < hi + 4):   # もう引いた直線のすぐ脇
            continue
        for j in mine:   # 途中で切れた先の切れ端は、別の直線として後で見る
            alive[j] = not size[0] - 4 < (ends[j].mean(0) - middle) @ way < size[1] + 4
        alive[i] = False
        ruled.append((middle, way, *size))
    if len(ruled) < MANY[0]:
        ruled = [r for r in ruled if r[3] - r[2] > MANY[1] * min(h, w)]
    if not ruled:
        return paths
    kept = []
    ruled = _meeting(ruled)
    tips = np.array([m + d * t for m, d, lo, hi in ruled for t in (lo, hi)])
    bands, tail = [[] for _r in ruled], {}
    for (p, band), (q, _b) in zip(paths, whole):
        head = headings(q) if len(q) > 2 else np.zeros_like(q)
        on = np.zeros(len(q), bool)
        for k, (m, d, lo, hi) in enumerate(ruled):
            t, off = (q - m) @ d, (q - m) @ np.array([-d[1], d[0]])
            by = (np.abs(off) < 1.25 * BESIDE) & (t > lo - 3) & (t < hi + 3) & (np.abs(head @ d) > 0.94)
            by = steady(by, 2) if len(by) > 2 else by
            for s, e in spans(by):   # 直線を斜めに横切る別の線（柱の前の指など）は、直線の切れ端ではない
                if abs(off[e - 1] - off[s]) > 1.5 * BESIDE:
                    by[s:e] = False
                    cross = t[s + int(np.abs(off[s:e]).argmin())]   # 手前の物の縁なので、直線の端はその手前で止める
                    if off[s] * off[e - 1] < 0 and min(cross - lo, hi - cross) < 3 * MEET < hi - lo:
                        tail[k] = (lo, cross) if hi - cross < cross - lo else (cross, hi)
            if by.any() and np.median(np.abs(off)[by]) > OFF and length_of(q) - by.sum() / len(q) * length_of(q) > 3 * MEET:
                continue   # すぐ脇を通って、その先まで続く別の線。切ると段になる
            on |= by
            if by.any():
                bands[k].append(band[np.linspace(0, len(band) - 1, len(q)).astype(int)[by]])
        if not on.any():
            kept.append((p, band))
            continue
        for s, e in spans(~on):
            a, b = (int(round(v / len(q) * len(p))) for v in (s, e))
            size = length_of(q[s:e])
            if size > 5 and not (size < 2 * MEET and all(np.hypot(*(tips - v).T).min() < MEET for v in (q[s], q[e - 1]))):   # 引き直した角に残る、丸い角の切れ端
                kept.append((p[a:b], band[a:b]))
    for k, ((m, d, lo, hi), band) in enumerate(zip(ruled, bands)):
        lo, hi = tail.get(k, (lo, hi))
        line = m + d * np.arange(lo, hi + 0.01, 0.25)[:, None]
        usual = np.median(np.concatenate(band), 0) if band else np.array([0.6, 5.0])
        kept.append(((line + 0.5) * unit - 0.5, np.tile(np.maximum(usual, (0.5, 4.0)), (len(line), 1))))
    return [(p, b) for p, b in kept if len(p) > 3]


def _meeting(ruled):
    """引き直した直線の端を、近くで交わる直線の上に合わせる。角は 1 点で閉じ、突き当たりははみ出さない"""
    out = [list(r) for r in ruled]
    for i, (m, d, lo, hi) in enumerate(ruled):
        for end, tip in ((2, lo), (3, hi)):
            best = MEET
            for j, (n, e, a, b) in enumerate(ruled):
                turn = d[0] * e[1] - d[1] * e[0]
                if j == i or abs(turn) < 0.35:
                    continue
                gap = n - m
                t, u = (gap[0] * e[1] - gap[1] * e[0]) / turn, (gap[0] * d[1] - gap[1] * d[0]) / turn
                if abs(t - tip) < best and a - MEET < u < b + MEET and lo + 8 < t + (end == 2) * 1e9 and t < hi - 8 + (end == 3) * 1e9:
                    best = abs(t - tip)
                    out[i][end] = t
    return [tuple(r) for r in out]


def _wavers(t, line, side, soft):
    """縁（色が一番急に変わる所）の、直線からの揺れ"""
    from scipy import ndimage as nd
    off = np.arange(-4, 4.01, 0.25)
    at = (line[:, None] + off[None, :, None] * side).reshape(-1, 2).T
    seen = np.stack([nd.map_coordinates(c, at, order=1, mode="nearest").reshape(len(t), -1) for c in soft], -1)
    steep = np.linalg.norm(np.gradient(nd.gaussian_filter1d(seen, 1.0, axis=0), 0.25, axis=1), axis=2)
    peak = nd.median_filter(off[(steep * np.exp(-(off / 3) ** 2)).argmax(1)], 5)
    return float(np.sqrt(np.mean((peak - np.median(peak)) ** 2)))


def _fit(points):
    middle = points.mean(axis=0)
    return middle, np.linalg.svd(points - middle, full_matrices=False)[2][0]


def straight(q):
    """道の中の、まっすぐな区間（始め, 終わりの次）。両端は、道の端か、はっきり折れた角。なだらかに曲がって続く所（髪、体、
    丸い物）から切り出した短い直線は、まっすぐな物ではない"""
    out, stack = [], [(0, len(q))]
    while stack:
        s, e = stack.pop()
        if e - s < PIECE:
            continue
        way = q[e - 1] - q[s]
        size = float(np.hypot(*way))
        if size < 1:
            m = (s + e) // 2
            stack += [(s, m), (m, e)]
            continue
        off = np.abs((q[s:e] - q[s]) @ np.array([-way[1], way[0]])) / size
        k = int(off.argmax())
        if off[k] < OFF:
            if all(_ends_there(q, s, e, way / size, end) for end in (0, 1)):
                out.append((s, e))
        elif 0 < k < e - s - 1:
            stack += [(s, s + k), (s + k, e)]
    return out


def _ends_there(q, s, e, way, end):
    """まっすぐな区間が、そこで終わっているか（道の端に近いか、角で折れる）"""
    after = q[e:e + 12] if end else q[max(0, s - 12):s]
    if len(after) < 8:
        return True
    d = after[-1] - after[0]
    return abs(d @ way) < CORNER * max(float(np.hypot(*d)), 1e-6)


def _shown(points, first, middle, way, side, soft, size, body=None):
    """直線の上で、線が続いて見える範囲（始め, 終わり。middle からの長さ）。first は一番長い切れ端の両端の位置。確かでなければ None"""
    from scipy import ndimage as nd
    h, w = size
    t = np.arange(-1.5 * max(h, w), 1.5 * max(h, w))
    line = middle + way * t[:, None]
    inside = ((line > 2) & (line < (h - 3, w - 3))).all(1)
    t, line = t[inside], line[inside]
    if len(t) < 8:
        return None

    def seen(r):
        return np.stack([nd.map_coordinates(c, (line + r * side).T, order=1, mode="nearest") for c in soft], 1)
    one, two, core = seen(2.5), seen(-2.5), np.minimum.reduce([seen(r)[:, 0] for r in (-0.7, 0, 0.7)])
    step = nd.gaussian_filter1d(one - two, 2.0, axis=0)
    dip = nd.gaussian_filter1d(np.minimum(one[:, 0], two[:, 0]) - core, 2.0)
    mine = (points - middle) @ way
    own = np.zeros(len(t), bool)
    own[np.searchsorted(t, mine).clip(0, len(t) - 1)] = True
    usual = np.median(step[own], axis=0)
    norm = max(float(np.linalg.norm(usual)), 1e-6)
    strong = np.linalg.norm(step, axis=1)
    alike = (step @ usual) / np.maximum(strong * norm, 1e-6) > 0.6
    deep = max(SEEN[1], 0.5 * float(np.median(dip[own])))
    shown = own | (strong > max(SEEN[0], 0.5 * norm)) & alike | (dip > deep)
    shown = nd.binary_closing(np.pad(shown, 4), np.ones(5, bool))[4:-4]
    here = (one + two) / 2
    front = ~shown & (np.linalg.norm(one - two, axis=1) < FRONT)   # 桟や柱が手前を横切る所。両脇が同じ、別の色になる
    for beside in (one, two):
        front &= np.linalg.norm(here - np.median(beside[own], axis=0), axis=1) > FRONT
    front = nd.binary_opening(front, np.ones(2, bool))
    far = np.flatnonzero(own)[[0, -1]]
    for end, past in ((far[0], t < t[far[0]]), (far[1], t > t[far[1]])):   # 読んだ道の先で、両脇とも別の色になったら、別の物の上
        on = slice(max(0, end - 8), end + 9)
        front |= past & np.logical_and.reduce([np.linalg.norm(b - np.median(b[on], axis=0), axis=1) > 1.5 * FRONT for b in (one, two)])
    if body is not None:
        at = np.clip(np.rint(middle + t[:, None] * way).astype(int), 0, (size[0] - 1, size[1] - 1))
        inside = body[at[:, 0], at[:, 1]]
        shown &= ~inside
    a, b = np.searchsorted(t, (first[0], first[1]))
    b = min(b, len(t) - 1)
    for sign in (-1, 1):   # 途切れるまで伸ばす。同じ直線に乗っていても、間に何も見えない切れ端は別の物
        k, last, hole = (a, a, 0) if sign < 0 else (b, b, 0)
        while 0 <= k < len(t):
            if front[k] or body is not None and inside[k]:
                break
            hole = 0 if shown[k] else hole + 1
            last = k if shown[k] else last
            if hole > HOLE:
                break
            k += sign
        a, b = (last, b) if sign < 0 else (a, last)
    part = shown[a:b + 1]
    if b - a < 8 or part.mean() < SURE or own[a:b + 1].mean() < OWN:
        return None
    if _wavers(t[a:b + 1], line[a:b + 1], side, soft) > min(TRUE[0] + TRUE[1] * (b - a), TRUE[2]):
        return None
    return float(t[a]), float(t[b])
