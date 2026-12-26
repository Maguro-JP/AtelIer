"""手本（模型が描いた工程の絵）と下の見え方の差を、道具 1 本ずつの「跡」に分ける（AI が道具で描く操作を作る
line_ops・fill_ops が使う。手本は読むだけで、キャンバスに貼らない）。

跡は 3 種類。どの画素も、差があれば必ずどれか 1 つの跡の持ち物になる（持ち主の無い差は作らない）。
- 消す（erase）: 線の絵で、前より明るくなった色の無い所（消した線、下のレイヤーを薄くした線）。消しゴムでなぞる
- 線（line）: 線の絵で、暗くなった細い所。線の色（インクの色の系統）ごとに分ける。色を替えるときは持ち替える
- 面（fill）: 太い所と、色の絵の差の全部。色の近い画素を 1 つの色にまとめ（幅 COLOR_TOL）、1 色ずつ塗る
1 つの跡は 1 色で、1 つの道具が描く。跡から通り道を作り（stroke_paths）、道具がその色で描く。

使うのは numpy と Pillow だけ（配る版に scipy と scikit-image は入っていない。packaging/build.sh）。
"""
from __future__ import annotations

import math

import numpy as np

COLOR_TOL = 24        # 1 色にまとめる色の差の幅（各色 0〜255 の差の最大、量子化の升の真ん中どうし）。測った値は docs/knowledge/
QUANT = 8             # 色をまとめる前の量子化の升（各色 8 段ずつ。画素の色と升の真ん中の差は 4 未満）
TOL_MEASURED = COLOR_TOL + QUANT // 2   # 1 つの色の画素と、その色の芯の色の差の上限（M3 の物差し）
LINE_MAX_MM = 1.2     # これより細い暗い所を線とみる（線の太さ。G ペンの太い所 1.0 mm より少し太く。私の推測）
GRAY_CHROMA = 28      # これより彩度の低い線は灰色の系統（鉛筆・黒のペン）
HUE_BINS = 12         # 色の付いた線の色相の分け方（30 度ずつ）
WHITE_LEAST = 225     # 紙の白とみる明るさ
TONE_R = 3            # 紙のトーンとみる明るい差の、正方形の半径の下限（画素。これより細い明るい差は線の縁）
REDRAW_SHARE = 12.0 / 384.0   # 新しい線からこの距離（絵の長い辺の割合）までの消える線は「引き直した線」（前の版と同じ値）


def channel_max(a):
    """RGB（最後の軸が 3）の画素ごとの最大。a.max(axis=-1) と同じ値。3 つの面を要素ごとに比べる方が、長さ 3 の軸で畳むより
    10 倍ほど速い（実寸の絵の描き足しを考える間の、いちばん大きい部分だった）"""
    return np.maximum(np.maximum(a[..., 0], a[..., 1]), a[..., 2])


def channel_min(a):
    """RGB の画素ごとの最小。a.min(axis=-1) と同じ値（channel_max と同じ理由）"""
    return np.minimum(np.minimum(a[..., 0], a[..., 1]), a[..., 2])


def lum(a):
    a = a.astype(np.float32)
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


def chroma(a):
    a = a.astype(np.int16)
    return channel_max(a) - channel_min(a)


def line_like(arr) -> bool:
    """線の絵（紙の白が大半で、中間の灰色が少なく、色が付いていない）か。atelier/ai/phase_tools.py の line_like と同じ物差し"""
    arr = np.asarray(arr, np.float32)
    lm = arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114
    mid = float(((lm > 40) & (lm < 200)).mean())
    sat = float((channel_max(arr) - channel_min(arr)).mean())
    return mid <= 0.10 and sat <= 15.0


def _shift_or(m, r, axis):
    out = m.copy()
    n = m.shape[axis]
    for k in range(1, r + 1):
        if k >= n:
            break
        if axis == 0:
            out[k:] |= m[:-k]
            out[:-k] |= m[k:]
        else:
            out[:, k:] |= m[:, :-k]
            out[:, :-k] |= m[:, k:]
    return out


def dilate(mask, r: int):
    """正方形（1 辺 2r+1）で太らせる"""
    if r <= 0:
        return mask.copy()
    return _shift_or(_shift_or(mask, r, 0), r, 1)


