"""跡（atelier/paint/stroke_marks.py）を、道具の通り道（ストローク）にする。AI が道具で描く操作を作る line_ops・fill_ops が使う。

- 線はつながった線ごとに、一番長い道を 1 本のストロークとして始めから終わりまで続けてなぞる。枝は、幹を描き終えて
  筆を上げてから、1 本ずつ別のストロークで描く（同じ時に 2 本の線が進まない。線の途中で別の所へ飛ばない）
- 面は 1 色の塊ごとに、塊の長い向き（主軸）に沿った帯を往復して塗る。隣の帯へは筆を付けたまま折り返す
- 細い面（筆の幅に収まる面）は、線と同じに真ん中をなぞる。1 升しかない小さな跡は、点を打つ 1 手にする
どの画素も、自分のストロークの通り道の 1 点（道のりの位置 pos）を持つ。通り道の各点の need は、そこを持ち物にする
画素までの距離の最大で、道具の太さと筆圧を決めるのに使う（tool_ops.stroke_to_op）。

計算は絵を升（1 辺 cell 画素。長い辺が 384 升ほど）に分けて行い、道の点は升の中の跡の画素の重心に置く（線の真ん中を通る）。
使うのは numpy だけ（配る版に scipy は入っていない）。
"""
from __future__ import annotations

from collections import deque

import numpy as np

from atelier.paint.stroke_marks import erode, label

GRID_SIDE = 384      # 升の数（長い辺）
NB8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def cell_size(size) -> int:
    return max(1, int(np.ceil(max(size) / GRID_SIDE)))


class Stroke:
    """1 本のストローク。path は通り道の点 (x, y)（元の絵の画素）、arc は始まりからの道のり、
    pix はこのストロークが出す画素（平らにした番号）、pos はその画素を出す道のりの位置、need は点ごとの丸の半径"""

    def __init__(self, kind, key, path, pix=None, pos=None):
        self.kind, self.key = kind, key
        self.path = np.asarray(path, np.float64).reshape(-1, 2)
        seg = np.hypot(*np.diff(self.path, axis=0).T) if len(self.path) > 1 else np.zeros(0)
        self.arc = np.concatenate([[0.0], np.cumsum(seg)])
        self.length = float(self.arc[-1])
        self.pix = np.zeros(0, np.int64) if pix is None else pix
        self.pos = np.zeros(0) if pos is None else pos
        self.need = np.zeros(len(self.path))

    @property
    def start(self):
        return self.path[0]

    @property
    def end(self):
        return self.path[-1]

    def settle(self, width: int):
        """画素ごとの道のりの位置から、その時の筆先の点との距離を測り、点ごとの丸の半径（need）を決める。
        画素の位置 p が点 k-1 と k の間なら、両方の点の半径を p での距離以上にする（間の半径は 2 つの間を結ぶので下回らない）"""
        if not len(self.pix):
            return
        py, px = np.divmod(self.pix, width)
        px = px + 0.0
        py = py + 0.0
        if len(self.path) == 1:
            d = np.hypot(px - self.path[0, 0], py - self.path[0, 1])
            self.need[:] = float(d.max()) + 0.5
            self.pos = np.zeros(len(self.pix))
            return
        p = np.clip(self.pos, 0.0, self.length)
        self.pos = p
        x = np.interp(p, self.arc, self.path[:, 0])
        y = np.interp(p, self.arc, self.path[:, 1])
        d = np.hypot(px - x, py - y) + 0.5
        k = np.clip(np.searchsorted(self.arc, p, side="right"), 1, len(self.arc) - 1)
        need = np.zeros(len(self.path))
        np.maximum.at(need, k, d)
        np.maximum.at(need, k - 1, d)
        self.need = need


