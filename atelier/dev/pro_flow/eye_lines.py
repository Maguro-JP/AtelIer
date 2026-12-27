"""瞳を線で描く。瞳の外の縁、瞳孔、光を、元の絵の縁に沿ったなめらかな線にする。画面も模型も使わない。

瞳の中を黒か白かの 2 つに分けて塗ると、柔らかい濃淡の途中を境が通り、少しの違いで波や塊や切れ端になった。
人の線画と同じに、黒く塗るのはまぶたの線とまつ毛だけにし、瞳の中の濃淡は塗りの工程に任せる。
縁は、明るさの境で形を切り出さず、真ん中から見て、色が一番急に変わる所を 1 周たどって決める（`ring`）。切り出した形の縁は、
ぼけた所や光の所で段やこぶになり、瞳孔は上の影とつながって読めなかった。1 周のうち縁の見えない所は、前後の縁からなめらかにつなぐ。
値はどれも私の推測。長さの割合は 2 つの目の間の倍。
"""
from __future__ import annotations

import math

import numpy as np

TURN = 180            # 縁をたどる、1 周の点の数
SIDE = 0.012          # 縁の両脇の色を比べる、縁からの離れ
RIM = (0.75, 1.2)     # 瞳の縁を探す、おおよその形の半径に対する範囲
AWAY = 0.15           # 瞳の縁が、おおよその形から離れることへの引き（色の差の割合）
HOLD = 0.35           # 縁をたどるときの、隣の点との段への引き（同じ）
CALM = {"rim": (2e2, 0.02), "pupil": (2e3, 0.03), "under": (5e2, 0.05), "shine": (1e3, 0.05), "dot": (1e3, 0.05)}   # 縁のならしの強さと、この幅（半径の倍）より外れた点を縁とみない
SHELL_IN = (0.55, 24.0)   # 獣の目の黒い縁取りの内側を探す範囲（半径の倍）と、縁取りの暗さの上限
LID = (0.025, 0.07)   # 瞳の上にかかるまぶたの線の太さの範囲
SURE = 0.3            # まぶたの線の一番濃い所とみる、まわりの明るい所までの割合
NEAR_LID = 0.1        # まぶたの線の太さを測る、瞳の脇の幅
ROUND = 0.2           # 獣の目の縁取りとみる黒が、縁に沿って続く割合の下限
SHELL = 0.022         # 瞳の縁の線とみる幅。元の絵で黒く描かれた縁を、塗りと線の二重にしない
PUPIL = (0.15, 0.8)   # 瞳孔の縁を探す範囲（真ん中から瞳の縁までの倍）
OFF = 0.35            # 瞳孔の真ん中が、瞳の真ん中からずれてよい幅（ここから下の割合は、瞳の半径の倍）
BIG = (0.35, 0.45)    # 大きい瞳孔への足しと、足しが一番大きくなる半径。中の色むらではなく外の縁を採る
SEEN = (0.35, 6.0)    # 瞳孔の縁がはっきりしているとみる明るさの差（瞳の明暗の幅の倍、下限）
ALONE = (0.35, 16.0, 0.3)   # 瞳孔が独りで見えているとみる、左右の脇で縁の見える割合の下限。人物は、小さい瞳ほど色むらを縁と読みやすいので、
                      # 2 つ目を瞳の半径（4 倍の絵の画素）で割って足す。影の落ちにくい獣は 3 つ目
