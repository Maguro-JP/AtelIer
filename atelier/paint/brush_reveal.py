"""AI の絵を、人が描くように筆で描き込んで見せる（通すのは、Pro モードで描いている回の工程の絵・途中の絵と、その回の結果。
AI モード・Select モード・加工・修正の結果は通さず、置いたらそのまま出す。決めるのは窓の _pro_drawing）。

前の絵（無ければ白）から次の絵へ移るとき、差のある所だけを、1 本の筆（消すときは 1 つの消しゴム）が
1 ストロークずつ順に動いて描き込む。決まりは 4 つ。
- 筆も消しゴムも 1 つだけ。同時に 2 か所が現れる・消えることはない。各画素は、筆の中心がそこを通った時刻に出る
- 動きは絵に沿わせる。線はつながった線に沿ってなぞり、面は塊の長い向き（主軸）に沿った何本かの太い筆で塗る
- 大きい物から先に、細部は後。順は（線の絵どうしの移りを除いて）消す → 外形の線 → 大きな面（多い色・大きい面・真ん中の主役から）→ 細部の線 → 細かい所
- 速さも間も一定にしない。入りと抜きはゆっくり、長い筆は速く、筆と筆の間は毎回少し違う間を置く
- 消すときは大きい消しゴムで、近い消し跡を塊にまとめ、塊ごとに往復でこする。塊は今の位置から近い順に回る。線の絵から線の絵へ移るときは、
  先に全部消さず、線 1 本ぶんの広さを消すたびに、すぐ近くの線を引く
前は、塗りが全部の塊で同時に真ん中から広がり（何百本の筆が同時に動く見え方）、はらいの斜線が塊の中に一斉に出、
仕上げと消す所が画面の上から 1 行ずつ走る（レーザープリンタのような機械の動き）見え方だった。

見せるのはキャンバスの上の重ね絵（overlay）と筆先の丸だけで、レイヤーの画素にも「元に戻す」の履歴にも触らない。
見せ終えたキャンバスは AI の絵と 1 画素も違わない。運びの計算は裏の糸で行い、再生は画面の糸のタイマーで追いかける。

画面に出す絵は、人が描くときと同じ筆（atelier/paint/brush.py の stamp。Canvas.draw_stroke が通る経路と同じ関数）で
1 筆ずつ描く。筆が作る濃さの型（点の連なり、縁の柔らかさ、間隔、筆圧での太さと濃さ、入り抜き）を、描き上がった絵を
筆が通った部分だけをキャンバスに表示するために使う。筆の質を上げれば、見せ方もそのまま良くなる。見せるためだけの型（計算の升を引き伸ばした
段々の型）で出すと、縁が 3〜4 画素の階段になり、カクカクして見えた。筆が通り終えた所に残った差は、その筆を
上げたときに埋める（Plan の時刻の表）。

Pro モードの工程の絵は、印の tool の画材（鉛筆・色鉛筆・細いペン・G ペン・筆など。TOOL_STYLES）で描き込む。
画材で替えるのは筆の名前・太さ・入り抜き・往復・筆先の形だけで、運び（どこをどの順に描くか、長さ）は同じにする。
"""
from __future__ import annotations

import threading
from collections import deque

import numpy as np
from PIL import Image, ImageChops, ImageFilter

WORK_SIDE = 384          # 筆の運びを計算する大きさ（長い辺）。見せるだけなので縮めて速くする
DIFF_MIN = 10            # これより小さい色の差は「変わっていない」とする（縮めたときの揺れ）
FAINT_MIN = 3            # 絵全体の差がどこも DIFF_MIN に届かない移り（光源の弱い傾き、仕上げの調子など）では、
                         # 一番大きい差の半分を「変わった」の境にする（一番大きい差がこの値に届かなければ変わっていない）。
                         # DIFF_MIN のままだと運びが空になり、筆のこまが 1 つも進まず、知らせも無いまま最後の絵になった（私の推測の値）
STROKE_MIN = 30          # これより小さい差は筆で描かず、一番近いストロークが通ったときに一緒に入れ替える。
                         # 工程の間の目に見えない揺れまで筆で描くと、絵全体を描き直しているように見えた
MIN_LINE_PX = 5          # これより小さい塊は線としてなぞらない（細かい所の段で、まとまりごとに描く）
BIG_AREA = 0.004         # 絵の面積に対するこの割合より大きい塊を「大きな面」にする
LINE_PX_PER_SEC = 600.0   # 線をなぞる速さ（計算の大きさの画素／秒）
FILL_PX_PER_SEC = 900.0   # 面を往復で塗る筆の速さ
ERASE_PX_PER_SEC = 1100.0  # 消しゴムでこする速さ
TRAVEL_PX_PER_SEC = 3000.0  # 描かずに次のストロークへ移る速さ
PEN_LIFT = 0.04           # ストロークの間にペンを上げている最短の秒（再生の 1 コマ 33 ミリ秒より長く）
SHORT_SLOW = 0.75         # 短い筆の速さの倍率の下限（短い筆はゆっくり置く）
LONG_FAST = 1.6           # 長い筆の速さの倍率の上限（長い筆は勢いで速く運ぶ）
SECONDS = 2.4             # 移りの長さの下限（秒）
ERASE_TILE = 8.0          # 線の絵どうしの移りで、1 度にこすって消す広さ（消しゴムの半径の倍。私の推測）
ERASER_R = 14.0           # 消しゴムの半径（計算の大きさ 384 のときの画素）。前は線の太さ（3〜12）で小さく、細かく走った
BRUSH_R_MAX = 24.0        # 大きな面を塗る筆の半径の上限。太い筆で手数を減らす（12 では背景が細い帯の往復になった）
SMALL_R = 7.0             # 細かい所を描く筆の半径


WHITE_LEAST = 225        # 白い物: RGB の一番小さい値がこれ以上の所を白とする（私の推測）
WHITE_AREA_MIN = 4       # 白い物: 計算の大きさでこれより小さい白い塊は筆を通さない（線の間の隙間。私の推測）


class ToolStyle:
    """Pro モードの工程の画材ごとの、筆の見せ方。運び（Plan の道筋）は変えず、筆の名前・太さ・入り抜き・往復・筆先の形だけを変える。
    base は穂先の質を借りる本物の筆（atelier/paint/brush.py の PRESETS の名前）。値はどれも私の推測。
    - width: 運びの半径に掛ける太さ（1 を大きく下回ると、筆が通り終えたときに残りが一度に出るので 0.85 より下げない）
    - low / power: 筆圧の入り抜き（ストロークの端の筆圧が low、真ん中が 1。low=1 で一定の太さ）
    - wobble / wobble_hz: 線を描くときに、進む向きと直角に細かく往復する幅（半径に対する割合）と回数（1 秒あたり）
    - tip: 筆先の丸の大きさ（半径に対する割合）。gray は筆先を鉛筆の芯の色にする"""

    def __init__(self, name, base, width=1.0, low=0.3, power=0.6, wobble=0.0, wobble_hz=0.0, tip=1.0, gray=False,
                 grain=None, flow=None, size_pressure=None):
        self.name, self.base, self.width, self.low, self.power = name, base, width, low, power
        self.wobble, self.wobble_hz, self.tip, self.gray = wobble, wobble_hz, tip, gray
        self.grain, self.flow, self.size_pressure = grain, flow, size_pressure

    def pressure(self, u: float) -> float:
        import math
        p = self.low + (1.0 - self.low) * math.sin(math.pi * min(1.0, max(0.0, u))) ** self.power
        return round(p * 20) / 20   # 点の作り置きが増えすぎないよう、0.05 刻み


# 印の tool（atelier/ai/draw_tools.py の BRUSHES の名前と、工程の画材の color_pencil・brush）→ 筆の見せ方
TOOL_STYLES = {
    "pencil": ToolStyle("鉛筆", "鉛筆", width=0.9, low=0.45, wobble=0.35, wobble_hz=14.0, tip=0.5, gray=True),   # 細かく往復
    "color_pencil": ToolStyle("色鉛筆", "鉛筆", width=1.0, low=0.45, wobble=0.25, wobble_hz=11.0, tip=0.6, grain=0.4, flow=0.8),
    "pen": ToolStyle("細いペン", "細いペン", width=0.85, low=0.3, power=0.7, tip=0.45),   # 丸ペン。筆圧で細い入り抜きと太い胴
    "gpen": ToolStyle("G ペン", "ペン", width=1.05, low=0.1, power=0.8, tip=0.6),   # 入り抜きのある太さ
    "brush": ToolStyle("筆", "筆", width=1.2, low=0.4, tip=1.0),   # 面を塗る
    "watercolor": ToolStyle("水彩の筆", "筆", width=1.2, low=0.4, tip=1.0, flow=0.35),
    # 足した画材。穂先の質はブラシの欄の同じ名前の筆から借りる（値は私の推測）
    "hard_pencil": ToolStyle("鉛筆（H）", "鉛筆（H）", width=0.85, low=0.6, wobble=0.25, wobble_hz=14.0, tip=0.45, gray=True),
    "charcoal": ToolStyle("木炭", "木炭", width=1.1, low=0.45, wobble=0.2, wobble_hz=9.0, tip=0.8, gray=True),
    "pastel": ToolStyle("パステル", "パステル", width=1.2, low=0.5, tip=1.0),
    "brush_pen": ToolStyle("筆ペン", "筆ペン", width=1.05, low=0.08, power=0.8, tip=0.6),
}


def _line_like(arr) -> bool:
    """線の絵（紙の白が大半で、中間の灰色が少なく、色が付いていない）か。atelier/ai/phase_tools.py の line_like と同じ物差し
    （見せ方の部品は描く側の部品に頼らないので、ここに写しを持つ）"""
    lum = arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114
    mid = float(((lum > 40) & (lum < 200)).mean())
    sat = float((arr.max(axis=2) - arr.min(axis=2)).mean())
    return mid <= 0.10 and sat <= 15.0


def _white_paint(A, B, before_is_paper: bool, opaque):
    """前の絵では紙だった所に、次の絵が白を塗った所（白い服・白い靴下・白目）。前の絵と同じ白なので差が無く、
    差だけで筆を通すと白い物だけ筆が通らず、いきなりそこにある絵になった。白は描く色で、紙（何も描いていない所）とは違う。
    白く塗った所とみるのは、色の付いた次の絵の中で、描いた物に囲まれた白（絵の縁につながる白は紙のまま）で、
    前の絵がそこを紙のままにしていた（前の絵が無いか、前の絵が線の絵）とき。色の絵から色の絵への移りでは、
    白い物はもう塗ってあるので、もう一度筆を通さない。透明な所（opaque が偽）には通さない"""
    from scipy import ndimage
    if not before_is_paper or _line_like(A):
        return np.zeros(A.shape[:2], bool)
    white = (A.min(axis=2) >= WHITE_LEAST) & (B.min(axis=2) >= WHITE_LEAST) & opaque
    lab, n = ndimage.label(white)
    if not n:
        return white
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    sizes = np.bincount(lab.ravel(), minlength=n + 1)
    keep = sizes >= WHITE_AREA_MIN
    keep[edge] = False   # 絵の縁につながる白は紙
    keep[0] = False
    return keep[lab]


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
            sy, sx = m + ulo * su * e1 + float(vv[first].mean()) * sv * e2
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
    for k in range(nl):
        if not has[k]:
            continue
        a, b = (lo[k], hi[k]) if k % 2 == 0 else (hi[k], lo[k])
        sel = lane == k
        vc = float(vv[sel].mean())
        p0 = m + a * su * e1 + vc * sv * e2
        if prev is not None:
            acc += float(np.hypot(*(p0 - prev)))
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


