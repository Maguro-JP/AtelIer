"""塗った絵から線を読む模型の絵（線の濃さの図）を、順番に筆でなぞれるストロークにする。画面は使わない。

元の絵の明暗の差から計算で線を読むと、縁が 1 画素の段になり、前髪と輪郭が途切れ、塗りの境まで線になった。
線を読む専用の模型は、描かれた線と物の境だけを濃さの図で返す。ただし図のままでは、灰色のにじみと点が残り、1 本ずつなぞれない。
ここでは図の尾根（一番濃い筋）を画素より細かい位置で読み、つなぎ、ならし、太さを付ける。
図に無い所へは線を足さない。切れ目をつなぐのも、間に薄くても図の濃さがある所だけ。
値はどれも私の推測で、制服の少女・手・動物・室内の 4 枚を見て決めた。座標と長さは、断りが無ければ図の画素。
"""
from __future__ import annotations

import math

import numpy as np

SCALES = (1.0, 1.6, 2.4)   # 尾根を見る幅（図が 2 倍の大きさのとき。模型の線の太さは 2〜5 画素）
STRONG, WEAK = 0.17, 0.055   # 線の始まりとみる尾根の強さと、つながっていれば残す強さ（模型の図をならした後の 0〜1）
SPUR = 7.0            # 線の途中から出る、これより短い枝は毛羽とみて外す
SHORT = 9.0           # どこにもつながらない、これより短い線は外す（鼻と口の端は残る長さ）
DOT = 3.0             # はっきり濃ければ残す点の長さ
FAINT_SHORT = 26.0    # 薄い線は、これより短ければ外す
LONG_FAINT = 34.0     # 薄くても、これより長く続いていれば線とみる（手のひらのしわ）
CROWD = 0.42          # 並んで走る隣の線との間の、この割合より太くしない（目・前髪・ひだが黒い塊にならない）
THIN = 0.9            # 込み合う所でも、これより細くしない（紙の画素）
RUNG = 15.0           # 両端が別の線に突き当たる、これより短い線は、並んだ線の間に渡った屑とみて外す
GAP = 22.0            # 切れた線の端どうしをつなぐ距離の上限
STRAIGHT_GAP = 4.0    # 長くまっすぐな線の端どうしは、GAP のこの倍までつなぐ
GAP_SEEN = 0.35       # つなぐ間の濃さの下限（WEAK の倍）
TURN = 0.75           # つなぐ向きのずれの上限（ラジアン）
CORNER = 0.9          # 角とみる曲がり（ラジアン。角はならさない）
CALM = 5.0            # 線をならす幅
WIDTHS = (1.2, 4.0)   # ストロークの太さの範囲（2 倍の紙の画素）


def ridges(dark, scales=SCALES):
    """濃さの図の尾根。返すのは (強さ, 尾根の画素より細かいずれ dy, dx, 向き ty, tx, 尾根の画素か)"""
    from scipy import ndimage as nd
    best = None
    for s in scales:
        g = {k: nd.gaussian_filter(dark, s, order=o, mode="nearest") for k, o in
             (("y", (1, 0)), ("x", (0, 1)), ("yy", (2, 0)), ("xx", (0, 2)), ("xy", (1, 1)))}
        half, mid = np.hypot((g["xx"] - g["yy"]) / 2, g["xy"]), (g["xx"] + g["yy"]) / 2
        low = mid - half   # 一番強く凹む向きの曲がり（尾根なら負）
        turn = 0.5 * np.arctan2(2 * g["xy"], g["xx"] - g["yy"]) + math.pi / 2   # その向き（尾根を横切る向き）
        nx, ny = np.cos(turn), np.sin(turn)
        step = -(g["x"] * nx + g["y"] * ny) / np.where(np.abs(low) < 1e-9, -1e-9, low)
        power = np.maximum(-low, 0) * s ** 1.5
        on = (np.abs(step * nx) <= 0.75) & (np.abs(step * ny) <= 0.75) & (low < 0)
        here = (power, step * ny, step * nx, nx, -ny, on)
        if best is None:
            best = [a.copy() for a in here]
        else:
            more = power > best[0]
            for a, b in zip(best, here):
                a[more] = b[more]
    return best