SOLID = 0.965         # 瞳孔とみる、凸な形に対する割合の下限
TRIES, EVEN = 10, 0.5   # 目ごとに残す瞳孔の読みの数と、両目の大きさの違いへの引き
UNDER = (0.2, 0.98, 0.84)   # 影とつながった瞳孔の下の縁を探す範囲と、瞳の縁とみて引かない所
ROUNDED = (0.66, 0.15)   # 瞳孔の下の縁とみる、縁の見える割合と、幅に対する丸みの下限
CLEAR_RIM = 0.2       # 瞳孔の縁とみない、瞳の縁からの近さ
SHINES = 2            # 1 つの瞳に描く光の数の上限
SHINE = (22.0, 66.0, (0.003, 0.16), 0.82, 0.85, 0.1)   # 光とみる、瞳のふつうの明るさとの差、明るさ、瞳に対する広さ、凸な形に対する割合の下限、鮮やかさ（瞳の倍）の上限、縁からの深さの下限
GREY = 20.0           # 鮮やかさがこれより低ければ、瞳の色によらず光とみる
FAINT = 6.0           # 瞳の縁の、まぶたの線に隠れていない所の色の差がこれより小さければ、そこに瞳は無い
PENS = ((0.013, (3.0, 8.0)), (0.0095, (2.5, 6.0)))   # 瞳の縁の線と、中の線の太さ（4 倍の絵の画素の範囲）
UNDER_LID = 0.1      # まぶたの線と瞳の間の、埋めるすき間
OPENED = (0.35, 0.013)   # 閉じた目とみる、まぶたの線の下に見える瞳の割合と広さ（2 つの目の間の 2 乗の倍）の上限
APART = 0.02          # 先に引いた線と、これより近い所には引かない

_TURNS = np.linspace(0, 2 * math.pi, TURN, endpoint=False)
RAYS = np.stack([np.sin(_TURNS), np.cos(_TURNS)], 1)   # 真ん中から外への向き (y, x)


def _at(a, p, order=1):
    from scipy import ndimage as nd
    return nd.map_coordinates(np.asarray(a, np.float32), np.moveaxis(np.asarray(p), -1, 0), order=order, mode="nearest")


def radii(shape, middle):
    """middle から見た、真偽の形の縁までの長さ。向きは RAYS の順"""
    t = np.arange(0, math.hypot(*shape.shape), 0.5)
    on = _at(np.pad(shape, 1), middle + 1 + t[:, None, None] * RAYS) > 0.5
    return np.maximum(np.where(on.any(0), t[len(t) - 1 - on[::-1].argmax(0)], 0), 1.0)


def ring(colour, middle, base, span, side, sign=0, free=None, pull=0.0, least=1.0, usual=None):
    """middle を 1 周して、base（向きごとの半径）の span 倍の間で、色が一番急に変わる所をたどる。
    sign が 1 なら外が明るい縁、-1 なら内が明るい縁、0 なら色の違う縁。free は (点の並び, 倍率) を受けて、縁を見ない所の代わりの良さ（見る所は nan）を返す。
    返すのは (半径, 縁の色の差, 良さ)"""
    f = np.linspace(*span, 28)
    at = middle + (f[None, :] * base[:, None])[..., None] * RAYS[:, None]
    layers = colour if colour.ndim == 3 else colour[..., None]
    step = np.stack([_at(layers[..., c], at + side * RAYS[:, None]) - _at(layers[..., c], at - side * RAYS[:, None]) for c in range(layers.shape[2])], -1)
    sharp = np.maximum(sign * step[..., 0], 0) if sign else np.linalg.norm(step, axis=2)
    instead = free(at, f) if free else np.full(sharp.shape, np.nan)
    seen = np.isnan(instead)
    usual = usual or max(float(np.percentile(np.where(seen, sharp, 0).max(1), 60)), least)
    gain = np.where(seen, np.minimum(sharp / usual, 1.0), instead) - pull * np.abs(f - 1) / max(1 - span[0], 1e-6)
    k, n = _way_round(gain), np.arange(TURN)
    return np.maximum(f[k] * base, 1.0), np.where(seen, sharp, 0)[n, k], gain[n, k]


