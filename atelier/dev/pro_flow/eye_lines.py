"""瞳を線で描く。瞳の外の縁、瞳孔、光を、元の絵の縁に沿ったなめらかな閉じた線にする。画面も模型も使わない。

瞳の中を黒か白かの 2 つに分けて塗ると、柔らかい濃淡の途中を境が通り、少しの違いで波や塊や切れ端になった。
人の線画と同じに、黒く塗るのはまぶたの線とまつ毛だけにし、瞳の中の濃淡は塗りの工程に任せる。
どの線も同じ計算で決める: おおよその形の縁を、そのまわりで色が一番急に変わる所へ寄せ、縁がはっきりしない物は引かない。
値はどれも私の推測。長さの割合は 2 つの目の間の倍。
"""
from __future__ import annotations

import math

import numpy as np

SIDE = 0.012          # 縁の両脇の色を比べる、縁からの離れ
RIM_BAND = (0.045, 0.02)   # 瞳の縁を探す、おおよその形から内と外への幅。形は外へ少し大きめに読める
HOLD = (0.35, 0.25)   # 縁を寄せるときの、隣の点との段と、おおよその形から離れることへの引き（色の差の割合）
LID = (0.025, 0.07)   # 瞳の上にかかるまぶたの線の太さの範囲
SURE = 0.3            # まぶたの線の一番濃い所とみる、まわりの明るい所までの割合
NEAR_LID = 0.1        # まぶたの線の太さを測る、瞳の脇の幅
SHELL = 0.022         # 瞳の縁の線とみる幅。元の絵で黒く描かれた縁を、塗りと線の二重にしない
FINE = 220            # 瞳孔と光を探すときの、2 つの目の間の画素の数
SPLIT = 14            # 瞳孔と光を探す、明るさの段の数
PUPIL = ((0.05, 0.5), 9.0, 0.88, 0.45)   # 瞳孔とみる、瞳に対する広さの範囲、縁の色の差の下限、凸な形に対する割合、真ん中からのずれ（瞳の半径の倍）
SHINE = ((0.004, 0.3), 18.0, 0.8, 1.1)   # 光とみる、同じ 4 つ
LIT = 50.0            # 光とみる明るさの下限
SHINES = 3            # 1 つの瞳に描く光の数の上限
OPEN, WHITE = 0.3, 45.0   # 瞳の縁に触れている割合がこれより多い明るい所は、縁の色の差がこれより大きいときだけ光とみる
FAINT = 6.0           # 瞳の縁の、まぶたの線に隠れていない所の色の差がこれより小さければ、そこに瞳は無い
PENS = ((0.013, (3.0, 8.0)), (0.0085, (2.5, 5.0)))   # 瞳の縁の線と、中の線の太さ（4 倍の絵の画素の範囲）
UNDER_LID = 0.1      # まぶたの線と瞳の間の、埋めるすき間
SHUT, OPENED = 0.2, (0.35, 0.008)   # 閉じた目とみる、瞳のうちまぶたの線より上にはみ出す割合の下限と、まぶたの線の下に見える割合と広さ（2 つの目の間の 2 乗の倍）の上限
APART = 0.02          # 先に引いた線と、これより近い所には引かない


def settle(q, lab, gap, reach):
    """閉じた道 q（(y, x)、最初の点は終わりに繰り返さない）を、内と外へ reach の中で色が一番急に変わる所へ、なめらかに寄せる。
    返すのは (道, 点ごとの縁の色の差)"""
    from scipy import ndimage as nd
    q = nd.gaussian_filter1d(q, 0.01 * gap, axis=0, mode="wrap")
    way = nd.gaussian_filter1d(np.roll(q, -1, 0) - np.roll(q, 1, 0), 0.02 * gap, axis=0, mode="wrap")
    out = np.stack([-way[:, 1], way[:, 0]], 1) / np.maximum(np.hypot(*way.T), 1e-6)[:, None]
    area = 0.5 * float((q[:, 1] * np.roll(q[:, 0], -1) - np.roll(q[:, 1], -1) * q[:, 0]).sum())
    out, side = out if area > 0 else -out, SIDE * gap
    steps = np.linspace(-reach[0], reach[1], max(5, int(round(sum(reach) / max(1.0, 0.004 * gap)))))
    at = q[:, None] + steps[None, :, None] * out[:, None]

    def seen(move):
        where = np.moveaxis(at + move * out[:, None], 2, 0)
        return np.stack([nd.map_coordinates(lab[..., c], where, order=1, mode="nearest") for c in range(3)], -1)
    sharp = nd.gaussian_filter1d(np.linalg.norm(seen(side) - seen(-side), axis=2), 0.008 * gap, axis=0, mode="wrap")
    usual = max(float(np.percentile(sharp.max(1), 60)), 1.0)
    gain = np.minimum(sharp / usual, 1.5) - HOLD[1] * np.where(steps < 0, -steps / reach[0], steps / reach[1])
    k = _way_round(gain)
    p = q + steps[k][:, None] * out
    return nd.gaussian_filter1d(p, 0.012 * gap, axis=0, mode="wrap"), sharp[np.arange(len(q)), k]