def _around(p):
    y, x = p
    return ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1), (y - 1, x - 1), (y - 1, x + 1), (y + 1, x - 1), (y + 1, x + 1))


def chains(mask):
    """1 画素の骨組みを、端と交わりで切った画素の列にする"""
    from scipy import ndimage as nd
    around = nd.convolve(mask.astype(int), np.ones((3, 3), int), mode="constant") - 1
    alive = {tuple(q) for q in np.argwhere(mask)}
    nodes = {p for p in alive if around[p] != 2}
    out, used = [], set()

    def walk(a, b):
        line = [a, b]
        while b not in nodes:
            used.add(b)
            ahead = [q for q in _around(b) if q in alive and q != a and q not in used]
            if not ahead:
                break
            touching = [q for q in ahead if q in nodes]
            a, b = b, (touching or ahead)[0]
            line.append(b)
        return line
    done = set()
    for p in sorted(nodes):
        for q in _around(p):
            if q not in alive or q in used or (q in nodes and (q, p) in done):
                continue
            line = walk(p, q)
            done.add((p, q))
            done.add((line[0], line[1]))
            if line[-1] in nodes:
                done.add((line[-1], line[-2]))
            out.append(line)
    for p in sorted(alive - nodes - used):   # 端も交わりも無い輪
        if p in used:
            continue
        used.add(p)
        line = [p]
        while True:
            ahead = [q for q in _around(line[-1]) if q in alive and q not in used and q not in nodes]
            if not ahead:
                break
            used.add(ahead[0])
            line.append(ahead[0])
        out.append(line + [p] if len(line) > 6 else line)
    return out


def _length(q):
    return float(np.hypot(*np.diff(q, axis=0).T).sum()) if len(q) > 1 else 0.0


def _way(q, end, reach=9.0):
    """端から外へ向かう向き"""
    p = q[::-1] if end else q
    far = np.hypot(*(p - p[0]).T)
    k = int(np.argmax(far >= reach)) if (far >= reach).any() else len(p) - 1
    d = p[0] - p[max(1, k)]
    return d / max(np.hypot(*d), 1e-6)


def _pair_up(lines, near):
    """交わりで切れた線を、一番まっすぐ続く組からつなぐ。near は同じ交わりとみる距離"""
    from scipy.spatial import cKDTree
    lines = [q for q in lines if len(q) > 1]
    ends = [(i, e) for i in range(len(lines)) for e in (0, 1)]
    at = np.array([lines[i][-e] for i, e in ends]).reshape(-1, 2)
    way = [_way(lines[i], e) for i, e in ends]
    pairs = []
    for a, b in cKDTree(at).query_pairs(near) if len(at) else ():
        if ends[a][0] == ends[b][0]:
            continue
        turn = math.acos(float(np.clip(-(way[a] @ way[b]), -1, 1)))
        if turn < TURN:
            pairs.append((turn + 0.05 * np.hypot(*(at[a] - at[b])), a, b))
    return _joined(lines, ends, [(a, b, None) for _c, a, b in sorted(pairs)])


def _joined(lines, ends, pairs):
    """端の組 (端, 端, 間の点) を先頭から採ってつなぐ。1 つの端は 1 回だけ"""
    mate = {}
    index = {e: k for k, e in enumerate(ends)}
    for a, b, way in pairs:
        if a not in mate and b not in mate:
            mate[a], mate[b] = (b, way), (a, None if way is None else way[::-1])
    out, seen = [], set()
    for first in range(len(lines)):
        if first in seen:
            continue
        i, e = first, 0   # 始まりの端まで戻る（輪なら 1 周で止まる）
        back = {i}
        while index[(i, e)] in mate:
            j, f = ends[mate[index[(i, e)]][0]]
            if j in back:
                break
            back.add(j)
            i, e = j, 1 - f
        parts = []
        while i not in seen:
            seen.add(i)
            parts.append(lines[i] if e == 0 else lines[i][::-1])
            tail = index[(i, 1 - e)]
            if tail not in mate:
                break
            k, way = mate[tail]
            if way is not None:
                parts.append(way)
            i, e = ends[k]
        out.append(np.concatenate(parts))
    return out


