"""描き込みラフの、鉛筆で軽く入れる面の影。画面も模型も使わない。

面を端から 1 行ずつ、同じ間隔の平行線で埋めると、印刷した網のように見えた。人は手首を支点に、向きのそろった短い線を
何本かまとめて引き、少し手をずらして次の組を重ねる。ここでも、暗い所に組を置いて、組ごとに向き・間隔・長さを変える。
指やベルトのような小さい面には入れない（影ではなく、折れ線の屑に見えた）。
値はどれも私の推測。長さは絵の短い辺の倍。
"""
from __future__ import annotations

import math

import numpy as np

HAND = 0.95               # 線の向き（ラジアン、右上がり。右手で楽に引ける向き）
TILT = 0.14               # 組ごとの向きの散り
GROUP = 0.075             # 組と組の間の目安
LONG = (0.055, 0.125)     # 線の長さの範囲
GAP = 0.0105              # 組の中の線の間隔の目安
COUNT = (6, 11)           # 組の中の線の本数
THICK = 0.014             # 影を入れる面の、一番細い所の半分の太さの下限
AREA = 0.012              # 影を入れる面の広さの下限（短い辺の 2 乗の倍）
DARK = (0.42, 0.2)        # 影とみる暗さ（絵の一番暗い所から明るい所までの、暗い側のこの割合）。後ろの方は、向きを変えてもう 1 度重ねる
AROUND = 0.16             # まわりの明るさを見る広さ
STAND = 0.1               # まわりより暗いとみる差（絵の明るさの幅の倍）
PRESS = (0.16, 0.34)      # 筆圧の範囲


def strokes(picture, paths, scale):
    """影の鉛筆のストローク（元の絵の画素）。paths は描き込みラフの形の線の道（点 (y, x)、元の絵の scale 倍）。線をまたいで影を入れない"""
    from scipy import ndimage as nd
    from atelier.ai import rough_strokes
    w, h = picture.size
    unit = min(w, h)
    light = nd.gaussian_filter(np.asarray(picture.convert("L"), np.float32), 0.006 * unit)
    low, high = np.percentile(light, (4, 92))
    if high - low < 25:
        return []
    around = nd.gaussian_filter(light[::4, ::4], AROUND * unit / 4, mode="nearest")
    around = np.repeat(np.repeat(around, 4, 0), 4, 1)[:h, :w]
    below = light < around - STAND * (high - low)   # 空や壁のゆるい明るさの移りは影ではない。まわりより暗い面だけ
    walls = np.zeros((h, w), bool)
    for p in paths:
        q = np.clip(np.rint((p + 0.5) / scale - 0.5).astype(int), 0, (h - 1, w - 1))
        walls[q[:, 0], q[:, 1]] = True
    walls = nd.binary_dilation(walls)
    rng = np.random.default_rng(11)
    out = []
    width = 1.15 * max(rough_strokes.MIN_WIDTH, unit * rough_strokes.WIDTH_SHARE)
    for turn, share in enumerate(DARK):
        place = _places(below & (light < low + share * (high - low)), walls, unit)
        for y, x in _spots(place, (1.0 + 0.35 * turn) * GROUP * unit, rng):
            out += _group(y, x, HAND + 0.5 * turn, place, walls, unit, width, rng, rough_strokes)
    return out


def _places(dark, walls, unit):
    """影を入れる面。線で囲まれた小さい所と、細い所を除く"""
    from scipy import ndimage as nd
    dark = nd.binary_opening(dark, iterations=max(1, round(0.004 * unit)))
    deep = nd.distance_transform_edt(dark & ~walls)
    marks, n = nd.label(dark & ~walls)
    size = np.bincount(marks.ravel(), minlength=n + 1)
    thick = nd.maximum(deep, marks, np.arange(n + 1)) if n else np.zeros(1)
    keep = (size > AREA * unit * unit) & (np.asarray(thick) > THICK * unit)
    keep[0] = False
    return keep[marks]


def _spots(place, far, rng):
    """組を置く所を、隣から隣へ手を運ぶ順に"""
    at = np.argwhere(place)
    if not len(at):
        return []
    at = at[rng.permutation(len(at))[:6000]].astype(float)
    chosen = []
    for p in at:
        if not chosen or np.hypot(*(np.array(chosen) - p).T).min() > far * rng.uniform(0.75, 1.2):
            chosen.append(p)
    left = np.array(chosen)
    here = left[np.argmin(left.sum(1))]
    out = []
    while len(left):
        k = int(np.argmin(np.hypot(*(left - here).T)))
        here = left[k]
        out.append(tuple(here))
        left = np.delete(left, k, 0)
    return out


def _group(y, x, base, place, walls, unit, width, rng, rough):
    """手首を支点にした、向きのそろった何本かの線。引いた所が面から出たら、そこで手を離す"""
    angle = base + rng.normal(0, TILT)
    way = np.array([-math.sin(angle), math.cos(angle)])
    side = np.array([way[1], -way[0]])
    count = int(rng.integers(*COUNT))
    size = rng.uniform(*LONG) * unit
    bow = rng.uniform(0.03, 0.09) * rng.choice((-1, 1))   # 組の中では、弧の向きがそろう
    press = rng.uniform(*PRESS)
    out, at = [], -0.5 * count * GAP * unit
    slip = 0.0
    for i in range(count):
        at += GAP * unit * rng.uniform(0.6, 1.5)
        slip += rng.normal(0, 0.06) * size
        long = size * rng.uniform(0.7, 1.15) * (0.75 + 0.25 * math.sin(math.pi * (i + 0.5) / count))   # 組の端の線は短い
        turn = rng.normal(0, 0.03)
        t = np.linspace(-0.5, 0.5, max(6, int(long / 3)))
        run = np.array([y, x]) + side * at + (t[:, None] * long + slip) * (way + turn * side) + (bow * long * (4 * t ** 2 - 1))[:, None] * side
        k = np.rint(run).astype(int)
        ok = ((k >= 0) & (k < place.shape)).all(1)
        ok[ok] = place[k[ok, 0], k[ok, 1]]
        middle = len(t) // 2
        if not ok[middle]:
            on = np.flatnonzero(ok)
            if not len(on):
                continue
            middle = int(on[np.argmin(np.abs(on - middle))])
        off = np.flatnonzero(~ok)
        s = int(off[off < middle].max()) + 1 if (off < middle).any() else 0
        e = int(off[off > middle].min()) if (off > middle).any() else len(t)
        run = run[s:e]
        if len(run) < 5 or (e - s) / len(t) * long < 0.3 * LONG[0] * unit:
            continue
        u = np.linspace(0, 1, len(run))
        force = press * rng.uniform(0.75, 1.2) * np.clip(u / 0.12, 0.5, 1) * np.clip((1 - u) / 0.6, 0.15, 1) ** 0.7   # 置いて、払う
        out.append({"tool": rough.TOOL, "color": rough.COLOR, "width": width, "what": "調子",
                    "points": [(float(b), float(a), float(v)) for (a, b), v in zip(run, force)]})
    return out
