"""線の道（点 (y, x) の列）を扱う小さな計算。骨組みから道を起こし、切れた端をつなぎ、震えを取る。絵も画面も使わない。"""
from __future__ import annotations

import math

import numpy as np

SHORT = 9.0           # どこにもつながらない、これより短い線は外す（鼻と口の端は残る長さ）
STRAIGHT_GAP = 4.0    # 長くまっすぐな線の端どうしは、GAP のこの倍までつなぐ
TURN = 0.75           # つなぐ向きのずれの上限（ラジアン）
CORNER = 0.9          # 角とみる曲がり（ラジアン。角はならさない）
CALM = 5.0            # 線をならす幅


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


def length_of(q):
    return float(np.hypot(*np.diff(q, axis=0).T).sum()) if len(q) > 1 else 0.0


def way_out(q, end, reach=9.0):
    """端から外へ向かう向き"""
    p = q[::-1] if end else q
    far = np.hypot(*(p - p[0]).T)
    k = int(np.argmax(far >= reach)) if (far >= reach).any() else len(p) - 1
    d = p[0] - p[max(1, k)]
    return d / max(np.hypot(*d), 1e-6)


def pair_up(lines, near):
    """交わりで切れた線を、一番まっすぐ続く組からつなぐ。near は同じ交わりとみる距離"""
    from scipy.spatial import cKDTree
    lines = [q for q in lines if len(q) > 1]
    ends = [(i, e) for i in range(len(lines)) for e in (0, 1)]
    at = np.array([lines[i][-e] for i, e in ends]).reshape(-1, 2)
    way = [way_out(lines[i], e) for i, e in ends]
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