def _bridge(lines, dark, gap, seen):
    """切れた線の端どうしを、向きが合い、間に図の濃さが残る所だけ、なめらかな曲線でつなぐ"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    ends = [(i, e) for i in range(len(lines)) for e in (0, 1)]
    if not ends:
        return lines
    at = np.array([lines[i][-e] for i, e in ends])
    way = [_way(lines[i], e, 14.0) for i, e in ends]
    size = [_length(q) for q in lines]
    pairs = []
    for a, b in cKDTree(at).query_pairs(STRAIGHT_GAP * gap):
        i, j = ends[a][0], ends[b][0]
        far = float(np.hypot(*(at[b] - at[a])))
        if far < 1e-6 or far > 1.2 * max(size[i], size[j]) or (i == j and size[i] < 4 * far):
            continue
        ahead = (at[b] - at[a]) / far
        ta, tb = (math.acos(float(np.clip(v, -1, 1))) for v in (way[a] @ ahead, -(way[b] @ ahead)))
        if max(ta, tb) > TURN and far > 4:
            continue
        if far > gap and (max(ta, tb) > 0.1 or min(size[i], size[j]) < 1.2 * far):   # 遠い端は、柱や床のまっすぐな線だけ
            continue
        t = np.linspace(0, 1, max(3, int(far)))[1:-1, None]
        reach = 0.4 * far
        p0, p1, p2, p3 = at[a], at[a] + reach * way[a], at[b] + reach * way[b], at[b]
        run = (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3
        if far > 5 and np.percentile(nd.map_coordinates(dark, run.T, order=1, mode="nearest"), 25) < seen:
            continue
        pairs.append((far * (1 + ta + tb), a, b, run))
    return _joined(lines, ends, [(a, b, run) for _c, a, b, run in sorted(pairs, key=lambda p: p[:3]) if ends[a][0] != ends[b][0]])


def resample(q, step=1.0):
    d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
    keep = np.concatenate([[True], np.diff(d) > 1e-6])
    q, d = q[keep], d[keep]
    if d[-1] < step:
        return q
    u = np.linspace(0, d[-1], max(3, int(round(d[-1] / step)) + 1))
    return np.stack([np.interp(u, d, q[:, k]) for k in (0, 1)], 1)


def smooth(q, width=CALM):
    """なぞりの震えを取る。角（急に曲がる所）で分け、角と端の点は動かさない"""
    from scipy import ndimage as nd
    q = resample(q)
    if len(q) < 8:
        return q
    calm = nd.gaussian_filter1d(q, 1.5, axis=0, mode="nearest")
    w = 6
    a, b = calm[w:-w] - calm[:-2 * w], calm[2 * w:] - calm[w:-w]
    turn = np.abs(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(1))) if len(q) > 2 * w + 1 else np.zeros(0)
    peak = [k + w for k in np.flatnonzero(turn > CORNER) if turn[k] == turn[max(0, k - w):k + w + 1].max()]
    cuts = [0]
    for k in peak:
        if k - cuts[-1] > w:
            cuts.append(k)
    cuts.append(len(q) - 1)
    out = []
    for s, e in zip(cuts, cuts[1:]):
        part = q[s:e + 1]
        # 端を点で裏返して延ばしてからならすと、端が縮まず、端の点も動かない
        pad = min(len(part) - 1, int(3 * width))
        long = np.concatenate([2 * part[0] - part[pad:0:-1], part, 2 * part[-1] - part[-2:-pad - 2:-1]])
        got = nd.gaussian_filter1d(long, min(width, len(part) / 6), axis=0)[pad:pad + len(part)]
        out.append(got if not out else got[1:])
    return np.concatenate(out)


def _ruled(p, unit):
    """ほとんどまっすぐな長い線（柱、窓枠、床）は、震えを取って定規に沿わせる。手の揺れは少し残す"""
    size = _length(p)
    if size < 90 * unit:
        return p
    middle = p.mean(axis=0)
    d = np.linalg.svd(p - middle, full_matrices=False)[2][0]
    line = middle + ((p - middle) @ d)[:, None] * d
    off = np.hypot(*(p - line).T).max()
    return line + 0.2 * (p - line) if off < 1.5 * unit + 0.006 * size else p


def trace(dark, strong=STRONG, weak=WEAK, scales=SCALES, calm=CALM, unit=1.0):
    """濃さの図から線の道。返すのは [(点 (y, x) の列, 強さの列)]。unit は図の大きさ（元の絵の 2 倍の図を 1 とする）"""
    from scipy import ndimage as nd
    from skimage.morphology import skeletonize
    dark = np.asarray(dark, np.float32)
    power, dy, dx, _ty, _tx, on = ridges(dark, [s * unit for s in scales])
    level = nd.gaussian_filter(dark, 0.7)
    keep = on & (power > weak)
    marks, _n = nd.label(keep, np.ones((3, 3), int))
    top = nd.maximum(np.minimum(power, level), marks, np.arange(marks.max() + 1))
    many = np.bincount(marks.ravel(), minlength=marks.max() + 1)
    mean = nd.sum(np.minimum(power, level), marks, np.arange(marks.max() + 1)) / np.maximum(many, 1)
    good = ((top > strong) & (many >= 4)) | ((many >= LONG_FAINT * unit) & (mean > 1.4 * weak))
    good[0] = False
    bone = skeletonize(nd.binary_closing(good[marks], np.ones((2, 2), bool)))
    lines = [np.array([(y + np.clip(dy[y, x], -0.75, 0.75) * on[y, x], x + np.clip(dx[y, x], -0.75, 0.75) * on[y, x]) for y, x in c])
             for c in chains(bone)]
    lines = _no_spurs(lines, SPUR * unit)
    lines = _pair_up(lines, 3.0 * unit)
    lines = _no_rungs(lines, RUNG * unit)
    lines = _bridge(lines, level, GAP * unit, GAP_SEEN * weak)
    lines = _bridge(lines, level, 0.5 * GAP * unit, 0.0)
    out = []
    for q in lines:
        size = _length(q)
        seen = nd.map_coordinates(level, resample(q).T, order=1, mode="nearest")
        if size < SHORT * unit and (size < DOT * unit or seen.max() < 3 * strong):   # はっきり濃い点（鼻先）は残す
            continue
        if size < FAINT_SHORT * unit and np.median(seen) < 1.6 * strong:
            continue
        p = _ruled(smooth(q, calm * unit), unit)
        out.append((p, nd.map_coordinates(level, p.T, order=1, mode="nearest")))
    return out


def _no_spurs(lines, least):
    """片方の端だけが交わりにつながる短い枝を外す"""
    count = {}
    for q in lines:
        for p in (q[0], q[-1]):
            k = tuple(np.rint(p).astype(int))
            count[k] = count.get(k, 0) + 1

    def met(p):
        y, x = np.rint(p).astype(int)
        return sum(count.get((y + a, x + b), 0) for a in (-1, 0, 1) for b in (-1, 0, 1)) > 1
    return [q for q in lines if _length(q) >= least or met(q[0]) == met(q[-1])]


def _no_rungs(lines, least):
    """並んだ 2 本の線の間に渡った、はしごの段のような短い線を外す"""
    from scipy.spatial import cKDTree
    owner = np.concatenate([np.full(len(q), i) for i, q in enumerate(lines)]) if lines else np.zeros(0)
    if not len(owner):
        return lines
    tree = cKDTree(np.concatenate(lines))

    def met(p, i):
        return any(owner[j] != i for j in tree.query_ball_point(p, 2.6))
    return [q for i, q in enumerate(lines) if _length(q) >= least or not (met(q[0], i) and met(q[-1], i))]


def weights(paths, picture, scale):
    """道の点ごとの太さ（0〜1）。両脇の色の差が大きい長い線（物の外の輪郭）は太く、同じ物の中の線と短い線は細い。
    picture は元の絵、scale は図が元の絵の何倍か"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    lab = rgb2lab(np.asarray(picture.convert("RGB"))).astype(np.float32)
    soft = [nd.gaussian_filter(lab[..., c], 1.5) for c in range(3)]
    out = []
    for p, seen in paths:
        q = (p + 0.5) / scale - 0.5
        t = np.gradient(nd.gaussian_filter1d(q, 2 * scale, axis=0, mode="nearest"), axis=0)
        n = np.stack([-t[:, 1], t[:, 0]], 1) / np.maximum(np.hypot(*t.T), 1e-6)[:, None]
        a, b = (np.stack([nd.map_coordinates(c, (q + r * n).T, order=1, mode="nearest") for c in soft], 1) for r in (6.0, -6.0))
        step = np.linalg.norm(a - b, axis=1)
        long = 6 * scale
        calm = nd.gaussian_filter1d(np.clip(step / 45, 0, 1), long, mode="nearest")
        ink = nd.gaussian_filter1d(np.clip(seen, 0, 1), long, mode="nearest")
        whole = min(1.0, _length(p) / (90 * scale))
        out.append(np.clip(0.1 + 0.55 * calm * (0.4 + 0.6 * whole) + 0.35 * ink * whole, 0, 1))
    return out


