"""AI の絵を、人が描くように筆で描き込んで見せる（描く・色塗り・加工・修正の見せ方は全部これを通る）。

前の絵（無ければ白）から次の絵へ移るとき、差のある所だけを、1 本の筆（消すときは 1 つの消しゴム）が
1 ストロークずつ順に動いて描き込む。決まりは 4 つ。
- 筆も消しゴムも 1 つだけ。同時に 2 か所が現れる・消えることはない。各画素は、筆の中心がそこを通った時刻に出る
- 動きは絵に沿わせる。線はつながった線に沿ってなぞり、面は塊の長い向き（主軸）に沿って往復する
- 大きい面から先に、細部は後。順は 消す → 大きな面 → 線 → 細かい所
- 消すときは大きい消しゴムで、近い消し跡を塊にまとめ、塊ごとに往復でこする。塊は今の位置から近い順に回る
前は、塗りが全部の塊で同時に真ん中から広がり（何百本の筆が同時に動く見え方）、はらいの斜線が塊の中に一斉に出、
仕上げと消す所が画面の上から 1 行ずつ走る（レーザープリンタのような機械の動き）見え方だった。

見せるのはキャンバスの上の重ね絵（overlay）と筆先の丸だけで、レイヤーの画素には触らない。見せ終えたキャンバスは
AI の絵と 1 画素も違わない。運びの計算は裏の糸で行い、再生は画面の糸のタイマーで追いかける。
"""
from __future__ import annotations

import threading
from collections import deque

import numpy as np
from PIL import Image, ImageChops, ImageFilter

WORK_SIDE = 384          # 筆の運びを計算する大きさ（長い辺）。見せるだけなので縮めて速くする
DIFF_MIN = 10            # これより小さい色の差は「変わっていない」とする（縮めたときの揺れ）
STROKE_MIN = 30          # これより小さい差は筆で描かず、一番近いストロークが通ったときに一緒に入れ替える。
                         # 工程の間の目に見えない揺れまで筆で描くと、絵全体を描き直しているように見えた
MIN_LINE_PX = 5          # これより小さい塊は線としてなぞらない（細かい所の段で、まとまりごとに描く）
BIG_AREA = 0.004         # 絵の面積に対するこの割合より大きい塊を「大きな面」にする
LINE_PX_PER_SEC = 600.0   # 線をなぞる速さ（計算の大きさの画素／秒）
FILL_PX_PER_SEC = 900.0   # 面を往復で塗る筆の速さ
ERASE_PX_PER_SEC = 1100.0  # 消しゴムでこする速さ
TRAVEL_PX_PER_SEC = 3000.0  # 描かずに次のストロークへ移る速さ
PEN_LIFT = 0.04           # ストロークの間にペンを上げている最短の秒（再生の 1 コマ 33 ミリ秒より長く）
SECONDS = 2.4             # 移りの長さの下限（秒）
ERASER_R = 14.0           # 消しゴムの半径（計算の大きさ 384 のときの画素）。前は線の太さ（3〜12）で小さく、細かく走った
BRUSH_R_MAX = 24.0        # 大きな面を塗る筆の半径の上限。太い筆で手数を減らす（12 では背景が細い帯の往復になった）
SMALL_R = 7.0             # 細かい所を描く筆の半径


def _greedy(items, start):
    """items は (重心 y, x) の表。start から一番近い物へ順につなぐ順（移動の道のりを短くする）"""
    left = list(range(len(items)))
    out = []
    cy, cx = start
    while left:
        j = min(range(len(left)), key=lambda k: (items[left[k]][0] - cy) ** 2 + (items[left[k]][1] - cx) ** 2)
        i = left.pop(j)
        out.append(i)
        cy, cx = items[i]
    return out


def _zigzag(ys, xs, r, cur):
    """塊の画素を、主軸に沿った往復のストロークで塗る順にする。幅 2r の帯ごとに行って戻る。
    4 通りの向き（行く向き・帯の順）のうち、始まりが今の位置 cur に一番近い物を選ぶ。
    返すのは 画素ごとの道のりの位置、道のりの全長、筆先の点の表 [(道のりの位置, y, x)]"""
    pts = np.stack([ys, xs], 1).astype(np.float32)
    m = pts.mean(0)
    d = pts - m
    if len(pts) > 2:
        cov = d.T @ d / len(pts)
        w, v = np.linalg.eigh(cov)
        e1 = v[:, 1]
    else:
        e1 = np.array([0.0, 1.0], np.float32)
    e2 = np.array([-e1[1], e1[0]], np.float32)
    u0 = d @ e1
    v0 = d @ e2
    lw = max(1.0, 2.0 * r * 0.85)
    best = None
    for su in (1.0, -1.0):
        for sv in (1.0, -1.0):
            u, vv = u0 * su, v0 * sv
            lane = np.floor((vv - vv.min()) / lw).astype(np.int32)
            first = lane == 0
            ulo = float(u[first].min())
            sy, sx = m + ulo * su * e1 + (vv.min() + lw / 2) * sv * e2
            dd = (sy - cur[0]) ** 2 + (sx - cur[1]) ** 2
            if best is None or dd < best[0]:
                best = (dd, su, sv, u, vv, lane)
    _, su, sv, u, vv, lane = best
    nl = int(lane.max()) + 1
    lo = np.full(nl, np.inf); hi = np.full(nl, -np.inf)
    np.minimum.at(lo, lane, u); np.maximum.at(hi, lane, u)
    has = np.isfinite(lo)
    lo[~has] = 0; hi[~has] = 0
    pos = np.zeros(len(u), np.float64)
    tips = []
    acc = 0.0
    prev = None
    vmin = float(vv.min())
    for k in range(nl):
        if not has[k]:
            continue
        a, b = (lo[k], hi[k]) if k % 2 == 0 else (hi[k], lo[k])
        vc = vmin + (k + 0.5) * lw
        p0 = m + a * su * e1 + vc * sv * e2
        if prev is not None:
            acc += float(np.hypot(*(p0 - prev)))
        sel = lane == k
        pos[sel] = acc + np.abs(u[sel] - a)
        L = float(b - a) if b >= a else float(a - b)
        n = max(1, int(L / max(2.0, r)))
        for q in range(n + 1):
            uu = a + (b - a) * q / n
            p = m + uu * su * e1 + vc * sv * e2
            tips.append((acc + L * q / n, float(p[0]), float(p[1])))
        acc += L
        prev = m + b * su * e1 + vc * sv * e2
    return pos, max(acc, 1.0), tips