def _sweep(ys, xs, r, cur):
    """大きな面を、人が太い筆で塗るように何本かのストロークに分けて塗る。面の長い向き（主軸）に沿った
    幅 1.6r の帯に分け、帯の中でつながった区間を 1 本のストロークにする（途中に別の物がある所では筆を上げる）。
    帯はゆるく波打たせ、筆先もその波に沿わせる（定規で引いたような真っすぐな帯にしない）。
    順は、今の位置に近い端から始め、隣の帯の重なる区間へ折り返して進む。隣が無くなったら、残りのうち一番近い区間へ移る。
    前は輪に分けて升を深さ優先でたどり、飛ばした升が後から埋まって市松の穴あきに見えた。
    返すのは [(画素の添字, 画素ごとの道のりの位置, 全長, 筆先の点の表)] をストロークの順に並べた表"""
    pts = np.stack([ys, xs], 1).astype(np.float64)
    m = pts.mean(0)
    d = pts - m
    if len(pts) > 2:
        _, vec = np.linalg.eigh(d.T @ d / len(pts))
        e1 = vec[:, 1]
    else:
        e1 = np.array([0.0, 1.0])
    e2 = np.array([-e1[1], e1[0]])
    u, v = d @ e1, d @ e2
    lw = max(2.0, 1.6 * r)
    amp = min(0.2 * lw, 0.12 * (float(np.ptp(v)) + 1.0))
    lam, ph = 8.0 * lw, float(len(ys) % 7)

    def wave(uu):
        return amp * np.sin(2 * np.pi * uu / lam + ph)
    vw = v + wave(u)
    vmin = float(vw.min())
    lane = np.floor((vw - vmin) / lw).astype(np.int64)
    gap = max(3.0, 1.5 * r)
    runs = []   # [添字, 始まりの u, 終わりの u, 帯の番号, 帯の中心]
    for k in np.unique(lane):
        idx = np.nonzero(lane == k)[0]
        idx = idx[np.argsort(u[idx], kind="stable")]
        cuts = np.nonzero(np.diff(u[idx]) > gap)[0] + 1
        for part in np.split(idx, cuts):
            # 細い面や端の帯では、帯の実際の幅の中央に筆を寄せる。
            center = 0.5 * (float(vw[part].min()) + float(vw[part].max()))
            runs.append([part, float(u[part[0]]), float(u[part[-1]]), int(k), center])
    # 帯の端のかけら（数画素）は 1 本のストロークにせず、一番近い区間の筆で一緒に塗る
    tiny_px = max(4.0, 0.3 * lw * lw)
    big = [q for q in runs if len(q[0]) >= tiny_px] or [max(runs, key=lambda q: len(q[0]))]
    for q in runs:
        if any(q is b for b in big):
            continue
        cu, ck = float(u[q[0]].mean()), q[3]
        best = min(big, key=lambda b: np.hypot((b[3] - ck) * lw, cu - min(max(cu, b[1]), b[2])))
        best[0] = np.concatenate([best[0], q[0]])
    runs = big

    def point(uu, center):
        return m + uu * e1 + (center - wave(uu)) * e2
    ends = [(point(q[1], q[4]), point(q[2], q[4])) for q in runs]
    left = set(range(len(runs)))
    pos_now = np.array([float(cur[0]), float(cur[1])])
    last = None
    out = []
    while left:
        def near(i):
            return min(float(np.hypot(*(ends[i][0] - pos_now))), float(np.hypot(*(ends[i][1] - pos_now))))
        cand = []
        if last is not None:
            a0, a1, k0 = runs[last][1:4]
            cand = [i for i in left if abs(runs[i][3] - k0) == 1 and min(a1, runs[i][2]) - max(a0, runs[i][1]) > 0]
        i = min(cand or left, key=near)
        left.discard(i)
        idx, a, b, _k, center = runs[i]
        if np.hypot(*(ends[i][1] - pos_now)) < np.hypot(*(ends[i][0] - pos_now)):
            a, b = b, a
        n = max(1, int(abs(b - a) / max(2.0, r / 2)))
        us = np.linspace(a, b, n + 1)
        pp = np.stack([point(x, center) for x in us])
        cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pp, axis=0).T))])
        L = max(1.0, float(cum[-1]))
        uo = np.clip(u[idx], min(a, b), max(a, b))
        pos = np.interp(uo, us, cum) if b >= a else np.interp(uo, us[::-1], cum[::-1])
        out.append((idx, pos, L, [(float(cum[j]), float(pp[j, 0]), float(pp[j, 1])) for j in range(n + 1)]))
        pos_now = pp[-1]
        last = i
    return out


def _tiles(ys, xs, side: float) -> list:
    """消し跡 1 つを、side 画素の升で分ける（つながった線の網を 1 度に全部消さない）"""
    key = (ys // max(1.0, side)).astype(np.int64) * 100003 + (xs // max(1.0, side)).astype(np.int64)
    return [(ys[key == k], xs[key == k]) for k in np.unique(key)]


def _erase_beside(segs: list) -> list:
    """消す 1 こすりを、一番近い線を引く直前に置いた並び（segs の番号の表）。先に全部消すと、描く前に絵が無くなって見えた"""
    from scipy.spatial import cKDTree
    rubs = [i for i, g in enumerate(segs) if g[0] == "erase"]
    draws = [i for i, g in enumerate(segs) if g[0] != "erase" and len(g[1])]
    if not rubs or not draws:
        return list(range(len(segs)))
    tree = cKDTree(np.concatenate([np.stack([segs[i][1], segs[i][2]], 1) for i in draws]))
    who = np.repeat(draws, [len(segs[i][1]) for i in draws])
    before: dict = {}
    for i in rubs:
        far, k = tree.query(np.stack([segs[i][1], segs[i][2]], 1))
        before.setdefault(int(who[k[int(np.argmin(far))]]), []).append(i)
    return [n for i in range(len(segs)) if segs[i][0] != "erase" for n in [*before.get(i, []), i]]


def _chain(groups, start):
    """近くにある同じ色の小さなかけら（groups は (ys, xs) の表）を、1 本の筆の通り道でつなぐ。
    かけらごとに 1 回ずつ筆を置くと、点を打つように見えた。かけらの長い向きの両端を、近い順にたどる線にする。
    返すのは (ys, xs, 筆先の点の表 [(道のりの位置, y, x)], 全長)。画素の時刻は呼び手が筆先の通り道から求め直す"""
    cents = [(float(g[0].mean()), float(g[1].mean())) for g in groups]
    pts = []
    cy, cx = start
    for i in _greedy(cents, start):
        ys, xs = groups[i]
        a = np.stack([ys, xs], 1).astype(np.float64)
        m = a.mean(0)
        d = a - m
        if len(a) > 2:
            e1 = np.linalg.eigh(d.T @ d / len(a))[1][:, 1]
        else:
            e1 = np.array([0.0, 1.0])
        u = d @ e1
        ends = [m + float(u.min()) * e1, m + float(u.max()) * e1]
        if np.hypot(*(ends[1] - (cy, cx))) < np.hypot(*(ends[0] - (cy, cx))):
            ends.reverse()
        pts.extend(ends)
        cy, cx = ends[-1]
    pp = np.array(pts)
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pp, axis=0).T))]) if len(pp) > 1 else np.zeros(1)
    tips = [(float(cum[j]), float(pp[j, 0]), float(pp[j, 1])) for j in range(len(pp))]
    ys = np.concatenate([g[0] for g in groups])
    xs = np.concatenate([g[1] for g in groups])
    return ys, xs, tips, max(1.0, float(cum[-1]))


def _ease(u):
    """ストロークの中の進み（0〜1）を時刻へ写す。入りと抜きはゆっくり、真ん中は速い（人の筆の緩急）。
    単調に増えるので、筆先が通る順は変わらない"""
    u = np.clip(u, 0.0, 1.0)
    return u + 0.5 * np.sin(2 * np.pi * u) / (2 * np.pi)


