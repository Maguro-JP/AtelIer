"""4 倍に広げた絵の「両脇より暗い筋」を、順番に筆でなぞれるストロークにする。画面は使わない。

元の絵の明暗の差から計算で線を読むと、縁が 1 画素の段になり、前髪と輪郭が途切れ、塗りの境まで線になった。
線を読む専用の模型の図をそのままなぞると、図の線がにじんで太く、目・指・髪の形と太さが元の絵とずれた。
ここでは、線の位置と太さは広げた絵の筋から取り、模型の図は「どの筋が線か」を選ぶのに使う（`read_lines.py` が渡す）。
絵にも図にも無い所へは線を足さない。切れ目をつなぐのも、間に薄くても濃さがある所か、向きのそろった短い間だけ。
値はどれも私の推測で、制服の少女・手・動物・室内の 4 枚を見て決めた。座標と長さは、断りが無ければ 4 倍の絵の画素の半分。
"""
from __future__ import annotations

import math

import numpy as np

SPUR = 7.0            # 線の途中から出る、これより短い枝は毛羽とみて外す
SHORT = 9.0           # どこにもつながらない、これより短い線は外す（鼻と口の端は残る長さ）
DOT = 3.0             # はっきり濃ければ残す点の長さ
FAINT_SHORT = 26.0    # 薄い線は、これより短ければ外す
LONG_FAINT = 34.0     # 薄くても、これより長く続いていれば線とみる（手のひらのしわ）
CROWD = 0.42          # 並んで走る隣の線との間の、この割合より太くしない（目・前髪・ひだが黒い塊にならない）
THIN = 1.25           # 線の途中を、これより細くしない（紙の画素）。ペンの太さは段になっていて、これより細い所は消えかけて点々に見えた
RUNG = 15.0           # 両端が別の線に突き当たる、これより短い線は、並んだ線の間に渡った屑とみて外す
GAP = 22.0            # 切れた線の端どうしをつなぐ距離の上限
STRAIGHT_GAP = 4.0    # 長くまっすぐな線の端どうしは、GAP のこの倍までつなぐ
GAP_SEEN = 0.35       # つなぐ間の濃さの下限（線とみる弱い方の境 weak の倍）
TURN = 0.75           # つなぐ向きのずれの上限（ラジアン）
CORNER = 0.9          # 角とみる曲がり（ラジアン。角はならさない）
CALM = 5.0            # 線をならす幅
RULED = 45.0          # まっすぐなら定規で引いた線とみる長さ（元の絵の画素）
WIDTHS = (1.3, 4.2)   # ストロークの太さの範囲（2 倍の紙の画素）
INK = (24, 22, 26)
SHADE_DEEP, SHADE_ALIKE, SHADE_STEP, SHADE_FREE = 3.0, 8.0, 25.0, 60.0   # 影の境とみる、筋の浅さ（明るさ）、両脇の色みの差、明るさの差、道の途中でも切る長さ
BETWEEN, DOUBLE = 10.0, 5.6   # 2 本の線に挟まれたとみる距離と、二重線とみる距離
CLOSE = 9.0           # 込み合った所で、弱い方を間引く隣との距離
EDGE = (20.0, 32.0)   # 物の縁とみる、両脇の色みの差と明るさの差
SEEN = 5.0            # 線のまわりに、これより大きい色の違いが無ければ、元の絵に無い線とみる
SCRAP = (24.0, 32.0)  # 宙に浮いた切れ端とみる長さ。はっきり濃い線（髪に近い口）は短い方で見る
FURROW = (1.8, 2.8, 4.4)   # 描かれた線の筋を見る幅（4 倍に広げた絵の画素）
PLAIN = 2.6           # 線のふつうの深さがこれより浅い絵は、線を描かずに塗った絵とみる
FACE_FAINT = (2.0, 0.4)   # 鼻と口のある所の薄い筋を強める倍率と、網の図の濃さの下限（小さい口の真ん中と鼻は、網が線と読まない）
DASH = 0.075          # 宙に浮いた切れ端とみる、縦横のまっすぐな線の長さの上限（絵の短い辺の倍）
SKIN_ALIKE, SKIN_STEP, SKIN_TURN = 28.0, 38.0, 10.0   # 両脇とも肌の色で、色の濃さ・明るさ・色みの差がこれより小さい段は影の境とみる
                      # （ももと首の影は、色の濃さも変わる。手と、肌に近い色の壁との境は、色みが変わる）
FLAT = 1.2            # 縁の無い所とみる、色の変わり方の上限（Lab／画素）
STEP_SOFT = 2.0       # 物の境を測るときのぼかし（元の絵の画素）
STEP_SEEN = (0.9, 2.0)   # 物の境とみる色の段の傾き（Lab／画素）。濃い方がどこかにあり、薄い方まで続く所
STEP_CLEAR = 4.5      # もう線のある所とみる距離（元の絵の画素）
FULL = (2.2, 8.0)     # 一番濃い線とみる筋の深さの範囲（明るさ 0〜100 のうち）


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