def _room(whole, every, owner, tree, reach):
    """道の点ごとの、並んで走る隣の線までの距離（reach より遠ければ reach）。交わる線と突き当たる線は数えない"""
    from scipy import ndimage as nd
    way = np.concatenate([_headings(p) for p in whole])
    along = np.concatenate([np.arange(len(p)) for p in whole])
    far, near = tree.query(every, k=48, distance_upper_bound=reach)
    here = np.minimum(near, len(every) - 1)
    apart = every[here] - every[:, None]
    side = np.abs(apart[..., 0] * way[:, None, 1] - apart[..., 1] * way[:, None, 0])   # 線を横切る向きの離れ
    same = np.abs((way[here] * way[:, None]).sum(-1)) > 0.8
    other = (owner[here] != owner[:, None]) | (np.abs(along[here] - along[:, None]) > 3 * reach)
    ok = np.isfinite(far) & same & other & (side > 0.75 * far)
    gap = np.where(ok, far, reach).min(1)
    out, k = [], 0
    for p in whole:
        out.append(nd.gaussian_filter1d(nd.minimum_filter1d(gap[k:k + len(p)], 9, mode="nearest"), 5, mode="nearest"))
        k += len(p)
    return out


def _headings(p):
    from scipy import ndimage as nd
    t = np.gradient(nd.gaussian_filter1d(p, 3, axis=0, mode="nearest"), axis=0)
    return t / np.maximum(np.hypot(*t.T), 1e-6)[:, None]