class Piece:
    """1 つの跡（同じ key）の中の、つながった升の塊"""

    def __init__(self, kind, key, cells, cent, pix, pix_cell, cell):
        self.kind, self.key = kind, key
        self.cells = cells          # [(cy, cx)]
        self.cent = cent            # {(cy, cx): (x, y)} 升の中の跡の画素の重心
        self.pix = pix              # 画素の平らな番号
        self.pix_cell = pix_cell    # 画素ごとの升 (cy, cx) の表 (N, 2)
        self.cell = cell
        ys = np.array([c[0] for c in cells])
        xs = np.array([c[1] for c in cells])
        self.center = (float(xs.mean() * cell), float(ys.mean() * cell))
        self.area = len(pix)
        self.span = float(max(np.ptp(ys), np.ptp(xs)) + 1) * cell

    def thickness_px(self) -> float:
        """塊のいちばん太い所の太さ（升の正方形で何回細らせると消えるか）"""
        ys = np.array([c[0] for c in self.cells])
        xs = np.array([c[1] for c in self.cells])
        m = np.zeros((np.ptp(ys) + 3, np.ptp(xs) + 3), bool)
        m[ys - ys.min() + 1, xs - xs.min() + 1] = True
        t = 0
        while m.any() and t < 64:
            m = erode(m, 1)
            t += 1
        return (2 * t - 1) * self.cell