def _bridge(lines, dark, gap, seen, short=False):
    """切れた線の端どうしを、向きが合い、間に図の濃さが残る所だけ、なめらかな曲線でつなぐ。short は、線の長さより広い間もつなぐ"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    ends = [(i, e) for i in range(len(lines)) for e in (0, 1)]
    if not ends:
        return lines
    at = np.array([lines[i][-e] for i, e in ends])
    way = [_way(lines[i], e, 14.0) for i, e in ends]
    size = [_length(q) for q in lines]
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


def furrows(dark, scales=FURROW):
    """両脇より暗い筋の深さと、筋を横切る向き (ny, nx)。塗りの境は片側だけが暗いので弱く出る"""
    from scipy import ndimage as nd
    deep = ny = nx = None
    for s in scales:
        yy, xx, xy = (nd.gaussian_filter(dark, s, order=o, mode="nearest", truncate=3.5) for o in ((2, 0), (0, 2), (1, 1)))
        now = np.maximum(-((yy + xx) / 2 - np.hypot((xx - yy) / 2, xy)), 0) * np.float32(s * s)
        turn = 0.5 * np.arctan2(2 * xy, xx - yy) + np.float32(math.pi / 2)
        if deep is None:
            deep, ny, nx = now, np.sin(turn), np.cos(turn)
            continue
        more = now > deep
        deep[more], ny[more], nx[more] = now[more], np.sin(turn[more]), np.cos(turn[more])
    return deep, ny, nx


def _tops(deep, ny, nx, weak):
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


def trace_furrows(picture, gate, read=None, strong=0.38, weak=0.13, calm=5.0, face=None, person=False):
    """はっきり 4 倍に広げた絵の、両脇より暗い筋（描かれた線）を道にする。gate は線の模型が線と読んだ度合い（同じ大きさ、0〜1）。
    線の位置と太さは絵の筋そのものから取り、影の境や布の織り目のように、模型が線と読まなかった筋を gate で落とす。
    read は模型の線の図（同じ大きさ）。光る物の縁のように、暗い筋は無いが模型が線と読んだ所だけは、これで引く。
    face は鼻と口のある所（真ん中の y, x と半径）。ここの短い線は切れ端とみず、薄い筋も拾う。person は人物の絵か"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    lab = rgb2lab(np.asarray(picture.convert("RGB"))).astype(np.float32)
    deep, ny, nx = furrows(100 - lab[..., 0])
    small = nd.gaussian_filter(deep[::4, ::4] ** 2, 20, mode="nearest")   # まわりの筋の深さ。暗い絵の浅い筋も拾う
    drawn = deep[::4, ::4][gate[::4, ::4] > 0.6]
    usual = float(np.percentile(drawn, 60)) if drawn.size else FULL[1]   # この絵の線の、ふつうの深さ
    if read is not None and usual < PLAIN:
        return _no_dashes(with_borders(_on_picture(_from_map(read, strong, weak, calm, face), lab, 2.0, face), picture, person, face),
                          min(deep.shape), face, 2.0)
    full = np.clip(2.6 * np.sqrt(np.repeat(np.repeat(small, 4, 0), 4, 1)[:deep.shape[0], :deep.shape[1]]),
                   np.clip(usual, *FULL), FULL[1])
    bare = np.minimum(deep / full, 1.6)
    deep = nd.gaussian_filter(bare * gate, 1.0)
    if face is not None:
        _faint_nose(deep, bare, gate, ny, nx, strong, weak, face)
    on, dy, dx = _tops(deep, ny, nx, weak)
    if read is not None:
        marks, n = nd.label(on, np.ones((3, 3), int))
        line = (_tallest(deep, marks) > strong) & (np.bincount(marks.ravel(), minlength=n + 1) > 24)
        line[0] = False
        rows, cols = np.nonzero(line[marks])
        near = np.zeros((deep.shape[0] // 4 + 1, deep.shape[1] // 4 + 1), bool)
        near[rows // 4, cols // 4] = True
        near = nd.binary_dilation(near, np.ones((3, 3), bool), iterations=2)   # 線になる筋から 8〜12 画素より近い所は補わない
        near[:6] = near[-7:] = near[:, :6] = near[:, -7:] = True   # 模型は絵の縁そのものも線と読むので、縁も補わない
        rest = np.where(np.repeat(np.repeat(near, 4, 0), 4, 1)[:deep.shape[0], :deep.shape[1]], 0, 1.6 * read).astype(np.float32)
        _r, my, mx = furrows(read, (2.5,))
        _no_frame(rest, my, mx)
        more = rest > np.maximum(deep, weak)
        deep[more], ny[more], nx[more] = rest[more], my[more], mx[more]
        on, dy, dx = _tops(deep, ny, nx, weak)
    paths = _no_shades(_follow(deep, dy, dx, on, deep, deep, strong, weak, calm, 2.0, face), lab, 2.0, float(np.clip(usual / FULL[1], 0.3, 1)), face,
                       _skin(picture) if person else None)
    paths = _on_picture(paths, lab, 2.0, face)
    if face is not None:
        paths = _no_shine(paths, picture, face, 2.0)
    return _no_dashes(with_borders(paths, picture, person, face), min(deep.shape), face, 2.0)


def _faint_nose(deep, bare, gate, ny, nx, strong, weak, face):
    """線の無い所にぽつんとある、薄い鼻と口の筋を、鼻と口のある所（face）だけ強めて deep に足す。
    もう線のある所のそばは強めない（鼻筋の影が箱の形の線に、鼻先の光の縁が丸い線になった）"""
    from scipy import ndimage as nd
    (y, x), r = face
    top, left = max(0, int(y - r)), max(0, int(x - r))
    here = np.s_[top:int(y + r) + 1, left:int(x + r) + 1]
    rows, cols = np.ogrid[here]
    own = deep[here]
    if min(own.shape) < 9:
        return
    more = nd.gaussian_filter(np.minimum(bare[here] * np.maximum(gate[here], FACE_FAINT[1]) * FACE_FAINT[0], 1.6), 1.0)
    more[np.hypot(rows - y, cols - x) > r] = 0
    marks, _n = nd.label(more > weak, np.ones((3, 3), int))
    now, _n = nd.label(own > weak, np.ones((3, 3), int))
    line = _tallest(own, now) > strong
    line[0] = False
    clear = nd.distance_transform_edt(~line[now]) if line.any() else np.full(own.shape, r)
    for i, where in enumerate(nd.find_objects(marks), 1):
        one = marks[where] == i
        if more[where][one].max() > strong and clear[where][one].min() > 0.4 * r and max(one.shape) < 0.6 * r:
            own[where][one] = more[where][one]


def _no_shine(paths, picture, face, unit):
    """髪のつや（まわりが暗い、髪の中の小さい明るい所）の縁を引いた、筋の無い線を外す。つやの帯が、れんがや小さな輪の並びになった"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    from atelier.ai import subject_shape
    small = _small(picture)
    light = nd.gaussian_filter(rgb2lab(np.asarray(small))[..., 0], 0.7)
    (y, x), r = face
    y, x, gap = y / 4, x / 4, r / 0.42 / 4   # 目の間。目の真ん中は、口のある所から 0.55 倍だけ上
    top, low = max(0, int(y - 2.6 * gap)), max(0, int(y - 0.75 * gap))
    left, right = max(0, int(x - 1.5 * gap)), int(x + 1.5 * gap)
    part = light[top:low, left:right]
    if min(part.shape) < 12:
        return paths
    hair = np.percentile(part, 30)
    marks, n = nd.label(part > hair + 8)
    skin = nd.mean(subject_shape.skin(small)[top:low, left:right], marks, np.arange(n + 1))
    shine = np.zeros(light.shape, bool)
    for i, where in enumerate(nd.find_objects(marks), 1):
        y0, x0 = (max(0, w.start - 3) for w in where)
        box = np.s_[y0:where[0].stop + 3, x0:where[1].stop + 3]
        one = marks[box] == i
        ring = nd.binary_dilation(one, iterations=2) & ~one
        at_edge = where[0].start == 0 or where[1].start == 0 or where[1].stop == part.shape[1] or where[0].stop == part.shape[0]
        if not at_edge and skin[i] < 0.4 and one.sum() < 0.5 * gap * gap and np.mean(part[box][ring] < hair + 8) > 0.8:
            shine[top:low, left:right][box] |= one
    if not shine.any():
        return paths
    near = nd.distance_transform_edt(~shine)
    kept = []
    for p, band in paths:
        q = (p + 0.5) / 4 - 0.5
        head = _headings(p)
        side = np.stack([-head[:, 1], head[:, 0]], 1)
        a, b, mid = (nd.map_coordinates(light, (q + k * side).T, order=1, mode="nearest") for k in (2.5, -2.5, 0))
        rim = (nd.map_coordinates(near, q.T, order=1, mode="nearest") < 2.5) & (np.minimum(a, b) - mid < 2)
        rim = _runs(rim, 3 * unit)
        if _length(p) > 1.5 * r and rim.mean() < 0.3:   # つやのそばを通るだけの、頭の輪郭と長い髪の筋
            rim[:] = False
        kept += [(p[s:e], band[s:e]) for s, e in _spans(~rim) if _length(p[s:e]) > (SHORT * unit if rim.any() else 0)]
    return kept


def _no_dashes(paths, size, face, unit):
    """どこにもつながらずに宙に浮いた、縦か横のまっすぐな短い線（壁の板目や窓のにじみの切れ端）を外す。
    同じ形の線は髪の筋にもあるので、頭のまわりでは外さない。size は絵の短い辺（4 倍の絵の画素）"""
    from scipy.spatial import cKDTree
    if len(paths) < 2:
        return paths
    owner = np.concatenate([np.full(len(p), i) for i, (p, _b) in enumerate(paths)])
    tree = cKDTree(np.concatenate([p for p, _b in paths]))
    kept = []
    for i, (p, band) in enumerate(paths):
        long, way = _length(p), np.abs(p[-1] - p[0])
        head = face is not None and np.hypot(*(p[len(p) // 2] - face[0])) < 6.5 * face[1]
        if not head and long < DASH * size and min(way) < 0.06 * max(way) and _bow(p) < 0.03 * long:
            if not any(owner[j] != i for e in (0, -1) for j in tree.query_ball_point(p[e], 5 * unit)):
                continue
        kept.append((p, band))
    return kept


def _small(picture):
    return picture.convert("RGB").resize((picture.width // 4, picture.height // 4), 4)   # 4 = BOX


def _skin(picture):
    """肌の画素の割合（元の絵の大きさ、0〜1）。肌に近い色の壁と床は、広く平らに続くので外す"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    from atelier.ai import subject_shape
    small = _small(picture)
    return nd.gaussian_filter((subject_shape.skin(small) & ~_wide(rgb2lab(np.asarray(small)))).astype(np.float32), 1.0)


def _wide(lab, body=None):
    """壁・床・空のように、縁に仕切られずに広く続く所（真偽の配列、lab と同じ大きさ）。
    body（人物の体のある所）を渡すと、体に多く載る広い所（上着など）は除く"""
    from scipy import ndimage as nd
    steep = np.sqrt(sum(nd.gaussian_gradient_magnitude(lab[..., c], 1.0) ** 2 for c in range(3)))
    marks, n = nd.label(steep < FLAT)
    size = np.bincount(marks.ravel(), minlength=n + 1)
    big = size > 0.03 * marks.size
    frame = np.concatenate([marks[0], marks[-1], marks[:, 0], marks[:, -1]])
    big |= (np.bincount(frame, minlength=n + 1) > 0.02 * len(frame)) & (size > 0.002 * marks.size)
    big[0] = False
    if body is not None:
        big &= np.bincount(marks[body], minlength=n + 1) < 0.35 * size
    return nd.binary_dilation(big[marks], iterations=4)


def _step_lines(lab):
    """ぼけた色の段の、一番急な所をつないだ道（lab と同じ大きさの画素）"""
    from scipy import ndimage as nd
    from skimage.morphology import skeletonize
    tall, across = ([nd.gaussian_filter(lab[..., c], STEP_SOFT, order=o, mode="nearest") for c in range(3)] for o in ((1, 0), (0, 1)))
    yy, xx, xy = sum(v * v for v in tall), sum(v * v for v in across), sum(a * b for a, b in zip(tall, across))
    steep = np.sqrt((yy + xx) / 2 + np.hypot((xx - yy) / 2, xy))
    turn = 0.5 * np.arctan2(2 * xy, xx - yy)
    on, dy, dx = _tops(steep, np.sin(turn), np.cos(turn), STEP_SEEN[0])
    marks, _n = nd.label(on, np.ones((3, 3), int))
    good = _tallest(steep, marks) > STEP_SEEN[1]
    good[0] = False
    lines = [np.array([(y + dy[y, x] * on[y, x], x + dx[y, x] * on[y, x]) for y, x in c]) for c in chains(skeletonize(good[marks]))]
    lines = _bridge(_pair_up(_no_spurs(lines, 5.0), 3.0), steep, 8.0, 0.5 * STEP_SEEN[0])
    return [smooth(q, 3.0) for q in lines if _length(q) > 36]


def _turned(one, two):
    """2 つの色（a, b）の、濃さではなく色みの違い"""
    return np.abs(one[0] * two[1] - one[1] * two[0]) / np.maximum(np.maximum(np.hypot(*one), np.hypot(*two)), 1.0)


def _is_border(p, soft, wide, skin):
    """色の段の道 p が物の境か。同じ物の中の影と照りの境は、色みが変わらず、まっすぐでも長くもない。
    wide は壁や床のように広く続く所。どちらの脇もそうでなければ、服や足の中の影とみて、はっきり違う色だけを境とする。
    skin は肌の割合。両脇とも肌の長い段は、ももや腕の影"""
    from scipy import ndimage as nd
    head = _headings(p)
    side = np.stack([-head[:, 1], head[:, 0]], 1)

    def at(a, r):
        return nd.map_coordinates(a, (p + r * side).T, order=1, mode="nearest")
    one, two = (np.array([np.median(at(c, r)) for c in soft]) for r in (6.0, -6.0))
    step, hue = abs(one[0] - two[0]), float(np.hypot(*(one[1:] - two[1:])))
    turned = float(_turned(one[1:], two[1:]))
    size, bow = _length(p), _bow(p)
    if max(np.median(at(wide, 6.0)), np.median(at(wide, -6.0))) < 0.5:
        limb = min(np.median(at(skin, 6.0)), np.median(at(skin, -6.0))) > 0.5
        if limb and not (bow < 0.012 * size and size > 0.3 * min(wide.shape)):   # まっすぐで長い段は、肌に近い色の柱と壁
            return turned > 8 and step + hue > 30
        return (turned > 8 and step + hue > 30) or (size > 0.17 * min(wide.shape) and bow < 0.08 * size and step + hue > 10)
    straight = bow < 0.012 * size
    if straight and ((size > 100 and step + hue > 9) or (size > 45 and turned > 6 and step + hue > 13)):
        return True
    return ((size > 45 and turned > 6 and step + hue > 20)
            or (turned > 4.5 and step > 20) or (size > 90 and bow < 0.08 * size and step + hue > 10))


def with_borders(paths, picture, person=False, face=None):
    """ぼけた物の境（窓の光の縁、台、棚、離れた袖）に線を足す。暗い筋が無く、網の図にも薄くしか出ないので、
    筋と図だけで引くと、窓の上の辺や袖の外の輪郭が丸ごと抜けた。もう線のある所には足さない。picture は 4 倍に広げた絵"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    from skimage.color import rgb2lab
    lab = rgb2lab(np.asarray(_small(picture))).astype(np.float32)
    h, w = lab.shape[:2]
    if min(h, w) < 48:
        return paths
    soft = [nd.gaussian_filter(lab[..., c], STEP_SOFT) for c in range(3)]
    wide = _wide(lab).astype(np.float32) if person else np.ones((h, w), np.float32)   # 人物の無い絵は、物が大きく映るので見分けない
    skin = _skin(picture) if person else np.zeros((h, w), np.float32)
    have = cKDTree((np.concatenate([p for p, _b in paths]) + 0.5) / 4 - 0.5) if paths else None
    added = []
    for q in _step_lines(lab):
        clear = (q > 5).all(1) & (q < (h - 6, w - 6)).all(1)
        if have is not None:
            clear &= have.query(q)[0] > STEP_CLEAR
        added += [q[s:e] for s, e in _spans(_runs(clear, 2)) if _length(q[s:e]) > 28 and _is_border(q[s:e], soft, wide, skin)]
    if not added:
        return paths
    usual = np.median(np.concatenate([b for _p, b in paths]), 0) if paths else np.array([0.6, 5.0])
    every = [(resample((q + 0.5) * 4 - 0.5), None) for q in added]
    every = [(p, np.tile(np.minimum(usual, (0.6, 6.0)), (len(p), 1))) for p, _b in every]
    points, bands = (np.concatenate([x[k] for x in (*paths, *every)]) for k in (0, 1))
    blank = np.zeros((h * 4, w * 4), np.float32)
    mouth = [_is_mouth(p, face) for p, _b in paths]
    lines = _reach(_bridge([p for p, _b in (*[q for q, m in zip(paths, mouth) if not m], *every)], blank, 28.0, 0.0), blank.shape, 28.0)
    near = cKDTree(points)
    out = [q for q, m in zip(paths, mouth) if m]   # 鼻と口は、足した線とつながない
    for q in lines:
        p = _ruled(resample(q), 2.0)
        out.append((p, bands[near.query(p)[1]]))
    return out


def _is_mouth(p, face):
    """鼻と口のある所にすっかり入る、短い線か"""
    return face is not None and _length(p) < 1.1 * face[1] and float(np.hypot(*(p - face[0]).T).max()) < face[1]


def _on_picture(paths, lab, unit, face=None):
    """元の絵に見える違いの無い所（平らな壁、髪のなだらかな面）を走る線を切り落とす"""
    from scipy import ndimage as nd
    small = nd.gaussian_filter(lab[::4, ::4], (0.7, 0.7, 0))   # 元の絵の画素に戻して見る
    around = sum((nd.maximum_filter(small[..., c], 5) - nd.minimum_filter(small[..., c], 5)) ** 2 for c in range(3)) ** 0.5
    kept = []
    for p, band in paths:
        shown = _runs(nd.map_coordinates(around, p.T / 4, order=1, mode="nearest") > SEEN, 4 * unit)
        if shown.all() or _is_mouth(p, face):
            kept.append((p, band))
        else:
            kept += [(p[s:e], band[s:e]) for s, e in _spans(shown) if _length(p[s:e]) > 2 * SHORT * unit]
    return kept


def _no_frame(deep, ny, nx):
    """絵の縁のすぐ内側で縁と平行に走る線は、模型が読んだ絵の縁そのものなので消す"""
    for part, across in ((np.s_[:36], ny), (np.s_[-36:], ny), (np.s_[:, :36], nx), (np.s_[:, -36:], nx)):
        deep[part][np.abs(across[part]) > 0.95] = 0


def _from_map(read, strong, weak, calm, face=None):
    """線を描いていない絵（明暗だけで塗った室内や風景）の道。物の縁に暗い筋が無いので、模型の線の図の尾根をそのままなぞる。
    暗い筋を拾うと、縁ではなく影の溝が線になり、燭台と階段の形が崩れた"""
    from scipy import ndimage as nd
    deep, ny, nx = furrows(read, (2.5,))
    rows = np.sqrt(nd.gaussian_filter(deep[::4, ::4] ** 2, 24, mode="nearest"))   # まわりの線の濃さ。光のまわりの薄い線も拾う
    usual = float(np.percentile(deep[deep > 0.02], 85)) if (deep > 0.02).any() else 1.0
    full = np.clip(np.repeat(np.repeat(3.2 * rows, 4, 0), 4, 1)[:deep.shape[0], :deep.shape[1]], 0.45 * usual, 1.2 * usual)
    deep = nd.gaussian_filter(np.minimum(deep / full, 1.6), 1.0)
    deep[:6] = deep[-6:] = 0
    deep[:, :6] = deep[:, -6:] = 0
    _no_frame(deep, ny, nx)
    on, dy, dx = _tops(deep, ny, nx, weak)
    return _thinned(_no_scraps(_follow(deep, dy, dx, on, deep, deep, strong, weak, calm, 2.0, face), 2.0, face), 2.0)


def _no_shades(paths, lab, unit, deep=1.0, face=None, skin=None):
    """描かれた線ではない道（影と光の境、照りの縁、隣の線の写り）を、点ごとに見て切り落とす。
    描かれた線は両脇のどちらより暗い。そうでない（浅い）所のうち、次の物を線にしない。
    - 両脇が同じ色みで明るさの差も小さく、端が抜けているか、道の全部がそう見える所（服と髪の影の境）
    - 並んだ 2 本の線の間に挟まれた所（指の照りの縁）と、深い線のすぐ脇を並んで走る所（二重線）
    柱や床のまっすぐな長い線は残す。deep はこの絵の線のふつうの深さ（はっきり描かれた絵を 1 とする）。
    skin は肌の割合（元の絵の大きさ）。両脇とも肌の段は、色みが少し変わっていても影の境とみる"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    paths = [(p, band) for p, band in paths if len(p) > 3]
    if len(paths) < 2:
        return paths
    soft = [nd.gaussian_filter(lab[..., c], 1.0) for c in range(3)]
    whole = [p for p, _b in paths]
    owner = np.concatenate([np.full(len(p), i) for i, p in enumerate(whole)])
    along = np.concatenate([np.arange(len(p)) for p in whole])
    every, way = np.concatenate(whole), np.concatenate([_headings(p) for p in whole])
    side = np.stack([-way[:, 1], way[:, 0]], 1)

    def seen(r):
        return np.stack([nd.map_coordinates(c, (every + r * side).T, order=1, mode="nearest") for c in soft])

    def ease(x):
        return np.concatenate([nd.gaussian_filter1d(x[at[i]:at[i + 1]], 5 * unit, mode="nearest")
                               for i in range(len(whole))])
    at = np.concatenate([[0], np.cumsum([len(p) for p in whole])])
    a, b = (np.mean([seen(k * r * unit) for r in (3, 4, 5)], 0) for k in (1, -1))
    valley = ease(np.minimum(a[0], b[0]) - np.minimum.reduce([seen(r * 0.5 * unit)[0] for r in (-1, 0, 1)]))
    shallow = valley < SHADE_DEEP * deep
    hue, step = ease(np.hypot(a[1] - b[1], a[2] - b[2])), ease(np.abs(a[0] - b[0]))
    alike = (hue < SHADE_ALIKE) & (step < SHADE_STEP)
    if skin is not None:
        both = np.minimum(*(nd.map_coordinates(skin, (every + k * 5 * unit * side).T / 4, order=1, mode="nearest") for k in (1, -1)))
        alike |= (both > 0.5) & (hue < SKIN_ALIKE) & (step < SKIN_STEP) & (ease(_turned(a[1:], b[1:])) < SKIN_TURN)
    tree = cKDTree(every)
    far, near = tree.query(every, k=64, distance_upper_bound=BETWEEN * unit)
    here = np.minimum(near, len(every) - 1)
    apart = every[here] - every[:, None]
    off = (apart * side[:, None]).sum(-1)
    beside = (np.isfinite(far) & (np.abs((way[here] * way[:, None]).sum(-1)) > 0.85) & (np.abs(off) > 0.8 * far) & (far > 1.5)
              & ((owner[here] != owner[:, None]) | (np.abs(along[here] - along[:, None]) > 4 * BETWEEN * unit)))
    between = (beside & (off > 0)).any(1) & (beside & (off < 0)).any(1)
    double = (beside & (far < DOUBLE * unit) & (valley[here] > valley[:, None] + 2 * deep)).any(1)
    extra = shallow & (between | double) & (hue < EDGE[0]) & (step < EDGE[1])   # 両脇が大きく違えば、込んでいても物の縁
    kept = []
    for i, (p, band) in enumerate(paths):
        k = slice(at[i], at[i + 1])
        size = _length(p)
        if _is_mouth(p, face):   # 薄く描いてあるので、影と見分けない
            kept.append((p, band))
            continue
        if size > SHADE_FREE * unit and np.hypot(*(p[-1] - p[0])) > 0.995 * size and not extra[k].mean() > 0.6:
            kept.append((p, band))
            continue
        loose = [all(owner[j] == i for j in tree.query_ball_point(p[-e], 6 * unit)) for e in (0, 1)]
        shade = _runs(shallow[k] & alike[k], 3 * unit)
        bad = _runs(extra[k], 3 * unit)
        for s, e in _spans(shade):
            open_end = (s == 0 and loose[0]) or (e == len(p) and loose[1])
            if open_end or e - s > 0.7 * len(p) or e - s > SHADE_FREE * unit:
                bad[s:e] = True
        if not bad.any():
            kept.append((p, band))
            continue
        kept += [(p[s:e], band[s:e]) for s, e in _spans(~bad) if _length(p[s:e]) > SHORT * unit]
    return _thinned(_no_scraps(kept, unit, face), unit)


def _thinned(paths, unit):
    """込み合った所の、隣より弱く短い線を間引く（髪の筋）。弱い線から順に、外しても隣の強い線が残る所だけを外す"""
    from scipy.spatial import cKDTree
    if len(paths) < 2:
        return paths
    whole = [p for p, _b in paths]
    owner = np.concatenate([np.full(len(p), i) for i, p in enumerate(whole)])
    every, way = np.concatenate(whole), np.concatenate([_headings(p) for p in whole])
    far, near = cKDTree(every).query(every, k=40, distance_upper_bound=CLOSE * unit)
    here = np.minimum(near, len(every) - 1)
    same = np.isfinite(far) & (owner[here] != owner[:, None]) & (np.abs((way[here] * way[:, None]).sum(-1)) > 0.85)
    score = np.array([float(np.median(b[:, 0])) * min(1.0, 0.3 + _length(p) / (100 * unit)) for p, b in paths])
    alive = np.ones(len(paths), bool)
    start = np.concatenate([[0], np.cumsum([len(p) for p in whole])])
    for i in np.argsort(score):
        k = slice(start[i], start[i + 1])
        rival = owner[here[k]]
        if (same[k] & alive[rival] & (score[rival] > 1.15 * score[i])).any(1).mean() > 0.6:
            alive[i] = False
    return [q for q, ok in zip(paths, alive) if ok]


def _runs(mask, width):
    """点ごとの判定から、短い途切れと短い飛び地をならす"""
    from scipy import ndimage as nd
    return nd.gaussian_filter1d(mask.astype(np.float32), width, mode="nearest") > 0.5


def _spans(mask):
    """真の続く区間（始め, 終わりの次）"""
    edge = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    return list(zip(edge[::2], edge[1::2]))


def _no_scraps(paths, unit, face=None):
    """ほかの線に囲まれて宙に浮いた、短い切れ端を外す（髪の間の点、照りのかけら）。まわりに線の無い短い線（鼻、口）は残す"""
    from scipy.spatial import cKDTree
    if len(paths) < 2:
        return paths
    owner = np.concatenate([np.full(len(p), i) for i, (p, _b) in enumerate(paths)])
    tree = cKDTree(np.concatenate([p for p, _b in paths]))
    kept = []
    for i, (p, band) in enumerate(paths):
        inside = face is not None and np.hypot(*(p[len(p) // 2] - face[0])) < face[1]
        if not inside and _length(p) < SCRAP[float(np.median(band[:, 0])) < 0.8] * unit:
            def others(q, r):
                return any(owner[j] != i for j in tree.query_ball_point(q, r * unit))
            if not others(p[0], 4) and not others(p[-1], 4) and others(p[len(p) // 2], SCRAP[1]):
                continue
        kept.append((p, band))
    return kept


def _tallest(a, marks):
    """印ごとの一番大きい値。nd.maximum は全画素を並べ替えるので、4 倍の絵では何秒もかかる"""
    out = np.zeros(int(marks.max()) + 1, np.float32)
    on = marks > 0
    np.maximum.at(out, marks[on], a[on])
    return out


def _follow(power, dy, dx, on, level, dark, strong, weak, calm, unit, face=None):
    """尾根の画素をつなぎ、切れ目と屑を直し、ならした道にする"""
    from scipy import ndimage as nd
    from skimage.morphology import skeletonize
    keep = on & (power > weak)
    marks, _n = nd.label(keep, np.ones((3, 3), int))
    seen = np.minimum(power, level) if level is not power else power
    top = _tallest(seen, marks)
    many = np.bincount(marks.ravel(), minlength=marks.max() + 1)
    mean = nd.sum(seen, marks, np.arange(marks.max() + 1)) / np.maximum(many, 1)
    good = ((top > strong) & (many >= 4)) | ((many >= LONG_FAINT * unit) & (mean > 1.4 * weak))
    good[0] = False
    bone = skeletonize(nd.binary_closing(good[marks], np.ones((2, 2), bool)))
    lines = [np.array([(y + np.clip(dy[y, x], -0.75, 0.75) * on[y, x], x + np.clip(dx[y, x], -0.75, 0.75) * on[y, x]) for y, x in c])
             for c in chains(bone)]
    lines = _no_spurs(lines, SPUR * unit)
    lines = [_straight_ends(q, 3.0 * unit) for q in lines]
    lines = _pair_up(lines, 3.0 * unit)
    lines = _no_rungs(lines, RUNG * unit)
    lines = _no_ghosts(lines, level, 5.0 * unit)
    mouth = [q for q in lines if len(q) > 1 and _is_mouth(q, face)]
    lines = [q for q in lines if not (len(q) > 1 and _is_mouth(q, face))]   # 鼻と口は、頬に垂れた髪の筋とはつながない
    for gap, seen in ((GAP * unit, GAP_SEEN * weak), (0.5 * GAP * unit, 0.0)):
        lines, mouth = _bridge(lines, level, gap, seen), _bridge(mouth, level, gap, seen)
    flat = [abs(q[-1] - q[0])[1] > abs(q[-1] - q[0])[0] for q in mouth]   # 両端だけが濃い、閉じた口は、薄い真ん中をつなぐ。立った線は鼻筋なのでつながない
    lines += [q for q, m in zip(mouth, flat) if not m]
    if any(flat):
        lines += _bridge([q for q, m in zip(mouth, flat) if m], level, 0.8 * face[1], 0.0, True)
    lines = _reach(lines, level.shape, 7.0 * unit)
    out = []
    for q in lines:
        size = _length(q)
        seen = nd.map_coordinates(level, resample(q).T, order=1, mode="nearest")
        if size < SHORT * unit and (size < DOT * unit or seen.max() < (1 if _is_mouth(q, face) else 2) * strong):   # はっきり濃い点（鼻先）は残す
            continue
        if size < FAINT_SHORT * unit and np.median(seen) < strong:
            continue
        p = _ruled(smooth(q, calm * unit), unit)
        out.append((p, np.stack([nd.map_coordinates(level, p.T, order=1, mode="nearest"), _broad(dark, p, unit)], 1)))
    return out


def _no_ghosts(lines, level, near):
    """太い線のすぐ脇に並んで走る、薄い線（同じ線の光の縁や、にじみの縁）を外す。二重線にしない"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    lines = [q for q in lines if len(q) > 1]
    if len(lines) < 2:
        return lines
    whole = [resample(q) for q in lines]
    owner = np.concatenate([np.full(len(p), i) for i, p in enumerate(whole)])
    every, way = np.concatenate(whole), np.concatenate([_headings(p) if len(p) > 2 else np.zeros((len(p), 2)) for p in whole])
    power = nd.map_coordinates(level, every.T, order=1, mode="nearest")
    far, at = cKDTree(every).query(every, k=40, distance_upper_bound=near)
    here = np.minimum(at, len(every) - 1)
    same = np.abs((way[here] * way[:, None]).sum(-1)) > 0.9
    beside = (np.isfinite(far) & same & (owner[here] != owner[:, None]) & (far > 1.5) & (power[here] > 1.35 * power[:, None])).any(1)
    share = np.bincount(owner, beside, len(whole)) / np.maximum(np.bincount(owner, minlength=len(whole)), 1)
    return [q for q, v in zip(lines, share) if v < 0.6]


def _board(lines, shape):
    """線の通る画素の番号（線の番号 + 1。無い所は 0）"""
    board = np.zeros(shape, np.int32)
    for i, q in enumerate(lines):
        k = np.clip(np.rint(resample(q) if len(q) > 1 else q).astype(int), 0, (shape[0] - 1, shape[1] - 1))
        board[k[:, 0], k[:, 1]] = i + 1
    return board


def _reach(lines, shape, far):
    """線の端のすぐ先に別の線があれば、そこまで伸ばして突き当てる。先に何も無い端はそのまま抜く"""
    from scipy import ndimage as nd
    board = nd.grey_dilation(_board(lines, shape), 3)
    out = []
    for i, q in enumerate(lines):
        for end in (0, 1):
            if _length(q) < 2 * far:
                break
            tip, way = q[-end], _way(q, end, 12.0)
            run = tip + way * np.arange(0.0, far + 0.5, 0.5)[:, None]
            k = np.rint(run).astype(int)
            k = k[((k >= 0) & (k < shape)).all(1)]
            hit = np.flatnonzero((board[k[:, 0], k[:, 1]] != 0) & (board[k[:, 0], k[:, 1]] != i + 1))
            if len(hit) and hit[0] > 2:
                more = run[2:hit[0] + 2]
                q = np.concatenate([q, more]) if end else np.concatenate([more[::-1], q])
        out.append(q)
    return out


def _straight_ends(q, reach):
    """交わりのすぐ手前は、骨組みが隣の線へ引かれて曲がる。手前からまっすぐ交わりへ向かわせる"""
    if len(q) < 2 or _length(q) < 4 * reach:
        return q
    for _side in (0, 1):
        far = np.hypot(*(q - q[0]).T)
        k = int(np.argmax(far >= reach))
        t = np.linspace(0, 1, k + 1)[:, None]
        q = np.concatenate([q[0] + (q[k] - q[0]) * t, q[k + 1:]])[::-1]
    return q


def _broad(dark, p, unit):
    """道の点ごとの、線の太さ（図の画素）。横切る向きに見て、真ん中の濃さの半分に落ちる所までの幅。
    交わりの所だけ太く測れるので、短い方の側を使い、線に沿って長くならす"""
    from scipy import ndimage as nd
    head = _headings(p)
    side = np.stack([-head[:, 1], head[:, 0]], 1)
    r = np.arange(0, 5 * unit + 0.01, 0.5)
    half = []
    for sign in (1, -1):
        q = p[:, None] + sign * r[None, :, None] * side[:, None]
        seen = nd.map_coordinates(dark, q.reshape(-1, 2).T, order=1, mode="nearest").reshape(len(p), -1)
        off = seen < 0.5 * np.maximum(seen[:, :3].max(1), 1e-3)[:, None]
        half.append(np.where(off.any(1), r[off.argmax(1)], r[-1]))
    wide = 2 * np.minimum(*half)
    return nd.gaussian_filter1d(nd.median_filter(wide, int(20 * unit) | 1, mode="nearest"), 12 * unit, mode="nearest")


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
    for p, band in paths:
        q = (p + 0.5) / scale - 0.5
        t = np.gradient(nd.gaussian_filter1d(q, 2 * scale, axis=0, mode="nearest"), axis=0)
        n = np.stack([-t[:, 1], t[:, 0]], 1) / np.maximum(np.hypot(*t.T), 1e-6)[:, None]
        a, b = (np.stack([nd.map_coordinates(c, (q + r * n).T, order=1, mode="nearest") for c in soft], 1) for r in (6.0, -6.0))
        step = np.linalg.norm(a - b, axis=1)
        long = 6 * scale
        calm = nd.gaussian_filter1d(np.clip(step / 45, 0, 1), long, mode="nearest")
        ink = nd.gaussian_filter1d(np.clip(band[:, 0], 0, 1), long, mode="nearest")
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
    ok = np.isfinite(far) & same & other & (side > 0.75 * far) & (far > 0.12 * reach)   # 触れている線は、込み合いではなく交わり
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


def _bow(p):
    """両端を結ぶ直線からの、道の離れの最大"""
    way = p[-1] - p[0]
    long = float(np.hypot(*way))
    return float(np.abs((p - p[0]) @ np.array([-way[1], way[0]])).max() / long) if long > 1e-6 else np.inf


def strokes(paths, picture, scale, paper=2.0, widths=WIDTHS, color=INK):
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
    for i, ((p, band), w) in enumerate(zip(paths, heavy)):
        size = _length(p)
        wide = band[:, 1] * k * (0.34 + 0.9 * w)   # 元の絵で太い線は太く。外の輪郭は少し太く、中の線は少し細く
        wide = np.clip(wide, *widths) * np.clip(band[:, 0] / 0.45, 0.45, 1)   # 薄れる所は細く抜く
        wide *= min(1.0, 0.7 + 0.3 * size / (30 * scale))   # 短い線は細く
        wide = np.minimum(wide, np.maximum(0.55 * wide, CROWD * k * room[i]))
        wide = np.maximum(wide, THIN)
        ruled = size > RULED * scale and _bow(p) < 0.012 * size
        if ruled:   # 柱や窓枠のように長くまっすぐな線は、途中で細らせず、同じ太さで引く
            wide = np.full(len(p), float(np.clip(np.median(wide), 1.15 * widths[0], widths[1])))
        u = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
        for end in (0, 1):
            tip = p[-1] if end else p[0]
            near = [owner[j] for j in tree.query_ball_point(tip, 2.5 * scale)]
            free = all(o == i for o in near)
            away = u[-1] - u if end else u
            reach = min((34 if end else 16) * scale, (0.5 if end else 0.3) * size) if free else min(5 * scale, 0.2 * size)
            if ruled:
                reach = min(reach, 6 * scale)
            elif free:   # 抜きの長さは太さに見合わせる。細い線を長く抜くと、先が消えかけて点々になる
                reach *= float(np.clip(np.median(wide) / 2.6, 0.35, 1))
            low = 0.16 if free else 0.85
            wide = wide * (low + (1 - low) * np.clip(away / max(reach, 1e-6), 0, 1) ** 0.8)
        most = float(wide.max())
        at = (p + 0.5) * k - 0.5
        points = [(round(float(x), 2), round(float(y), 2), round(float(np.clip(v / most, 0.05, 1)), 3)) for (y, x), v in zip(at, wide)]
        out.append({"tool": "gpen", "color": tuple(color), "width": round(most, 2), "points": points, "what": "輪郭" if w.mean() > 0.5 else "中の線"})
    return out


DARK = 0.25           # まつ毛と瞳の濃い所とみる暗さ（一番暗い所から肌までの、暗い側のこの割合）
DOT_SHINE = 45.0      # 黒い目の中の光とみる明るさの下限
DOT_DARK = 13.0       # 黒い目とみる明るさの上限（0〜100）
EYE = (0.36, 0.29)    # 目のまわりとみる楕円の半径（2 つの目の間の倍。横、縦）


def filled(shape, z, least=0.0):
    """真偽の形を、筆でなぞって塗りつぶす道にする。縁に沿った線を外から内へ重ね、細い先は真ん中の 1 本で抜く。
    形の縁がそのまま線の縁になる。返すのは [(点 (y, x), 太さ)]（形の画素）"""
    from scipy import ndimage as nd
    from skimage.measure import find_contours
    from skimage.morphology import skeletonize
    out = []
    body = nd.gaussian_filter(np.pad(shape.astype(np.float32), 2), 0.25 * z) > 0.5   # 画素の段を取る
    deep = nd.distance_transform_edt(body)
    pen = max(1.0, 0.45 * z)   # 縁をなぞる筆の半分の太さ
    level = pen
    while level < deep.max():
        for q in find_contours(nd.gaussian_filter(deep, 0.5), level):
            if len(q) > 5:
                p = resample(q)
                if np.hypot(*(p[0] - p[-1])) < 2 and len(p) > 12:
                    p = nd.gaussian_filter1d(p[:-1], 0.3 * z, axis=0, mode="wrap")
                    p = np.concatenate([p, p[:1]])
                out.append((p - 2, np.full(len(p), 2 * pen + 0.6)))
        level += 1.7 * pen
    for q in _pair_up(_no_spurs([np.array(c, float) for c in chains(skeletonize(body))], 0.6 * z), 1.5):
        if _length(q) < max(least, z):
            continue
        p = smooth(q, 0.5 * z)
        wide = 2 * nd.gaussian_filter1d(nd.map_coordinates(deep, p.T, order=1), 0.4 * z, mode="nearest")
        p, wide = _pointed(p, wide)
        out.append((p - 2, wide))
    return out


def _pointed(p, wide):
    """線の両端を、丸い頭のままにせず、向いている先へ半分の太さだけ伸ばして細く抜く"""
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


def nose_and_mouth(points, z):
    """2 つの目の点から見た、鼻と口のある所（真ん中の (y, x), 半径。z 倍の絵の画素）。目の点が無ければ None"""
    eyes = [np.array((points or {})[n][:2], float) for n in ("right_eye", "left_eye") if n in (points or {})]
    if len(eyes) != 2:
        return None
    way = eyes[1] - eyes[0]
    way = way if way[0] >= 0 else -way
    x, y = ((eyes[0] + eyes[1]) / 2 + 0.55 * np.array([-way[1], way[0]]) + 0.5) * z   # 目を結ぶ線の真下
    return np.array([y, x]), 0.42 * float(np.hypot(*way)) * z


def eye_shapes(big, z, points):
    """まつ毛・まぶた・瞳の濃い所の形（真偽の配列、big の大きさ）。big は元の絵を z 倍にはっきり広げた絵。
    一番暗い所から肌の明るさまでを目ごとに測り、暗い側だけを取るので、白い光と瞳の明るい所は抜けて残る"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    shape = np.zeros((big.height, big.width), bool)
    eyes = [np.array((points or {})[n][:2], float) for n in ("left_eye", "right_eye") if n in (points or {})]
    if len(eyes) != 2:
        return shape
    gap = float(np.hypot(*(eyes[0] - eyes[1]))) * z
    if gap < 40:
        return shape
    for cx, cy in eyes:
        cx, cy = (cx + 0.5) * z, (cy + 0.5) * z
        x0, y0 = max(0, int(cx - 0.5 * gap)), max(0, int(cy - 0.45 * gap))
        x1, y1 = min(big.width, int(cx + 0.5 * gap)), min(big.height, int(cy + 0.45 * gap))
        light = nd.gaussian_filter(rgb2lab(np.asarray(big.crop((x0, y0, x1, y1)).convert("RGB")))[..., 0], max(0.5, 0.0025 * gap))
        yy, xx = np.mgrid[y0:y1, x0:x1]
        inside = np.hypot((xx - cx) / (EYE[0] * gap), (yy - cy) / (EYE[1] * gap)) < 1
        floor, skin = np.percentile(light[inside], (2, 85))
        dark = (light < floor + DARK * (skin - floor)) & inside
        runs = dark.copy()   # 外側で縦に長く続く暗い所は、まつ毛ではなく横の髪
        long = nd.binary_opening(np.pad(dark, 1), np.ones((max(3, int(0.14 * gap)), 1), bool))[1:-1, 1:-1]
        runs[long & (np.abs(xx - cx) > 0.24 * gap)] = False
        dark = nd.binary_opening(runs, iterations=1) if runs.any() else runs
        marks, n = nd.label(dark)
        size = np.bincount(marks.ravel(), minlength=n + 1)
        away = nd.mean(np.hypot((xx - cx) / (EYE[0] * gap), (yy - cy) / (EYE[1] * gap)), marks, np.arange(n + 1))
        keep = (size > (0.02 * gap) ** 2) & (away < 0.8)   # 目の外から入る髪は、線のほうで引く
        keep[0] = False
        dark = keep[marks]
        holes, n = nd.label(~dark)
        dark |= (np.bincount(holes.ravel(), minlength=n + 1) < (0.025 * gap) ** 2)[holes]
        dark |= _pupil(light, floor, (cy - y0, cx - x0), gap)
        dark = nd.gaussian_filter(dark.astype(np.float32), 0.007 * gap) > 0.5   # まつ毛の塊の縁のちぎれをならす
        shape[y0:y1, x0:x1] |= dark
    return shape


def _pupil(light, floor, middle, gap):
    """瞳の真ん中の、まわりの虹彩より暗い丸（瞳孔）。大きい目では、まつ毛より明るいので輪だけになっていた。読めなければ空"""
    from scipy import ndimage as nd
    rows, cols = np.ogrid[:light.shape[0], :light.shape[1]]
    away = np.hypot(rows - middle[0], cols - middle[1]) / gap
    none = np.zeros(light.shape, bool)
    core, rim = light[away < 0.045], light[(away > 0.09) & (away < 0.14)]
    if gap < 400 or core.size < 20 or not rim.size:   # 小さい目の瞳孔は、まつ毛と同じ濃さで描いてあり、もう塗れている
        return none
    low, high = np.percentile(core, 25), np.median(rim)
    if high - low < 8:
        return none
    seen = nd.gaussian_filter(light, 0.006 * gap) < (low + high) / 2
    y, x = (v.mean() for v in np.nonzero(seen & (away < 0.06)))
    one = nd.binary_opening(seen & (np.hypot(rows - y, cols - x) < 0.078 * gap), iterations=max(1, int(0.01 * gap)))
    return one if one.sum() > 0.5 * math.pi * (0.078 * gap) ** 2 else none


def black_dots(big, z):
    """動物の黒い目のような、まわりより際立って黒い、丸くまとまった小さい形（真偽の配列、big の大きさ）。
    体の点が無い絵では目の場所が分からないので、形だけで決める。中に小さな光の無い物は、耳や、物の間の暗いすき間と
    見分けられないので塗らず、線だけで引く"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    from skimage.measure import regionprops
    small = big.resize((big.width // z, big.height // z), 1)
    light = nd.gaussian_filter(rgb2lab(np.asarray(small.convert("RGB")))[..., 0], 0.6)
    out = np.zeros((big.height, big.width), bool)
    marks, _n = nd.label(light < DOT_DARK)
    for i, where in enumerate(nd.find_objects(marks), 1):
        y0, x0 = (max(0, w.start - 6) for w in where)
        y1, x1 = where[0].stop + 6, where[1].stop + 6
        one = marks[y0:y1, x0:x1] == i
        holes = nd.binary_fill_holes(one) & ~one
        full = one | (holes & ~nd.binary_opening(holes, iterations=5))   # 目の中の小さな光は、丸さを見るときは埋める
        deep = nd.distance_transform_edt(np.pad(full, 1))[1:-1, 1:-1]
        r = float(deep.max())
        if r < 4 or 3.2 * r * r > 0.006 * light.size:
            continue
        core = nd.distance_transform_edt(deep <= 0.8 * r) <= 0.8 * r + 0.5   # 目につながる影の筋を切り、丸い所だけにする
        got, _n = nd.label(core)
        core = got == got[np.unravel_index(deep.argmax(), deep.shape)]
        shape = regionprops(core.astype(int))[0]
        if (light[y0:y1, x0:x1][core] > DOT_SHINE).sum() < 4:
            continue
        ring = nd.binary_dilation(core, iterations=4) & ~nd.binary_dilation(core, iterations=2)
        if shape.axis_minor_length < 0.72 * shape.axis_major_length or core.sum() < 0.4 * one.sum():
            continue
        if np.mean(light[y0:y1, x0:x1][ring] > DOT_DARK + 8) < 0.65:
            continue
        box = (x0 * z, y0 * z, min(x1, light.shape[1]) * z, min(y1, light.shape[0]) * z)
        fine = nd.gaussian_filter(rgb2lab(np.asarray(big.crop(box).convert("RGB")))[..., 0], 1.0)
        near = np.repeat(np.repeat(nd.binary_dilation(core), z, 0), z, 1)[:fine.shape[0], :fine.shape[1]]
        out[box[1]:box[3], box[0]:box[2]] |= (fine < DOT_DARK + 3) & near
    return out


def ink_shapes(shape, z, paths, scale, paper=2.0, color=INK):
    """濃い形（元の絵の z 倍の大きさ）を塗りつぶすストロークと、形の縁に重なる線を外した道を返す"""
    from scipy import ndimage as nd
    if not shape.any():
        return [], paths
    ys, xs = np.where(shape.any(1))[0], np.where(shape.any(0))[0]
    y0, x0 = max(0, ys[0] - 4), max(0, xs[0] - 4)
    out = []
    for p, wide in filled(shape[y0:ys[-1] + 5, x0:xs[-1] + 5], z):
        at, wide = (p + (y0, x0) + 0.5) * paper / z - 0.5, wide * paper / z
        top = max(0.8, float(wide.max()))
        out.append({"tool": "gpen", "color": tuple(color), "width": round(top, 2), "what": "まつ毛",
                    "points": [(round(float(x), 2), round(float(y), 2), round(float(np.clip(v / top, 0.05, 1)), 3)) for (y, x), v in zip(at, wide)]})
    far = nd.distance_transform_edt(~shape) / z   # 形までの距離（元の絵の画素）
    return out, _cut(paths, lambda p: nd.map_coordinates(far, ((p + 0.5) * z / scale - 0.5).T, order=1, mode="nearest") > 0.8, scale)


def _cut(paths, free, scale, least=4.0):
    """道のうち free が真の区間だけを残す。端が切られた所は、もう線の端ではない"""
    kept = []
    for p, wide in paths:
        ok = free(p)
        if ok.all():
            kept.append((p, wide))
            continue
        for run in np.split(np.arange(len(p)), np.flatnonzero(np.diff(ok.astype(int))) + 1):
            if ok[run[0]] and len(run) >= least * scale:
                kept.append((p[run], wide[run]))
    return kept


SHADE_GAP = 0.0092    # 影の斜線の間隔（絵の短い辺の倍）。線ごとに 0.75〜1.35 倍に散らす
SHADE_WIDE = 1.5      # 引いてよい所の分からない絵（室内、動物）で、間隔を広げる倍率（絵の全体に引くと込み合う）
SHADE_LONG = (0.035, 0.085)   # 影の斜線の長さの範囲（同じ）
SHADE_NEAR = 0.045     # 影とみるときに比べる、近くの広さ（同じ）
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
