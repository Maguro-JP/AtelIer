"""線画の最後に重ねる影の斜線。清書には入れない。

値はどれも私の推測。
"""
from __future__ import annotations

import math

import numpy as np

from atelier.dev.pro_flow.line_paths import headings, resample

SHADE_GAP = 0.0092    # 影の斜線の間隔（絵の短い辺の倍）。線ごとに 0.75〜1.35 倍に散らす
SHADE_WIDE = 1.5      # 引いてよい所の分からない絵（室内、動物）で、間隔を広げる倍率（絵の全体に引くと込み合う）
SHADE_LONG = (0.035, 0.085)   # 影の斜線の長さの範囲（同じ）
SHADE_NEAR = 0.045     # 影とみるときに比べる、近くの広さ（同じ）
SHADE_BEND = 0.3      # 1 本の斜線の曲がりの上限（ラジアン）
PLANE_NEAR = 0.03      # 面を囲む線を探す、影からの距離（絵の短い辺の倍）
SWING = 0.12           # 1 つの影の中で変えてよい向き（ラジアン）
PLANE_LEAST = 0.4      # まわりの線のうち、まっすぐな線がこの割合より多ければ、平らな面とみる
SHADE_TILT = 27.0     # 近くの線の向きから、斜線を傾ける角度（度）