def calmed(r, trust, how, size):
    """1 周の半径を、点の並びの曲がりを小さくしてならす。まわりから外れた点（段やこぶ）は縁と数えない。trust は点ごとの確かさ"""
    stiff, off = CALM[how]
    turn = np.arange(TURN)
    bend = np.zeros((TURN, TURN))
    bend[turn, turn], bend[turn, (turn + 1) % TURN], bend[turn, (turn - 1) % TURN] = -2, 1, 1
    bend, trust, now = stiff * bend.T @ bend, np.maximum(trust, 0), np.maximum(trust, 0)
    for _again in range(4):
        out = np.linalg.solve(np.diag(now + 1e-4) + bend, (now + 1e-4) * r)
        far = np.abs(r - out)
        most = 3 * max(1.5 * float(np.median(far[trust > 0])) if (trust > 0).any() else 0.0, off * size)
        now = trust * np.clip(1 - (far / most) ** 2, 0, 1) ** 2
    return np.maximum(out, 1.0)


def _way_round(gain):
    """点ごとのずれの番号を、隣と 1 段までの違いで、gain の和が一番大きくなるように選ぶ。始めと終わりはつながる"""
    twice = np.concatenate([gain, gain, gain])   # 3 周して、真ん中の 1 周を取る
    total, back = twice[0].copy(), np.zeros(twice.shape, np.int8)
    for i in range(1, len(twice)):
        ways = np.stack([np.concatenate([[-np.inf], total[:-1] - HOLD]), total, np.concatenate([total[1:] - HOLD, [-np.inf]])])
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
    outside = ink & ~zone

    def around(kept):   # 瞳のまわりの太い黒（獣の縁取り）は、縁の線とせずに瞳まで塗る
        return kept | ink & zone & ~iris & (nd.distance_transform_edt(~(kept & ~zone)) < 1.5 * SHELL * gap)
    none = around(outside), np.zeros(across), np.zeros(across)
    if len(seen) < 0.25 * len(cols):
        return none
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
    known = [s for s in sides if s is not None]
    if not known:   # 瞳の外へ続かない黒は、まぶたの線ではなく、瞳の上の濃い所
        return none
    thick = np.interp(np.arange(across), (left, right), [max(LID[0] * gap, min(known) if s is None else s) for s in sides])
    x, tops, _ends = np.array(sorted(seen), float).T
    line = np.interp(np.arange(across), x, nd.gaussian_filter1d(np.maximum(tops, _arch(x, tops, gap)), 0.03 * gap, mode="nearest"))
    low = line + thick
    for edge in (line, low):
        edge[:left], edge[right + 1:] = 0, 0
    rows = np.arange(tall)[:, None]
    kept = ink & ~(zone & (rows > low)) | zone & (rows >= line) & (rows <= low) & (low > 0)   # 光や濃淡で欠けた所も埋め、下の端をなめらかにする
    return around(kept), line, low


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


def shown(q, taken, gap, least=0.05, also=False, onto=None):
    """閉じた道のうち、taken（もう描いた所）に重ならず、点ごとの also も偽の区間の道。
    端は onto（黒く塗った所）に届くまで延ばす。届かなければ、少しだけ重ねる"""
    from scipy import ndimage as nd
    from atelier.dev.pro_flow.line_paths import length_of, resample, spans
    loop = resample(np.concatenate([q, q[:1]]))[:-1]   # 長さで延ばせるように、点の間を 1 画素にそろえる
    also = np.broadcast_to(also, len(q))[np.hypot(*(loop[:, None] - q[None]).transpose(2, 0, 1)).argmin(1)]
    q = loop

    def at(mask):
        return nd.map_coordinates(mask.astype(np.float32), q.T, order=1, mode="nearest") > 0.5
    show = ~at(taken) & ~also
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


def inside_shell(iris, lab, gap):
    """獣の目の形から、まわりの黒い縁取りを外す。色みの違いで探した形には縁取りも入り、目の開き全体が瞳に見えた"""
    middle, light = np.argwhere(iris).mean(0), lab[..., 0]
    base = radii(iris, middle)
    if np.median(_at(light, middle + 0.93 * base[:, None] * RAYS)) > SHELL_IN[1]:
        return iris
    size = float(np.median(base))
    r, sharp, _gain = ring(light, middle, base, (SHELL_IN[0], 1.0), SIDE * gap, -1, pull=AWAY)
    return inside_of(middle + calmed(r, sharp > FAINT, "rim", size)[:, None] * RAYS, iris.shape)


