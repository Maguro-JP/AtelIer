"""眉を 1 本の線として読む。画面も模型も使わない。

眉は前髪の下に透けて見え、髪の筋と同じ計算で線を選ぶと、筋で切れ、筋とつながって箱や枠の形になった。
ここでは、目の上だけを目を結ぶ線に沿った向きにならし、縦に走る髪の筋を打ち消して、横へ続く濃い帯を 1 本の道として読む。
値はどれも私の推測。長さの割合は 2 つの目の間の倍。
"""
from __future__ import annotations

import numpy as np

FINE = 110            # 読むときの、2 つの目の間の点の数
WIDE = (-0.34, 0.5)   # 目の点から見た、眉を探す横の範囲（内側、外側）
HIGH = (0.2, 0.64)    # 同じく、上の範囲
HALVES = (0.008, 0.014, 0.022, 0.032)   # 眉の太さの半分として試す値
SLOPES = np.linspace(-0.8, 0.8, 13)     # 眉の傾きとして試す値（外へ行くほど下がるのが負）
ALONG = 0.05          # 髪の筋を打ち消すために、眉の向きにならす長さ
CLEAR, FULL = 2.5, 14.0   # 眉の濃さとみる、両脇より暗い度合いの下限と、これより濃くても同じに数える値（明るさ、Lab）
ENDS, SURE = 0.6, 5.0   # 眉の先とみる濃さ（真ん中の倍）と、眉と言える濃さの下限
OFF = 0.02            # 弧から外れてよい幅
SAG = 0.014           # 真ん中が両端より下がっている形は、眉ではなく髪の筋
TRIES = 2             # 眉の形でない帯を除いて、探し直す回数
LID = 0.06            # まぶたの線からこれより近い所は、二重の線とみて眉にしない
BEND = 4.0            # 道が 1 段上下することへの引き
SHORT = 0.13          # 眉とみる長さの下限


def read(picture, eyes, black):
    """[(眉の道 (y, x)、元の絵の画素、内から外へ), 点ごとの太さ]。eyes は 2 つの目の点 [(x, y)]、
    black はまつ毛とまぶたの線の黒（真偽の配列、元の絵の何倍でもよい）"""
    from skimage.color import rgb2lab
    gap = float(np.hypot(*(eyes[1] - eyes[0])))
    if gap < 24:
        return []
    light = rgb2lab(np.asarray(picture.convert("RGB")))[..., 0]
    along = (eyes[1] - eyes[0]) / gap
    up = np.array([along[1], -along[0]])
    up = up if up[1] < 0 else -up
    out = []
    for eye, way in zip(eyes, (-along, along)):
        got = _one(light, black, eye, way, up, gap)
        if got is not None:
            out.append(got)
    return out