def shadow_lines(picture, paths, scale, paper=2.0, where=None, color=(48, 47, 52)):
    """影の斜線。同じ色の面の中の暗い側に、近くの輪郭としわの向きへ沿った線を、隣の線をまねて 1 本ずつ引く。
    長さ・間隔・端・曲がりは線ごとに少し違う（前は面ごとに 1 つの向き・同じ間隔・同じ長さの直線で、機械の線に見えた）。
    where は引いてよい所（真偽の配列。None なら全体）"""
    from scipy import ndimage as nd
    from atelier.ai import ink_shadow
    w, h = picture.size
    unit = min(w, h)
    light = nd.gaussian_filter(np.asarray(picture.convert("L"), np.float32), max(1.8, unit * 0.005))
    plain, keys = ink_shadow.hue_labels(picture)
    place = np.zeros((h, w), bool)
    for key in keys:
        one = plain == key if where is None else (plain == key) & where
        if one.sum() < w * h * 0.001:
            continue
        low, mid, high = np.percentile(light[one], [12, 42, 75])
        if high - low >= 14:   # 暗い服は影ではない。同じ面の中に明るい側と暗い側がある所だけ
            share = nd.gaussian_filter(one.astype(np.float32), unit * SHADE_NEAR)
            around = nd.gaussian_filter(np.where(one, light, 0), unit * SHADE_NEAR) / np.maximum(share, 1e-3)
            fall = light < around - max(3.0, 0.12 * (high - low))   # 壁のゆるい明るさの移りは影ではない。近くより暗い所だけ
            place |= nd.binary_opening(one & (light < mid) & fall, iterations=max(1, round(unit * 0.004)))
    marks, n = nd.label(place)
    place &= (np.bincount(marks.ravel(), minlength=n + 1) > unit * unit * 0.0018)[marks]
    drawn = np.ones((h, w), bool)
    turn = np.zeros((2, h, w), np.float32)
    for p, _seen in paths:
        q = np.clip(np.rint((p + 0.5) / scale - 0.5).astype(int), 0, (h - 1, w - 1))
        t = headings(p)
        drawn[q[:, 0], q[:, 1]] = False
        np.add.at(turn[0], (q[:, 0], q[:, 1]), t[:, 1] ** 2 - t[:, 0] ** 2)
        np.add.at(turn[1], (q[:, 0], q[:, 1]), 2 * t[:, 0] * t[:, 1])
    place &= nd.distance_transform_edt(drawn) > max(2.0, unit * 0.004)
    if not place.any():
        return []
    turn = np.stack([nd.gaussian_filter(c, unit * 0.03, truncate=6) for c in turn])
    angle = 0.5 * np.arctan2(turn[1], turn[0]) + math.radians(SHADE_TILT)
    flat = _planes(place, paths, scale, unit, angle)
    rng = np.random.default_rng(7)
    gap = SHADE_GAP * unit * (SHADE_WIDE if where is None else 1)
    taken = np.zeros((h, w), bool)   # 引いた線から、間隔の下限より近い所
    disk = np.hypot(*np.mgrid[-int(gap) - 1:int(gap) + 2, -int(gap) - 1:int(gap) + 2]) <= 0.7 * gap
    reach = disk.shape[0] // 2

    def free(p):
        y, x = int(round(p[0])), int(round(p[1]))
        return 0 <= y < h and 0 <= x < w and place[y, x] and not taken[y, x]

    def flow(p, size):
        sides, start = [], float(angle[int(round(p[0])), int(round(p[1]))])
        for sign in (1, -1):
            q, run, last = np.array(p, float), [], None
            bow = 0.0 if flat[int(round(p[0])), int(round(p[1]))] else rng.normal(0, 0.0022)
            while len(run) < size / 2 and free(q):
                a = float(angle[int(round(q[0])), int(round(q[1]))]) + bow * len(run)
                d = np.array([math.sin(a), math.cos(a)]) * sign
                if last is not None and d @ last < 0:
                    d = -d
                run.append(q.copy())
                last = d
                q = q + d
                if abs(math.remainder(a - start, math.pi)) > SHADE_BEND:   # 向きの変わり目で「へ」の字に折れない
                    break
            sides.append(run)
        return np.array(sides[1][::-1] + sides[0][1:]) if sides[1] else np.zeros((0, 2))
    out = []
    seeds = np.argwhere(place)
    seeds = seeds[np.argsort(light[seeds[:, 0], seeds[:, 1]] + rng.uniform(0, 12, len(seeds)))]   # 暗い所から
    least, most = (v * unit for v in SHADE_LONG)
    for first in seeds[::max(1, int(gap))]:
        queue = [(first.astype(float), float(rng.uniform(least, most)))]
        while queue:
            p, size = queue.pop(0)
            if not free(p):
                continue
            run = flow(p, size)
            if len(run) < 0.7 * least:
                continue
            k = np.clip(np.rint(run).astype(int), 0, (h - 1, w - 1))
            for y, x in k[::max(1, reach // 2)]:
                y0, x0 = max(0, y - reach), max(0, x - reach)
                part = taken[y0:y + reach + 1, x0:x + reach + 1]
                part |= disk[y0 - y + reach:y0 - y + reach + part.shape[0], x0 - x + reach:x0 - x + reach + part.shape[1]]
            t = np.linspace(0, 1, len(run))
            shake = nd.gaussian_filter1d(rng.normal(0, 1, len(run)), 9, mode="nearest") * 1.4
            line = run + headings(run)[:, ::-1] * (1, -1) * shake[:, None]
            wide = (0.55 + 0.45 * np.sin(math.pi * np.clip(t * 1.15 + 0.1, 0, 1)) ** 0.6) * np.clip((1 - t) / 0.35, 0.25, 1)
            at = (line + 0.5) * paper - 0.5
            width = paper * unit * 0.0011 * float(rng.uniform(0.85, 1.15))
            out.append({"tool": "gpen", "color": tuple(color), "width": round(max(1.4, width), 2), "what": "線で入れる影",
                        "points": [(round(float(x), 2), round(float(y), 2), round(float(max(0.2, v)), 3)) for (y, x), v in zip(at[::2], wide[::2])]})
            middle = run[len(run) // 2]
            a = float(angle[int(round(middle[0])), int(round(middle[1]))])
            for sign in (1, -1):   # 次の線は、引いた線の隣から
                step = gap * rng.uniform(0.75, 1.35) * sign
                slip = rng.normal(0, 0.12) * len(run)
                queue.append((middle + step * np.array([math.cos(a), -math.sin(a)]) + slip * np.array([math.sin(a), math.cos(a)]),
                              float(np.clip(size * rng.uniform(0.75, 1.3), least, most))))
    return out


def _planes(place, paths, scale, unit, angle):
    """まわりがまっすぐな線で囲まれた平らな面（机、箱、壁）の影は、面の一番長い辺と同じ向きの、曲がらない線で引く。
    まわりの線の向きを場所ごとに混ぜると、角のたびに向きが変わり、扇の形に広がった。angle を書き換え、平らな面の画素を返す"""
    from scipy import ndimage as nd
    from atelier.dev.pro_flow.line_rule import straight
    h, w = place.shape
    long, bent = np.zeros((2, h, w), np.float32), np.zeros((h, w), np.float32)
    for p, _seen in paths:
        q = resample((p + 0.5) / scale - 0.5) if len(p) > 3 else p
        runs = straight(q) if len(p) > 3 else []
        k = np.clip(np.rint(q).astype(int), 0, (h - 1, w - 1))
        bent[k[:, 0], k[:, 1]] = 1
        for s, e in runs:
            way = q[e - 1] - q[s]
            way = way / max(float(np.hypot(*way)), 1e-6)
            at = k[s:e]
            bent[at[:, 0], at[:, 1]] = 0
            long[0][at[:, 0], at[:, 1]], long[1][at[:, 0], at[:, 1]] = way[1] ** 2 - way[0] ** 2, 2 * way[0] * way[1]
    marks, n = nd.label(place)
    flat = np.zeros((h, w), bool)
    reach = max(3, round(PLANE_NEAR * unit))
    for i, where in enumerate(nd.find_objects(marks), 1):
        box = tuple(slice(max(0, v.start - reach), v.stop + reach) for v in where)
        near = nd.distance_transform_edt(marks[box] != i) <= reach
        one, two = long[0][box][near], long[1][box][near]
        on = one ** 2 + two ** 2 > 0.5
        inner = marks[box] == i
        mean = 0.5 * math.atan2(np.sin(2 * angle[box][inner]).mean(), np.cos(2 * angle[box][inner]).mean())
        turn = (angle[box] - mean + math.pi / 2) % math.pi - math.pi / 2
        angle[box][inner] = mean + np.clip(turn, -SWING, SWING)[inner]   # 1 つの影の中では、線の向きをほとんど変えない
        if on.sum() < PLANE_LEAST * (on.sum() + (bent[box][near] > 0).sum()) or on.sum() < 0.5 * math.sqrt(near.sum()):
            continue
        ways = np.arctan2(two[on], one[on])
        bins = np.histogram(ways, 36, (-math.pi, math.pi))[0]
        bins = bins + np.roll(bins, 1) + np.roll(bins, -1)
        peak = -math.pi + (int(bins.argmax()) + 0.5) * math.pi / 18
        close = np.cos(ways - peak) > 0.9
        turn = 0.5 * math.atan2(np.sin(ways[close]).mean(), np.cos(ways[close]).mean())
        angle[box][marks[box] == i] = turn
        flat |= marks == i
    return flat