def trim(view, ink, iris, gap):
    """黒い所 ink から瞳の中と縁の黒を外す。返すのは (黒, 確かに目の物とみる黒, 瞳の読み)。瞳の読みは `lines` に渡す。閉じた目は None。
    iris は瞳のおおよその形"""
    from scipy import ndimage as nd
    iris = rounded(iris, gap)
    kept, line, low = lid_over(ink, view["rel"] < SURE, iris, gap)
    rows = np.arange(len(iris))[:, None]
    top = np.where(iris.any(0), iris.argmax(0), len(iris))
    iris = iris | (low[None] > 0) & (rows >= low) & (rows < top) & (top - low < UNDER_LID * gap)   # まぶたの線と瞳の間に、細いすき間と二重の線を残さない
    hidden, middle = kept | (rows < low), np.argwhere(iris).mean(0)
    base, size = radii(iris, middle), math.sqrt(iris.sum() / math.pi)
    r, sharp, _gain = ring(view["lab"], middle, base, RIM, SIDE * gap, free=lambda at, f: np.where(_at(hidden, at, 0) > 0.5, 0, np.nan), pull=AWAY)
    rim = middle + calmed(r, np.minimum(sharp / max(float(np.percentile(sharp, 60)), 1.0), 1), "rim", size)[:, None] * RAYS
    whole = inside_of(rim, iris.shape)
    if not low.any():   # まぶたの線の無い目（獣）の縁取りは、縁に沿って長く続く黒だけ。毛の影の切れ端は、縁の線に任せる
        marks, n = nd.label(kept)
        close = _at(nd.maximum_filter(marks, 2 * int(0.035 * gap) + 1), rim, 0)
        kept = np.isin(marks, [i for i in range(1, n + 1) if (close == i).mean() > ROUND])
        hidden = kept
    free = _at(hidden, rim) < 0.5
    if (iris & ~kept & (rows >= low)).sum() < max(OPENED[0] * iris.sum(), OPENED[1] * gap ** 2) or np.median(sharp[free] if free.any() else sharp) < FAINT:
        return ink, ink & iris, None
    seeds = kept & (rows >= line) & ((low > 0) & (rows <= low) | (nd.distance_transform_edt(~whole) < 0.035 * gap))
    return kept, seeds, (whole, rim, middle + base[:, None] * RAYS, line, low)


def shines(lab, whole, core, gap):
    """瞳の中の光 [(道, 形)]。明るい頂から、瞳のふつうの明るさまでの半分に落ちる所を縁にする。瞳の下の明るい側は、色が鮮やかか、広がりすぎる"""
    from scipy import ndimage as nd
    from skimage.morphology import convex_hull_image
    if core.sum() < 30:
        return []
    more, least, (small, large), solid, tint, deep = SHINE
    light, vivid = nd.gaussian_filter(lab[..., 0], 0.004 * gap), np.hypot(lab[..., 1], lab[..., 2])
    usual, tint = float(np.median(light[core])), max(GREY, tint * float(np.median(vivid[core])))
    area, depth = float(whole.sum()), nd.distance_transform_edt(whole)
    left, out = core.copy(), []
    for _again in range(8):
        peak = np.unravel_index(np.where(left, light, -1).argmax(), light.shape)
        top = float(light[peak])
        if not left.any() or len(out) == SHINES or top < max(least, usual + more):
            break
        marks, _n = nd.label(whole & (light > (top + usual) / 2))
        one = nd.binary_fill_holes(marks == marks[peak])
        left &= ~nd.binary_dilation(one, iterations=max(1, int(0.01 * gap)))
        if (small * area < one.sum() < large * area and one.sum() > solid * convex_hull_image(one).sum() and np.median(vivid[one]) < tint
                and depth[one].max() > deep * math.sqrt(area / math.pi)):
            middle = np.argwhere(one).mean(0)
            r = radii(one, middle)
            out.append((middle + calmed(r, np.ones(TURN), "shine", float(np.median(r)))[:, None] * RAYS, one))
    return out