def _way_round(gain):
    """点ごとのずれの番号を、隣と 1 段までの違いで、gain の和が一番大きくなるように選ぶ。始めと終わりはつながる"""
    twice = np.concatenate([gain, gain, gain])   # 3 周して、真ん中の 1 周を取る
    total, back = twice[0].copy(), np.zeros(twice.shape, np.int8)
    for i in range(1, len(twice)):
        ways = np.stack([np.concatenate([[-np.inf], total[:-1] - HOLD[0]]), total, np.concatenate([total[1:] - HOLD[0], [-np.inf]])])
        best = ways.argmax(0)
        back[i], total = best - 1, ways[best, np.arange(len(total))] + twice[i]
    k, ks = int(total.argmax()), []
    for i in range(len(twice) - 1, -1, -1):
        ks.append(k)
        k += int(back[i][k])
    return np.array(ks[::-1])[len(gain):2 * len(gain)]


def outline(shape, calm):
    """真偽の形の一番長い縁の道（(y, x)、閉じて、最初の点は繰り返さない）"""
    from scipy import ndimage as nd
    from skimage.measure import find_contours
    from atelier.dev.pro_flow.line_paths import resample
    found = find_contours(nd.gaussian_filter(np.pad(shape, 3).astype(np.float32), calm), 0.5)
    return resample(max(found, key=len) - 3)[:-1] if found else None


def rounded(shape, gap):
    """縁のえぐれを埋めた形。瞳の中の明るい所や光が縁にかかると、形がそこで欠けて読める"""
    from scipy import ndimage as nd
    r = 1.2 * math.sqrt(shape.sum() / math.pi)
    pad = int(r) + 2
    grown = nd.distance_transform_edt(~np.pad(shape, pad)) < r
    return (nd.distance_transform_edt(grown) >= r)[pad:-pad, pad:-pad]


def inside_of(q, size):
    """道の中の画素"""
    from skimage.draw import polygon2mask
    return polygon2mask(size, q)


def lid_over(ink, sure, iris, gap):
    """瞳の上にかかるまぶたの線を、瞳の外で測った太さのまま瞳の上に続け、瞳の中と縁の黒を外す。
    返すのは (黒, 列ごとのまぶたの線の上の端, 下の端)。sure は黒のうち、一番濃い所。
    瞳の上の濃い影はまぶたの線と同じくらい暗く、色では分けられない"""
    from scipy import ndimage as nd
    zone = nd.distance_transform_edt(~iris) < SHELL * gap
    tall, across = ink.shape
    cols = np.flatnonzero(zone.any(0))
    left, right = int(cols[0]), int(cols[-1])
    near, far, wide = max(2, int(0.03 * gap)), int(UNDER_LID * gap), int(NEAR_LID * gap)

    def run(x, y, up):   # 列 x で、y のあたりか、すぐ上（up まで）から続く黒の (上の端, 下の端)
        for mask in (sure, ink):
            spot = np.flatnonzero(mask[max(0, y - up):y + near, x])
            if len(spot):
                y = max(0, y - up) + int(spot[-1])
                gaps = np.flatnonzero(~mask[:, x])
                above, below = gaps[gaps < y], gaps[gaps > y]
                return (int(above[-1]) + 1 if len(above) else 0), (int(below[0]) if len(below) else tall)
        return None
    top_of, deep = zone.argmax(0), nd.distance_transform_edt(ink)
    seen = [(x, *got) for x in cols if (got := run(x, int(top_of[x]), far))]
    if len(seen) < 0.25 * len(cols):
        return ink & ~zone, np.zeros(across), np.zeros(across)
    sides = []
    for start, step, y in ((left, -1, seen[0][1]), (right, 1, seen[-1][1])):
        y, thick = y + 0.02 * gap, []
        for x in range(start, start + step * wide, step):
            got = run(x, int(y), near) if 0 <= x < across else None
            if got is None:
                break
            thick.append(min(got[1] - got[0], 2 * float(deep[got[0]:got[1], x].max())))   # 斜めの所は、縦に測ると太い
            seen.append((x, *got))
            y = min(got[0] + 0.02 * gap, 0.5 * (got[0] + got[1]))
        size = float(np.median(thick)) if len(thick) > 0.3 * wide else np.inf
        sides.append(min(size, LID[1] * gap) if size < np.inf else None)
    known = [s for s in sides if s is not None] or [0.05 * gap]
    thick = np.interp(np.arange(across), (left, right), [max(LID[0] * gap, min(known) if s is None else s) for s in sides])
    x, tops, _ends = np.array(sorted(seen), float).T
    line = np.interp(np.arange(across), x, nd.gaussian_filter1d(np.maximum(tops, _arch(x, tops, gap)), 0.03 * gap, mode="nearest"))
    low = line + thick
    for edge in (line, low):
        edge[:left], edge[right + 1:] = 0, 0
    rows = np.arange(tall)[:, None]
    kept = ink & ~(zone & (rows > low)) | zone & (rows >= line) & (rows <= low) & (low > 0)   # 光や濃淡で欠けた所も埋め、下の端をなめらかにする
    ring = nd.distance_transform_edt(~(kept & ~zone)) < 1.5 * SHELL * gap   # 瞳のまわりの太い黒（獣の縁取り）は、縁の線とせずに瞳まで塗る
    return kept | ink & zone & ~iris & ring, line, low