def erode(mask, r: int):
    """正方形（1 辺 2r+1）で細らせる（絵の外は無いものとみる）"""
    if r <= 0:
        return mask.copy()
    return ~dilate(~mask, r)


def box_count(mask, r: int):
    """各画素のまわり（1 辺 2r+1）にある mask の数"""
    c = np.pad(mask.astype(np.int32), ((r + 1, r), (r + 1, r))).cumsum(0).cumsum(1)
    k = 2 * r + 1
    return c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]


def label(mask):
    """8 近傍でつながった塊に番号を振る（0 は塊でない所）。行ごとの連なり（run）を union-find でつなぐ。
    返すのは (番号の表, 塊の数)"""
    mask = np.asarray(mask, bool)
    h, w = mask.shape
    pad = np.zeros((h, w + 2), np.int8)
    pad[:, 1:-1] = mask
    d = np.diff(pad, axis=1)
    rs, cs = np.nonzero(d == 1)
    re_, ce = np.nonzero(d == -1)
    n = len(rs)
    if not n:
        return np.zeros((h, w), np.int32), 0
    parent = np.arange(n)

    def find(i):
        root = i
        while parent[root] != root:
            root = parent[root]
        while parent[i] != root:
            parent[i], i = root, parent[i]
        return root
    starts = np.searchsorted(rs, np.arange(h + 1))
    cs_l, ce_l = cs.tolist(), ce.tolist()
    st = starts.tolist()
    for y in range(1, h):
        i, i1 = st[y - 1], st[y]
        j, j1 = st[y], st[y + 1]
        while i < i1 and j < j1:
            if cs_l[i] <= ce_l[j] and cs_l[j] <= ce_l[i]:   # 8 近傍で触れている（終わりは含まない）
                a, b = find(i), find(j)
                if a != b:
                    parent[max(a, b)] = min(a, b)
            if ce_l[i] < ce_l[j]:
                i += 1
            else:
                j += 1
    roots = np.array([find(i) for i in range(n)])
    uniq, lab_of_run = np.unique(roots, return_inverse=True)
    out = np.zeros((h, w), np.int32)
    lens = ce - cs
    flat_start = rs * w + cs
    idx = np.repeat(flat_start, lens) + (np.arange(lens.sum()) - np.repeat(np.cumsum(lens) - lens, lens))
    out.ravel()[idx] = np.repeat(lab_of_run + 1, lens)
    return out, len(uniq)


class Marks:
    """差の画素ごとの持ち主。key は画素ごとの跡の番号（-1 は差の無い所）、kinds[k] は erase・line・fill、
    colors[k] はその跡の 1 色（筆先に見せる色）、seeds[k] は色をまとめた芯の色（面だけ。M3 の物差し）"""

    def __init__(self, key, kinds, colors, seeds, mode, tol, late=(), wash=()):
        self.key, self.kinds, self.colors, self.seeds, self.mode, self.tol = key, kinds, colors, seeds, mode, tol
        self.late = set(late)   # 線を描いたあとに消す跡（引き直した線の古い方）の番号
        self.wash = set(wash)   # 線の絵の紙のトーン（広い筆で、線のあとに塗る面）の番号


def line_half(ink) -> int:
    """この絵の線の太さの半分（画素）。正方形で k 回細らせたときに半分より多くの画素が消える、いちばん小さい k。
    線の太さの上限を mm だけで決めると、小さい絵（300 画素で 1.2 mm は 1.4 画素）では 3 画素の線まで面になり、
    1 本の線が線と面の切れ切れのストロークに割れた"""
    n = int(ink.sum())
    m = ink
    for k in range(1, 16):
        m = erode(m, 1)
        if int(m.sum()) * 2 < n:
            return k
    return 16


WHITE_AREA_MIN = 16   # 白く塗った所とみる白い塊の画素の下限（線の間の隙間は除く。前の版の 4 升ほど。私の推測）