def _area(q):
    return 0.5 * abs(float((q[:, 1] * np.roll(q[:, 0], -1) - np.roll(q[:, 1], -1) * q[:, 0]).sum()))


def pupils(light, eye, hidden, lit, down, beast):
    """瞳孔の縁の ([(良さ, 半径, 独りで見えているか, 閉じた道)], 上の影とつながっているときの下の縁の (道, 引かない点))。読めなければ None。
    光のかかった所は、まわりの色が続くとみる。down は顔の下への向き (y, x)"""
    from scipy import ndimage as nd
    from scipy.spatial import ConvexHull
    whole = eye[0]
    seen = whole & ~hidden & ~lit
    if seen.sum() < 50:
        return None
    middle, size = np.argwhere(whole).mean(0), math.sqrt(whole.sum() / math.pi)
    low, high = np.percentile(light[seen], (5, 90))
    usual, side = max(SEEN[0] * (high - low), SEEN[1]), max(1.0, 0.035 * size)
    face, across = RAYS @ down, RAYS @ np.array([-down[1], down[0]])

    if lit.any():   # 光の下にあった色を、すぐ外の色で埋める。残すと、光の縁を瞳孔の縁と読む
        light = light[tuple(nd.distance_transform_edt(lit, return_distances=False, return_indices=True))]

    def free(at, _f):
        return np.where(_at(hidden, at, 0) > 0.5, 0, np.nan)

    def under(at, f):
        return np.where(face[:, None] < 0.05, 0, np.where(f > UNDER[2], 0.25, free(at, f)))
    tries = []
    for off in np.stack(np.meshgrid(*[np.linspace(-OFF, OFF, 5)] * 2), -1).reshape(-1, 2):
        c = middle + off * size
        if _at(whole, c[None])[0] < 0.5:
            continue
        r, sharp, gain = ring(light, c, radii(whole, c), PUPIL, side, 1, free, usual=usual)
        spots = c + np.linspace(0, 0.6, 6)[:, None, None] * r[:, None] * RAYS
        dark = float(np.median(_at(light, spots)))
        good = gain.mean() + BIG[0] * min(float(np.median(r)) / (BIG[1] * size), 1) - 0.2 * max(0.0, dark - low) / max(high - low, 1.0)
        tries.append((good, c, r, sharp, gain))
    depth = nd.distance_transform_edt(whole)
    out, need = [], ALONE[2] if beast else ALONE[0] + ALONE[1] / size
    for good, c, r, sharp, gain in sorted(tries, key=lambda t: -t[0])[:TRIES]:
        q = c + calmed(r, gain, "pupil", size)[:, None] * RAYS
        use, solid = _at(lit, c + r[:, None] * RAYS, 0) < 0.5, _area(q) / ConvexHull(q).volume
        clear = (sharp > 0.4 * usual) & (beast | (_at(depth, c + r[:, None] * RAYS) > CLEAR_RIM * size))   # 瞳の縁のすぐ内側は、瞳の縁のぼけ
        sides = [float(clear[use & (way * across > 0.7)].mean()) if (use & (way * across > 0.7)).any() else 1.0 for way in (1, -1)]
        out.append((good, float(np.median(r)), solid > SOLID and min(sides) > need, q))
    spots = np.argwhere(whole & ~hidden) - middle
    column = spots[np.abs(spots @ np.array([-down[1], down[0]])) < 0.15 * size] @ down
    c = middle + down * ((float(np.percentile(column, 3)) if len(column) else -size) + 0.08 * size)   # まぶたの線のすぐ下の真ん中から、下だけを見る
    base = radii(whole, c)
    r, sharp, gain = ring(light, c, base, UNDER[:2], side, 1, under, usual=usual)
    q = c + calmed(r, np.maximum(gain, 0.05) * (face > 0.05), "under", size)[:, None] * RAYS
    off = (face <= 0.05) | (_at(whole, q) < 0.5) | (_at(hidden, q, 0) > 0.5) | (_at(depth, q) < CLEAR_RIM * size)
    on = np.flatnonzero(~off)
    if len(on) < 5 or np.mean(sharp[on] > 0.4 * usual) < ROUNDED[0]:
        return out, None
    x, v = (q - c)[on] @ np.array([-down[1], down[0]]), (q - c)[on] @ down
    order, middling = np.argsort(x), np.abs(x - x.mean()) < 0.2 * np.ptp(x)
    ends = v[order][[0, 1, 2, -3, -2, -1]].mean()
    return out, (q, off) if np.median(v[middling]) - ends > ROUNDED[1] * np.ptp(x) else None   # まっすぐな境は、まぶたの影