def _arch(x, tops, gap):
    """まぶたの線の上の端の、なだらかな弧より少し上。髪や二重の線が上でつながった列では、黒の上の端はまぶたの線の端ではない"""
    t = (x - x.mean()) / max(np.ptp(x), 1.0)
    use = np.ones(len(x), bool)
    fit = tops
    for _again in range(8):
        fit = np.polyval(np.polyfit(t[use], tops[use], 2), t)
        more = (tops > fit - 0.012 * gap) & (tops < fit + 0.05 * gap)
        if more.sum() < 0.25 * len(x) or (more == use).all():
            break
        use = more
    return fit - 0.015 * gap


def islands(light, iris, lab, gap, kind, sign):
    """瞳の中の、まわりより暗い（sign -1）か明るい（1）まとまった形を、縁のはっきりした順に [(道, 縁の色の差, 形)]。
    明るさの段を順に上げ、どの段の形も元の絵の縁へ寄せて測る。1 つの境では、縁のぼけ方で形が変わった"""
    from scipy import ndimage as nd
    from skimage.morphology import convex_hull_image
    k, size = max(1, int(gap / FINE)), iris.shape
    light, iris, lab, gap = light[::k, ::k], iris[::k, ::k], lab[::k, ::k], gap / k
    (small, large), least, solid, off = kind
    area = float(iris.sum())
    r, middle = math.sqrt(area / math.pi), np.argwhere(iris).mean(0)
    deep = sign * light
    some = deep[iris]
    out = []
    if not len(some):
        return out
    for level in np.linspace(*np.percentile(some, (30, 99.5)), SPLIT):
        marks, n = nd.label(iris & (deep > level))
        sizes = np.bincount(marks.ravel(), minlength=n + 1)
        for i in np.flatnonzero((sizes > small * area) & (sizes < large * area)):
            if i == 0:
                continue
            one = nd.binary_fill_holes(marks == i)
            if one.sum() < solid * convex_hull_image(one).sum() or math.dist(np.argwhere(one).mean(0), middle) > off * r:
                continue
            q = outline(one, 0.004 * gap)
            if q is None or len(q) < 0.06 * gap:
                continue
            p, sharp = settle(q, lab, gap, (min(0.015 * gap, 0.25 * math.sqrt(one.sum() / math.pi)),) * 2)
            out.append((float(np.percentile(sharp, 15)), p, one))
    out = [o for o in out if o[0] > least]
    out.sort(key=lambda o: -o[0] * math.sqrt(min(1.0, o[2].sum() / (0.03 * area))))
    kept = []
    for sure, p, one in out:
        if not any((one & k[2]).any() for k in kept):
            kept.append((sure, p, one))
    return [((p + 0.5) * k - 0.5, sure, np.repeat(np.repeat(one, k, 0), k, 1)[:size[0], :size[1]]) for sure, p, one in kept]


def shown(q, taken, gap, least=0.05, also=False, onto=None):
    """閉じた道のうち、taken（もう描いた所）に重ならず、点ごとの also も偽の区間の道。
    端は onto（黒く塗った所）に届くまで延ばす。届かなければ、少しだけ重ねる"""
    from scipy import ndimage as nd
    from atelier.dev.pro_flow.line_paths import length_of, spans

    def at(mask):
        return nd.map_coordinates(mask.astype(np.float32), q.T, order=1, mode="nearest") > 0.5
    show = ~at(taken) & ~np.asarray(also)
    if not show.any():
        return []
    if show.all():
        return [np.concatenate([q, q[:1]])]
    first = int(np.flatnonzero(~show)[0])
    q, show = np.roll(q, -first, axis=0), np.roll(show, -first)
    show = nd.binary_closing(show, iterations=max(1, int(0.02 * gap)))
    there, n = at(nd.binary_dilation(taken if onto is None else onto, iterations=max(1, int(0.006 * gap)))), len(q)
    near, far = max(1, int((APART + 0.004) * gap)), int(UNDER_LID * gap)
    out = []
    for s, e in spans(show):
        ends = [next((k + 2 for k in range(far) if there[(start + step * k) % n]), None) for start, step in ((s, -1), (e - 1, 1))]
        if length_of(q[s:e]) <= least * gap and None in ends:   # 短くても、黒く塗った所の間をつなぐ線は引く
            continue
        ends = [near if k is None else k for k in ends]
        out.append(q[np.arange(s - ends[0], e + ends[1]) % n])
    return out