def _one(light, black, eye, way, up, gap):
    from scipy import ndimage as nd
    us, vs = np.arange(WIDE[0] - 0.1, WIDE[1] + 0.1, 1 / FINE), np.arange(HIGH[0] - 0.1, HIGH[1] + 0.1, 1 / FINE)
    v, u = np.meshgrid(vs, us, indexing="ij")
    at = [eye[k] + gap * (u * way[k] + v * up[k]) for k in (1, 0)]
    seen = nd.map_coordinates(light, at, order=1, mode="nearest")
    depth = _bands(seen)
    calm = (vs < HIGH[0]) | (vs > HIGH[1])
    depth[calm] = 0
    depth[:, (us < WIDE[0]) | (us > WIDE[1])] = 0
    k = max(1, black.shape[0] // light.shape[0])
    lid = nd.map_coordinates(nd.maximum_filter(black, k)[::k, ::k].astype(np.float32), at, order=1, mode="constant") > 0.3
    top = np.where(lid.any(0), len(vs) - 1 - lid[::-1].argmax(0), -99)   # 列ごとの、まぶたの線の一番上
    top = nd.maximum_filter1d(top, int(2 * LID * FINE) + 1)
    depth[np.arange(len(vs))[:, None] < top[None] + LID * FINE] = 0
    for _again in range(TRIES):
        path = _best_way(np.minimum(depth, FULL) - CLEAR)
        if path is None:
            return None
        got = _brow(seen, depth, *path)
        if got is not None:
            cols, rows, wide = got
            return np.stack([nd.map_coordinates(a, (rows, cols), order=1) for a in at], 1), wide * gap / FINE
        for x, y in zip(*path):   # 眉でなかった筋を除いて、次に濃い帯を探す
            depth[max(0, y - int(OFF * FINE)):y + int(OFF * FINE) + 1, x] = 0
    return None


def _brow(seen, depth, cols, rows):
    """濃い帯の道から、眉の (列, 行, 太さ)。眉の形でなければ None"""
    from scipy import ndimage as nd
    deep = np.minimum(depth[rows, cols], FULL)
    keep = _arch(cols, rows, deep)
    if keep is None or (len(keep) - 1) / FINE < SHORT or np.median(deep[keep]) < SURE:
        return None
    cols, rows = cols[keep], rows[keep].astype(float)
    near = np.arange(-int(0.05 * FINE), int(0.05 * FINE) + 1)   # 向きにならす前の絵で、帯の真ん中と太さを測る
    across = nd.gaussian_filter1d(nd.map_coordinates(seen, (rows[:, None] + near, np.repeat(cols[:, None], len(near), 1)), order=1, mode="nearest"), 0.02 * FINE, axis=0)
    base = np.minimum(across[:, :near.size // 2 + 1].max(1), across[:, near.size // 2:].max(1))[:, None]
    dark = np.maximum(base - across, 0)
    dark = np.where(dark > 0.5 * dark.max(1, keepdims=True), dark, 0) * np.exp(-0.5 * (near / (0.025 * FINE)) ** 2)
    full = dark.sum(1)
    rows = rows + np.where(full > 0, (dark * near).sum(1) / np.maximum(full, 1e-6), 0)
    t = cols / FINE
    fit = np.polyfit(t, rows, 3, w=np.sqrt(full) + 1e-3)   # 前の髪の筋で上下した所も、1 つのなだらかな弧にそろえる
    if np.polyfit(t, rows, 2)[0] * np.ptp(t) ** 2 / 4 > SAG * FINE:
        return None
    return cols, np.polyval(fit, t), nd.gaussian_filter1d((dark > 0).sum(1).astype(float), 0.05 * FINE, mode="nearest")


def _arch(cols, rows, deep):
    """道のうち、眉の 1 つのなだらかな弧に乗る所の番号の列。髪の筋へ折れた先と、薄れた先は眉ではない"""
    use = np.ones(len(cols), bool)
    t = cols / FINE
    for _again in range(6):
        if use.sum() < 0.5 * SHORT * FINE:
            return None
        fit = np.polyval(np.polyfit(t[use], rows[use], 2, w=deep[use]), t)
        good = (np.abs(rows - fit) < OFF * FINE) & (deep > ENDS * np.median(deep[use]))
        edge = np.flatnonzero(np.diff(np.concatenate([[False], good, [False]]).astype(int)))
        if not len(edge):
            return None
        s, e = max(zip(edge[::2], edge[1::2]), key=lambda k: deep[k[0]:k[1]].sum())
        use = np.zeros(len(cols), bool)
        use[s:e] = True
    return np.flatnonzero(use)


def _bands(seen):
    """点ごとの、横へ続く濃い帯らしさ（両脇より暗い度合い）"""
    from scipy import ndimage as nd
    best = np.full(seen.shape, -np.inf)
    rows, cols = np.mgrid[:seen.shape[0], :seen.shape[1]].astype(float)
    middle = seen.shape[1] / 2
    for slope in SLOPES:
        flat = nd.map_coordinates(seen, (rows + slope * (cols - middle), cols), order=1, mode="nearest")
        flat = nd.gaussian_filter1d(flat, ALONG * FINE, axis=1, mode="nearest")
        got = np.full(seen.shape, -np.inf)
        for h in HALVES:
            n = max(1, int(round(h * FINE)))
            core = nd.uniform_filter1d(flat, 2 * n - 1, axis=0, mode="nearest")
            above, below = np.roll(core, -(2 * n + 1), 0), np.roll(core, 2 * n + 1, 0)
            got = np.maximum(got, np.minimum(above, below) - core)
        best = np.maximum(best, nd.map_coordinates(got, (rows - slope * (cols - middle), cols), order=1, mode="constant", cval=-99))
    return best


def _best_way(gain):
    """gain の和が一番大きくなる、左から右への道 (列, 行)。始めと終わりはどこでもよい"""
    tall, across = gain.shape
    total, back = np.zeros(gain.shape), np.full(gain.shape, 9, np.int8)
    total[:, 0] = gain[:, 0]
    for x in range(1, across):
        last = total[:, x - 1]
        ways = np.stack([np.concatenate([[-np.inf], last[:-1] - BEND]), last, np.concatenate([last[1:] - BEND, [-np.inf]])])
        which = ways.argmax(0)
        come = ways[which, np.arange(tall)]
        go = come > 0
        total[:, x] = gain[:, x] + np.where(go, come, 0)
        back[:, x] = np.where(go, which - 1, 9)
    y, x = np.unravel_index(total.argmax(), total.shape)
    if total[y, x] <= 0:
        return None
    cols, rows = [x], [y]
    while back[y, x] != 9 and x > 0:
        y, x = y + int(back[y, x]), x - 1
        cols.append(x)
        rows.append(y)
    return np.array(cols[::-1]), np.array(rows[::-1])