def bridge(lines, dark, gap, seen, short=False, check=None):
    """切れた線の端どうしを、向きが合い、間に図の濃さが残る所だけ、なめらかな曲線でつなぐ。short は、線の長さより広い間もつなぐ。
    check(手前の線, 間の点, 向こうの線) が偽なら、元の絵で同じ線が続いていないので、つながない"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    ends = [(i, e) for i in range(len(lines)) for e in (0, 1)]
    if not ends:
        return lines
    at = np.array([lines[i][-e] for i, e in ends])
    way = [way_out(lines[i], e, 14.0) for i, e in ends]
    size = [length_of(q) for q in lines]
    pairs, board = [], _board(lines, dark.shape)
    for a, b in cKDTree(at).query_pairs(STRAIGHT_GAP * gap):
        i, j = ends[a][0], ends[b][0]
        far = float(np.hypot(*(at[b] - at[a])))
        if far < 1e-6 or (far > 1.2 * max(size[i], size[j]) and not short) or (i == j and size[i] < 4 * far):
            continue
        ahead = (at[b] - at[a]) / far
        ta, tb = (math.acos(float(np.clip(v, -1, 1))) for v in (way[a] @ ahead, -(way[b] @ ahead)))
        if max(ta, tb) > (1.1 if short else TURN) and far > 4:
            continue
        if far > gap and (max(ta, tb) > 0.1 or min(size[i], size[j]) < 1.2 * far):   # 遠い端は、柱や床のまっすぐな線だけ
            continue
        t = np.linspace(0, 1, max(3, int(far)))[1:-1, None]
        reach = 0.4 * far
        out_a, out_b = way[a], way[b]
        if short:   # 口は、端の傾きのまま延ばすと「く」の字に折れるので、寝かせてつなぐ
            out_a, out_b = (v / max(np.hypot(*v), 1e-6) for v in (out_a + 1.5 * ahead, out_b - 1.5 * ahead))
        p0, p1, p2, p3 = at[a], at[a] + reach * out_a, at[b] + reach * out_b, at[b]
        run = (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3
        if far > 10:   # 間を別の線が横切るなら、手前に物がある（指の後ろの窓枠）
            k = np.clip(np.rint(run[3:-3]).astype(int), 0, (dark.shape[0] - 1, dark.shape[1] - 1))
            if np.any(~np.isin(board[k[:, 0], k[:, 1]], (0, i + 1, j + 1))):
                continue
        if far > 5 and np.percentile(nd.map_coordinates(dark, run.T, order=1, mode="nearest"), 25) < seen:
            continue
        if check is not None and not check(lines[i] if ends[a][1] else lines[i][::-1], run, lines[j][::-1] if ends[b][1] else lines[j]):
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
        w = min(width, len(part) / 6)
        got = nd.gaussian_filter1d(long, w, axis=0)
        got = (got + nd.gaussian_filter1d(long - got, w, axis=0))[pad:pad + len(part)]   # ならして縮んだ曲がりを戻す
        out.append(got if not out else got[1:])
    return np.concatenate(out)


def ruled(p, unit):
    """ほとんどまっすぐな長い線（柱、窓枠、床）は、震えを取って定規に沿わせる。手の揺れは少し残す"""
    size = length_of(p)
    if size < 90 * unit:
        return p
    middle = p.mean(axis=0)
    d = np.linalg.svd(p - middle, full_matrices=False)[2][0]
    line = middle + ((p - middle) @ d)[:, None] * d
    off = np.hypot(*(p - line).T).max()
    return line + 0.2 * (p - line) if off < 1.5 * unit + 0.006 * size else p


def crests(deep, ny, nx, weak):
    """横切る向き (ny, nx) に一番深い画素（芯）と、芯の画素からのずれ"""
    from scipy import ndimage as nd
    at = np.nonzero(deep > weak)
    n = np.stack([ny[at], nx[at]])
    a, c = (nd.map_coordinates(deep, np.stack(at) + k * n, order=1, mode="nearest") for k in (1, -1))
    b = deep[at]
    slip = np.clip((a - c) / np.maximum(2 * (2 * b - a - c), 1e-6), -0.75, 0.75)
    on, dy, dx = np.zeros(deep.shape, bool), np.zeros(deep.shape, np.float32), np.zeros(deep.shape, np.float32)
    on[at] = (b >= a) & (b >= c)
    dy[at], dx[at] = slip * n
    return on, dy, dx


def is_mouth(p, face):
    """鼻と口のある所にすっかり入る、短い線か"""
    return face is not None and length_of(p) < 1.1 * face[1] and float(np.hypot(*(p - face[0]).T).max()) < face[1]


def steady(mask, width):
    """点ごとの判定から、短い途切れと短い飛び地をならす"""
    from scipy import ndimage as nd
    return nd.gaussian_filter1d(mask.astype(np.float32), width, mode="nearest") > 0.5


def spans(mask):
    """真の続く区間（始め, 終わりの次）"""
    edge = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    return list(zip(edge[::2], edge[1::2]))


def tallest(a, marks):
    """印ごとの一番大きい値。nd.maximum は全画素を並べ替えるので、4 倍の絵では何秒もかかる"""
    out = np.zeros(int(marks.max()) + 1, np.float32)
    on = marks > 0
    np.maximum.at(out, marks[on], a[on])
    return out


def _board(lines, shape):
    """線の通る画素の番号（線の番号 + 1。無い所は 0）"""
    board = np.zeros(shape, np.int32)
    for i, q in enumerate(lines):
        k = np.clip(np.rint(resample(q) if len(q) > 1 else q).astype(int), 0, (shape[0] - 1, shape[1] - 1))
        board[k[:, 0], k[:, 1]] = i + 1
    return board


def reach_out(lines, shape, far, check=None):
    """線の端のすぐ先に別の線があれば、そこまで伸ばして突き当てる。先に何も無い端はそのまま抜く。
    check(線, 伸ばす点) が偽なら伸ばさない"""
    from scipy import ndimage as nd
    board = nd.grey_dilation(_board(lines, shape), 3)
    out = []
    for i, q in enumerate(lines):
        for end in (0, 1):
            if length_of(q) < 2 * far:
                break
            tip, way = q[-end], way_out(q, end, 12.0)
            run = tip + way * np.arange(0.0, far + 0.5, 0.5)[:, None]
            k = np.rint(run).astype(int)
            k = k[((k >= 0) & (k < shape)).all(1)]
            hit = np.flatnonzero((board[k[:, 0], k[:, 1]] != 0) & (board[k[:, 0], k[:, 1]] != i + 1))
            if len(hit) and hit[0] > 2:
                more = run[2:hit[0] + 2]
                if check is not None and not check(q if end else q[::-1], more):
                    continue
                q = np.concatenate([q, more]) if end else np.concatenate([more[::-1], q])
        out.append(q)
    return out


def straight_ends(q, reach):
    """交わりのすぐ手前は、骨組みが隣の線へ引かれて曲がる。手前からまっすぐ交わりへ向かわせる"""
    if len(q) < 2 or length_of(q) < 4 * reach:
        return q
    for _side in (0, 1):
        far = np.hypot(*(q - q[0]).T)
        k = int(np.argmax(far >= reach))
        t = np.linspace(0, 1, k + 1)[:, None]
        q = np.concatenate([q[0] + (q[k] - q[0]) * t, q[k + 1:]])[::-1]
    return q


def no_spurs(lines, least):
    """片方の端だけが交わりにつながる短い枝を外す"""
    count = {}
    for q in lines:
        for p in (q[0], q[-1]):
            k = tuple(np.rint(p).astype(int))
            count[k] = count.get(k, 0) + 1

    def met(p):
        y, x = np.rint(p).astype(int)
        return sum(count.get((y + a, x + b), 0) for a in (-1, 0, 1) for b in (-1, 0, 1)) > 1
    return [q for q in lines if length_of(q) >= least or met(q[0]) == met(q[-1])]


def no_rungs(lines, least):
    """並んだ 2 本の線の間に渡った、はしごの段のような短い線を外す"""
    from scipy.spatial import cKDTree
    owner = np.concatenate([np.full(len(q), i) for i, q in enumerate(lines)]) if lines else np.zeros(0)
    if not len(owner):
        return lines
    tree = cKDTree(np.concatenate(lines))

    def met(p, i):
        return any(owner[j] != i for j in tree.query_ball_point(p, 2.6))
    return [q for i, q in enumerate(lines) if length_of(q) >= least or not (met(q[0], i) and met(q[-1], i))]


def headings(p):
    from scipy import ndimage as nd
    t = np.gradient(nd.gaussian_filter1d(p, 3, axis=0, mode="nearest"), axis=0)
    return t / np.maximum(np.hypot(*t.T), 1e-6)[:, None]


def bow_of(p):
    """両端を結ぶ直線からの、道の離れの最大"""
    way = p[-1] - p[0]
    long = float(np.hypot(*way))
    return float(np.abs((p - p[0]) @ np.array([-way[1], way[0]])).max() / long) if long > 1e-6 else np.inf