def trim(view, ink, iris, gap):
    """黒い所 ink から瞳の中と縁の黒を外す。返すのは (黒, 確かに目の物とみる黒, 瞳の読み)。瞳の読みは `lines` に渡す。閉じた目は None。
    iris は瞳のおおよその形"""
    from scipy import ndimage as nd
    iris = rounded(iris, gap)
    kept, line, low = lid_over(ink, view["rel"] < SURE, iris, gap)
    rows = np.arange(len(iris))[:, None]
    top = np.where(iris.any(0), iris.argmax(0), len(iris))
    iris = iris | (low[None] > 0) & (rows >= low) & (rows < top) & (top - low < UNDER_LID * gap)   # まぶたの線と瞳の間に、細いすき間と二重の線を残さない
    rough = outline(iris, 0.01 * gap)
    rim, sharp = settle(rough, view["lab"], gap, [b * gap for b in RIM_BAND])
    whole = inside_of(rim, iris.shape)   # その真ん中をまぶたの線が通るのは、閉じた目
    free = nd.map_coordinates((kept | (rows < low)).astype(np.float32), rim.T, order=1, mode="nearest") < 0.5
    if (whole & ~kept & (rows >= low)).sum() < max(OPENED[0] * whole.sum(), OPENED[1] * gap ** 2) or (whole & (rows < line)).sum() > SHUT * whole.sum() or np.median(sharp[free] if free.any() else sharp) < FAINT:
        return ink, ink & iris, None
    seeds = kept & ((low > 0) & (rows >= line) & (rows <= low) | (nd.distance_transform_edt(~whole) < 0.035 * gap))
    return kept, seeds, (whole, rim, rough, line, low)


def lines(view, ink, eye, gap):
    """瞳の外の縁と光を引く道 [(道, 太さ)] と、瞳孔を引く道。ink は黒く塗ると決めた所、eye は `trim` の瞳の読み"""
    from scipy import ndimage as nd
    whole, q, rough, line, low = eye
    size, light, lab = whole.shape, view["lab"][..., 0], view["lab"]
    rows = np.arange(size[0])[:, None]
    wide, thin = (float(np.clip(share * gap, *most)) for share, most in PENS)
    covered = ink | (rows < low)   # まぶたの線より上に、瞳は無い
    core = whole & ~ink & (rows >= line)
    ways, shines, lit = [], 0, np.zeros(size, bool)
    dots = max(2.2 * thin, 0.024 * gap) ** 2   # ペンの太さと変わらない小さな光は、点の汚れに見える
    depth = nd.distance_transform_edt(core)
    for p, sure, one in islands(light, core, lab, gap, SHINE, 1):
        edge = one & ~nd.binary_erosion(one)
        touch, by = ((depth[edge] < 0.012 * gap + more).mean() for more in (0, wide))
        top = float(np.percentile(light[one], 90))
        if one.sum() < dots or shines == SHINES or top < LIT or (touch > 0.08 or by > OPEN) and sure < WHITE:
            continue   # 後の方は、瞳の下の明るい側。閉じた光ではなく、瞳の縁まで続く濃淡
        ways += [(s, thin) for s in shown(p, ink, gap, least=0.02)]
        lit |= inside_of(p, size)
        shines += 1
    drawn = nd.distance_transform_edt(~(covered | lit)) < APART * gap
    under = nd.map_coordinates(drawn.astype(np.float32), rough.T, order=1, mode="nearest") > 0.5
    ways += [(p, wide) for p in shown(q, drawn, gap, also=under, onto=ink | lit)]   # 縁にかかった光の所は、光の線が縁を兼ねる
    pupil, taken = [], covered | (nd.distance_transform_edt(whole) < APART * gap)
    lit = nd.binary_dilation(lit, iterations=max(1, int(SIDE * gap)))
    dim = np.where(lit, light[core].min(), light)   # 瞳孔にかかった光は、瞳孔の続きとして読み、光の所には瞳孔の縁を引かない
    for p, _sure, _one in islands(dim, (depth > APART * gap) & ~covered, lab, gap, PUPIL, -1)[:1]:
        if nd.map_coordinates(taken.astype(np.float32), p.T, order=1, mode="nearest").mean() < 0.12:
            pupil = [(s, thin) for s in shown(p, taken | lit, gap)]
    return ways, pupil