def strokes(paths, picture, scale, paper=2.0, widths=WIDTHS, color=(24, 22, 26)):
    """道を、元の絵の paper 倍の紙に引くストロークにする。入りと抜きは線の端で細くし、ほかの線に突き当たる端はあまり細くしない"""
    from scipy.spatial import cKDTree
    k = paper / scale
    heavy = weights(paths, picture, scale)
    whole = [p for p, _s in paths]
    if not whole:
        return []
    owner = np.concatenate([np.full(len(p), i) for i, p in enumerate(whole)])
    every = np.concatenate(whole)
    tree = cKDTree(every)
    room = _room(whole, every, owner, tree, 14.0 * scale)
    out = []
    for i, ((p, _seen), w) in enumerate(zip(paths, heavy)):
        size = _length(p)
        wide = widths[0] + (widths[1] - widths[0]) * w
        wide *= min(1.0, 0.55 + 0.45 * size / (40 * scale))   # 短い線は細く
        wide = np.minimum(wide, np.maximum(THIN, CROWD * k * room[i]))
        u = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
        for end in (0, 1):
            tip = p[-1] if end else p[0]
            near = [owner[j] for j in tree.query_ball_point(tip, 2.5 * scale)]
            free = all(o == i for o in near)
            away = u[-1] - u if end else u
            reach = min((34 if end else 16) * scale, (0.5 if end else 0.3) * size) if free else min(5 * scale, 0.2 * size)
            low = 0.16 if free else 0.6
            wide = wide * (low + (1 - low) * np.clip(away / max(reach, 1e-6), 0, 1) ** 0.8)
        most = float(wide.max())
        at = (p + 0.5) * k - 0.5
        points = [(round(float(x), 2), round(float(y), 2), round(float(np.clip(v / most, 0.05, 1)), 3)) for (y, x), v in zip(at, wide)]
        out.append({"tool": "gpen", "color": tuple(color), "width": round(most, 2), "points": points, "what": "輪郭" if w.mean() > 0.5 else "中の線"})
    return out