def pieces(key, kinds, cell):
    """跡ごとに、つながった升の塊へ分ける。返すのは [Piece]（跡の番号の順）"""
    h, w = key.shape
    flat = key.ravel()
    sel = np.nonzero(flat >= 0)[0]
    if not len(sel):
        return []
    order = np.argsort(flat[sel], kind="stable")
    sel = sel[order]
    ks = flat[sel]
    cuts = np.nonzero(np.diff(ks))[0] + 1
    out = []
    for part in np.split(sel, cuts):
        k = int(flat[part[0]])
        py, px = np.divmod(part, w)
        cy, cx = py // cell, px // cell
        y0, x0 = int(cy.min()), int(cx.min())
        grid = np.zeros((int(cy.max()) - y0 + 1, int(cx.max()) - x0 + 1), bool)
        grid[cy - y0, cx - x0] = True
        lab, n = label(grid)
        comp = lab[cy - y0, cx - x0]
        # 升の重心
        gw = grid.shape[1]
        cid = (cy - y0) * gw + (cx - x0)
        sx = np.bincount(cid, weights=px + 0.0, minlength=grid.size)
        sy = np.bincount(cid, weights=py + 0.0, minlength=grid.size)
        sc = np.bincount(cid, minlength=grid.size)
        o2 = np.argsort(comp, kind="stable")
        cuts2 = np.nonzero(np.diff(comp[o2]))[0] + 1
        for grp in np.split(o2, cuts2):
            ccells = np.unique(cid[grp])
            cells = [(int(c // gw) + y0, int(c % gw) + x0) for c in ccells]
            cent = {(int(c // gw) + y0, int(c % gw) + x0): (sx[c] / sc[c], sy[c] / sc[c]) for c in ccells}
            out.append(Piece(kinds[k], k, cells, cent, part[grp], np.stack([cy[grp], cx[grp]], 1), cell))
    return out


def _bfs(src, cells, parent=False):
    d = {src: 0}
    par = {src: None}
    q = deque([src])
    while q:
        c = q.popleft()
        for dy, dx in NB8:
            nxt = (c[0] + dy, c[1] + dx)
            if nxt in cells and nxt not in d:
                d[nxt] = d[c] + 1
                par[nxt] = c
                q.append(nxt)
    return (d, par) if parent else d


def upper_end(a, b):
    """2 つの端（y, x）のうち、筆を入れる側。縦に伸びる線は上の端、横に寝た線（縦の差が横の差の半分より小さい）は左の端。
    人は線を下から上へ引かないため"""
    dy, dx = abs(a[0] - b[0]), abs(a[1] - b[1])
    if dy * 2 < dx:
        return a if (a[1], a[0]) <= (b[1], b[0]) else b
    return a if (a[0], a[1]) <= (b[0], b[1]) else b


LEFT_LAYERS = 2   # 道の持ち物のすぐ外に残ったかけらを、何升まで持ち物に足すか（斜めの線の段の角が 1〜2 升残る）


def trace(piece: Piece, width: int, half_px: float, flip: bool = False):
    """線（か細い面）の塊を、1 本ずつのストロークに分ける。残りの升の中でいちばん長い道を 1 本取り、その太さの分の
    まわりの升をその道の持ち物にして外し、残りで同じことを繰り返す（幹 → 枝の順）。half_px は線の太さの半分（画素）で、
    道から何升までを持ち物にするかを決める（枝や隣の線を幹の持ち物にして、遠くの画素が幹の筆で出ないように）。
    flip を渡すと、向きを問わない塗りの道は、近い端から運ぶ（chain_near）。返すのは [Stroke]"""
    remaining = set(piece.cells)
    out_paths = []      # [(道の升の表, {升: 道の何番目})]
    while remaining:
        seed = min(remaining)
        d0 = _bfs(seed, remaining)
        part = set(d0)
        a = max(d0, key=lambda c: (d0[c], c))
        da = _bfs(a, part)
        b = max(da, key=lambda c: (da[c], c))
        start = upper_end(a, b)
        end = b if start == a else a
        ds, par = _bfs(start, part, parent=True)
        path = [end]
        while par[path[-1]] is not None:
            path.append(par[path[-1]])
        path.reverse()
        own = {c: i for i, c in enumerate(path)}
        depth = max(1, int(np.ceil(half_px / piece.cell)))
        front = list(path)
        for _ in range(depth):
            nxt = []
            for c in front:
                for dy, dx in NB8:
                    n = (c[0] + dy, c[1] + dx)
                    if n in part and n not in own:
                        own[n] = own[c]
                        nxt.append(n)
            front = nxt
        # 外したあとに道のそばに残ったかけらは、どの升も道の持ち物から LEFT_LAYERS 升以内なら、触れている道の点の持ち物にする
        # （斜めの線の段の角など。かけらごとに筆を出さない）。それより遠くへ伸びるかけらは枝なので、次の道になる
        left = part - set(own)
        seen = set()
        for c in sorted(left):
            if c in seen:
                continue
            grp = set(_bfs(c, left))
            seen |= grp
            todo, got_all, layers = set(grp), {}, 0
            while todo and layers < LEFT_LAYERS:
                got = [g for g in sorted(todo)
                       if any((g[0] + dy, g[1] + dx) in own or (g[0] + dy, g[1] + dx) in got_all for dy, dx in NB8)]
                if not got:
                    break
                for g in got:
                    n = next((g[0] + dy, g[1] + dx) for dy, dx in NB8
                             if (g[0] + dy, g[1] + dx) in own or (g[0] + dy, g[1] + dx) in got_all)
                    got_all[g] = own[n] if n in own else got_all[n]
                for g in got:
                    todo.discard(g)
                layers += 1
            if not todo:
                own.update(got_all)
        remaining -= set(own)
        out_paths.append((path, own))
    # 升 → (道の番号, 点の番号)
    where = {}
    for j, (path, own) in enumerate(out_paths):
        for c, i in own.items():
            where[c] = (j, i)
    strokes = []
    pts_all = []
    for path, _own in out_paths:
        pts = np.array([piece.cent[c] for c in path], np.float64)
        if len(pts) >= 3:   # 升の重心の揺れをならす（端は動かさない）
            sm = pts.copy()
            sm[1:-1] = (pts[:-2] + 2 * pts[1:-1] + pts[2:]) / 4.0
            pts = sm
        pts_all.append(pts)
        strokes.append(Stroke(piece.kind, piece.key, pts))
    # 画素を道の点へ
    pc = piece.pix_cell
    jj = np.empty(len(pc), np.int64)
    for n_, (cy, cx) in enumerate(pc.tolist()):
        jj[n_] = where[(cy, cx)][0]
    py, px = np.divmod(piece.pix, width)
    for j, st in enumerate(strokes):
        sel = jj == j
        if not sel.any():
            continue
        pts = pts_all[j]
        st.pix = piece.pix[sel]
        if len(pts) == 1:
            st.pos = np.zeros(int(sel.sum()))
            continue
        # 画素ごとに、道の上のいちばん近い位置を取る（点の番号のままだと升ごとにまとめて出て線の先が角張った点々に見え、
        # かけらを持たせた点が道の向きにずれると穂先の丸が大きくなった）
        st.pos = project(pts, st.arc, px[sel] + 0.0, py[sel] + 0.0)
    return chain_near([s for s in strokes if len(s.pix)], flip)


def centered(st: Stroke, width: int, rounds: int = 2) -> Stroke:
    """通り道の点を、その点が受け持つ画素の真ん中へ、道に直角の向きにだけ寄せたストロークを返す（道の向きには動かさない）。
    trace の道は升の重心をつなぐ。升より太い帯（升 2 つぶんの幅）では片方の升の並びだけを通り、もう片方の並びを持ち物にするので、
    道が帯の縁に寄る。描き足しの帯（線の内側に残った紙）でそうなると、細い道具は帯の縁の描いてある線の上だけをなぞり、
    帯は何回描き足しても白いまま残った（B-463）"""
    if len(st.path) < 2 or not len(st.pix):
        return st
    py, px = np.divmod(st.pix, width)
    px = px + 0.0
    py = py + 0.0
    path = st.path.copy()
    idx = np.arange(len(path))
    for _ in range(rounds):
        seg = np.hypot(*np.diff(path, axis=0).T)
        arc = np.concatenate([[0.0], np.cumsum(seg)])
        if arc[-1] <= 0:
            break
        pos = project(path, arc, px, py)
        k = np.searchsorted((arc[1:] + arc[:-1]) / 2.0, pos)   # 画素ごとの、道のりで一番近い点
        n = np.bincount(k, minlength=len(path))
        has = n > 0
        if not has.any():
            break
        mx = np.bincount(k, weights=px, minlength=len(path)) / np.maximum(n, 1)
        my = np.bincount(k, weights=py, minlength=len(path)) / np.maximum(n, 1)
        d = np.empty_like(path)
        d[1:-1] = path[2:] - path[:-2]
        d[0] = path[1] - path[0]
        d[-1] = path[-1] - path[-2]
        ln = np.hypot(d[:, 0], d[:, 1])
        ln[ln <= 0] = 1.0
        nx, ny = -d[:, 1] / ln, d[:, 0] / ln
        off = (mx - path[:, 0]) * nx + (my - path[:, 1]) * ny
        off = np.interp(idx, idx[has], off[has])   # 画素を持たない点は、前後の点の寄せ方をつなぐ
        if len(off) >= 3:   # 画素の段の揺れをならす
            sm = off.copy()
            sm[1:-1] = (off[:-2] + 2 * off[1:-1] + off[2:]) / 4.0
            off = sm
        path = path + np.stack([nx * off, ny * off], 1)
    out = Stroke(st.kind, st.key, path, st.pix, None)
    out.pos = project(out.path, out.arc, px, py) if out.length > 0 else np.zeros(len(st.pix))
    return out


def reverse(st: Stroke) -> Stroke:
    """同じ道を逆の向きに運ぶストローク（画素の道のりの位置も裏返す）"""
    out = Stroke(st.kind, st.key, st.path[::-1].copy(), st.pix, st.length - np.asarray(st.pos, np.float64))
    for k, v in vars(st).items():
        if k not in vars(out):   # 呼び手が足した印（帯の番号 ring など）
            setattr(out, k, v)
    return out


def _back(a: Stroke, b: Stroke) -> bool:
    """b が a のすぐ横を逆の向きに戻る（帯を行って戻る往復の）ストロークか"""
    va, vb = a.end - a.start, b.end - b.start
    la, lb = float(np.hypot(*va)), float(np.hypot(*vb))
    return la > 1e-6 and lb > 1e-6 and float(np.dot(va, vb)) / (la * lb) < -0.7


def chain_near(strokes: list, flip: bool = False) -> list:
    """幹（初めの 1 本）のあと、枝を、今の筆の位置（前の 1 本の終わり）から始まりが一番近い順に並べる。
    枝は残りの升の左上から順に取り出すので、取り出した順のまま引くと、左右に分かれた枝を行ごとに左・右・左と
    往復して引き、プリンターの印字のように見えた。flip（向きを問わない塗りの道）では、終わりの方が近い道を逆向きに運ぶ
    （輪を描き終えた所から、次の道の遠い端へ跳ばない）。ただし逆にすると前の 1 本の横を逆の向きに戻る道は、向きを変えない
    （帯を行って戻る往復になる）"""
    if not strokes:
        return strokes
    out = [strokes[0]]
    left = list(strokes[1:])
    while left:
        at = out[-1].end

        def gap(k):
            d = float(np.hypot(*(left[k].start - at)))
            return min(d, float(np.hypot(*(left[k].end - at)))) if flip else d
        j = min(range(len(left)), key=gap)
        st = left.pop(j)
        if flip and np.hypot(*(st.end - at)) < np.hypot(*(st.start - at)) and not _back(out[-1], reverse(st)):
            st = reverse(st)
        out.append(st)
    return out


CHUNK = 1 << 20   # 画素と区間の組を一度に何個まで測るか（メモリを抑える）


PROJECT_TILE = 16          # 画素を何画素四方の升にまとめて、近い区間だけを比べるか
PROJECT_BRUTE = 1 << 16   # 画素の数 × 区間の数がこれ以下なら、全部の組を比べる（升に分ける手間の方が大きい）


def _project_all(p0, dx, dy, L2, arc, xs, ys):
    """xs, ys（列）の画素を、区間 p0〜p0+(dx, dy) の全部と比べて、いちばん近い区間の上の道のりを返す"""
    f = np.clip(((xs - p0[:, 0]) * dx + (ys - p0[:, 1]) * dy) / L2, 0.0, 1.0)
    d = (p0[:, 0] + f * dx - xs) ** 2 + (p0[:, 1] + f * dy - ys) ** 2
    j = d.argmin(axis=1)
    r = np.arange(len(j))
    return arc[j] + f[r, j] * (arc[j + 1] - arc[j])


def project(pts, arc, x, y):
    """画素 (x, y) を、折れ線 pts の上のいちばん近い所へ写し、その道のり（arc の単位）を返す。
    道の全部の区間から選ぶ（道が自分と交わる・折り返すとき、升の持ち主の点の近くだけを見ると、もう一方の通りの画素を
    遠い時刻に出してしまい、その時の筆先から離れた所に色が出た）。
    実寸の絵では画素と区間の組が数億になり、描き足しを考える間（1 回 5〜10 秒）の大半を占めた。そこで画素を升にまとめ、
    升の真ん中から一番近い区間の距離 d と升の半径 R で、升のどの画素にとっても一番近い区間は、真ん中からの距離が
    d + 2R 以内の区間に限られる（三角不等式）ことを使い、その区間とだけ比べる。選ぶ区間も同じ距離のときの順も、
    全部と比べたときと同じになる"""
    p0, p1 = pts[:-1], pts[1:]
    dx, dy = p1[:, 0] - p0[:, 0], p1[:, 1] - p0[:, 1]
    L2 = np.maximum(dx * dx + dy * dy, 1e-12)
    out = np.empty(len(x))
    if len(x) * len(p0) <= PROJECT_BRUTE:
        out[:] = _project_all(p0, dx, dy, L2, arc, x[:, None], y[:, None])
        return out
    tile = np.floor(y / PROJECT_TILE).astype(np.int64) * (1 << 20) + np.floor(x / PROJECT_TILE).astype(np.int64)
    order = np.argsort(tile, kind="stable")
    cuts = np.nonzero(np.diff(tile[order]))[0] + 1
    for grp in np.split(order, cuts):
        gx, gy = x[grp], y[grp]
        cx, cy = 0.5 * (gx.min() + gx.max()), 0.5 * (gy.min() + gy.max())
        R = float(np.hypot(gx.max() - cx, gy.max() - cy))
        fc = np.clip(((cx - p0[:, 0]) * dx + (cy - p0[:, 1]) * dy) / L2, 0.0, 1.0)
        dc = np.sqrt((p0[:, 0] + fc * dx - cx) ** 2 + (p0[:, 1] + fc * dy - cy) ** 2)
        near = np.nonzero(dc <= dc.min() + 2.0 * R + 1e-6)[0]   # 増える順のまま（同じ距離なら番号の小さい区間を選ぶ）
        step = max(1, CHUNK // max(1, len(near)))
        for s0 in range(0, len(grp), step):
            part = grp[s0:s0 + step]
            xs, ys = x[part, None], y[part, None]
            q0, qx, qy, qL = p0[near], dx[near], dy[near], L2[near]
            f = np.clip(((xs - q0[:, 0]) * qx + (ys - q0[:, 1]) * qy) / qL, 0.0, 1.0)
            d = (q0[:, 0] + f * qx - xs) ** 2 + (q0[:, 1] + f * qy - ys) ** 2
            k = d.argmin(axis=1)
            j = near[k]
            r = np.arange(len(k))
            out[part] = arc[j] + f[r, k] * (arc[j + 1] - arc[j])
    return out


def sweep(piece: Piece, r: float, cur, width: int, lane: float | None = None):
    """広い面を、主軸に沿った幅 1.7r の帯（lane を渡すとその幅）で往復して塗る。帯の中のつながった区間を 1 本の運びにし、隣の帯の重なる区間へは
    筆を付けたまま折り返す（離れた区間へは筆を上げて移る）。帯はゆるく波打たせる（定規で引いた帯にしない）。
    始まりは cur（今の筆の位置）に近い端。返すのは [Stroke]"""
    pts = np.array([piece.cent[c] for c in piece.cells], np.float64)
    m = pts.mean(0)
    d = pts - m
    if len(pts) > 2:
        _, vec = np.linalg.eigh(d.T @ d / len(pts))
        e1 = vec[:, 1]
    else:
        e1 = np.array([1.0, 0.0])
    e2 = np.array([-e1[1], e1[0]])
    py, px = np.divmod(piece.pix, width)
    P = np.stack([px + 0.0, py + 0.0], 1) - m
    u, v = P @ e1, P @ e2
    lw = max(2.0, 1.7 * r) if lane is None else max(0.75, float(lane))
    amp, lam = 0.15 * lw, 8.0 * lw

    def wave(uu):
        return amp * np.sin(2 * np.pi * uu / lam)
    vw = v + wave(u)
    vmin = float(vw.min())
    lane = np.floor((vw - vmin) / lw).astype(np.int64)
    gap = max(2.0 * piece.cell + 1.0, 1.2 * r)
    runs = []   # [画素の添字, u の下, u の上, 帯]
    for k in np.unique(lane):
        idx = np.nonzero(lane == k)[0]
        idx = idx[np.argsort(u[idx], kind="stable")]
        cuts = np.nonzero(np.diff(u[idx]) > gap)[0] + 1
        for part in np.split(idx, cuts):
            runs.append([part, float(u[part[0]]), float(u[part[-1]]), int(k)])

    def point(uu, k):
        return m + np.outer(uu, e1) + np.outer(vmin + (k + 0.5) * lw - wave(uu), e2)
    left = set(range(len(runs)))
    pos_now = np.asarray(cur, np.float64)
    last = None
    seq = []   # [(区間の番号, 向き)]
    while left:
        def ends(i):
            q = runs[i]
            return point(np.array([q[1]]), q[3])[0], point(np.array([q[2]]), q[3])[0]

        def near(i):
            a_, b_ = ends(i)
            return min(np.hypot(*(a_ - pos_now)), np.hypot(*(b_ - pos_now)))
        cand = []
        if last is not None:
            a0, a1, k0 = runs[last][1], runs[last][2], runs[last][3]
            cand = [i for i in left if abs(runs[i][3] - k0) == 1 and min(a1, runs[i][2]) - max(a0, runs[i][1]) > -gap]
        i = min(cand or left, key=near)
        left.discard(i)
        a_, b_ = ends(i)
        forward = np.hypot(*(a_ - pos_now)) <= np.hypot(*(b_ - pos_now))
        seq.append((i, forward))
        pos_now = b_ if forward else a_
        last = i
    strokes = []
    cur_pts, cur_parts = None, None
    for i, forward in seq:
        idx, lo, hi, k = runs[i]
        n = max(1, int(np.ceil((hi - lo) / max(1.0, r / 2))))
        us = np.linspace(lo, hi, n + 1)
        if not forward:
            us = us[::-1]
        pp = point(us, k)
        if cur_pts is not None and np.hypot(*(pp[0] - cur_pts[-1])) <= 2.0 * lw:
            base = len(cur_pts)
            cur_pts = np.vstack([cur_pts, pp])
            cur_parts.append((idx, us, base))
        else:
            if cur_pts is not None:
                strokes.append((cur_pts, cur_parts))
            cur_pts, cur_parts = pp, [(idx, us, 0)]
    if cur_pts is not None:
        strokes.append((cur_pts, cur_parts))
    out = []
    for pts, parts in strokes:
        st = Stroke(piece.kind, piece.key, pts)
        pix, pos = [], []
        for idx, us, base in parts:
            arc = st.arc[base:base + len(us)]
            uu = np.clip(u[idx], min(us[0], us[-1]), max(us[0], us[-1]))
            if us[0] <= us[-1]:
                pp_ = np.interp(uu, us, arc)
            else:
                pp_ = np.interp(uu, us[::-1], arc[::-1])
            pix.append(piece.pix[idx])
            pos.append(pp_)
        st.pix = np.concatenate(pix)
        st.pos = np.concatenate(pos)
        out.append(st)
    return out


def dot(piece: Piece):
    """1 升だけの小さな跡を、点を打つ 1 手にする"""
    st = Stroke(piece.kind, piece.key, [piece.cent[piece.cells[0]]], piece.pix, np.zeros(len(piece.pix)))
    return [st]