class Plan:
    """前の絵から次の絵への筆の運び。frame(t) で途中の絵、tip(t) で筆先の位置を返す。
    strokes は 1 本ずつのストロークの表で、時刻の重なりは無い（筆は 1 本）"""

    def __init__(self, before: Image.Image | None, after: Image.Image, work_side: int = WORK_SIDE, *, group_colors=False):
        from scipy import ndimage
        a = after.convert("RGB")
        self.full = a.size
        self.group_colors = group_colors
        self.A_full = np.asarray(a, np.uint8)
        self.B_full = (np.full_like(self.A_full, 255) if before is None
                       else np.asarray(before.convert("RGB").resize(a.size, Image.LANCZOS) if before.size != a.size
                                       else before.convert("RGB"), np.uint8))
        alpha = np.asarray(after.getchannel("A"), np.uint8) if after.mode in ("RGBA", "LA") else None
        if alpha is not None:
            # 透明な所は何も描いていない所。次の絵として見えるのは前の絵なので、前の絵のまま残し、筆も通さない
            k_ = (alpha.astype(np.float32) / 255.0)[..., None]
            self.A_full = np.clip(self.A_full * k_ + self.B_full * (1.0 - k_) + 0.5, 0, 255).astype(np.uint8)
            a = Image.fromarray(self.A_full)
        s = min(1.0, work_side / max(a.size))
        self.scale = s
        w, h = max(1, round(a.width * s)), max(1, round(a.height * s))
        a = a.resize((w, h), Image.LANCZOS) if s < 1 else a
        b = Image.new("RGB", (w, h), "white") if before is None else before.convert("RGB").resize((w, h), Image.LANCZOS)
        self.size = (w, h)
        self.A = np.asarray(a, np.float32)
        self.B = np.asarray(b, np.float32)
        gray = a.convert("L")
        lum_a = np.asarray(gray, np.float32)
        lum_b = np.asarray(b.convert("L"), np.float32)
        sketch = ((lum_a > WHITE_LEAST).mean() > 0.65 and (lum_b > WHITE_LEAST).mean() > 0.65
                  and _line_like(self.A) and _line_like(self.B))
        absd = np.abs(self.A - self.B).max(axis=2)
        paper = None
        if sketch:
            # 線を描く間、紙の白さの違いだけで余白全部に筆を運ばない。
            paper_a, paper_b = (np.median(np.concatenate((p[0], p[-1], p[:, 0], p[:, -1])), axis=0)
                                for p in (self.A, self.B))
            if min(paper_a.min(), paper_b.min()) >= WHITE_LEAST and np.abs(paper_a - paper_b).max() > DIFF_MIN:
                paper = ((np.abs(self.A - paper_a).max(axis=2) <= DIFF_MIN / 2)
                         & (np.abs(self.B - paper_b).max(axis=2) <= DIFF_MIN / 2))
                absd[paper] = 0
        self._ry = np.minimum((np.arange(self.full[1]) * h) // self.full[1], h - 1)
        self._rx = np.minimum((np.arange(self.full[0]) * w) // self.full[0], w - 1)
        # 縮めた絵では拾えない細かい差も、その画素の入る計算の升に印を付けて同じ筆で描く
        fda = np.abs(self.A_full.astype(np.int16) - self.B_full.astype(np.int16)).max(axis=2)
        if paper is not None:
            still_paper = paper[self._ry][:, self._rx]
            for full, tone in ((self.A_full, paper_a), (self.B_full, paper_b)):
                for channel, value in enumerate(tone):
                    still_paper &= full[..., channel] >= value - DIFF_MIN / 2
                    still_paper &= full[..., channel] <= value + DIFF_MIN / 2
            fda[still_paper] = 0
        top = int(fda.max()) if fda.size else 0
        dmin = DIFF_MIN if top > DIFF_MIN or top < FAINT_MIN else max(FAINT_MIN - 1, top // 2)
        weak = absd > dmin
        weak = ndimage.binary_closing(weak, iterations=1) | weak
        diff = absd > STROKE_MIN
        diff = ndimage.binary_closing(diff, iterations=1) | diff
        fy, fx = np.nonzero(fda > dmin)
        cells_all = np.zeros((h, w), bool)
        cells_all[self._ry[fy], self._rx[fx]] = True
        fy, fx = np.nonzero(fda > STROKE_MIN)
        cells = np.zeros((h, w), bool)
        cells[self._ry[fy], self._rx[fx]] = True
        strong = diff | cells
        all_ = weak | cells_all | strong
        if dmin < DIFF_MIN:
            # 小さい差だけの移りは、散った画素を 1 つずつなぞらず、まとまった面として往復で塗る（薄い色を全体に掛ける塗り方）。
            # 散ったままだと細かいストロークが数千になり、仕上げの調子 1 つの見せ方に 30 秒かかった
            # 差をならして、薄く変わった広がりを面として拾う（丸めの揺れで 1 画素ずつ散った差は、ならすと境を下回る）
            spread = ndimage.uniform_filter(np.abs(self.A - self.B).max(axis=2), size=9) > max(1.0, top / 3)
            all_ = ndimage.binary_fill_holes(ndimage.binary_opening(spread, iterations=2))
            if not all_.any():   # 広がりが無い（小さな所だけが変わった）ときは、変わった所をそのまま描く
                all_ = weak | cells_all
        # 小さな差でも、筆で描く差から離れている所（そこだけ薄く変わった所）は、それ自体を筆で描く。
        # 一緒に入れ替える相手のストロークが無いと、最初か最後にいきなり出てしまう
        from scipy.ndimage import distance_transform_edt as _edt
        far = all_ & ((_edt(~strong) > 6) if strong.any() else True)
        # 白い物: 前の絵の紙の上に白を塗った所にも筆を通す（差が無くても描いている）。透明な所には通さない
        opaque = np.ones((h, w), bool)
        if alpha is not None:
            opaque = np.asarray(Image.fromarray(alpha).resize((w, h), Image.NEAREST)) > 0
        self.white = _white_paint(self.A, self.B, before is None or _line_like(self.B), opaque) & ~all_
        self.diff = strong | far | self.white          # 筆で描く差
        self.diff_all = all_ | self.white               # 見せ終えるまでに入れ替える差の全部
        self._k = work_side / WORK_SIDE if s < 1 else max(w, h) / WORK_SIDE   # 筆の大きさを絵の大きさに合わせる
        dark = np.asarray(ImageChops.subtract(gray.filter(ImageFilter.MaxFilter(5)), gray)) > 28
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
        brighter = self.diff & (lum_a - lum_b > 25)
        # 両方が線の絵（紙が大半で、色が無い）か。sketch の物差しは中間の灰色も 1 割までしか許さず、髪や布の線の込んだ線画と清書が
        # 入らない。消す順だけは、込んだ線の絵でも 1 本ずつにする
        self.line_art = all(float((lum > WHITE_LEAST).mean()) > 0.65 and float((p.max(axis=2) - p.min(axis=2)).mean()) <= 15.0
                            for lum, p in ((lum_a, self.A), (lum_b, self.B)))
        self._match_radius = max(4.0, 12.0 * self._k) if sketch else 4.0
        moved = np.zeros_like(brighter)
        if ridge_a.any() and ridge_b.any():
            near_new = distance_transform_edt(~ridge_a) <= self._match_radius
            moved = near_new & ndimage.binary_dilation(ridge_b, iterations=2)
        self._replaced = brighter & moved
        # 明るい別の色を重ねるのは色塗り。消すのは、紙や周りに残っている色が現れた所。
        # 明るさだけで選ぶと、塗り直す隣の色もまとめて消しゴムで描いてしまう。
        exposed = sketch & (chroma < 24) & ((self.B.max(axis=2) - self.B.min(axis=2)) < 24)
        soft_exposed = exposed
        unchanged = absd <= DIFF_MIN
        if (brighter & ~exposed).any() and unchanged.any():
            iy, ix = distance_transform_edt(~unchanged, return_distances=False, return_indices=True)
            color_diff = np.abs(self.A - self.A[iy, ix]).max(axis=2)
            exposed |= color_diff <= DIFF_MIN
            soft_exposed = exposed | (color_diff <= STROKE_MIN)
        erase = brighter & ~moved & exposed
        # 消し跡のすぐ縁の少しだけ明るくなった所（ぼけた縁）も、同じ消しゴムのストロークで消す
        erase |= self.diff & ~brighter & (lum_a > lum_b) & ~moved & soft_exposed & ndimage.binary_dilation(erase, iterations=3)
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
        self.pigments = {}

        def pigment(ys, xs):
            return tuple(map(int, np.median(self.A[ys, xs], axis=0).round()))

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
            marks = clumps(self.erase, er * 0.5)
            if self.line_art:   # 線の絵どうしの移りは、線 1 本ぶんずつ消して、すぐ近くの線を引く（_erase_beside）
                marks = [g for ys, xs in marks for g in _tiles(ys, xs, ERASE_TILE * er)]
            run_zig("erase", marks, lambda n_: er)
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
                # 外形の線の幅の中で内側に残った画素は、外形の線のまま 1 本でなぞる。切り離すと、線が縦に 2 つに割れ、
                # 外形が細い線で出てから後で太る見え方になった（線 1 本が何本もの短い筆に割れた）
                from scipy.ndimage import distance_transform_edt as _edt_o
                across = min(10.0, max(3.0, 2.0 * float(_edt_o(comp).max()) + 1.0))   # 線の幅（太い線ほど広く取る）
                inner = inner & (_edt_o(~outer) > across)
                il, k = ndimage.label(inner, ndimage.generate_binary_structure(2, 2))
                if k:   # 斜めの線の段々に残った数画素のかけらも、外形の線のまま（1 かけらごとに筆を出さない）
                    inner = inner & (np.bincount(il.ravel(), minlength=k + 1) >= 12)[il]
                if not inner.any():
                    continue
                il, k = ndimage.label(inner, ndimage.generate_binary_structure(2, 2))
                lab[inner] = il[inner] + nxt - 1
                nxt += k
            n = nxt - 1
        comps, nlab = [], None
        if n:
            from scipy.ndimage import distance_transform_edt
            dl, (iy, ix) = distance_transform_edt(~self.line, return_indices=True)
            near = rest & ((dl <= 2) | (self._replaced & (dl <= self._match_radius + 2)))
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
        # 画素の数が多くても、差し渡しの短い濃い塊（塗った瞳など）は形を取る線ではない。細部に回す。
        # 前は塗った瞳が外形の線として最初に出た
        def long_enough(c_):
            return len(c_[0]) >= major_px and max(np.ptp(c_[0]), np.ptp(c_[1])) >= major_px / 2
        majors = [i for i, c_ in enumerate(comps) if long_enough(c_)]
        minors = [i for i, c_ in enumerate(comps) if len(c_[0]) and not long_enough(c_)]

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
        from atelier.ai.morphology import banded
        flat = np.asarray(banded(banded(a, ImageFilter.ModeFilter(7)), ImageFilter.MedianFilter(5)), np.int32)
        # 周りと違う色で塗られた細い部分を、平滑化で消えた縁のにじみと区別する。
        high = ndimage.maximum_filter(self.A, size=(2, 2, 1))
        low = ndimage.minimum_filter(self.A, size=(2, 2, 1))
        solid = ndimage.maximum_filter((high - low).max(axis=2) <= DIFF_MIN, size=2, origin=-1)
        accent = solid & (np.abs(self.A - flat).max(axis=2) > STROKE_MIN)
        q = flat // 32
        key = q[..., 0] * 64 + q[..., 1] * 8 + q[..., 2]
        palette = self.A.astype(np.int32) // 32
        small_key = palette[..., 0] * 64 + palette[..., 1] * 8 + palette[..., 2]
        key[accent] = small_key[accent]
        big = []   # (色の番号, ys, xs)
        big_px = BIG_AREA * w * h
        free = rest & ~taken
        # 主役の重み: 絵の真ん中ほど大きい（人物は真ん中に置かれることが多い）
        gy, gx = np.mgrid[0:h, 0:w]
        main = np.exp(-(((gx - w / 2) / (0.35 * w)) ** 2 + ((gy - h / 2) / (0.4 * h)) ** 2))
        for v in np.unique(key[free]):
            lb, nn = ndimage.label(free & (key == v))
            if not nn:
                continue
            area = np.bincount(lb.ravel())[1:]
            for i in np.nonzero(area >= big_px)[0]:
                ys, xs = np.nonzero(lb == i + 1)
                big.append((int(v), ys, xs))
                taken[ys, xs] = True
        t0 = len(segs)
        # 塗る順は、多い色から（同じ色の面は続けて塗る。人は色を筆に取ったら、その色の所を塗り切る）。
        # 色の中では大きい面から。どちらも主役（真ん中）に近いほど先にする。
        # 前は一番大きい面のあとを近い順に回り、小さな面が大きな面より先に塗られた
        def weight(ys_, xs_):
            return len(ys_) * (0.5 + float(main[ys_, xs_].mean()))
        by_color = {}
        for v, ys, xs in big:
            by_color.setdefault(v, []).append((ys, xs))
        for v in sorted(by_color, key=lambda c_: -sum(weight(*g) for g in by_color[c_])):
            for ys, xs in sorted(by_color[v], key=lambda g: -weight(*g)):
                r_ = min(br_max, max(sr, np.sqrt(len(ys)) / 4))
                color = pigment(ys, xs) if self.group_colors else None
                for idx, pos, L, tps in _sweep(ys, xs, r_, cur):
                    if color is not None:
                        self.pigments[len(segs)] = color
                    segs.append(("fill", ys[idx], xs[idx], pos, L, tps, r_))
                    cur[0], cur[1] = tps[-1][1], tps[-1][2]
        stages.append(("fill", t0, len(segs)))
        # 4. 細部の線（目・指・模様・髪の毛筋）は、面のあと
        t0 = len(segs)
        trace(minors)
        stages.append(("line", t0, len(segs)))
        # 5. 細かい所: 色が同じ範囲を一箇所ずつ塗り切る。
        t0 = len(segs)
        small = rest & ~taken
        if small.any() and segs:
            # もう筆が通る所のすぐ縁に残った薄い差（線や面の縁のにじみ）は、細かい所として別の筆で描かない。
            # 下の「一番近いストロークの仲間にする」に回す。前は縁の数画素ごとに筆が出て、色の絵 1 枚で
            # 200 本を超える 0.02 秒の筆が絵の上を跳び回り、見せる時間の半分が目に見えない直しだった
            from scipy.ndimage import distance_transform_edt as _edt_s
            done = np.zeros((h, w), bool)
            for sg in segs:
                done[sg[1], sg[2]] = True
            small = small & ((_edt_s(~done) > 2.5) | accent)
        if small.any():
            # 同じ色の小さなかけらは、近い物どうしを 1 本の筆でつないで塗る（かけらごとに筆を置くと点を打つように見えた）。
            # 広い塊は今までどおり往復で塗り切る
            reach = max(12.0, 8.0 * sr)
            for color in np.unique(small_key[small]):
                part = small & (small_key == color)
                pieces = clumps(part, 0)
                big_p = [g for g in pieces if len(g[0]) > 4.0 * sr * sr]
                tiny = [g for g in pieces if len(g[0]) <= 4.0 * sr * sr]
                for ys, xs in sorted(big_p, key=lambda group: -weight(*group)):
                    if self.group_colors:
                        self.pigments[len(segs)] = pigment(ys, xs)
                    add_zig("fill", ys, xs, sr)
                if not tiny:
                    continue
                lab_t = np.zeros((h, w), np.int32)
                for k_, (ys, xs) in enumerate(tiny, 1):
                    lab_t[ys, xs] = k_
                for cy_, cx_ in clumps(lab_t > 0, reach / 2):
                    ids = np.unique(lab_t[cy_, cx_])
                    members = [tiny[k_ - 1] for k_ in ids if k_ > 0]
                    ys, xs, tps, L = _chain(members, tuple(cur))
                    if self.group_colors:
                        self.pigments[len(segs)] = pigment(ys, xs)
                    segs.append(("fill", ys, xs, np.zeros(len(ys)), L, tps, sr))
                    cur[0], cur[1] = tps[-1][1], tps[-1][2]
        stages.append(("detail", t0, len(segs)))

        where = list(range(len(segs)))   # 並べ替えたあとの並び（元の番号）
        if self.line_art:
            where = _erase_beside(segs)
            segs = [segs[i] for i in where]
            self.pigments = {where.index(i): c for i, c in self.pigments.items()}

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
            # 端の塗りや消し跡では、帯の中心が紙の外へ出ることがある。
            # 紙に収めた道のりから、筆の速さと画素を出す時刻を求め直す。
            y, x = tp[:, 1], tp[:, 2]
            if ((y < 0) | (y > h - 1) | (x < 0) | (x > w - 1)).any():
                np.clip(y, 0, h - 1, out=y)
                np.clip(x, 0, w - 1, out=x)
                tp[0, 0] = 0
                tp[1:, 0] = np.cumsum(np.hypot(np.diff(y), np.diff(x)))
                L_ = max(1.0, float(tp[-1, 0]))
            n_ = max(2, int(np.ceil(max(L_, 1.0))) + 1)
            dp = np.linspace(tp[0, 0], tp[-1, 0], n_) if tp[-1, 0] > tp[0, 0] else np.array([tp[0, 0]])
            dy_ = np.interp(dp, tp[:, 0], tp[:, 1]) if len(dp) > 1 else tp[:1, 1]
            dx_ = np.interp(dp, tp[:, 0], tp[:, 2]) if len(dp) > 1 else tp[:1, 2]
            dist_, idx_ = cKDTree(np.stack([dy_, dx_], 1)).query(np.stack([ys_, xs_], 1).astype(np.float64))
            r_eff = max(float(r_) if r_ is not None else 0.0, float(np.max(dist_)) + 0.75)
            segs[si] = (k_, ys_, xs_, dp[idx_], L_, tp, r_eff if (r_ is not None or k_ != "line") else -r_eff)
        # 時刻を割り当てる。ストロークは 1 本ずつ、間は描かずに移る
        speed = {"erase": ERASE_PX_PER_SEC, "fill": FILL_PX_PER_SEC, "line": LINE_PX_PER_SEC}
        sk = max(0.25, self._k)
        # ストロークの間はペンを上げて移る。上げている時間は実の秒で PEN_LIFT 以上にし、
        # 全体を縮めても 1 コマの中で 2 本のストロークが描かれないようにする
        draws, moves = [], []
        prev = None
        prev_kind, prev_draw = None, 0.0
        travel = 0.0
        # 人の手は等速でも等間隔でもない。長い筆は速く、短い筆はゆっくり運び、筆と筆の間は毎回少し違う間を置く。
        # 揺らぎは絵の大きさと手数から決める（同じ絵は毎回同じ運びになる。試験と見直しで再現できる）
        rng = np.random.default_rng(len(segs) * 7919 + w * 31 + h)
        for kind, ys, xs, pos, L, tps, r in segs:
            dist = 0.0 if prev is None else float(np.hypot(tps[0][1] - prev[0], tps[0][2] - prev[1]))
            travel += dist
            # 間: 移る時間に、ひと呼吸（0〜0.06 秒）、長い筆のあとの息継ぎ、道具を持ち替えるときの間を足す（その場で消しては引く
            # 線の絵の移りには、持ち替えの間を置かない。1 本ごとに足すと、まとめて消していたときより長くなる）
            rest_s = float(rng.uniform(0.0, 0.06)) + min(0.10, 0.08 * prev_draw) + (0.10 if prev_kind not in (None, kind) and not (self.line_art and "erase" in (prev_kind, kind)) else 0.0)
            moves.append(0.0 if prev is None else max(PEN_LIFT, dist / (TRAVEL_PX_PER_SEC * sk)) + rest_s)
            # 太い筆は 1 往復で広く塗るので、太さに合わせて速く動かす（手数を減らす。細い筆の速さのままだと大きな面だけで 10 秒かかった）
            boost = min(1.5, max(1.0, (r or 0.0) / (8.0 * sk))) if kind == "fill" else 1.0   # 速すぎると 1 コマで筆の丸の外まで出た
            swing = min(LONG_FAST, max(SHORT_SLOW, (L / (60.0 * sk)) ** 0.3)) * float(rng.uniform(0.9, 1.1))
            prev_draw = max(0.02, L / (speed[kind] * sk * boost * swing))
            draws.append(prev_draw)
            prev = (tps[-1][1], tps[-1][2])
            prev_kind = kind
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
        lift = np.full((h, w), np.inf, np.float32)   # その画素を描く筆を上げる時刻（再生で、筆の跡に残った差を埋める時刻）
        tips = []
        meta = []   # 筆先の点ごとの (半径, 種類)
        self.strokes = []
        for (kind, ys, xs, pos, L, tps, r), (c0, c1) in zip(segs, spans):
            a0, a1 = c0 / natural, c1 / natural
            t[ys, xs] = (a0 + (a1 - a0) * _ease(np.clip(pos / L, 0.0, 1.0))).astype(np.float32)
            lift[ys, xs] = a1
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
        self.lift = lift
        self.stage = {}
        for name, s0, s1 in stages:
            mine = [self.strokes[n] for n, i in enumerate(where) if s0 <= i < s1]
            if mine:
                self.stage[name] = (mine[0][0], mine[-1][1])
        # 互換: 線の段の秒
        ls = self.stage.get("line")
        self.line_seconds = (ls[1] - ls[0]) * self.seconds if ls else 0.0
        self.travel = travel / self.scale   # 描かずに移った道のり（元の大きさの画素）
        self.path = (travel + sum(sg[4] for sg in segs)) / self.scale

    def empty(self) -> bool:
        return not self.diff_all.any()

    def prepare_play(self):
        """再生（Player）が使う物を作る。重いので裏の糸で 1 度だけ呼ぶ。
        A32・B32 は次の絵と前の絵（画面の絵と同じ並びの 4 バイト）。order は筆で描く画素を出る時刻の順に並べた番号で、
        筆を上げたときに、その筆までの画素をまとめて埋めるのに使う（毎コマ絵全体を調べない）"""
        if getattr(self, "order", None) is not None:
            return
        h, w = self.A_full.shape[:2]

        def bgrx(a):
            out = np.empty((h, w, 4), np.uint8)
            out[..., 0], out[..., 1], out[..., 2], out[..., 3] = a[..., 2], a[..., 1], a[..., 0], 255
            return out
        self.A32, self.B32 = bgrx(self.A_full), bgrx(self.B_full)
        self.pixel_lift = self._lift_full()
        tf = self.pixel_lift.ravel()
        idx = np.nonzero(np.isfinite(tf))[0]
        o = np.argsort(tf[idx], kind="stable")
        self.order = idx[o]
        self.order_times = tf[idx][o]

    def _lift_full(self):
        """筆を上げる時刻の表を、絵の大きさへ引き伸ばす。筆ごとの境が升の段々（3〜4 画素の階段）にならないよう、
        なめらかに引き伸ばした値に一番近い、まわりの升の時刻を取る（2 つの筆の境が斜めのなめらかな線になる）。
        差のある升の中の画素は、必ずその升か隣の升の筆で埋める（見せ終わりまで残さない）"""
        own = self.lift[self._ry][:, self._rx]
        hh, ww = self.lift.shape
        H, W = own.shape
        if (H, W) == (hh, ww):
            return own
        far = 4.0   # 変わらない升の印（時刻は 0〜1 なので、どの筆よりも後）
        src = np.where(np.isfinite(self.lift), self.lift, far).astype(np.float32)
        soft = np.asarray(Image.fromarray(src, "F").resize((W, H), Image.BILINEAR), np.float32)
        fy = (np.arange(H) + 0.5) * hh / H - 0.5
        fx = (np.arange(W) + 0.5) * ww / W - 0.5
        y0 = np.clip(np.floor(fy).astype(np.int64), 0, hh - 1); y1 = np.clip(y0 + 1, 0, hh - 1)
        x0 = np.clip(np.floor(fx).astype(np.int64), 0, ww - 1); x1 = np.clip(x0 + 1, 0, ww - 1)
        best = src[y0][:, x0]
        err = np.abs(best - soft)
        for ya, xa in ((y0, x1), (y1, x0), (y1, x1)):
            cand = src[ya][:, xa]
            e = np.abs(cand - soft)
            better = e < err
            best = np.where(better, cand, best)
            err = np.where(better, e, err)
        best = np.where((best >= far) & np.isfinite(own), own, best)
        return np.where(best >= far, np.inf, best).astype(np.float32)

    def stroke_at(self, t: float) -> int:
        """時刻 t に筆が紙に触れているストロークの番号（触れていなければ -1）"""
        from bisect import bisect_right
        i = bisect_right(self._stroke_starts, t) - 1
        return i if i >= 0 and t <= self.strokes[i][1] else -1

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


def _upper_end(a, b):
    """2 つの端（y, x）のうち、筆を入れる側。縦に伸びる線は上の端、横に寝た線（縦の差が横の差の半分より小さい）は左の端"""
    dy, dx = abs(a[0] - b[0]), abs(a[1] - b[1])
    if dy * 2 < dx:
        return a if (a[1], a[0]) <= (b[1], b[0]) else b
    return a if (a[0], a[1]) <= (b[0], b[1]) else b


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
    # 線の 2 つの端のうち、上の端から始める（横に寝た線は左の端から）。人は線を上から下へ、左から右へ引く。
    # 前は今の筆の位置に近い端から始めたので、下から上へ引く線が多く、人の描き方に見えなかった
    start = _upper_end(far, end2)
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


def strokes(before: Image.Image | None, after: Image.Image, n: int = 18, work_side: int = 256) -> list[Image.Image]:
    """タイムラプスに残す筆の運び（n 枚、最後の 1 枚は次の絵そのもの）"""
    plan = Plan(before, after, work_side=work_side)
    plan.fill()
    if plan.empty():
        return [after.convert("RGB")]
    return [plan.frame(i / n) for i in range(1, n)] + [after.convert("RGB")]


class Player:
    """キャンバスの上で筆の運びを再生する。canvas は atelier/paint/canvas.py の Canvas。
    見せている途中に次の絵が届いたら、今の絵を描き切ってから、届いた順に 1 枚ずつ見せる（待ち行列）。
    描く側（裏の糸）は見せ終わりを待たない。待ちが 2 枚以上たまったら、筆を速めて追い付く。
    keep=False は絵を先にレイヤーへ置いた場合で、見せ終えたら重ね絵を外す。True は途中の絵で、最後に重ね絵として残す"""

    SECONDS = SECONDS   # 線の無い移りの長さ（秒）。線のある移りは Plan.seconds（線の量で決まる）を使う
    MID_SECONDS = 1.0   # 前は途中の絵の移りをこの秒に縮めていた。今は縮めない（呼ぶ側の互換のために残す）
    TICK_MS = 16         # 再生の間隔。33 では速い筆の先が 1 コマで絵の長い辺の 3 割を跳び、カクカクして見えた
    PHASE_RATE = 0.72    # キャンバスに置く工程の筆運び
    CATCH_UP_MAX = 8.0   # 待ちがたまったときに筆を速める倍率の上限
    MAX_LAG = 0.25       # 1 コマで進める実の秒の上限。画面が長く止まったあと、筆が絵の半分を一気に跳ばないように
    SUB_STEP = 0.004     # 1 コマの中で筆の道筋を刻む秒。コマが遅れても、道筋を飛ばさずに点を並べる
    _detail_stroke, _detail_down = 0, False   # 今のストロークの番号と、筆が紙に付いているか（_detail）
    SLIDE_APART = 4.0    # 画素を置かずにこれより長く（絵の画素）滑らせたら、細かい所の判定では別のストロークとみる（私の推測）
    DAB_LEAD = 0.04     # 穂先の縁は、その画素を通る時刻の少し手前から描ける
    BRUSH = {"line": "ペン", "fill": "筆", "erase": "消しゴム"}   # 動きの種類ごとに使う本物の筆（工程の画材の無い移り）
    STYLES = TOOL_STYLES   # 工程の画材（Pro モードの工程の絵の印の tool）ごとの筆の見せ方

    def __init__(self, canvas):
        from PySide6.QtCore import QObject, Qt, QTimer
        self.canvas = canvas
        self.timer = QTimer(canvas if isinstance(canvas, QObject) else None)
        # Plus の塗り（plus_reveal.ColorReplay）は 1 コマに筆の 1 区切りなので、コマの間の揃い方がそのまま筆の速さの揃い方になる。
        # 既定の CoarseTimer は Windows では普通の Windows のタイマーで、16 ミリ秒のコマが揃わない（Qt の文書）
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(self.TICK_MS)
        self.timer.timeout.connect(self._tick)
        self.queue: deque = deque(maxlen=1)   # 裏の糸で計算し終えた運び（新しい物だけを残す）
        self.plan: Plan | None = None
        self.keep = False
        self.final = None
        self._dur_done = False   # 運びの計算が終わったら、決まった長さ（仕上げの移動分を含む）を取り直したか
        self.t = 0.0
        self.seconds = self.SECONDS   # 今の移りの長さ（秒）。運びが決まったら Plan.seconds にする
        self._pending: deque = deque()   # 見せている途中に届いた次の絵（描き切ってから、届いた順に続けて見せる）
        self.rate = 1.0        # 今の筆の速さの倍率（待ちがたまると上がり、追い付くと 1 に戻る）
        self._last = None      # 前のコマの実の時刻（time.monotonic）
        self._art = None       # 今の移りの画面の絵と筆の跡（_begin_art で作る）
        self.placing = False   # AI の結果を置いている間は True。置いたことでレイヤーが変わっても、今の筆を飛ばさない
        self.token = 0
        self.tip_item = None
        self._tip_drawn = None   # 前に出した筆先の丸（場面の x, y と画面の半径 rx, ry）。動いたら前と今の所を描き直す
        self._tip_recent = []    # 最後に描き直しを頼んだ筆先の丸の所（場面の座標）。スクロールしたらもう一度頼む
        self.shown: Image.Image | None = None   # 重ね絵として見せたままの途中の絵（次の移りの出発点）
        self.on_fail = None    # 運びを作れなかったときに理由を 1 行で受け取る口（窓が知らせに出す）。前は黙って最後の絵にしていた
        self.failed = ""       # 最後に運びを作れなかった理由（作れたら空）
        self.tool = None       # 今の移りの画材（印の tool）。None は画材の分からない移り（画材の印の無い途中の絵、工程の絵の届いていない回の描き終わり）
        self._start_tool = None   # 次に始める移りの画材（_start の引数を変えずに渡す）
        # 移りを描き終えた（飛ばして最後の絵にしたときも）ことを受け取る口。on_drawn(最後の絵, 印) で呼ぶ。
        # 印（mark）を付けて show した移りだけを知らせる。窓は、筆がその工程を描き終えたあとの絵を進みのポップアップに出すのに使う
        # （描いている途中に出来上がった工程の絵を隅に先に見せない）
        self.on_drawn = None
        self.mark = None
        self._start_mark = None
        self._start_replay = None
        self._start_paint_into = self._paint_into = None
        self._replay = None
        self._tool_brushes: dict = {}

        class _Touch(QObject):   # 見せている途中にキャンバスを触ったら、すぐ最後の絵にする（邪魔しない）
            def eventFilter(s, obj, e):
                from PySide6.QtCore import QEvent
                if e.type() in (QEvent.MouseButtonPress, QEvent.TabletPress, QEvent.Wheel, QEvent.KeyPress) and self.active() and self._paint_into is None and self._skip_on_input:
                    self.finish()
                return False
        self._skip_on_input = True
        self._touch = _Touch()
        canvas.installEventFilter(self._touch)
        canvas.viewport().installEventFilter(self._touch)
        if hasattr(canvas, "changed"):
            canvas.changed.connect(self._layers_changed)
        if hasattr(canvas, "document_reset"):
            canvas.document_reset.connect(self._document_reset)

    def _document_reset(self):
        if self.placing:
            return
        self._pending.clear()
        self.keep = False
        self.finish()
        if self.shown is not None:
            self.shown = None

    def _layers_changed(self):
        """置いた絵を見せている途中にレイヤーが変わった（消した・隠した・元に戻した）ら、すぐ見せ終える。
        重ね絵は置いたときの絵の写しなので、そのままだと消したレイヤーの絵が見せ終えるまで画面に残った"""
        if self.active() and not self.keep and not self.placing:
            valid = getattr(self, "_mandatory_pro_ownership", None)
            if valid is None:
                valid = getattr(self._replay, "plus_owned", None)   # Plus の工程（results_and_progress の owned）
            if valid is not None and valid():
                return  # selection or refresh did not edit the drawing state
            self.finish()

    def active(self) -> bool:
        from shiboken6 import isValid
        return isValid(self.timer) and self.timer.isActive()

    def visible(self) -> Image.Image | None:
        """次の移りの出発点になる絵（無ければ None）。見せている途中なら、飛ばさずに今描いている先の絵を返す"""
        if self.active():
            return self._pending[-1][0] if self._pending else self.final
        return self.shown

    def show(self, before: Image.Image | None, after: Image.Image, keep: bool = False, max_seconds: float | None = None,
             tool: str | None = None, mark=None, *, ordered: bool = False, replay=None, paint_into=None,
             skip_on_input: bool = True):
        """前の絵から次の絵への筆の運びを見せる。keep=False は絵を先にレイヤーへ置いた場合で、見せ終えたら重ね絵を外す。
        keep=True は途中の絵で、最後に重ね絵として残す。max_seconds は前の互換のために受けるだけで、縮めない。
        tool は Pro モードの工程の画材（印の tool）で、筆の名前・太さ・入り抜き・往復・筆先の形を画材に合わせる（運びは同じ）。
        見せている途中なら、今の移りを最後まで描き切ってから、続けてこの絵を見せる（筆を飛ばさない）。
        mark を付けると、この移りを描き終えたときに on_drawn(after, mark) を呼ぶ"""
        if self.active():
            if self.keep and not keep and not self._pending and not ordered:
                # 途中の絵（拡散の途中のノイズの多い絵）の運びは、ノイズの量で何十秒にも延びる。描き切るまで待つと、
                # 描き上がった工程の絵がその後ろに溜まり、画面の筆が今描いている工程から大きく遅れた。
                # 途中の絵の運びはそこで打ち切り、描き上がった絵の運びを先に見せる。
                # 画材と印も渡す（渡さないと、打ち切って始めた工程の絵だけ既定の筆になり、縮小図にも出なかった）
                self._skip_on_input = skip_on_input
                self._start_tool, self._start_mark, self._start_replay, self._start_paint_into = tool, mark, replay, paint_into
                self._start(self.final, after, keep)
                return
            # 届いた順に全部並べる（出発点は 1 つ前の絵）。前は最新の 1 枚だけを残し、
            # 見せている間に進んだ工程の絵が飛ばされた
            self._pending.append((after, keep, tool, mark, replay, paint_into, skip_on_input))
            return
        self._skip_on_input = skip_on_input
        self._start_tool, self._start_mark, self._start_replay, self._start_paint_into = tool, mark, replay, paint_into
        self._start(before, after, keep)

    def style(self) -> ToolStyle | None:
        """今の移りの画材の筆の見せ方（工程の画材の無い移りと、知らない画材は None で、今までの筆）"""
        return self.STYLES.get(self.tool) if self.tool else None

    def _start(self, before, after, keep):
        self.token += 1
        tok = self.token
        self.tool, self._start_tool = self._start_tool, None
        self.mark, self._start_mark = self._start_mark, None
        self._replay, self._start_replay = self._start_replay, None
        self._paint_into, self._start_paint_into = self._start_paint_into, None
        # 移りごとに別の入れ物を持たせる。古い糸が遅れても、新しい計算結果を押し出さない。
        self.queue = ready = deque(maxlen=1)
        self.final = after
        self.keep = keep
        if self._paint_into is not None:
            self.rate = self.PHASE_RATE
        self.shown = None
        self.plan, self._art = None, None
        self._tip(None)
        if self._replay is not None:
            self.failed = ""
            self._pace_budget, self._pace_last, self._pace_from, self._pace_lift = 0.0, None, None, None
            self._pace_lift_due, self._pace_up, self._pace_air = False, True, 0.0
            self.timer.start()
            return
        # 途中の絵はキャンバスに重ねない（覗く窓は外した）。レイヤーに描き込むときは今見えている絵から始める
        if self._paint_into is not None:
            from atelier.app.window.image_convert import qimage_to_pil
            before = qimage_to_pil(self.canvas.flatten())

        group_colors = self._paint_into is not None

        def work():
            why = ""
            try:
                plan = Plan(before, after, group_colors=True) if group_colors else Plan(before, after)
            except Exception as e:   # 見せ方の失敗で絵を出さないことはしない。最後の絵をそのまま出し、理由は知らせる
                plan, why = None, f"{type(e).__name__}: {e}"
            # 前の移りの計算が遅れて後から届くと、入れ物（1 つだけ持つ）が新しい物を押し出して、
            # 新しい移りが始まらなかった。今の移りの物だけを入れる
            if plan is not None:
                try:
                    plan.fill()
                    if not plan.empty():
                        plan.prepare_play()
                except Exception as e:
                    plan, why = None, f"{type(e).__name__}: {e}"
            if tok == self.token:
                ready.append((tok, plan, why))
        threading.Thread(target=work, daemon=True).start()
        self.t = -1.0
        self.timer.start()

    def _tick(self):
        if self._replay is not None:
            try:
                pace = getattr(self._replay, "pace_px_s", None)
                if pace:
                    got = self._paced_step(pace)
                    if got is None:
                        return   # 前のコマで進みすぎた分だけ、筆をそこに止めて待つ
                    frame, tip = got
                else:
                    frame, tip = self._replay.frame()
                for _ in range(1, 1 if pace else getattr(self._replay, "visual_rate", 1)):
                    try:
                        frame, tip = self._replay.frame()
                    except StopIteration:
                        break
                if self._paint_into is not None:
                    self._paint_into(frame)
                self._tip(tip)
                presented = getattr(self._replay, "plus_presented", None)
                if presented is not None:
                    presented(frame)
            except StopIteration:
                self._plus_terminal("exhausted")
                self._advance()
            except Exception as e:  # noqa: BLE001  置いた絵は残す
                reason = f"{type(e).__name__}: {e}"
                if not self._plus_terminal(reason):
                    self._fail(reason)
                self._advance()
            return
        if self.t < 0:
            if not self.queue:
                return
            tok, plan, why = self.queue.pop()
            if tok != self.token:
                return
            self._fail(why)
            if plan is None or plan.empty():
                self._advance()
                return
            self.plan, self.t = plan, 0.0
            self._last, self._art = None, None
            self._dur_done = False
            self.seconds = getattr(plan, "seconds", self.SECONDS)
        if self.plan is not None and self.plan.ready and not self._dur_done:
            # 塗りと仕上げの計算が終わって初めて、移りの長さが確定する（仕上げの移動距離で伸びる）
            self._dur_done = True
            self.seconds = getattr(self.plan, "seconds", self.seconds)
        # 待ちが 2 枚以上たまったら速めて追い付く。倍率は少しずつ変える（急に速くならないように）
        if self._paint_into is not None:
            want = self.PHASE_RATE
        else:
            want = 1.0 if len(self._pending) < 2 else min(self.CATCH_UP_MAX, float(len(self._pending)))
        self.rate += (want - self.rate) * 0.15
        # 実際に経った時間で進める。決まった刻み（33 ミリ秒）ずつ進めると、コマが遅れた分だけ筆が遅くなり、
        # 裏で模型が描いている間は見せる長さが 1.5〜2 倍に延びた
        import time
        now = time.monotonic()
        dt = self.TICK_MS / 1000.0 if self._last is None else min(self.MAX_LAG, max(0.0, now - self._last))
        self._last = now
        t0 = self.t
        self.t = min(1.0, self.t + dt / self.seconds * self.rate)
        if self._paint_into is not None:
            self.t = self._phase_frame_end(t0, self.t)
        if self._paint_into is not None:
            self._paint(t0, self.t)
            self._paint_into(self._art["q_cover"])
        if self.t >= 1.0:
            self._advance()
            return
        if self._paint_into is None and not self._on_screen():
            return   # 窓が隠れている・最小化しているときは、時間だけ進めて絵は作らない（見えない絵の計算と変換を省く）
        self._tip(self.tip_at(self.t), self.plan.tip_kind(self.t), drawing=self.plan.is_drawing(self.t))

    PACE_MOST_STEPS = 400   # 1 コマで進める再生の区切りの数の上限（区切りの細かい再生で、1 コマの計算が長くならないように）
    # 筆を上げて移る道のりと、画素を置かない区切りを、筆を上げて移る速さ（replay.travel_px_s）の何倍で払うか。画素を置かない間は
    # 絵が変わらないので、速く運ぶ。336×416 の Plus の 1 回で、上げて移る道のりは 1 倍の速さで合わせて 63 秒あり、そのほとんどが
    # 絵の変わらない間だった。値は私の推測
    PACE_TRAVEL_X = 4.0

    def _paced_step(self, pace: float):
        """筆の道のりで進める再生（replay.pace_px_s を持つ Plus の再生）。実際に経った時間 × pace（画素／秒）の道のりだけ、
        再生の区切り（replay.step）を進めてから 1 コマ見せる。区切りの大きさは再生ごと・工程ごとに違い、前は 1 コマに 1 区切り
        だったので、区切りの大きい工程は速すぎ、小さい工程は遅すぎた。進みすぎた分は次のコマで筆を止めて返す（None を返す）。
        画素を置く区切りは描く速さ（pace）で払う。筆を上げて次の所へ移る道のりと、紙に付けたまま画素を置かない区切り（滑らせる・
        塗り終えた所を通る運び）は、筆を上げて移る速さ（replay.travel_px_s。無ければ描く速さ）の PACE_TRAVEL_X 倍で払う。画素を
        置かない間は絵が変わらない（筆の印も出さない。F103）ので、描く速さで払うと、その間ずっと絵が止まって見えた（B-387）。
        筆を上げる区切り（None）は、筆を上げたコマ（筆先を消し、新しい画素を出さないコマ）を 1 つ見せる。筆を下ろして見せた
        コマのあとは必ず見せる（上げずに離れた所へ跳んで見えないように。tests/test_plus_paint_lifts_between_strokes.py）。
        上げたコマを見せたあとに続けて来る筆を上げる区切りは、コマを分けずにそのまま上げて移る。上げて移る道のりは、上げたコマの
        間に貯まった道のりから先に払い、余りは描く所に回さない"""
        import math
        import time
        now = time.monotonic()
        # 1 コマは少なくとも再生の間隔 1 つ分（窓の時計は TICK_MS より短くは来ない。手で _tick を続けて呼ぶ試験でも進む）
        tick = self.TICK_MS / 1000.0
        dt = tick if self._pace_last is None else min(self.MAX_LAG, max(tick, now - self._pace_last))
        self._pace_last = now
        was = self._pace_budget
        self._pace_budget = min(self._pace_budget + pace * dt, pace * self.MAX_LAG)
        replay = self._replay
        if getattr(self, "_pace_lift_due", False):
            # 前のコマの途中で筆を上げた。上げた筆先はこのコマで見せる（筆を上げたコマで新しい画素が出ないように）
            self._pace_lift_due = False
            return self._pace_lifted(was)
        if self._pace_budget <= 0:
            return None
        step, picture = getattr(replay, "step", None), getattr(replay, "picture", None)
        if step is None or picture is None:   # 区切りだけを進める口の無い再生は、1 コマに 1 区切り
            step = picture = None
        air = (getattr(replay, "travel_px_s", None) or pace) * self.PACE_TRAVEL_X
        unknown = object()   # 画素を置いたかを知らせない再生（_dirty を持たない）は、どの区切りも画素を置いたものとして払う
        tip = frame = shown = None
        for taken in range(self.PACE_MOST_STEPS):
            before = getattr(replay, "_dirty", unknown)
            try:
                if step is not None:
                    tip = step()
                else:
                    frame, tip = replay.frame()
            except StopIteration:
                if not taken:
                    raise   # 前のコマで最後の絵を見せ終えた。ここで工程を終える
                break   # このコマの途中で終わりまで進んだ。このコマで最後の絵を見せ、次のコマで終える
            if tip is None:
                if self._pace_from is not None:
                    self._pace_lift = self._pace_from
                self._pace_from = None
                waiting = getattr(replay, "waiting", False)
                if waiting and not taken:
                    # 再生が絵の用意を待つだけのコマ。待つ間は筆の道のりを貯めない（Plus の塗り。#437 で画面の糸を待たせずに
                    # 返すようにしたので、貯めると待ち終えた筆が貯めた分だけ速く走った）
                    self._pace_budget = 0.0
                if shown is not None:
                    # このコマで置いた画素は、置いた筆先と一緒に見せ、筆を上げるのは次のコマ
                    self._pace_lift_due = True
                    tip = shown
                    break
                if not taken and not waiting and step is not None and not getattr(self, "_pace_up", True):
                    return self._pace_lifted(was)   # 筆を下ろして見せたあとの筆を上げる区切りは、このコマで筆を上げて見せる
                if waiting or step is None:
                    break
                continue   # 上げたコマを見せたあとは、このコマのまま上げて移り、次のストロークへ進む
            here = (float(tip[0]), float(tip[1]))
            painted = before is unknown or getattr(replay, "_dirty", None) is not before
            if self._pace_from is not None:
                gap = math.dist(self._pace_from, here)
                self._pace_budget -= gap if painted else gap * pace / air
                if not painted and gap > self.SLIDE_APART:
                    # 筆を付けたまま、何も置かずに次のかけらへ滑らせた。描いた線は続いていないので、細かい所の判定では別のストロークにする
                    self._detail_stroke += 1
            elif getattr(self, "_pace_lift", None) is not None:
                # 上げたコマの間に貯まった分（_pace_air）から先に払う。余りは描く所に回さない（上げたあとに筆が速く走らない）
                cost = math.dist(self._pace_lift, here) * pace / air
                self._pace_budget -= max(0.0, cost - getattr(self, "_pace_air", 0.0))
                self._pace_lift, self._pace_air = None, 0.0
            self._pace_from = here
            shown = tip
            if self._pace_budget <= 0 or step is None:
                break
        self._pace_up = tip is None
        return (picture() if picture is not None else frame), tip

    def _pace_lifted(self, was: float):
        """筆を上げたコマを見せる（筆先を消し、絵は前のコマのまま）。このコマで貯まった道のりは、上げて移る道のりにだけ使う"""
        gained = max(0.0, self._pace_budget - was)
        self._pace_budget = was
        self._pace_air = getattr(self, "_pace_air", 0.0) + gained
        self._pace_up = True
        picture = getattr(self._replay, "picture", None)
        return (picture() if picture is not None else None), None

    def _phase_frame_end(self, start: float, stop: float) -> float:
        """描き終わりと次の筆の入りを別々のフレームにする。"""
        from bisect import bisect_right

        i = bisect_right(self.plan._stroke_starts, start)
        if i and start < self.plan.strokes[i - 1][1]:
            return min(stop, self.plan.strokes[i - 1][1])
        if i < len(self.plan.strokes):
            return min(stop, self.plan.strokes[i][0])
        return stop

    # ---- 本物の筆で描く ----
    def _brush(self, kind: str):
        from atelier.paint.brush import PRESETS
        st = self.style()
        if st is not None and kind != "erase":
            # 工程の画材の筆: 穂先の質は本物の筆（base）から借り、画材の違い（ざらつき・濃さ・筆圧での太さ）だけを替える
            got = self._tool_brushes.get(self.tool)
            if got is None:
                from atelier.paint.brush import Brush
                src = getattr(self.canvas, "brushes", {}).get(st.base) or next(b_ for b_ in PRESETS if b_.name == st.base)
                fields = {k: v for k, v in src.to_dict().items() if k != "name"}
                for key in ("grain", "flow", "size_pressure"):
                    if getattr(st, key) is not None:
                        fields[key] = getattr(st, key)
                got = Brush(name=st.name, **fields)
                got.tip = src.tip
                self._tool_brushes[self.tool] = got
            return got
        name = self.BRUSH.get(kind, "筆")
        got = getattr(self.canvas, "brushes", {}).get(name)
        return got or next(b_ for b_ in PRESETS if b_.name == name)

    def _press(self, u: float) -> float:
        """今の移りの画材の筆圧（入り抜き）。画材の無い移りは今までの pressure"""
        st = self.style()
        return self.pressure(u) if st is None else st.pressure(u)

    def _wobbled(self, pos, way, t: float, a0: float, kind: str):
        """鉛筆・色鉛筆の線は、進む向き（way）と直角に細かく往復させる。運びの道筋そのものは変えない。
        往復の位置はストロークの始まりからの時刻で決まるので、続いた区切りの継ぎ目で跳ばない"""
        import math
        st = self.style()
        if st is None or not st.wobble or kind != "line" or pos is None:
            return pos
        dx, dy = way
        d = math.hypot(dx, dy)
        if d < 1e-6:
            return pos
        off = st.wobble * pos[2] * math.sin(2 * math.pi * st.wobble_hz * (t - a0) * self.seconds)
        return pos[0] - dy / d * off, pos[1] + dx / d * off, pos[2]

    def _dabs(self):
        from atelier.paint.brush import Dabs
        dabs = getattr(self.canvas, "dabs", None)
        if dabs is None:
            dabs = self._own_dabs = getattr(self, "_own_dabs", None) or Dabs()
        return dabs

    def tip_at(self, t: float):
        """時刻 t の筆の先（x, y, 半径）。Plan の道筋は計算の升の真ん中を結んでいて、升ごとに数画素ずつ左右に揺れる。
        前後 10 ミリ秒の位置とならして、線の上をなめらかに進める（同じストロークの中だけでならす。端は動かさない）"""
        p = self.plan
        here = p.tip(t)
        i = p.stroke_at(t)
        if here is None or i < 0:
            return here
        a0, a1, _k = p.strokes[i]
        d = min(0.010 / max(self.seconds, 1e-6), t - a0, a1 - t)
        if d <= 0:
            return here
        pts = [p.tip(t + d * f) for f in (-1.0, -0.5, 0.5, 1.0)]
        pts = [q for q in pts if q is not None] + [here]
        return (sum(q[0] for q in pts) / len(pts), sum(q[1] for q in pts) / len(pts), here[2])

    @staticmethod
    def pressure(u: float) -> float:
        """ストロークの中の進み（0〜1）での筆圧。入りと抜きは弱く、真ん中は強い（入り抜き）。
        点の作り置きが増えすぎないよう、0.05 刻みにする"""
        import math
        p = 0.3 + 0.7 * math.sin(math.pi * min(1.0, max(0.0, u))) ** 0.6
        return round(p * 20) / 20

    def stamp_path(self, target, kind: str, points, pressures, size: float, carry: float = 0.0, first: bool = True, *, color=None):
        """点の列を、本物の筆で target（QImage）に描く。Canvas.draw_stroke と同じ手順を通す:
        初めの点に 1 つ置き、点の間は同じ曲線（drawing_assist.curve_tangent・curve_points）でつなぎ、筆圧は前の区切りの
        終わりから次の値へなめらかに変えて、同じ関数（brush.stamp）で間隔をそろえて並べる。描いた四角と持ち越す距離を返す。
        人の筆の補間や筆圧の直しが、見せ方にもそのまま効くようにするため、ここで別の描き方を持たない"""
        from PySide6.QtCore import QPointF, QRectF
        from PySide6.QtGui import QColor
        from atelier.paint import drawing_assist as assist
        from atelier.paint.brush import stamp
        brush, dabs = self._brush(kind), self._dabs()
        ink = color if color is not None else QColor(0, 0, 0)
        pts = [(float(x), float(y)) for x, y in points]
        dirty = QRectF()
        if not pts:
            return dirty, carry
        last = float(pressures[0])   # 1 つ前に置いた筆圧（Canvas の _stroke_pressure と同じ役目）
        if first:
            carry = 0.0
            a = QPointF(*pts[0])
            rect, carry = stamp(target, brush, dabs, a, a, size, ink, last, carry, pressure_from=last)
            dirty = dirty.united(rect)
        n = len(pts)
        tans = [None] * n   # 点ごとの線の向き。端と大きく折れた角は None（そこで曲線を切る）
        for k in range(1, n - 1):
            if pts[k - 1] != pts[k] and pts[k] != pts[k + 1]:
                tans[k] = assist.curve_tangent(pts[k - 1], pts[k], pts[k + 1])
        for k in range(1, n):
            a, b, want = pts[k - 1], pts[k], float(pressures[k])
            if a == b:   # 同じ所で筆圧だけ変わった
                q = QPointF(*b)
                rect, carry = stamp(target, brush, dabs, q, q, size, ink, want, carry, pressure_from=last)
                dirty, last = dirty.united(rect), want
                continue
            mid, ks = assist.curve_points(a, b, tans[k - 1], tans[k])
            start, prev = last, QPointF(*a)
            for q, t in zip(mid, ks):
                cur, now = QPointF(*q), start + (want - start) * t
                rect, carry = stamp(target, brush, dabs, prev, cur, size, ink, now, carry, pressure_from=last)
                dirty, prev, last = dirty.united(rect), cur, now
        return dirty, carry

    def _begin_art(self):
        """今の移りの画面の絵（前の絵から始める）と、筆の跡を溜める絵（透明から始める）を用意する"""
        from PySide6.QtGui import QImage
        p = self.plan
        p.prepare_play()   # ふつうは裏の糸で済んでいる。済んでいれば何もしない
        h, w = p.A32.shape[:2]
        shown = p.B32.copy()
        cover = np.zeros((h, w, 4), np.uint8)
        fmt = QImage.Format_ARGB32_Premultiplied

        def wrap(a):
            return QImage(a.data, w, h, w * 4, fmt)
        self._art = {"shown": shown, "cover": cover, "q_shown": wrap(shown), "q_cover": wrap(cover),
                     "q_a": wrap(p.A32), "q_b": wrap(p.B32), "settled": 0, "stroke": -1, "carry": 0.0}

    def _paint(self, t0: float, t1: float):
        """時刻 t0 から t1 までの筆の動きを、本物の筆で描き足した画面の絵（QImage）を返す。
        作り直すのは筆が通った四角の中だけ。絵全体を毎コマ作って変換すると、1200×1600 で 1 コマ 26 ミリ秒かかった"""
        from bisect import bisect_right

        from PySide6.QtCore import QPointF, QRect, QRectF
        from PySide6.QtGui import QColor, QPainter

        p, art = self.plan, self._art
        if art is None:
            self._begin_art()
            art = self._art
        h, w = p.A32.shape[:2]
        direct_color = self._paint_into is not None and p.group_colors
        paint_color = direct_color or (self.tool is not None and not self.keep)
        # 1. 筆の道筋を細かく刻み、同じストロークの中の続いた点を本物の筆で結ぶ
        n = int(min(64, max(1, np.ceil((t1 - t0) * self.seconds / self.SUB_STEP))))
        ts = set(np.linspace(t0, t1, n + 1).tolist())
        start = max(0, bisect_right(p._stroke_starts, t0) - 1)
        for index in range(start, len(p.strokes)):
            a0, a1, _kind = p.strokes[index]
            if a0 > t1:
                break
            ts.update(x for x in (a0, a1) if t0 < x < t1)
        ts = sorted(ts)
        bounds = QRect(0, 0, w, h)
        dab_lead = self.DAB_LEAD / self.seconds
        dirty = QRect()
        for ta, tb in zip(ts, ts[1:]):
            i = p.stroke_at((ta + tb) / 2)
            if i < 0:
                continue
            a0, a1, kind = p.strokes[i]
            pa, pb = self.tip_at(max(a0, ta)), self.tip_at(min(a1, tb))
            if pa is None or pb is None:
                continue
            st = self.style()
            if st is not None and st.wobble and kind == "line":
                way = (pb[0] - pa[0], pb[1] - pa[1])
                pa, pb = self._wobbled(pa, way, max(a0, ta), a0, kind), self._wobbled(pb, way, min(a1, tb), a0, kind)
            size = max(2.0, 2.0 * pb[2] * (1.15 if kind != "line" else 1.0) * (st.width if st is not None and kind != "erase" else 1.0))
            first = art["stroke"] != i
            art["stroke"] = i
            span = max(a1 - a0, 1e-9)
            pr = [self._press((max(a0, ta) - a0) / span), self._press((min(a1, tb) - a0) / span)]
            if direct_color:
                # Preserve existing paint outside this area's brush footprint.
                pad = size / 2 + 5
                footprint = QRectF(QPointF(*pa[:2]), QPointF(*pb[:2])).normalized()
                footprint = footprint.adjusted(-pad, -pad, pad, pad).toAlignedRect().intersected(bounds)
                fy, fx = footprint.top(), footprint.left()
                old_paint = art["cover"][fy:fy + footprint.height(), fx:fx + footprint.width()].copy()
            if paint_color:
                if first:
                    rgb = p.pigments.get(i)
                    if rgb is None:
                        x, y, _ = self.tip_at((a0 + a1) / 2) or pb
                        rgb = p.A_full[min(h - 1, max(0, round(y))), min(w - 1, max(0, round(x)))]
                    art["pigment"] = QColor(*map(int, rgb))
                rect, art["carry"] = self.stamp_path(art["q_cover"], "fill", [pa[:2], pb[:2]], pr, size,
                                                      art["carry"], first, color=art["pigment"])
            else:
                rect, art["carry"] = self.stamp_path(art["q_cover"], kind, [pa[:2], pb[:2]], pr, size, art["carry"], first)
            r = rect.toAlignedRect().intersected(bounds)
            if not r.isEmpty():
                # 曲がった線の向こう側に穂先が重なっても、そこを通るまでは描かない。
                rows, cols = slice(r.top(), r.bottom() + 1), slice(r.left(), r.right() + 1)
                owner = p.pixel_lift[rows, cols]
                end = np.float32(a1)
                cover = art["cover"][rows, cols]
                if direct_color:
                    # Lay down the brush's full dab within its own area.
                    # Adjacent colors and earlier coats keep their existing paint.
                    sy, sx = r.top() - fy, r.left() - fx
                    prior = old_paint[sy:sy + r.height(), sx:sx + r.width()]
                    outside = owner != end
                    cover[outside] = prior[outside]
                else:
                    cells = np.ix_(p._ry[rows], p._rx[cols])
                    ahead = (owner == end) & (p.lift[cells] == end) & (p.t[cells] > tb + dab_lead)
                    cover[(owner > end) | ahead] = 0
                dirty = dirty.united(r)
        # 2. 筆が通った四角の中だけ、前の絵の上に、筆の跡の濃さで次の絵を重ねる
        if not dirty.isEmpty():
            if paint_color:
                piece = art["q_cover"].copy(dirty)
            else:
                piece = art["q_a"].copy(dirty)
                q = QPainter(piece)
                q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
                q.drawImage(0, 0, art["q_cover"], dirty.x(), dirty.y(), dirty.width(), dirty.height())
                q.end()
            q = QPainter(art["q_shown"])
            q.setCompositionMode(QPainter.CompositionMode_Source)
            q.drawImage(dirty.topLeft(), art["q_b"], dirty)
            q.setCompositionMode(QPainter.CompositionMode_SourceOver)
            q.drawImage(dirty.topLeft(), piece)
            q.end()
        # 3. 上げ終えた筆の画素を埋める（筆の縁の薄い所や、筆の丸から少し外れた画素を残さない）
        done = p.stroke_at(t1)
        last = bisect_right(p._stroke_starts, t1) - 1
        if done >= 0:
            last -= 1   # 今描いている筆は、まだ埋めない
        if not paint_color and last >= 0:
            # 時刻の表は 32 ビットの小数なので、丸めの分（1e-6）だけ先まで取る（筆と筆の間は 1e-3 より長い）
            k = int(np.searchsorted(p.order_times, p.strokes[last][1] + 1e-6, side="right"))
            if k > art["settled"]:
                idx = p.order[art["settled"]:k]
                art["shown"].reshape(-1, 4).view(np.uint32).ravel()[idx] = p.A32.reshape(-1, 4).view(np.uint32).ravel()[idx]
                art["cover"].reshape(-1, 4).view(np.uint32).ravel()[idx] = 0xFFFFFFFF
                art["settled"] = k
        return art["q_shown"]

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

    def _fail(self, why):
        self.failed = why
        if why and callable(self.on_fail):
            try:
                self.on_fail(why)
            except Exception:  # noqa: BLE001  知らせの失敗で見せ方を止めない
                pass

    def _advance(self):
        """今の絵を確定し、次の絵が届いていればそこへ続ける。"""
        if self._pending:
            self._drawn()
            after, keep, self._start_tool, self._start_mark, self._start_replay, self._start_paint_into, self._skip_on_input = self._pending.popleft()
            self._start(self.final, after, keep)
        else:
            self._advancing = True
            try:
                self.finish()
            finally:
                self._advancing = False

    def cover(self, im):
        """前は今見えている絵で重ね絵を覆った。途中の絵をキャンバスに重ねない形にしたので、何もしない（呼ぶ側の口だけ残す）"""

    def _plus_terminal(self, reason):
        ended = getattr(self._replay, "plus_finish", None)
        if ended is not None:
            ended(reason)
            return True
        return False

    INTERRUPTED = "筆の表示が中断されました"   # 描き終える前に finish で終わらせたときに、Plus の工程（plus_finish）へ渡す理由

    def finish(self):
        """今の移りを最後まで飛ばす。keep でなければ重ね絵を外し、置いてある絵（AI の絵そのもの）を見せる"""
        self._plus_terminal(self.INTERRUPTED)
        if (self.active() and getattr(self, "_mandatory_pro_ack", None) is not None
                and not getattr(self, "_advancing", False) and not self.failed):
            self._fail("筆の表示が途中で中断されました")
        # 飛ばすとき（キャンバスを触った・レイヤーを消した）は、続きの筆も見せない。ただし行き着く形は、待っていた最後の絵の形にする。
        # 途中の絵（keep）を見せている間に、出来た絵（置いてあって keep でない）が待ちに入っていると、待ちを捨てるだけでは
        # 途中の絵の重ね絵が出来た絵の上に残り、描くのが途中で止まったように見えた
        if self._pending:
            self.final, self.keep = self._pending[-1][:2]
            self.mark = self._pending[-1][3]
        self._pending.clear()
        if not self.timer.isActive() and self.final is None:
            return
        self.timer.stop()
        self.token += 1
        self.plan = None
        self._replay = None
        self._paint_into = None
        self._art = None
        self._tip(None)
        if self.final is not None and self.keep:
            self.shown = self.final
        else:
            self.shown = None
        self._drawn()
        self.final = None
        try:
            changed = getattr(self.canvas, "changed", None)
            if changed is not None:
                changed.emit()   # 見せ方が終わったことをレイヤーの欄などへ知らせる（縮小図が今の絵に追い付く）
            finished = getattr(self.canvas, "replay_finished", None)
            if finished is not None:
                finished.emit()
        except Exception:   # noqa: BLE001  知らせの失敗で見せ方を止めない
            pass

    def _drawn(self):
        """今の移りを描き終えた。印の付いた移りなら on_drawn に最後の絵と印を渡す（1 つの移りで 1 回だけ）"""
        mark, self.mark = self.mark, None
        if mark is None or self.final is None or not callable(self.on_drawn):
            return
        try:
            self.on_drawn(self.final, mark)
        except Exception:   # noqa: BLE001  知らせの失敗で見せ方を止めない
            pass

    def _detail(self, pos, kind: str, drawing: bool = True):
        """細かい所を描いている間の枠・筆の大きさの円・拡大の小窓（Canvas.show_detail）に、筆の位置と半径を渡す。
        筆を上げた（pos が None の）コマでは消さない（細かい筆の間の短い移りで小窓が点滅しないように）。見せ終えたら消す"""
        show = getattr(self.canvas, "show_detail", None)
        if show is None:
            return
        try:
            # ストロークの番号は、筆を紙から上げるたびに 1 つ進める。渡さないと、離れた所に置いた短い線が 1 本の長い線に数えられ、
            # Plus の細かい所で枠と小窓が出なかった（B-591）
            if pos is None or not drawing:
                if self._detail_down:
                    self._detail_stroke, self._detail_down = self._detail_stroke + 1, False
            else:
                self._detail_down = True
            if pos is None:
                if not self.timer.isActive():
                    self.canvas.hide_detail()
                return
            x, y, r = pos
            w, h = self.canvas.size_px()
            fw, fh = self.final.size if self.final is not None else (w, h)
            st = self.style()
            if st is not None and kind != "erase":
                r *= st.tip
            # Plus の再生（筆の道のりで進める再生）は、太い筆・広い塗りでも描いている間は筆の大きさの円を出す。前は細かい所だけに
            # 出し、塗りの工程（筆の半径が絵の短い辺の 15 分の 1）では円が出なかった
            ring = getattr(self._replay, "pace_px_s", None) is not None
            show(x * w / max(1, fw), y * h / max(1, fh), r * w / max(1, fw), drawing, **({"ring": True} if ring else {}),
                 color=self._stroke_color(x, y, kind), stroke=self._detail_stroke)
        except Exception:   # noqa: BLE001  見せ方の添え物の失敗で、筆の再生を止めない
            pass

    def _stroke_color(self, x, y, kind: str):
        """円の輪と筆の中央の点に出す、今のストロークの色 (r, g, b)（F143）。消しゴムは None（色を出さず前と同じ見え方）。
        Plus の塗り（ColorReplay）は今塗っている 1 色、ほかは筆先の所の仕上がりの色、鉛筆の画材は芯の色"""
        if kind == "erase":
            return None
        try:
            c = getattr(self._replay, "color", None)
            if c is not None:
                return tuple(int(v) for v in tuple(c)[:3])
            st = self.style()
            if st is not None and st.gray:
                return (70, 70, 70)
            if self.plan is not None:
                fw, fh = self.plan.full
                rgb = self.plan.A_full[min(fh - 1, max(0, round(y))), min(fw - 1, max(0, round(x)))]
                return tuple(int(v) for v in rgb[:3])
            return (30, 30, 30)
        except Exception:   # noqa: BLE001  色が読めなければ前と同じ見え方（白と濃い灰の輪）にする
            return None

    def _tip(self, pos, kind: str = "fill", drawing: bool = True):
        """筆先の範囲を絵の拡大率に合わせ、紙から離れている間は輪郭だけを表示する。"""
        self._detail(pos, kind, drawing)
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QBrush, QColor, QPen
        from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsRectItem
        if self.tip_item is None:
            if pos is None:
                return
            paper = QGraphicsRectItem()
            paper.setPen(QPen(Qt.NoPen))
            paper.setFlag(QGraphicsRectItem.ItemClipsChildrenToShape)
            paper.setAcceptedMouseButtons(Qt.NoButton)
            paper.setZValue(1e8 + 1)
            self.canvas.scene().addItem(paper)
            self.tip_item = QGraphicsEllipseItem(paper)
            self.tip_item.setAcceptedMouseButtons(Qt.NoButton)
            self.tip_item.setPen(QPen(QColor(30, 30, 30, 200)))
            self.tip_item.setBrush(QBrush(QColor(30, 30, 30, 150)))
            self.tip_item.setFlag(QGraphicsEllipseItem.ItemIgnoresTransformations, True)
            for bar in (getattr(self.canvas, "horizontalScrollBar", None), getattr(self.canvas, "verticalScrollBar", None)):
                if bar is not None:
                    bar().valueChanged.connect(lambda _v: self._tip_repaint())
        if pos is None:
            self.tip_item.setVisible(False)
            self._tip_moved(None)
            return
        x, y, r = pos
        if not drawing:
            color = QColor(0, 0, 0, 0)
        elif kind == "erase":
            color = QColor(255, 255, 255, 130)
        elif self.style() is not None and self.style().gray:
            color = QColor(70, 70, 70, 150)   # 鉛筆の芯の色
        elif getattr(self._replay, "color", None) is not None:
            # Plus の塗りは今塗っている 1 色で筆先を出す（F143）。前は灰色の丸で、今の色が筆の所で分からなかった
            red, green, blue = (int(v) for v in tuple(self._replay.color)[:3])
            color = QColor(red, green, blue, 110)
        elif self.plan is not None:
            fw, fh = self.plan.full
            rgb = self.plan.A_full[min(fh - 1, max(0, round(y))), min(fw - 1, max(0, round(x)))]
            red, green, blue = map(int, rgb)
            color = QColor(red, green, blue, 110)
        else:
            color = QColor(30, 30, 30, 110)
        self.tip_item.setBrush(QBrush(color))
        w, h = self.canvas.size_px()
        self.tip_item.parentItem().setRect(0, 0, w, h)
        fw, fh = self.final.size if self.final is not None else (w, h)
        z = self.canvas.transform().m11() if hasattr(self.canvas, "transform") else 1.0
        st = self.style()
        if st is not None and kind != "erase":
            r *= st.tip   # 画材の筆先の大きさ（ペンや鉛筆の先は細く、筆は太い）
        rx = max(1.0, r * (w / fw) * z)
        ry = max(1.0, r * (h / fh) * z)
        self.tip_item.setRect(-rx, -ry, 2 * rx, 2 * ry)
        self.tip_item.setPos(x * w / fw, y * h / fh)
        self.tip_item.setVisible(True)
        self._tip_moved((x * w / fw, y * h / fh, rx, ry))

    def _tip_moved(self, now):
        """前に出した筆先の丸の所と今の所を、いまの表示の向きで画面の座標に直して描き直す。
        筆先の丸は拡大しても画面の大きさのまま（ItemIgnoresTransformations）なので、前の所を Qt が覚えた画面の座標で
        描き直させると、拡大のあとに絵を動かした（Qt はスクロールで画面の画素をずらして使い回す）コマで、
        ずれた所に動いた前の丸が残ることがあった（B-371 の測り）。場面の座標で覚えておけば、ずれた先を描き直せる（detail_inset と同じ）"""
        self._tip_recent = [b for b in (self._tip_drawn, now) if b is not None]
        self._tip_drawn = now
        self._tip_repaint()

    def _tip_repaint(self):
        """覚えた筆先の丸の所（場面の座標）を、いまの表示の向きで画面に直して描き直す。描き直しを頼んだあと、画面に出る前に
        絵が動くと、頼んだ所（画面の座標）はずれた画素に付いて行かないので、スクロールしたときにもう一度呼ぶ"""
        canvas = self.canvas
        if not (hasattr(canvas, "viewport") and hasattr(canvas, "mapFromScene")):
            return
        from PySide6.QtCore import QPointF, QRect
        vp = canvas.viewport()
        for sx, sy, rx, ry in getattr(self, "_tip_recent", ()):
            c = canvas.mapFromScene(QPointF(sx, sy))
            ex, ey = int(rx) + 4, int(ry) + 4   # 輪郭の線と丸めの分だけ広げる
            vp.update(QRect(c.x() - ex, c.y() - ey, 2 * ex + 1, 2 * ey + 1))