DARK = 0.26           # まつ毛と瞳孔とみる暗さ（一番暗い所から肌までのうち、暗い側のこの割合）
EYE = (0.33, 0.27)    # 目のまわりとみる楕円の半径（2 つの目の間の倍。横、縦）
LASH = 4.6            # 1 本の筆でなぞる暗い所の、太さの上限（元の絵の画素。目の間 100 画素のとき）


def _pointed(p, wide):
    """太い筆の線の両端を、丸い頭のままにせず、向いている先へ半分の太さだけ伸ばして細く抜く"""
    head = _headings(p)
    for end in (0, -1):
        n = max(2, int(wide[end] / 2))
        t = np.arange(1, n + 1)[:, None]
        way = -head[0] if end == 0 else head[-1]
        more = p[end] + way * t
        thin = wide[end] * (1 - t[:, 0] / (n + 1)) ** 0.8
        if end == 0:
            p, wide = np.concatenate([more[::-1], p]), np.concatenate([thin[::-1], wide])
        else:
            p, wide = np.concatenate([p, more]), np.concatenate([wide, thin])
    return p, wide


def eye_ink(picture, points, paths, scale, paper=2.0, color=(24, 22, 26)):
    """上まぶたとまつ毛、瞳の暗い所を、元の絵の暗い形のとおりに太い筆でなぞる。返すのは (ストローク, 残す道)。
    模型は太いまつ毛を縁の 2 本の線で返すので、そのままでは目が空の輪になる。暗い形の真ん中を、その太さの筆で引き、縁の線は外す"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    from skimage.morphology import skeletonize
    from atelier.ai import trace_lines
    eyes = [np.array((points or {})[n][:2], float) for n in ("left_eye", "right_eye") if n in (points or {})]
    if len(eyes) != 2:
        return [], paths
    gap = float(np.hypot(*(eyes[0] - eyes[1])))
    if gap < 12:
        return [], paths
    z = max(2, int(math.ceil(260 / gap)))   # 目の間が 260 画素ほどになるまで大きくして形を読む
    out, laid = [], []
    for cx, cy in eyes:
        x0, y0 = max(0, int(cx - 0.42 * gap)), max(0, int(cy - 0.36 * gap))
        x1, y1 = min(picture.width, int(cx + 0.42 * gap) + 1), min(picture.height, int(cy + 0.36 * gap) + 1)
        part = trace_lines._enlarged(picture.crop((x0, y0, x1, y1)), z)
        light = nd.gaussian_filter(np.asarray(part.convert("L"), np.float32), max(0.35 * z, 0.005 * gap * z))
        yy, xx = np.mgrid[:light.shape[0], :light.shape[1]]
        inside = np.hypot(((xx + 0.5) / z + x0 - cx) / (EYE[0] * gap), ((yy + 0.5) / z + y0 - cy) / (EYE[1] * gap)) < 1
        floor, skin = np.percentile(light[inside], (3, 85))
        cut = floor + DARK * (skin - floor)   # 肌の明るさから見て、一番暗い側だけ
        dark = nd.binary_opening((light < cut) & inside, iterations=max(1, z // 4))
        marks, n = nd.label(dark)
        sizes = nd.sum(dark, marks, np.arange(n + 1))
        dark = (sizes > (0.03 * gap * z) ** 2 * 4)[marks] & dark
        half = nd.distance_transform_edt(dark)
        bone = skeletonize(dark)
        most = 0.5 * LASH * gap / 100 * z * 2
        for q in _pair_up(_no_spurs([np.array(c, float) for c in chains(bone)], 0.05 * gap * z), 1.5):
            if _length(q) < 0.05 * gap * z:
                continue
            p = smooth(q, 0.02 * gap * z)
            if np.median(np.hypot(((p[:, 1] + 0.5) / z + x0 - cx) / (EYE[0] * gap), ((p[:, 0] + 0.5) / z + y0 - cy) / (EYE[1] * gap))) > 0.88:
                continue   # 目の外の髪の筋
            wide = 2 * np.minimum(nd.map_coordinates(half, p.T, order=1), most)
            wide = nd.gaussian_filter1d(wide, 0.015 * gap * z, mode="nearest")
            p, wide = _pointed(p, wide)
            wide = wide * paper / z
            at = ((p + 0.5) / z + (y0, x0)) * paper - 0.5
            laid.append(((at + 0.5) * scale / paper - 0.5, wide / 2 * scale / paper))
            top = max(1.0, float(wide.max()))
            out.append({"tool": "gpen", "color": tuple(color), "width": round(top, 2), "what": "まつ毛",
                        "points": [(round(float(x), 2), round(float(y), 2), round(float(np.clip(v / top, 0.05, 1)), 3)) for (y, x), v in zip(at, wide)]})
    if not laid:
        return out, paths
    tree = cKDTree(np.concatenate([q for q, _r in laid]))
    round_ = np.concatenate([r for _q, r in laid])
    kept = []
    for p, seen in paths:
        far, i = tree.query(p)
        free = far > round_[i] + 0.8 * scale   # 太い筆で引いた所の縁の線は外す
        if free.all():
            kept.append((p, seen))
            continue
        for run in np.split(np.arange(len(p)), np.flatnonzero(np.diff(free.astype(int))) + 1):
            if free[run[0]] and len(run) >= SHORT:
                kept.append((p[run], seen[run]))
    return out, kept


SHADE_GAP = 0.0092    # 影の斜線の間隔（絵の短い辺の倍）。線ごとに 0.75〜1.35 倍に散らす
SHADE_LONG = (0.035, 0.085)   # 影の斜線の長さの範囲（同じ）
SHADE_BEND = 0.3      # 1 本の斜線の曲がりの上限（ラジアン）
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
            place |= nd.binary_opening(one & (light < mid), iterations=max(1, round(unit * 0.004)))
    marks, n = nd.label(place)
    place &= (np.bincount(marks.ravel(), minlength=n + 1) > unit * unit * 0.0018)[marks]
    drawn = np.ones((h, w), bool)
    turn = np.zeros((2, h, w), np.float32)
    for p, _seen in paths:
        q = np.clip(np.rint((p + 0.5) / scale - 0.5).astype(int), 0, (h - 1, w - 1))
        t = _headings(p)
        drawn[q[:, 0], q[:, 1]] = False
        np.add.at(turn[0], (q[:, 0], q[:, 1]), t[:, 1] ** 2 - t[:, 0] ** 2)
        np.add.at(turn[1], (q[:, 0], q[:, 1]), 2 * t[:, 0] * t[:, 1])
    place &= nd.distance_transform_edt(drawn) > max(2.0, unit * 0.004)
    if not place.any():
        return []
    turn = np.stack([nd.gaussian_filter(c, unit * 0.03, truncate=6) for c in turn])
    angle = 0.5 * np.arctan2(turn[1], turn[0]) + math.radians(SHADE_TILT)
    rng = np.random.default_rng(7)
    gap = SHADE_GAP * unit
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
            bow = rng.normal(0, 0.0022)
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
            line = run + _headings(run)[:, ::-1] * (1, -1) * shake[:, None]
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