def _spiral(ys, xs, r, cur):
    """塊を、輪郭に沿って外から内へ回りながら塗る順にする。輪郭からの距離で幅 2r の輪に分け、
    輪の中は塊の真ん中のまわりの角度の順にたどる。最初の輪は今の位置 cur に一番近い角度から始め、
    内の輪は前の輪の終わりの角度から続ける（筆は 1 本のまま、ぐるっと回って内へ入る）。
    返すのは _zigzag と同じ 画素ごとの道のりの位置、全長、筆先の点の表"""
    from scipy.ndimage import distance_transform_edt
    y0, x0 = int(ys.min()), int(xs.min())
    m = np.zeros((int(ys.max()) - y0 + 3, int(xs.max()) - x0 + 3), bool)
    m[ys - y0 + 1, xs - x0 + 1] = True
    d = distance_transform_edt(m)[ys - y0 + 1, xs - x0 + 1]
    lw = max(1.0, 1.4 * r)   # 輪の角まで筆の丸の中に入る幅（2r だと角の画素が筆から離れて出た）
    ring = np.floor((d - 1.0) / lw).astype(np.int32)
    from scipy import ndimage
    pos = np.zeros(len(ys), np.float64)
    tips = []
    acc = 0.0
    prev = (float(cur[0]), float(cur[1]))
    first = True
    for k in range(int(ring.max()) + 1):
        sel = np.nonzero(ring == k)[0]
        if not len(sel):
            continue
        # 同じ輪でも、穴のある面（人物のまわりの背景など）は離れた輪に分かれる。
        # 輪をつながりごとに分け、1 つずつ回る（1 つの角度で 2 か所を同時に塗らない）
        rm = np.zeros_like(m)
        rm[ys[sel] - y0 + 1, xs[sel] - x0 + 1] = True
        lab, n = ndimage.label(rm, ndimage.generate_binary_structure(2, 2))
        li = lab[ys[sel] - y0 + 1, xs[sel] - x0 + 1]
        parts = [sel[li == i] for i in range(1, n + 1)]
        cents = [(float(ys[p_].mean()), float(xs[p_].mean())) for p_ in parts]
        for pi in _greedy(cents, prev):
            ps = parts[pi]
            # 輪の中は、筆の太さほどの升を深さ優先でたどる（輪の帯に沿って進む）。
            # 角度の順だと、穴のまわりと外のまわりの帯が同じ角度で混ざり、離れた 2 か所が同時に出た
            c = max(2.0, r * 1.2)
            gy, gx = (ys[ps] / c).astype(np.int64), (xs[ps] / c).astype(np.int64)
            key = gy * 100000 + gx
            uk, inv = np.unique(key, return_inverse=True)
            cnt = np.bincount(inv)
            cyy = np.bincount(inv, ys[ps]) / cnt; cxx = np.bincount(inv, xs[ps]) / cnt
            j0 = int(np.argmin((cyy - prev[0]) ** 2 + (cxx - prev[1]) ** 2))
            order = _dfs(set(zip((uk // 100000).tolist(), (uk % 100000).tolist())), (int(uk[j0] // 100000), int(uk[j0] % 100000)))
            rank = {cl: q_ for q_, cl in enumerate(order)}
            o = np.array([rank[(int(k_ // 100000), int(k_ % 100000))] for k_ in uk])
            seq = np.argsort(o)
            py, px = cyy[seq], cxx[seq]
            cum = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(py), np.diff(px)))])
            if not first:
                acc += float(np.hypot(py[0] - prev[0], px[0] - prev[1]))
            first = False
            pos[ps] = acc + cum[o[inv]]
            for q in range(len(py)):
                tips.append((acc + float(cum[q]), float(py[q]), float(px[q])))
            acc += float(cum[-1])
            prev = (float(py[-1]), float(px[-1]))
    return pos, max(acc, 1.0), tips


def _ease(u):
    """ストロークの中の進み（0〜1）を時刻へ写す。入りと抜きはゆっくり、真ん中は速い（人の筆の緩急）。
    単調に増えるので、筆先が通る順は変わらない"""
    u = np.clip(u, 0.0, 1.0)
    return u + 0.5 * np.sin(2 * np.pi * u) / (2 * np.pi)


class Plan:
    """前の絵から次の絵への筆の運び。frame(t) で途中の絵、tip(t) で筆先の位置を返す。
    strokes は 1 本ずつのストロークの表で、時刻の重なりは無い（筆は 1 本）"""

    def __init__(self, before: Image.Image | None, after: Image.Image, work_side: int = WORK_SIDE):
        from scipy import ndimage
        a = after.convert("RGB")
        self.full = a.size
        self.A_full = np.asarray(a, np.uint8)
        self.B_full = (np.full_like(self.A_full, 255) if before is None
                       else np.asarray(before.convert("RGB").resize(a.size, Image.LANCZOS) if before.size != a.size
                                       else before.convert("RGB"), np.uint8))
        s = min(1.0, work_side / max(a.size))
        self.scale = s
        w, h = max(1, round(a.width * s)), max(1, round(a.height * s))
        a = a.resize((w, h), Image.LANCZOS) if s < 1 else a
        b = Image.new("RGB", (w, h), "white") if before is None else before.convert("RGB").resize((w, h), Image.LANCZOS)
        self.size = (w, h)
        self.A = np.asarray(a, np.float32)
        self.B = np.asarray(b, np.float32)
        absd = np.abs(self.A - self.B).max(axis=2)
        weak = absd > DIFF_MIN
        weak = ndimage.binary_closing(weak, iterations=1) | weak
        diff = absd > STROKE_MIN
        diff = ndimage.binary_closing(diff, iterations=1) | diff
        self._ry = np.minimum((np.arange(self.full[1]) * h) // self.full[1], h - 1)
        self._rx = np.minimum((np.arange(self.full[0]) * w) // self.full[0], w - 1)
        # 縮めた絵では拾えない細かい差も、その画素の入る計算の升に印を付けて同じ筆で描く
        fda = np.abs(self.A_full.astype(np.int16) - self.B_full.astype(np.int16)).max(axis=2)
        fy, fx = np.nonzero(fda > DIFF_MIN)
        cells_all = np.zeros((h, w), bool)
        cells_all[self._ry[fy], self._rx[fx]] = True
        fy, fx = np.nonzero(fda > STROKE_MIN)
        cells = np.zeros((h, w), bool)
        cells[self._ry[fy], self._rx[fx]] = True
        strong = diff | cells
        all_ = weak | cells_all | strong
        # 小さな差でも、筆で描く差から離れている所（そこだけ薄く変わった所）は、それ自体を筆で描く。
        # 一緒に入れ替える相手のストロークが無いと、最初か最後にいきなり出てしまう
        from scipy.ndimage import distance_transform_edt as _edt
        far = all_ & ((_edt(~strong) > 6) if strong.any() else True)
        self.diff = strong | far          # 筆で描く差
        self.diff_all = all_              # 見せ終えるまでに入れ替える差の全部
        self._k = work_side / WORK_SIDE if s < 1 else max(w, h) / WORK_SIDE   # 筆の大きさを絵の大きさに合わせる
        gray = a.convert("L")
        dark = np.asarray(ImageChops.subtract(gray.filter(ImageFilter.MaxFilter(5)), gray)) > 28
        lum_b = np.asarray(b.convert("L"), np.float32)
        lum_a = np.asarray(gray, np.float32)
        def ridge_of(g):
            """両側より暗い所（線の尾根）。面の縁は片側だけが明るいので入らない"""
            hh, ww = g.shape
            pad = np.pad(g, 4, mode="edge")
            out = np.zeros(g.shape, bool)
            for dy, dx in ((0, 4), (4, 0), (3, 3), (3, -3)):
                s1 = pad[4 - dy:4 - dy + hh, 4 - dx:4 - dx + ww]
                s2 = pad[4 + dy:4 + dy + hh, 4 + dx:4 + dx + ww]
                out |= (s1 - g > 20) & (s2 - g > 20)
            return out
        # 明るい有彩色の細い面を、黒線や鉛筆線と一緒になぞらない。
        chroma = self.A.max(axis=2) - self.A.min(axis=2)
        ridge_a = ridge_of(lum_a) & dark & ((lum_a < 145) | (chroma < 24))
        ridge_b = ridge_of(lum_b)
        # 消すのは、前の工程から消えた所だけ。明るくなっても、すぐそばに新しい線がある所は
        # 「同じ線を引き直した」所なので消しゴムで消さず、新しい線をなぞる筆が通ったときに入れ替える。
        # 前は工程が変わるたびに少しずれた線を全部消してから描き直し、全部消して描き直しているように見えた
        from scipy.ndimage import distance_transform_edt
        d_new = distance_transform_edt(~ridge_a)
        brighter = self.diff & (lum_a - lum_b > 25)
        moved = (d_new <= 4) & ndimage.binary_dilation(ridge_b, iterations=2)   # 前の線が、すぐそばに引き直された所
        erase = brighter & ~moved
        # 消し跡のすぐ縁の少しだけ明るくなった所（ぼけた縁）も、同じ消しゴムのストロークで消す
        erase = erase | (self.diff & (lum_a > lum_b) & ~moved & ndimage.binary_dilation(erase, iterations=3))
        # 線: 尾根で、変わった所。つながりごとに見て、前と同じ所で濃さもほぼ同じ線（色だけ変わった線）はなぞらない。
        # 薄いアタリを濃い線で引き直した所は、なぞる（清書）
        # 画素ごとに「前と同じ所」を外すと線が切れ切れになり、点々（ブツブツ）で描かれた
        # 線のすぐそばが変わった線（太い線を細く引き直した、濃さを変えた）も、線に沿ってなぞって入れ替える。
        # 変わった画素だけを拾うと、線が切れ切れの点々（ブツブツ）になった
        cand = ndimage.binary_dilation(ridge_a & ndimage.binary_dilation(diff, iterations=3), iterations=1) & dark & ~erase
        same = ndimage.binary_dilation(ridge_b, iterations=1) & (np.abs(lum_a - lum_b) < 60)   # 同じ所で濃さもほぼ同じ
        lab0, n0 = ndimage.label(cand, ndimage.generate_binary_structure(2, 2))
        if n0:
            tot = np.bincount(lab0.ravel(), minlength=n0 + 1)
            sm = np.bincount(lab0.ravel(), weights=(same & cand).ravel(), minlength=n0 + 1)
            keep0 = (sm / np.maximum(tot, 1)) < 0.8
            keep0[0] = False
            line = keep0[lab0]
        else:
            line = np.zeros_like(cand)
        lab, n = ndimage.label(line, ndimage.generate_binary_structure(2, 2))
        if n:
            sizes = ndimage.sum(np.ones_like(lab), lab, index=np.arange(1, n + 1))
            keep = sizes >= MIN_LINE_PX
            if not keep.all():
                line = line & np.concatenate([[False], keep])[lab]
        self.line = line
        self.erase = erase
        from scipy.ndimage import distance_transform_edt
        self._line_width = distance_transform_edt(line) * 2.0
        self.ready = False
        self._build()
        self.ready = True

    def fill(self):
        """前は塗りを裏で後から足していた。今は運び全体を初めに 1 度で決めるので、何もしない（呼ぶ側の互換）"""
        self.ready = True

    def _build(self):
        from scipy import ndimage
        w, h = self.size
        k = max(0.25, self._k)
        er, br_max, sr = ERASER_R * k, BRUSH_R_MAX * k, max(1.5, SMALL_R * k)
        segs = []   # (種類, ys, xs, 画素ごとの道のりの位置, 全長, 筆先の点, 半径)
        cur = [0.0, 0.0]

        def add_zig(kind, ys, xs, r, way=None):
            pos, L, tps = (way or _zigzag)(ys, xs, r, cur)
            segs.append((kind, ys, xs, pos, L, tps, r))
            cur[0], cur[1] = tps[-1][1], tps[-1][2]

        def clumps(mask, gap):
            lb, nn = ndimage.label(ndimage.binary_dilation(mask, iterations=max(1, int(gap))) if gap >= 1 else mask,
                                   ndimage.generate_binary_structure(2, 2))
            lb = np.where(mask, lb, 0)
            out = []
            for sl_i, sl in enumerate(ndimage.find_objects(lb)):
                if sl is None:
                    continue
                yy, xx = np.nonzero(lb[sl] == sl_i + 1)
                if len(yy):
                    out.append((yy + sl[0].start, xx + sl[1].start))
            return out

        def run_zig(kind, groups, rfun, way=None):
            cents = [(float(g[0].mean()), float(g[1].mean())) for g in groups]
            order = _greedy(cents, tuple(cur))
            for i in order:
                ys, xs = groups[i]
                add_zig(kind, ys, xs, rfun(len(ys)), way)

        stages = []
        # 1. 消す: 近い消し跡を消しゴムの大きさでまとめ、塊ごとに往復でこする
        t0 = len(segs)
        if self.erase.any():
            run_zig("erase", clumps(self.erase, er * 0.5), lambda n_: er)
        stages.append(("erase", t0, len(segs)))
        # 線の縁の薄い差（ぼけた縁）と、同じ線を引き直して明るくなった所は、一番近い線の画素と同じ時刻に、
        # その線のストロークで一緒に描く（細かい所の段で別に塗ると、筆が線をもう 1 度往復した）
        rest = self.diff & ~self.erase & ~self.line
        taken = np.zeros((h, w), bool)
        lab, n = ndimage.label(self.line, ndimage.generate_binary_structure(2, 2))
        major_px = max(40.0, 0.12 * float(np.sqrt(w * h)))
        if n:
            # 長い線のうち、外形の内側にある線（顔の目・口、服の中の線など）は外形の線とつながっていても切り離し、
            # 細部として後に回す。つながったまま 1 本にすると、顔の線が外形と一緒に最初に出た
            sizes0 = np.bincount(lab.ravel())
            nxt = n + 1
            for i in np.nonzero(sizes0[1:] >= major_px)[0] + 1:
                comp = lab == i
                filled = ndimage.binary_fill_holes(ndimage.binary_dilation(comp, iterations=2))
                outer = comp & ndimage.binary_dilation(~filled, iterations=4)
                inner = comp & ~outer
                if outer.sum() < major_px or not inner.any():
                    continue
                il, k = ndimage.label(inner, ndimage.generate_binary_structure(2, 2))
                lab[inner] = il[inner] + nxt - 1
                nxt += k
            n = nxt - 1
        comps, nlab = [], None
        if n:
            from scipy.ndimage import distance_transform_edt
            dl, (iy, ix) = distance_transform_edt(~self.line, return_indices=True)
            near = rest & (dl <= 2)
            taken = taken | near
            ny, nx = np.nonzero(near)
            nlab = lab[iy[ny, nx], ix[ny, nx]]
            for i, sl_ in enumerate(ndimage.find_objects(lab, max_label=n)):
                if sl_ is None:
                    comps.append((np.zeros(0, int), np.zeros(0, int)))
                    continue
                ys, xs = sl_
                yy, xx = np.nonzero(lab[ys, xs] == i + 1)
                comps.append((yy + ys.start, xx + xs.start))
        # 線の長さ（画素の数）で、形を取る線（輪郭・主役の外形）と細部の線（目・指・模様・髪の毛筋）に分ける
        majors = [i for i, c_ in enumerate(comps) if len(c_[0]) >= major_px]
        minors = [i for i, c_ in enumerate(comps) if 0 < len(c_[0]) < major_px]

        def trace(ids):
            """線をつながった 1 本のストロークとしてなぞる。順は、長い線から始め、あとは今の位置から近い線"""
            if not ids:
                return
            cents = {i: (float(comps[i][0].mean()), float(comps[i][1].mean())) for i in ids}
            first = max(ids, key=lambda i: len(comps[i][0]))
            rest_ids = [i for i in ids if i != first]
            order_ids = [first] + [rest_ids[j] for j in _greedy([cents[i] for i in rest_ids], cents[first])]
            for i in order_ids:
                ys, xs = comps[i]
                sel_n = nlab == i + 1
                ly = np.concatenate([ys, iy[ny[sel_n], nx[sel_n]]]); lx = np.concatenate([xs, ix[ny[sel_n], nx[sel_n]]])
                ays = np.concatenate([ys, ny[sel_n]]); axs = np.concatenate([xs, nx[sel_n]])
                # 太い線の画素を 1 つずつたどると、筆が線の幅の中を行き来して道のりが何倍にもなる。
                # 線の太さほどの升にまとめ、升をたどる（筆の中心が線の真ん中を 1 度だけ通る）
                c = 3
                cy_, cx_ = ly // c, lx // c
                cells = sorted(set(zip(cy_.tolist(), cx_.tolist())))
                j = int(np.argmin((ys - cur[0]) ** 2 + (xs - cur[1]) ** 2))
                order = _walk(set(cells), (int(cy_[j]), int(cx_[j])))
                rank = {cl: q_ for q_, cl in enumerate(order)}
                cell_y = np.zeros(len(order)); cell_x = np.zeros(len(order)); cnt = np.zeros(len(order))
                ci = np.array([rank[(a_, b_)] for a_, b_ in zip(cy_.tolist(), cx_.tolist())])
                np.add.at(cell_y, ci, ly); np.add.at(cell_x, ci, lx); np.add.at(cnt, ci, 1)
                oy, ox = cell_y / cnt, cell_x / cnt   # 升の中の線の真ん中
                # 深さ優先で枝の根元へ戻る所は、ペンを上げて移る（同じ時刻に 2 か所を描かない）
                jump = np.hypot(np.diff(oy), np.diff(ox)) > 4.0 * c
                cuts = [0] + (np.nonzero(jump)[0] + 1).tolist() + [len(oy)]
                for c0, c1 in zip(cuts[:-1], cuts[1:]):
                    py, px = oy[c0:c1], ox[c0:c1]
                    cpos = np.zeros(len(py), np.float64)
                    cpos[1:] = np.cumsum(np.hypot(np.diff(py), np.diff(px)))
                    L = max(1.0, float(cpos[-1]))
                    sel = (ci >= c0) & (ci < c1)
                    tps = [(float(cpos[q_]), float(py[q_]), float(px[q_])) for q_ in range(len(py))]
                    # 升の中でも、進む向きに沿って少しずつ出す（升ごとにまとめて出すと、線の先が角張った点々に見えた）
                    k_ = ci[sel] - c0
                    if len(py) > 1:
                        ddy = np.gradient(py); ddx = np.gradient(px)
                        nrm = np.maximum(np.hypot(ddy, ddx), 1e-6)
                        off = ((ly[sel] - py[k_]) * ddy[k_] + (lx[sel] - px[k_]) * ddx[k_]) / nrm[k_]
                        pp = np.clip(cpos[k_] + np.clip(off, -c / 2, c / 2), 0.0, L)
                    else:
                        pp = cpos[k_]
                    segs.append(("line", ays[sel], axs[sel], pp, L, tps, None))
                cur[0], cur[1] = float(oy[-1]), float(ox[-1])

        # 2. 形を取る: 長い線（輪郭・大きな形）から描く
        t0 = len(segs)
        trace(majors)
        stages.append(("outline", t0, len(segs)))
        # 3. 大きな面: 平塗りの色でつながった大きな塊を、輪郭から内へ塗る
        a = Image.fromarray(self.A.astype(np.uint8))
        flat = np.asarray(a.filter(ImageFilter.ModeFilter(7)).filter(ImageFilter.MedianFilter(5)), np.int32)
        q = flat // 32
        key = q[..., 0] * 64 + q[..., 1] * 8 + q[..., 2]
        big = []
        big_px = BIG_AREA * w * h
        free = rest & ~taken
        for v in np.unique(key[free]):
            lb, nn = ndimage.label(free & (key == v))
            if not nn:
                continue
            area = np.bincount(lb.ravel())[1:]
            for i in np.nonzero(area >= big_px)[0]:
                ys, xs = np.nonzero(lb == i + 1)
                big.append((ys, xs))
                taken[ys, xs] = True
        t0 = len(segs)
        big.sort(key=lambda g: -len(g[0]))
        if big:   # 大きい面から先に。同じくらいの大きさなら近い物へ（一番大きい面から始めて、近い順）
            g0 = big.pop(0)
            # 大きな面は、輪郭に沿って外から内へ渦を巻くように塗る（上から帯で塗ると機械の動きに見えた）
            add_zig("fill", g0[0], g0[1], min(br_max, max(sr, np.sqrt(len(g0[0])) / 4)), _spiral)
            run_zig("fill", big, lambda n_: min(br_max, max(sr, np.sqrt(n_) / 4)), _spiral)
        stages.append(("fill", t0, len(segs)))
        # 4. 細部の線（目・指・模様・髪の毛筋）は、面のあと
        t0 = len(segs)
        trace(minors)
        stages.append(("line", t0, len(segs)))
        # 5. 細かい所: 色が同じ範囲を一箇所ずつ塗り切る。
        t0 = len(segs)
        small = rest & ~taken
        if small.any():
            palette = self.A.astype(np.int32) // 32
            small_key = palette[..., 0] * 64 + palette[..., 1] * 8 + palette[..., 2]
            groups = [group for color in np.unique(small_key[small])
                      for group in clumps(small & (small_key == color), sr * 0.5)]
            run_zig("fill", groups, lambda n_: sr)
        stages.append(("detail", t0, len(segs)))

        # 筆で描かない小さな差は、一番近いストロークの画素の仲間にする（そのストロークの筆が通ったときに一緒に入れ替える）
        segmap = np.full((h, w), -1, np.int32)
        for si, sg in enumerate(segs):
            segmap[sg[1], sg[2]] = si
        left = self.diff_all & (segmap < 0)
        if left.any():
            if segs:
                from scipy.ndimage import distance_transform_edt
                _, (jy, jx) = distance_transform_edt(segmap < 0, return_indices=True)
                ly_, lx_ = np.nonzero(left)
                own = segmap[jy[ly_, lx_], jx[ly_, lx_]]
                for si in np.unique(own):
                    k_, ys_, xs_, pos_, L_, tps_, r_ = segs[si]
                    sel_ = own == si
                    segs[si] = (k_, np.concatenate([ys_, ly_[sel_]]), np.concatenate([xs_, lx_[sel_]]),
                                np.concatenate([pos_, np.zeros(int(sel_.sum()))]), L_, tps_, r_)
            else:
                run_zig("fill", clumps(left, sr * 2), lambda n_: sr)
        # 画素の出る時刻は、筆先の通り道で一番近い点を筆先が通る時刻にする。升や帯ごとにまとめて出すと、
        # 筆先から離れた所が先に出て、点や升を順に埋めるプリンターの動きに見えた。
        # 筆の太さは、ストロークの画素が全部その丸に入る大きさにする（筆の丸の外に 1 画素も出さない）
        from scipy.spatial import cKDTree
        for si, (k_, ys_, xs_, pos_, L_, tps_, r_) in enumerate(segs):
            if not len(ys_) or not tps_:
                continue
            tp = np.array(tps_, np.float64)
            n_ = max(2, int(np.ceil(max(L_, 1.0))) + 1)
            dp = np.linspace(tp[0, 0], tp[-1, 0], n_) if tp[-1, 0] > tp[0, 0] else np.array([tp[0, 0]])
            dy_ = np.interp(dp, tp[:, 0], tp[:, 1]) if len(dp) > 1 else tp[:1, 1]
            dx_ = np.interp(dp, tp[:, 0], tp[:, 2]) if len(dp) > 1 else tp[:1, 2]
            dist_, idx_ = cKDTree(np.stack([dy_, dx_], 1)).query(np.stack([ys_, xs_], 1).astype(np.float64))
            r_eff = max(float(r_) if r_ is not None else 0.0, float(np.max(dist_)) + 0.75)
            segs[si] = (k_, ys_, xs_, dp[idx_], L_, tps_, r_eff if (r_ is not None or k_ != "line") else -r_eff)
        # 時刻を割り当てる。ストロークは 1 本ずつ、間は描かずに移る
        speed = {"erase": ERASE_PX_PER_SEC, "fill": FILL_PX_PER_SEC, "line": LINE_PX_PER_SEC}
        sk = max(0.25, self._k)
        # ストロークの間はペンを上げて移る。上げている時間は実の秒で PEN_LIFT 以上にし、
        # 全体を縮めても 1 コマの中で 2 本のストロークが描かれないようにする
        draws, moves = [], []
        prev = None
        travel = 0.0
        for kind, ys, xs, pos, L, tps, r in segs:
            dist = 0.0 if prev is None else float(np.hypot(tps[0][1] - prev[0], tps[0][2] - prev[1]))
            travel += dist
            moves.append(0.0 if prev is None else max(PEN_LIFT, dist / (TRAVEL_PX_PER_SEC * sk)))
            # 太い筆は 1 往復で広く塗るので、太さに合わせて速く動かす（手数を減らす。細い筆の速さのままだと大きな面だけで 10 秒かかった）
            boost = min(1.5, max(1.0, (r or 0.0) / (8.0 * sk))) if kind == "fill" else 1.0   # 速すぎると 1 コマで筆の丸の外まで出た
            draws.append(max(0.02, L / (speed[kind] * sk * boost)))
            prev = (tps[-1][1], tps[-1][2])
        mv, dr = float(sum(moves)), float(sum(draws)) or 1.0
        self.natural = mv + dr   # 上限で縮める前の長さ（秒）
        # 長さは手数（ストロークの道のりとペンを上げる回数）で決まる。上限で縮めて筆を速めたり、
        # ストロークを飛ばしたりしない。前は 20 秒で縮め、描き進んでいる途中で筆が急に速くなった
        self.seconds = max(SECONDS, mv + dr)
        fd_ = (self.seconds - mv) / dr
        natural = self.seconds
        clock = 0.0
        spans = []
        for m_, d_ in zip(moves, draws):
            clock += m_
            spans.append((clock, clock + d_ * fd_))
            clock += d_ * fd_
        t = np.full((h, w), np.inf, np.float32)
        tips = []
        meta = []   # 筆先の点ごとの (半径, 種類)
        self.strokes = []
        for (kind, ys, xs, pos, L, tps, r), (c0, c1) in zip(segs, spans):
            a0, a1 = c0 / natural, c1 / natural
            t[ys, xs] = (a0 + (a1 - a0) * _ease(np.clip(pos / L, 0.0, 1.0))).astype(np.float32)
            # 長い直線で筆先の点が疎でも、入り抜きの緩急と画素が出る時刻をそろえる。
            path = np.asarray(tps, np.float64)
            sample = np.union1d(path[:, 0], np.linspace(0, path[-1, 0], 17))
            tx = np.interp(sample, path[:, 0], path[:, 2])
            ty = np.interp(sample, path[:, 0], path[:, 1])
            times = a0 + (a1 - a0) * _ease(sample / L)
            tips.extend(zip(times, tx, ty))
            meta.extend([(r, kind)] * len(sample))
            self.strokes.append((a0, a1, kind))
        o = sorted(range(len(tips)), key=lambda i: tips[i][0])
        self.tips = [tips[i] for i in o]
        self._meta = [meta[i] for i in o]
        self._ttimes = [tp[0] for tp in self.tips]
        self._stroke_starts = [start for start, _, _ in self.strokes]
        self.t = t
        self.stage = {}
        for name, s0, s1 in stages:
            if s1 > s0:
                self.stage[name] = (self.strokes[s0][0], self.strokes[s1 - 1][1])
        # 互換: 線の段の秒
        ls = self.stage.get("line")
        self.line_seconds = (ls[1] - ls[0]) * self.seconds if ls else 0.0
        self.travel = travel / self.scale   # 描かずに移った道のり（元の大きさの画素）
        self.path = (travel + sum(sg[4] for sg in segs)) / self.scale

    def empty(self) -> bool:
        return not self.diff_all.any()

    def frame(self, t: float) -> Image.Image:
        """時刻 t（0〜1）の途中の絵。t>=1 は次の絵そのもの"""
        if t >= 1.0:
            return Image.fromarray(self.A_full)
        shown = (self.t <= t)[self._ry][:, self._rx]
        return Image.fromarray(np.where(shown[..., None], self.A_full, self.B_full))

    def _at(self, t):
        import bisect
        i = bisect.bisect_right(self._ttimes, t) - 1
        return max(0, min(len(self.tips) - 1, i))

    def tip(self, t: float):
        """時刻 t の筆先の位置と太さ（元の絵の大きさの座標）。動いていないときは None。
        ストロークの途中は点の間を、ストロークの間は前の終わりと次の始まりの間を進む"""
        if not self.tips or t >= 1.0:
            return None
        i = self._at(t)
        t0, x0, y0 = self.tips[i]
        if i + 1 < len(self.tips) and t > t0:
            t1, x1, y1 = self.tips[i + 1]
            f = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            x, y = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
        else:
            x, y = x0, y0
        r, kind = self._meta[i]
        if r is not None and r < 0:   # 線の筆: 線の太さに合わせるが、ストロークの画素が全部入る大きさは下回らない
            need = -r
            wx = min(self.size[0] - 1, max(0, int(x)))
            wy = min(self.size[1] - 1, max(0, int(y)))
            r = max(need, min(12.0, max(3.0, float(self._line_width[wy, wx]) / 2.0)))
        elif r is None:
            wx = min(self.size[0] - 1, max(0, int(x)))
            wy = min(self.size[1] - 1, max(0, int(y)))
            r = min(12.0, max(3.0, float(self._line_width[wy, wx]) / 2.0))
        return x / self.scale, y / self.scale, r / self.scale

    def is_drawing(self, t: float) -> bool:
        """この時刻に筆先が紙に触れているか。"""
        from bisect import bisect_right

        index = bisect_right(self._stroke_starts, t) - 1
        return index >= 0 and t <= self.strokes[index][1]

    def tip_kind(self, t: float) -> str:
        """時刻 t に動いている道具（erase は消しゴム、それ以外は筆）"""
        if not self.tips:
            return "fill"
        return self._meta[self._at(t)][1]


def _walk(cells: set, seed):
    """線の升を、ペンが線に沿って前へ進む順にたどる。始まりは seed に近い線の端。
    升ごとに、隣の升のうち始まりから一番近い（まだ進んでいない）物へ進むので、線の幅の中を
    埋めてから前へ進む。深さ優先だと、太い線の片側だけを先へ伸ばしてから戻ってもう片側を描き、
    線が切れ切れの点々（ブツブツ）で出た"""
    import heapq
    from collections import deque as _dq
    nb = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]

    def bfs(src):
        d = {src: 0}
        q = _dq([src])
        while q:
            c = q.popleft()
            for dy, dx in nb:
                n = (c[0] + dy, c[1] + dx)
                if n in cells and n not in d:
                    d[n] = d[c] + 1
                    q.append(n)
        return d
    d0 = bfs(seed)
    # seed から一番遠い升（線の端）と seed の近い方の端から始める。真ん中から始めると、両側へ 2 回描くことになる
    far = max(d0, key=d0.get)
    df = bfs(far)
    end2 = max(df, key=df.get)
    start = end2 if d0.get(end2, 0) <= d0.get(far, 0) else far
    dist = bfs(start)
    for c in cells:   # つながっていない升（無いはず）は後に回す
        dist.setdefault(c, 10 ** 9)
    seen = {start}
    order = [start]
    heap = [(dist[c], c) for c in cells if c != start]
    heapq.heapify(heap)
    cur = start
    while len(order) < len(cells):
        cand = [(cur[0] + dy, cur[1] + dx) for dy, dx in nb]
        cand = [c for c in cand if c in cells and c not in seen]
        if cand:
            cur = min(cand, key=lambda c: (dist[c], c))
        else:
            while heap and heap[0][1] in seen:
                heapq.heappop(heap)
            if not heap:
                break
            cur = heapq.heappop(heap)[1]
        seen.add(cur)
        order.append(cur)
    return order


def _dfs(pix: set, seed):
    """線の画素を、ペンが通る順にたどる（深さ優先。枝は 1 本ずつ順に描く）"""
    order = []
    stack = [seed]
    seen = {seed}
    while stack:
        y, x = stack.pop()
        order.append((y, x))
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                q = (y + dy, x + dx)
                if q in pix and q not in seen:
                    seen.add(q)
                    stack.append(q)
    return order


def strokes(before: Image.Image | None, after: Image.Image, n: int = 18, work_side: int = 256) -> list[Image.Image]:
    """タイムラプスに残す筆の運び（n 枚、最後の 1 枚は次の絵そのもの）"""
    plan = Plan(before, after, work_side=work_side)
    plan.fill()
    if plan.empty():
        return [after.convert("RGB")]
    return [plan.frame(i / n) for i in range(1, n)] + [after.convert("RGB")]


class Player:
    """キャンバスの上で筆の運びを再生する。canvas は atelier/paint/canvas.py の Canvas。
    見せている途中に次の絵が届いたら、今の絵を描き切ってから最新の絵へ進む。
    keep=False は絵を先にレイヤーへ置いた場合で、見せ終えたら重ね絵を外す。True は途中の絵で、最後に重ね絵として残す"""

    SECONDS = SECONDS   # 線の無い移りの長さ（秒）。線のある移りは Plan.seconds（線の量で決まる）を使う
    MID_SECONDS = 1.0   # 前は途中の絵の移りをこの秒に縮めていた。今は縮めない（呼ぶ側の互換のために残す）
    TICK_MS = 33

    def __init__(self, canvas):
        from PySide6.QtCore import QObject, QTimer
        self.canvas = canvas
        self.timer = QTimer()
        self.timer.setInterval(self.TICK_MS)
        self.timer.timeout.connect(self._tick)
        self.queue: deque = deque(maxlen=1)   # 裏の糸で計算し終えた運び（新しい物だけを残す）
        self.plan: Plan | None = None
        self.keep = False
        self.final = None
        self._dur_done = False   # 運びの計算が終わったら、決まった長さ（仕上げの移動分を含む）を取り直したか
        self.t = 0.0
        self.seconds = self.SECONDS   # 今の移りの長さ（秒）。運びが決まったら Plan.seconds にする
        self._pending = None   # 見せている途中に届いた次の絵（描き切ってから続けて見せる）
        self.placing = False   # AI の結果を置いている間は True。置いたことでレイヤーが変わっても、今の筆を飛ばさない
        self.token = 0
        self.tip_item = None
        self.shown: Image.Image | None = None   # 重ね絵として見せたままの途中の絵（次の移りの出発点）

        class _Touch(QObject):   # 見せている途中にキャンバスを触ったら、すぐ最後の絵にする（邪魔しない）
            def eventFilter(s, obj, e):
                from PySide6.QtCore import QEvent
                if self.active() and e.type() in (QEvent.MouseButtonPress, QEvent.TabletPress, QEvent.Wheel, QEvent.KeyPress):
                    self.finish()
                return False
        self._touch = _Touch()
        canvas.installEventFilter(self._touch)
        canvas.viewport().installEventFilter(self._touch)
        if hasattr(canvas, "changed"):
            canvas.changed.connect(self._layers_changed)

    def _layers_changed(self):
        """置いた絵を見せている途中にレイヤーが変わった（消した・隠した・元に戻した）ら、すぐ見せ終える。
        重ね絵は置いたときの絵の写しなので、そのままだと消したレイヤーの絵が見せ終えるまで画面に残った"""
        if self.active() and not self.keep and not self.placing:
            self.finish()

    def active(self) -> bool:
        return self.timer.isActive()

    def visible(self) -> Image.Image | None:
        """次の移りの出発点になる絵（無ければ None）。見せている途中なら、飛ばさずに今描いている先の絵を返す"""
        if self.active():
            return self.final
        return self.shown

    def show(self, before: Image.Image | None, after: Image.Image, keep: bool = False, max_seconds: float | None = None):
        """前の絵から次の絵への筆の運びを見せる。keep=False は絵を先にレイヤーへ置いた場合で、見せ終えたら重ね絵を外す。
        keep=True は途中の絵で、最後に重ね絵として残す。max_seconds は前の互換のために受けるだけで、縮めない。
        見せている途中なら、今の移りを最後まで描き切ってから、続けてこの絵を見せる（筆を飛ばさない）"""
        if self.active():
            self._pending = (after, keep)   # 何枚も届いたら最新の 1 枚だけを残す（出発点は今描いている先の絵）
            return
        self._start(before, after, keep)

    def _start(self, before, after, keep):
        self.token += 1
        tok = self.token
        self.final = after
        self.keep = keep
        self.shown = None
        # 計算の間は前の絵を重ねておく（置いた絵がいきなり見えないように）
        self._overlay(before if before is not None else Image.new("RGB", after.size, "white"))

        def work():
            try:
                plan = Plan(before, after)
            except Exception:   # 見せ方の失敗で絵を出さないことはしない。最後の絵をそのまま出す
                plan = None
            # 前の移りの計算が遅れて後から届くと、入れ物（1 つだけ持つ）が新しい物を押し出して、
            # 新しい移りが始まらなかった。今の移りの物だけを入れる
            if tok == self.token:
                self.queue.append((tok, plan))
            if plan is not None:
                try:
                    plan.fill()
                except Exception:
                    plan.ready = True
        threading.Thread(target=work, daemon=True).start()
        self.t = -1.0
        self.timer.start()

    def _tick(self):
        if self.t < 0:
            if not self.queue:
                return
            tok, plan = self.queue.pop()
            if tok != self.token:
                return
            if plan is None or plan.empty():
                self._advance()
                return
            self.plan, self.t = plan, 0.0
            self._dur_done = False
            self.seconds = getattr(plan, "seconds", self.SECONDS)
        if self.plan is not None and self.plan.ready and not self._dur_done:
            # 塗りと仕上げの計算が終わって初めて、移りの長さが確定する（仕上げの移動距離で伸びる）
            self._dur_done = True
            self.seconds = getattr(self.plan, "seconds", self.seconds)
        self.t = min(1.0, self.t + self.TICK_MS / 1000.0 / self.seconds)
        if self.t >= 1.0:
            self._advance()
            return
        if not self._on_screen():
            return   # 窓が隠れている・最小化しているときは、時間だけ進めて絵は作らない（見えない絵の計算と変換を省く）
        self._overlay(self.plan.frame(self.t))
        self._tip(self.plan.tip(self.t), self.plan.tip_kind(self.t), drawing=self.plan.is_drawing(self.t))

    def _on_screen(self) -> bool:
        """キャンバスが画面に見えているか。見えないときに毎コマ絵全体を作って Qt の絵に替えると、
        33 ミリ秒ごとに約 10 ミリ秒の計算が裏で回り続けた。分からないときは見えているとする"""
        try:
            c = self.canvas
            if hasattr(c, "isVisible") and not c.isVisible():
                return False
            win = c.window() if hasattr(c, "window") else None
            if win is not None and hasattr(win, "isMinimized") and win.isMinimized():
                return False
            vp = c.viewport() if hasattr(c, "viewport") else None
            if vp is not None and hasattr(vp, "visibleRegion") and vp.visibleRegion().isEmpty():
                return False
        except Exception:   # noqa: BLE001  確かめられなければ今までどおり見せる
            return True
        return True

    def _advance(self):
        """今の絵を確定し、次の絵が届いていればそこへ続ける。"""
        done, pending = self.final, self._pending
        self.finish()
        if pending is not None:
            self._start(done, *pending)

    def finish(self):
        """今の移りを最後まで飛ばす。keep でなければ重ね絵を外し、置いてある絵（AI の絵そのもの）を見せる"""
        self._pending = None   # 飛ばすとき（キャンバスを触った・レイヤーを消した）は、続きも見せない
        if not self.timer.isActive() and self.final is None:
            return
        self.timer.stop()
        self.token += 1
        self.plan = None
        self._tip(None)
        if self.final is not None and self.keep:
            self._overlay(self.final)
            self.shown = self.final
        else:
            self.canvas.show_overlay(None)
            self.shown = None
        self.final = None

    def _overlay(self, im: Image.Image):
        from atelier.app.window.image_convert import qimage_from_pil
        self.canvas.show_overlay(qimage_from_pil(im))

    def _tip(self, pos, kind: str = "fill", drawing: bool = True):
        """筆先の範囲を絵の拡大率に合わせ、紙から離れている間は輪郭だけを表示する。"""
        from PySide6.QtGui import QBrush, QColor, QPen
        from PySide6.QtWidgets import QGraphicsEllipseItem
        if self.tip_item is None:
            if pos is None:
                return
            self.tip_item = QGraphicsEllipseItem()
            self.tip_item.setZValue(1e8 + 1)
            self.tip_item.setPen(QPen(QColor(30, 30, 30, 200)))
            self.tip_item.setBrush(QBrush(QColor(30, 30, 30, 150)))
            self.tip_item.setFlag(QGraphicsEllipseItem.ItemIgnoresTransformations, True)
            self.canvas.scene().addItem(self.tip_item)
        if pos is None:
            self.tip_item.setVisible(False)
            return
        x, y, r = pos
        if not drawing:
            color = QColor(0, 0, 0, 0)
        elif kind == "erase":
            color = QColor(255, 255, 255, 130)
        elif self.plan is not None:
            fw, fh = self.plan.full
            rgb = self.plan.A_full[min(fh - 1, max(0, round(y))), min(fw - 1, max(0, round(x)))]
            red, green, blue = map(int, rgb)
            color = QColor(red, green, blue, 110)
        else:
            color = QColor(30, 30, 30, 110)
        self.tip_item.setBrush(QBrush(color))
        w, h = self.canvas.size_px()
        fw, fh = self.final.size if self.final is not None else (w, h)
        z = self.canvas.transform().m11() if hasattr(self.canvas, "transform") else 1.0
        rx = max(1.0, r * (w / fw) * z)
        ry = max(1.0, r * (h / fh) * z)
        self.tip_item.setRect(-rx, -ry, 2 * rx, 2 * ry)
        self.tip_item.setPos(x * w / fw, y * h / fh)
        self.tip_item.setVisible(True)