def white_paint(A, B):
    """前の絵（線の絵）では紙だった所に、次の色の絵が白を塗った所（白い服・白目）。前と同じ白なので差が無く、差だけで
    筆を通すと白い物だけ筆が通らず、いきなりそこにある絵になった。描いた物に囲まれた白だけを取る（絵の縁につながる白は紙）。
    色の絵から色の絵への移りでは、白い物はもう塗ってあるので取らない"""
    none = np.zeros(A.shape[:2], bool)
    if not line_like(B):
        return none
    white = (channel_min(A) >= WHITE_LEAST) & (channel_min(B) >= WHITE_LEAST)
    lab, n = label(white)
    if not n:
        return none
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    keep = np.bincount(lab.ravel(), minlength=n + 1) >= WHITE_AREA_MIN
    keep[edge] = False
    keep[0] = False
    return keep[lab]


def split(A, B, px_mm: float) -> Marks:
    """A（次の絵）と B（前の絵）の RGB（同じ大きさの uint8）から、差の画素の持ち主を決める"""
    h, w = A.shape[:2]
    diff = (A != B).any(axis=2)
    key = np.full((h, w), -1, np.int32)
    kinds, colors, seeds = [], [], []
    if not diff.any():
        return Marks(key, kinds, colors, seeds, "none", TOL_MEASURED)
    la, lb = lum(A), lum(B)
    lines_mode = line_like(A)
    if lines_mode:
        # 消す: 前の絵も線の絵で、明るくなった色の無い所（線を消した所、下のレイヤーを薄くした線）
        erase = diff & (la > lb) & (chroma(A) < GRAY_CHROMA) & line_like(B)
        ink = diff & ~erase
        # 紙の色が少し変わっただけの所（紙のトーン。線から離れた明るい所）は、線とも線の中の面とも分けて、線のあとに
        # 広い筆で塗る。線と同じ跡にすると、灰色の紙に引いた線が紙ごと 1 つの面になり、線をなぞらずに往復で塗った
        light = ink & (la >= WHITE_LEAST)
        tone = dilate(erode(light, TONE_R), TONE_R) & light   # 広い所だけ（線の縁の薄い画素は細いので線に残る）
        ink &= ~tone
        r_mm = max(1, int(round(0.5 * LINE_MAX_MM * px_mm)))
        r = max(r_mm, min(3 * r_mm, line_half(ink) + 1))
        thick = dilate(erode(ink, r), r) & ink    # 線より太い所（塗った瞳、黒く塗った髪など）は面
    else:
        erase = np.zeros_like(diff)
        ink = thick = None
    late = []
    if erase.any():
        # 新しい線のすぐそばで消える線は、同じ線を少しずらして引き直した古い方。先に消すと「全部消して描き直す」動きに
        # なったので、新しい線を描いてから消しゴムでなぞって消す（人がペン入れのあとに下描きを消すのと同じ順）
        near = dilate(ink, max(1, int(round(REDRAW_SHARE * max(h, w))))) if ink.any() else np.zeros_like(ink)
        for part, after in ((erase & ~near, False), (erase & near, True)):
            if not part.any():
                continue
            key[part] = len(kinds)
            if after:
                late.append(len(kinds))
            kinds.append("erase")
            colors.append(tuple(int(v) for v in np.median(A[part], axis=0)))
            seeds.append(None)
    wash = []
    if lines_mode:
        if ink.any():
            _ink_keys(A, la, ink, thick, key, kinds, colors, seeds)
        if tone.any():
            key[tone] = len(kinds)
            wash.append(len(kinds))
            kinds.append("fill")
            colors.append(tuple(int(v) for v in np.median(A[tone], axis=0)))
            seeds.append(None)
    else:
        _fill_keys(A, diff | white_paint(A, B), key, kinds, colors, seeds)
    return Marks(key, kinds, colors, seeds, "lines" if lines_mode else "paint", TOL_MEASURED, late, wash)