def lines(view, ink, eye, gap, beast=False):
    """瞳の外の縁と光を引く道 [(道, 太さ)] と、瞳孔の読み ([(良さ, 半径, 独りで見えているか, 閉じた縁の道)], 下の縁の道)。
    ink は黒く塗ると決めた所、eye は `trim` の瞳の読み"""
    from scipy import ndimage as nd
    whole, q, rough, line, low = eye
    rows = np.arange(whole.shape[0])[:, None]
    wide, thin = (float(np.clip(share * gap, *most)) for share, most in PENS)
    hidden = ink | (rows < low)   # まぶたの線より上に、瞳は無い
    lit, ways = np.zeros(whole.shape, bool), []
    for p, one in shines(view["lab"], whole, whole & ~ink & (rows >= line), gap):
        ways += [(s, thin) for s in shown(p, ink, gap, least=0.02)]
        lit |= one
    drawn = nd.distance_transform_edt(~(hidden | lit)) < APART * gap
    ways += [(p, wide) for p in shown(q, drawn, gap, also=_at(drawn, rough) > 0.5, onto=ink | lit)]   # 縁にかかった光の所は、光の線が縁を兼ねる
    slope = np.array([np.diff(view["v"], axis=0).mean(), np.diff(view["v"], axis=1).mean()])
    got = pupils(view["lab"][..., 0], eye, hidden, nd.binary_dilation(lit, iterations=max(1, int(SIDE * gap))), slope / np.hypot(*slope), beast)
    if got is None:
        return ways, ([], [])
    tries, under = got
    taken = hidden | (nd.distance_transform_edt(whole) < APART * gap) | lit
    near = taken | (nd.distance_transform_edt(whole) < CLEAR_RIM * math.sqrt(whole.sum() / math.pi))
    return ways, ([(*read, [(s, thin) for s in shown(p, taken, gap)]) for *read, p in tries],
                  [(s, thin) for s in shown(under[0], near, gap, also=under[1], onto=~whole | hidden)] if under else [])


def pupil_ways(reads, beast=False):
    """目ごとの瞳孔の読み（`lines`）から、引く道を目ごとに。どの目でも独りで見えていれば、両目の大きさがそろう組の閉じた線に、
    そうでなければ、上の影とつながった瞳孔の丸い下の縁が、どの目でも見えているときだけそれを引く。
    どちらでもなければ引かず、瞳の縁と光に任せる。片方ずつ決めると、左右で違う目に見えた"""
    alone = [[t for t in tries if t[2]] for tries, _under in reads]
    if not all(a and (beast or a[0] is tries[0]) for a, (tries, _under) in zip(alone, reads)):   # 一番はっきりした読みが影とつながっていれば、ほかの読みは色むら
        return [under if all(u for _tries, u in reads) else [] for _tries, under in reads]
    first = max(alone, key=lambda a: a[0][0] if a else 0) if alone else []
    best = max(first, key=lambda t: t[0] + sum(max(o[0] - EVEN * abs(math.log(o[1] / t[1])) for o in a) for a in alone if a is not first), default=None)
    return [(best if a is first else max(a, key=lambda o: o[0] - EVEN * abs(math.log(o[1] / best[1]))))[3] for a in alone]