def _ink_keys(A, la, line, thick, key, kinds, colors, seeds):
    """線の絵の暗くなった画素（line）を、インクの色の系統（灰色と、色相 30 度ずつ）に分ける。系統ごとに、細い所は線の跡、
    太い所（thick。塗った瞳、黒く塗った髪）はその系統の色の面の跡にする。どちらも同じ道具・同じ 1 色
    （鉛筆のラフは灰色の系統 1 つで、色を替えない）。線の縁の薄い画素（紙と混ざって彩度の落ちた所）は、
    すぐそばの色の付いた線の系統にする（縁だけが別の灰色の線として、もう 1 度なぞられないように）"""
    # 色相は線の画素だけで計算する（線の外は -1 にするので、絵全体で計算しても使わない）。式は画素ごとに同じなので値も同じ。
    # 絵全体で計算すると、実寸の絵の描き足しを考える 1 回ごとに 0.1 秒ほどかかった
    group = np.full(line.shape, -1, np.int32)
    sub = A[line]
    ch = chroma(sub)
    a = sub.astype(np.float32)
    mx = channel_max(a)
    mn = channel_min(a)
    rgb_d = np.maximum(mx - mn, 1e-6)
    r_, g_, b_ = a[..., 0], a[..., 1], a[..., 2]
    hue = np.where(mx == r_, ((g_ - b_) / rgb_d) % 6, np.where(mx == g_, (b_ - r_) / rgb_d + 2, (r_ - g_) / rgb_d + 4)) * 60.0
    group[line] = np.where(ch >= GRAY_CHROMA, (hue // (360 // HUE_BINS)).astype(np.int32) + 1, 0)
    colored = [g for g in np.unique(group[line]) if g > 0]
    if colored:
        best_n = np.zeros(line.shape, np.int32)
        best_g = np.zeros(line.shape, np.int32)
        for g in colored:
            n = box_count(group == g, 2)
            better = n > best_n
            best_n[better] = n[better]
            best_g[better] = g
        pale = line & (group == 0) & (la > 150) & (best_n > 0)
        group[pale] = best_g[pale]
    for g in sorted(np.unique(group[line]).tolist(), key=lambda g_: -int((group == g_).sum())):
        sel = line & (group == g)
        px = A[sel]
        lm = la[sel]
        ink = tuple(int(v) for v in np.median(px[lm <= np.percentile(lm, 30)], axis=0))
        for part, kind in ((sel & ~thick, "line"), (sel & thick, "fill")):
            if part.any():
                key[part] = len(kinds)
                kinds.append(kind)
                colors.append(ink)
                seeds.append(None)


def _fill_keys(A, fill, key, kinds, colors, seeds):
    """面の画素を色でまとめる。量子化した升を多い順に見て、どの芯からも COLOR_TOL より離れた升を新しい芯にし、
    残りの升は一番近い芯へ入れる（升の真ん中どうしの差は COLOR_TOL 以下）。そのあと、まわりで一番多い色の芯にも
    幅の中で入る画素はその色にそろえる（幅の境に揺れる画素で、1 色の面が細かい別の色のかけらに割れないように）"""
    px = A[fill].astype(np.int32)
    q = px // QUANT
    nb = 256 // QUANT
    code = (q[:, 0] * nb + q[:, 1]) * nb + q[:, 2]
    bins, inv, counts = np.unique(code, return_inverse=True, return_counts=True)
    centers = np.stack([bins // (nb * nb), (bins // nb) % nb, bins % nb], 1) * QUANT + QUANT // 2
    order = np.argsort(-counts, kind="stable")
    seed_idx = []
    owner = np.full(len(bins), -1, np.int64)
    seed_arr = np.zeros((0, 3), np.int32)
    for b in order.tolist():
        c = centers[b]
        if len(seed_idx):
            dd = np.abs(seed_arr - c).max(axis=1)
            j = int(np.argmin(dd))
            if dd[j] <= COLOR_TOL:
                owner[b] = j
                continue
        owner[b] = len(seed_idx)
        seed_idx.append(b)
        seed_arr = np.vstack([seed_arr, c[None]])
    lab = owner[inv]
    # まわりの多数の色へそろえる（幅の中に入るときだけ）
    h, w = fill.shape
    full = np.full((h, w), -1, np.int64)
    full[fill] = lab
    k = len(seed_idx)
    if 1 < k <= 255:
        ys, xs = np.nonzero(fill)
        best_n = np.zeros(len(ys), np.int32)
        best_c = lab.copy()
        tall = px.T.astype(np.int16)
        for c in range(k):
            # 幅の中に入る画素だけを数える（色ごとに全部の画素を 3 色まとめて測ると、描き始めるまでの計算の 3 分の 1 を占めた）
            ok = np.abs(tall[0] - seed_arr[c, 0]) <= TOL_MEASURED
            ok &= np.abs(tall[1] - seed_arr[c, 1]) <= TOL_MEASURED
            ok &= np.abs(tall[2] - seed_arr[c, 2]) <= TOL_MEASURED
            at = np.flatnonzero(ok)
            n = box_count(full == c, 2)[ys[at], xs[at]]
            better = n > best_n[at]
            best_n[at[better]] = n[better]
            best_c[at[better]] = c
        lab = best_c
    base = len(kinds)
    key[fill] = base + lab
    sums = np.stack([np.bincount(lab, weights=px[:, j], minlength=k) for j in range(3)], axis=1)
    cnt = np.bincount(lab, minlength=k)
    for c in range(k):
        kinds.append("fill")
        colors.append(tuple(int(round(v)) for v in sums[c] / max(1, cnt[c])))
        seeds.append(tuple(int(v) for v in seed_arr[c]))


WALK_CELL = 8   # walk_nearest の升の一辺（画素）


def walk_nearest(xs, ys, start):
    """点の表を、start（無ければ最初の点）から、まだ通っていない一番近い点へ順にたどる並びにする。

    距離が同じ点が並んだら、表の前の方の点を選ぶ（numpy の argmin と同じ）。前は 1 歩ごとに残りの点を全部測り直し
    （点の数の 2 乗）、実寸（832×1216）の Plus の仕上げで、縁の画素を 1 つずつ並べた数万点の帯が 1 本に数十秒から
    数分かかった。裏の塗りが表示に追いつかず、筆を上げたまま 17 分止まった。いまは点を升に分け、今の所の升から外へ
    升の輪を広げて探し、見つけた点より近い点が残りの升に無いと分かった所で止める。選ぶ点と順は前と 1 点も変わらない"""
    px = np.asarray(xs, np.float64).reshape(-1)
    py = np.asarray(ys, np.float64).reshape(-1)
    n = len(px)
    if not n:
        return []
    fx, fy = px.tolist(), py.tolist()
    cx = np.floor(px / WALK_CELL).astype(np.int64).tolist()
    cy = np.floor(py / WALK_CELL).astype(np.int64).tolist()
    cells = {}
    for i in range(n):
        cells.setdefault((cx[i], cy[i]), []).append(i)   # 升の中は表の順（番号の小さい順）
    left = np.ones(n, bool)
    out = []
    at = None if start is None else (float(start[0]), float(start[1]))
    for done in range(n):
        j = 0 if at is None else _nearest_left(at, cells, fx, fy, left, n - done, px, py)
        left[j] = False
        bucket = cells[(cx[j], cy[j])]
        bucket.remove(j)
        if not bucket:
            del cells[(cx[j], cy[j])]
        at = (fx[j], fy[j])
        out.append((int(fx[j]), int(fy[j])))
    return out


def _nearest_left(at, cells, fx, fy, left, remaining, px, py):
    """walk_nearest の 1 歩。at から一番近い残りの点の番号（同じ距離なら番号の小さい点）"""
    ax, ay = at
    acx, acy = math.floor(ax / WALK_CELL), math.floor(ay / WALK_CELL)
    best = best_d = None
    scanned = r = 0
    while True:
        if r == 0:
            ring = ((acx, acy),)
        else:
            ring = [(acx + d, acy - r) for d in range(-r, r + 1)] + [(acx + d, acy + r) for d in range(-r, r + 1)] \
                + [(acx - r, acy + d) for d in range(1 - r, r)] + [(acx + r, acy + d) for d in range(1 - r, r)]
        for key in ring:
            for i in cells.get(key, ()):
                dx, dy = fx[i] - ax, fy[i] - ay
                d = dx * dx + dy * dy   # numpy の (pts - at) ** 2 の和と同じ丸め
                if best_d is None or d < best_d or (d == best_d and i < best):
                    best, best_d = i, d
        # 輪 r までを見た。まだ見ていない升の点は、at から r 升分（r * WALK_CELL 画素）より離れている
        if best_d is not None and best_d < (r * WALK_CELL) ** 2:
            return best
        scanned += len(ring)
        if scanned > remaining + len(cells) + 64:
            # 残りが遠くにしか無い（升の輪が空のまま広がる）。残りの点を全部測る方が速い（前と同じ測り方）
            idx = np.flatnonzero(left)
            dist = (px[idx] - ax) ** 2 + (py[idx] - ay) ** 2
            return int(idx[int(np.argmin(dist))])
        r += 1
