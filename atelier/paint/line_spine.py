"""手本の線を、線の真ん中を通る 1 本ずつのストロークにする（太さと強弱は手本の線のまま）。line_ops の wide が使う。

ストロークの無い直しの絵（裏が模型や消しゴムで直した線の絵）は、手本の絵から線をなぞり直す。前は道が受け持つ幅を、なぞる所全体の
線の太さの見当（stroke_marks.line_half）で決めていた。直す所は線の縁の細い切れ端が多く、見当が 1 画素になるので、5 画素の線を
2〜3 本の細い道に分けて引き、道ごとに入りと抜きを付け、足りない幅を短い描き足しで埋めた。縁がざらつき、線の中が灰色に見えた
（B-483。832×1216 の清書で、濃い画素の 12.4% が灰色、描き足し 174 本）。

- なぞる所を、つながりを保ったまま 1 画素の芯まで細らせる（thin）。芯はなぞる所の真ん中を通るので、1 本の線は太さによらず
  1 本の道になる。芯を、いちばん長い道 → 枝の順に 1 本ずつの道にし（stroke_paths.trace）、枝の端は分かれ目の道の点までつなぐ
- 道の点ごとに、道に直角の両側の濃さの合計（なぞる所の縁までの距離。縁のぼけた線でも、濃さの合計は線の太さ）を測り、道を
  真ん中へ寄せる。穂先の半径は両側の平均で、手本の線の縁までの距離（どの向きでも線の外へ出ない。reach）を超えない
- 筆の線は、丸の直径より少し太く描かれる（点が 0.5 画素ごとに重なり、縁の画素が濃くなる）。実測の表（DRAWN）で、描かれた太さが
  手本の線の太さになる直径を選ぶ
- 筆圧は点ごとの直径から決める（手本の線が細い所で細く、太い所で太い）。入りと抜きは手本の線の形のままで、穂先の入り
  （G ペンの細い描き始め）は付け直さない
- なぞる所の縁で切れた線（線はなぞる所の外へ続く）は、切り口の 1 画素先まで同じ太さで引く（切り口で細らせない）
- 線 1 本では引けない太い所（塗った瞳など）は、前と同じく線に沿った帯に分けて引く（line_ops.bands）
使うのは numpy と Pillow だけ（配る版に scipy は入っていない）。
"""
from __future__ import annotations

import numpy as np

from atelier.paint import tool_motion
from atelier.paint.stroke_marks import lum, split
from atelier.paint.stroke_paths import dot, pieces, trace
from atelier.paint.tool_ops import ink_mask, order_by_place, order_near, rgb_on_white, stroke_to_op

# 筆の線の「描かれた太さ」（線を横切る向きの濃さの合計。画素）を、丸の直径ごとに測った表。(直径, 描かれた太さ)。
# 2026-12-22 に、キャンバスの道具の経路（tool_stroke_begin → tool_stroke_to）で、傾き 0.37 の線を引いて測った
# （tests/test_line_spine.py が、今の筆で測り直して表と比べる。筆の点の置き方を変えたら、表を測り直す）
DRAWN = ((0.5, 0.36), (0.6, 0.57), (0.75, 0.73), (0.9, 0.92), (1.0, 1.10), (1.25, 1.45), (1.5, 1.75), (1.75, 2.07), (2.0, 2.34),
         (2.5, 2.89), (3.0, 3.42), (3.5, 3.96), (4.0, 4.48), (5.0, 5.52), (6.0, 6.56), (8.0, 8.60), (12.0, 12.54), (16.0, 16.51))
# 細い線も濃く出す筆（brush.crisp。細いペン）は、2 画素より細い線が太く描かれる。それより太い所は上の表と同じ
DRAWN_CRISP = ((0.5, 1.45), (0.6, 1.50), (0.75, 1.55), (0.9, 1.59), (1.0, 1.63), (1.25, 1.76), (1.5, 1.90), (1.75, 2.12),
               (2.0, 2.35)) + DRAWN[9:]
HARD_FROM = 0.9     # 表を使う筆の硬さの下限（表は縁のくっきりした筆で測った。柔らかい筆は測っていないので、直径をそのまま使う）
ATTACH = 3.0        # 道の端からこの画素までに先に取った道の点があれば、そこまでつなぐ（trace は道の隣の升を幹の持ち物にし、枝は 2 升先から始まる）
ATTACH_ROOM = 1.5   # つなぐ先の道の線の半分の太さに、これだけ足した所まではつなぐ（太い線の跡の外に残った芯から引く短い枝。画素）
LINE_WIDE = 2.0     # 線 1 本で引く太さの上限（道具の太さの上限に対する割合）。これより太い所だけを帯に分ける。上限をわずかに超える線を帯に
                    # 分けると、狭い 2 本の帯になって間が抜けた（ぼけた手本の 8 画素の線で、内側に 85 画素の紙。値は私の推測）
GAIN_LEAST = 3      # 引いても新しく覆える画素がこれより少ない道は引かない（線の角や縁の出っ張りへ伸びた芯のひげ。描き足しが拾う塊の下限 refine_ops.SPECK と同じ）
CORNER_LEAST = 1    # 道を引いたあとに残った線の先と角は、これだけの画素から引き足す（線の先が 1〜2 画素欠けると、先が平らに切れて見える）
TOUCH = 0.25        # 穂先の丸の縁から、これだけ外の画素の真ん中までは、覆えたとみる（縁までの距離の測りの揺れ。画素）
CENTER_ROUNDS = 2   # 道を真ん中へ寄せる回数
TIGHT = 0.8         # 置ける丸の半径が、道に直角の幅の半分のこれだけの割合より小さい所を、線の分かれ目のそばとみる（私の推測）
RIDGE_REACH = 0.6   # 分かれ目のそばで道をずらす幅の上限（道に直角の幅の半分に対する割合。私の推測）
RIDGE_STEPS = 6     # ずらす先を、片側で何か所試すか
RIDGE_STAY = 0.02   # 丸の大きさが同じなら、ずらさない（ずらす量 1 画素あたりの割引）
SHIFT_MOST = 1.0    # 1 回に寄せる幅の上限（画素）。芯は真ん中から 1 画素より外れない
TIP_LAG = 0.5       # 線の終わりの丸が、最後の点の手前で止まる幅（画素。点の間隔。実寸の 2 枚で、線の先の欠けがいちばん少ない値）
STEP = 0.5          # 道の点の間隔と、縁を探す歩幅（画素）。画素の真ん中と境目の両方で測る（斜めの細い線の太さを 1 画素の升目で見誤らない）
STOP = 0.02         # 濃さがこれより薄い所で、なぞる所は終わりとみる
HALF = 0.5          # 濃さがこれより薄い画素は、線の縁か外（縁のぼけた線の縁は濃さ 0.5 の所）
LOOK = 6            # 道の向きを、前後この数の点（3 画素）の差から決める（1 画素ごとの段で向きが揺れない）
REACH_FIRST = 4     # 縁を探す窓の半径の初めの値（画素）。見つけた距離が窓に近ければ、窓を広げて探し直す
REACH_MOST = 32     # 縁を探す幅の上限（画素。これより太い所は、線ではなく面として帯に分けて引く）
RADIUS_LEAST = 0.25  # 穂先の半径の下限（画素。筆の点の直径の下限 0.5 画素の半分）
FAINT = 0.6         # まわり 2 画素のいちばん濃い所でも濃さがこれに届かない線は、薄い線とみて、その線の濃さの色で引く（私の推測）
FAINT_NEAR = 2      # 薄い線かを見るまわりの幅（画素。濃い線の縁の薄い画素は、この幅の中に線の芯がある）
FAINT_LEAST = 12    # 薄い線とみるつながりの画素の下限（線の縁や端の薄いかけらを、別の線にしない。私の推測）
FAINT_STEPS = 10    # 薄い線の濃さを何段に分けるか（段ごとに 1 色で引く）
CHUNK = 1 << 18     # 点と窓の画素の組を一度に何個まで測るか（メモリを抑える）


def thin(mask) -> np.ndarray:
    """線の塊 mask（bool）を、つながりを保ったまま 1 画素の芯まで細らせる（Guo–Hall の細線化）。線の端は縮めない。
    芯は線の両方の縁から同じ回数で残る所なので、線の真ん中を通る"""
    mask = np.asarray(mask, bool)
    out = np.zeros(mask.shape, bool)
    ys, xs = np.nonzero(mask)
    if not len(ys):
        return out
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    m = np.zeros((y1 - y0 + 2, x1 - x0 + 2), bool)   # まわりに 1 画素の紙を付ける（絵の外は紙）
    m[1:-1, 1:-1] = mask[y0:y1, x0:x1]
    mid = m[1:-1, 1:-1]
    while True:
        gone = False
        for second in (False, True):
            p2, p3, p4 = m[:-2, 1:-1], m[:-2, 2:], m[1:-1, 2:]
            p5, p6, p7 = m[2:, 2:], m[2:, 1:-1], m[2:, :-2]
            p8, p9 = m[1:-1, :-2], m[:-2, :-2]
            turns = ((~p2 & (p3 | p4)).astype(np.uint8) + (~p4 & (p5 | p6)) + (~p6 & (p7 | p8)) + (~p8 & (p9 | p2)))
            n1 = (p9 | p2).astype(np.uint8) + (p3 | p4) + (p5 | p6) + (p7 | p8)
            n2 = (p2 | p3).astype(np.uint8) + (p4 | p5) + (p6 | p7) + (p8 | p9)
            near = np.minimum(n1, n2)
            side = ((p2 | p3 | ~p5) & p4) if second else ((p6 | p7 | ~p9) & p8)
            kill = mid & (turns == 1) & (near >= 2) & (near <= 3) & ~side
            if kill.any():
                mid[kill] = False
                gone = True
        if not gone:
            break
    out[y0:y1, x0:x1] = mid
    return out


def fat_part(mask, widest: float) -> np.ndarray:
    """mask（bool）のうち、線 1 本では引けない太い所（太さが widest 画素より太い所と、そのすぐまわり）"""
    from atelier.paint.tool_fit import distance_to
    mask = np.asarray(mask, bool)
    out = np.zeros(mask.shape, bool)
    ys, xs = np.nonzero(mask)
    if not len(ys):
        return out
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    sub = np.zeros((y1 - y0 + 2, x1 - x0 + 2), bool)
    sub[1:-1, 1:-1] = mask[y0:y1, x0:x1]
    r = (float(widest) + 1.0) / 2.0   # 太さ W の線の真ん中の画素は、縁の外の画素から (W + 1) / 2 の所
    inner = distance_to(~sub, r + 1.0) > r
    if inner.any():
        out[y0:y1, x0:x1] = (sub & (distance_to(inner, r + 1.0) <= r))[1:-1, 1:-1]
    return out


def _sample(img, x, y) -> np.ndarray:
    """画素の間の値（まわりの 4 画素から線形に補う）。絵の外は 0"""
    h, w = img.shape
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - x0, y - y0

    def at(yy, xx):
        inside = (xx >= 0) & (xx < w) & (yy >= 0) & (yy < h)
        return np.where(inside, img[np.clip(yy, 0, h - 1), np.clip(xx, 0, w - 1)], 0.0)
    return (at(y0, x0) * (1 - fx) + at(y0, x0 + 1) * fx) * (1 - fy) + (at(y0 + 1, x0) * (1 - fx) + at(y0 + 1, x0 + 1) * fx) * fy


def across(pts, toward, shade) -> np.ndarray:
    """点から toward の向き（点ごとの単位の向き）へ、濃さ shade が途切れるまでの濃さの合計（画素）。縁のくっきりした線でも
    縁のぼけた線でも、縁までの距離になる（縁の画素の濃さは、線がその画素を覆う割合）。
    濃さが HALF より薄くなったあとでまた濃くなる所は、隣の線の縁なので、そこで止める（1 画素の隙間を隔てた隣の線は、間の画素を
    線形に補うと濃さが 0 まで落ちず、隣の線の中まで数えて、道を隣の線の側へ寄せた）"""
    out = np.zeros(len(pts))
    live = np.arange(len(pts))
    low = np.full(len(pts), np.inf)   # HALF より薄くなってからの、いちばん薄い濃さ
    t = STEP / 2.0
    while len(live) and t < REACH_MOST:
        v = _sample(shade, pts[live, 0] + t * toward[live, 0], pts[live, 1] + t * toward[live, 1])
        on = (v >= STOP) & (v <= low[live])
        live, v = live[on], v[on]
        out[live] += STEP * v
        low[live] = np.where(v < HALF, v, np.inf)
        t += STEP
    return out


def edge_table(shade) -> np.ndarray:
    """線の縁の表。濃さが HALF より薄い画素（線の外と、線の縁の薄い画素）は、線がその画素へ入っている深さ（濃さ）。
    線の中の画素は inf（縁ではない）"""
    return np.where(shade < HALF, shade, np.inf).astype(np.float32)


def _window(pts, off, k: int) -> np.ndarray:
    """点ごとの、まわり k 画素の窓の中で一番近い線の縁までの距離"""
    h, w = off.shape
    span = np.arange(-k, k + 1)
    oy, ox = (a.ravel() for a in np.meshgrid(span, span, indexing="ij"))
    out = np.empty(len(pts))
    step = max(1, CHUNK // len(oy))
    for s in range(0, len(pts), step):
        p = pts[s:s + step]
        qx = np.rint(p[:, 0]).astype(np.int64)[:, None] + ox[None, :]
        qy = np.rint(p[:, 1]).astype(np.int64)[:, None] + oy[None, :]
        inside = (qx >= 0) & (qx < w) & (qy >= 0) & (qy < h)
        edge = np.where(inside, off[np.clip(qy, 0, h - 1), np.clip(qx, 0, w - 1)], 0.0)   # 絵の外は紙
        out[s:s + step] = (np.maximum(np.hypot(qx - p[:, 0:1], qy - p[:, 1:2]) - 0.5, 0.0) + edge).min(axis=1)
    return out


def reach(pts, off) -> np.ndarray:
    """点ごとの、どの向きでも一番近い線の縁までの距離（その点に置いて線の外へ出ない丸の半径の上限）。off は縁の表（edge_table）。
    窓の縁より遠い画素は窓の半径より近くならないので、見つけた距離が窓の半径 − 1 より小さければ確か。届かない点だけ、窓を広げる"""
    pts = np.asarray(pts, np.float64).reshape(-1, 2)
    out = np.full(len(pts), float(REACH_MOST))
    todo = np.arange(len(pts))
    k = REACH_FIRST
    while len(todo):
        got = _window(pts[todo], off, k)
        sure = got <= k - 1.0
        out[todo[sure]] = got[sure]
        todo = todo[~sure]
        if k >= REACH_MOST:
            break
        k = min(REACH_MOST, 2 * k)
    return out


def _smooth(v):
    if len(v) < 3:
        return v
    out = v.copy()
    out[1:-1] = (v[:-2] + 2 * v[1:-1] + v[2:]) / 4.0
    return out


def _normals(pts) -> np.ndarray:
    """点ごとの、道に直角の単位の向き（道の左）"""
    n = len(pts)
    i = np.arange(n)
    d = pts[np.minimum(i + LOOK, n - 1)] - pts[np.maximum(i - LOOK, 0)]
    ln = np.hypot(d[:, 0], d[:, 1])
    ln[ln <= 0] = 1.0
    return np.stack([-d[:, 1] / ln, d[:, 0] / ln], 1)


def _resampled(pts) -> np.ndarray:
    """道の点を、道のり STEP ごとに取り直す"""
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    if arc[-1] <= 0:
        return pts[:1]
    at = np.linspace(0.0, arc[-1], max(2, int(np.ceil(arc[-1] / STEP)) + 1))
    return np.stack([np.interp(at, arc, pts[:, 0]), np.interp(at, arc, pts[:, 1])], 1)


def _beyond_cut(pts, end: int, own, origin, ink) -> np.ndarray:
    """道の端 end（0 か -1）が、なぞる所の縁で切れた線の切り口の手前で終わっていれば、切り口の 1 画素先までの点（端から外へ
    1 画素ごと）。芯は切り口の手前（線の太さの半分ほど）で終わり、そのままでは切り口の角に穂先が届かない。
    線が続いていない端（紙で終わる線の先）は延ばさない"""
    h, w = ink.shape
    x0, y0 = origin
    tip = pts[end]
    t = tip - (pts[min(LOOK, len(pts) - 1)] if end == 0 else pts[max(-LOOK - 1, -len(pts))])
    ln = float(np.hypot(*t))
    if ln <= 0:
        return np.zeros((0, 2))
    t = t / ln
    for s in range(1, REACH_MOST + 2):
        qx, qy = int(round(tip[0] + t[0] * s)), int(round(tip[1] + t[1] * s))
        if not (0 <= qx < w and 0 <= qy < h):
            break
        sy, sx = qy - y0, qx - x0
        if 0 <= sy < own.shape[0] and 0 <= sx < own.shape[1] and own[sy, sx]:
            continue   # まだなぞる所の中
        if ink[qy, qx]:   # 線は、なぞる所の外へ続いている
            return tip[None, :] + t[None, :] * np.arange(1, s + 1)[:, None]
        break
    return np.zeros((0, 2))


def _to_tip(pts, half, end: int, shade) -> np.ndarray:
    """紙で終わる線の先まで、道を延ばす点。芯は線の先の 1〜2 画素手前で終わり、最後の点の丸も点の間隔の分だけ手前で止まるので、
    そのままでは線の先が 1〜2 画素欠けた。先の丸の縁が線の先に届くまで延ばす"""
    tip = pts[end]
    t = tip - (pts[min(LOOK, len(pts) - 1)] if end == 0 else pts[max(-LOOK - 1, -len(pts))])
    ln = float(np.hypot(*t))
    if ln <= 0:
        return np.zeros((0, 2))
    t = t / ln
    short = float(across(tip[None, :], t[None, :], shade)[0]) - float(half[end]) + TIP_LAG
    if short <= TIP_LAG / 2.0:
        return np.zeros((0, 2))
    return tip[None, :] + t[None, :] * np.linspace(0.0, short, max(2, int(np.ceil(short / STEP)) + 1))[1:, None]


def _to_ridge(pts, nrm, width, mine) -> np.ndarray:
    """点ごとの、道に直角の向き nrm へずらす量。ずらした先に置ける丸（mine の縁に触れない丸）がいちばん大きくなる所を選ぶ。
    線の分かれ目の手前では、道に直角の両側だけを見ても、少し先の分かれ目の隙間が見えない。隙間に触れない丸は小さくなり、
    反対側の縁に届かずに線の縁が 1〜2 画素くびれた。隙間から離れる向きへ寄せると、丸が反対側の縁に届く"""
    span = np.linspace(-1.0, 1.0, 2 * RIDGE_STEPS + 1)
    by = np.maximum(RIDGE_REACH * width, 1.0)[:, None] * span[None, :]
    spots = pts[:, None, :] + nrm[:, None, :] * by[:, :, None]
    room = reach(spots.reshape(-1, 2), mine).reshape(by.shape) - RIDGE_STAY * np.abs(by)
    return by[np.arange(len(pts)), np.argmax(room, axis=1)]


def measure(pts, tied, own, origin, shade, off, ink, mine) -> tuple:
    """道の点（なぞる所の芯）を真ん中へ寄せ、点ごとの穂先の半径（画素）を測る。返すのは (1 画素ごとの点, 半径)。
    shade はなぞる所だけの濃さ（0〜1）、off は手本の線全部の縁の表（edge_table）、mine はなぞる所の縁の表、ink は手本の線の画素、
    tied は端ごとの「ほかの道につないだか」。両方の縁が同じくらいの近さに見える所は、その真ん中へ寄せる（分かれ目で寄せると、
    道が枝の中へ曲がる）。丸の大きさが、道に直角の幅より小さく抑えられる所（分かれ目のそば）は、丸がいちばん大きくなる所へ寄せる"""
    pts = np.asarray(pts, np.float64).reshape(-1, 2)
    if len(pts) > 1:
        pts = _resampled(pts)
    if len(pts) == 1:   # 点 1 つの跡。上下左右のいちばん近い縁までの丸
        four = np.array([[1.0, 0.0], [-1.0, 0.0], [0.0, 1.0], [0.0, -1.0]])
        near = np.concatenate([across(pts, four[i:i + 1], shade) for i in range(4)]).min()
        return pts, np.maximum(np.minimum(near, reach(pts, off)), RADIUS_LEAST)

    def both_sides(p):
        nrm = _normals(p)
        left, right = across(p, nrm, shade), across(p, -nrm, shade)
        return nrm, left, right, np.maximum(left, right) <= 2.0 * np.minimum(left, right) + 1.0
    for _ in range(CENTER_ROUNDS):
        nrm, left, right, both = both_sides(pts)
        shift = _smooth(np.where(both, np.clip((left - right) / 2.0, -SHIFT_MOST, SHIFT_MOST), 0.0))
        shift[0] *= not tied[0]    # つないだ端は、つないだ先の道の上から動かさない
        shift[-1] *= not tied[1]
        pts = pts + nrm * shift[:, None]
    nrm, left, right, both = both_sides(pts)
    half = np.where(both, (left + right) / 2.0, np.minimum(left, right))
    tight = np.flatnonzero(reach(pts, mine) < TIGHT * half)
    if len(tight):
        shift = np.zeros(len(pts))
        shift[tight] = _to_ridge(pts[tight], nrm[tight], half[tight], mine)
        shift = _smooth(shift)
        shift[0] *= not tied[0]
        shift[-1] *= not tied[1]
        pts = pts + nrm * shift[:, None]
        _nrm, left, right, both = both_sides(pts)
    half = _smooth(np.minimum(np.where(both, (left + right) / 2.0, np.minimum(left, right)), reach(pts, off) + 0.2))
    for end in (0, -1):
        if tied[end]:
            continue
        more = _beyond_cut(pts, end, own, origin, ink)
        if not len(more):
            more = _to_tip(pts, half, end, shade)
        if len(more):
            # 切り口の先は同じ太さのまま引く（その先の線が細ければ、その線の外へは出ない）
            r = np.minimum(float(np.median(half[:4] if end == 0 else half[-4:])), reach(more, off))
            pts = np.vstack([more[::-1], pts]) if end == 0 else np.vstack([pts, more])
            half = np.concatenate([r[::-1], half]) if end == 0 else np.concatenate([half, r])
    # 道具に渡す点は 1 画素ごと（測るのは STEP ごと）。端の点は必ず残す
    keep = np.arange(0, len(pts), max(1, int(round(1.0 / STEP))))
    if keep[-1] != len(pts) - 1:
        keep = np.append(keep, len(pts) - 1)
    return pts[keep], np.maximum(half[keep], RADIUS_LEAST)


def dab_for(width, brush) -> np.ndarray:
    """描かれた線の太さが width（画素）になる、穂先の丸の直径。筆の線は点の重なりで直径より太く描かれる（DRAWN）"""
    width = np.asarray(width, np.float64)
    if brush is None or float(getattr(brush, "hardness", 0.0)) < HARD_FROM or float(getattr(brush, "flow", 0.0)) < 1.0:
        return np.maximum(width, 0.5)
    dia, drawn = (np.array(v) for v in zip(*(DRAWN_CRISP if getattr(brush, "crisp", False) else DRAWN)))
    return np.where(width > drawn[-1], width - (drawn[-1] - dia[-1]), np.interp(width, drawn, dia))


def _tied(pts, kept: list, own, origin) -> tuple:
    """道の端を、先に取った道の近い点までつなぐ（分かれ目で枝が幹から離れて始まらない）。つなぐ線の真ん中がなぞる所の外なら、
    つながない。両端のつなぎが同じ側へ戻る短い道（幹から突き出た短い先）は、近い方の端だけをつなぐ（両端をつなぐと、行って戻る
    輪になり、先の太さを測れない）。返すのは (つないだ道, 端ごとのつないだか)"""
    tied = [False, False]
    if not kept:
        return pts, tied
    x0, y0 = origin
    every = np.vstack([k[0] for k in kept])
    room = np.maximum(ATTACH, np.concatenate([k[1] for k in kept]) + ATTACH_ROOM)
    to = {}
    for end in ((0,) if len(pts) == 1 else (0, -1)):
        tip = pts[end]
        d = np.hypot(every[:, 0] - tip[0], every[:, 1] - tip[1])
        j = int(np.argmin(np.where(d <= room, d, np.inf)))
        if d[j] > room[j]:
            continue
        mx, my = (every[j] + tip) / 2.0
        sy, sx = int(round(my)) - y0, int(round(mx)) - x0
        if 0 <= sy < own.shape[0] and 0 <= sx < own.shape[1] and own[sy, sx]:
            to[end] = (float(d[j]), every[j])
    if len(to) == 2:
        go = [to[end][1] - pts[end] for end in (0, -1)]
        if float(go[0] @ go[1]) > 0 and float(np.hypot(*np.diff(pts, axis=0).T).sum()) < to[0][0] + to[-1][0]:
            to.pop(0 if to[0][0] > to[-1][0] else -1)
    for end, (far, at) in to.items():
        if far > 0.5:
            pts = np.vstack([at[None, :], pts]) if end == 0 else np.vstack([pts, at[None, :]])
        tied[end] = True
    return pts, tied


def _stamp(shape, pts, radius) -> np.ndarray:
    """点ごとの丸（半径 radius。画素）が覆う画素（bool。画素の真ん中が丸の中）"""
    out = np.zeros(shape, bool)
    k = int(np.ceil(float(np.max(radius)))) + 1
    span = np.arange(-k, k + 1)
    oy, ox = (a.ravel() for a in np.meshgrid(span, span, indexing="ij"))
    step = max(1, CHUNK // len(oy))
    for s in range(0, len(pts), step):
        p, r = pts[s:s + step], radius[s:s + step]
        qx = np.rint(p[:, 0]).astype(np.int64)[:, None] + ox[None, :]
        qy = np.rint(p[:, 1]).astype(np.int64)[:, None] + oy[None, :]
        on = np.hypot(qx - p[:, 0:1], qy - p[:, 1:2]) <= r[:, None]
        on &= (qx >= 0) & (qx < shape[1]) & (qy >= 0) & (qy < shape[0])
        out[qy[on], qx[on]] = True
    return out


def _paths(mask) -> list:
    """芯の升 mask（bool）を、1 本ずつの道（升の番号の点。長い順）にする"""
    out = []
    for sp in pieces(np.where(mask, 0, -1).astype(np.int32), ["line"], 1):
        out += [st.path for st in (dot(sp) if len(sp.cells) == 1 else trace(sp, mask.shape[1], 1.0))]
    return sorted(out, key=lambda p: -len(p))


def spine_ops(pc, shape, core, shade, off, mine_edge, ink, tool: str, color, px_mm: float, widest: float) -> list:
    """なぞる所の塊 pc（stroke_paths.Piece。1 画素の升）を、真ん中を通るストロークの操作にする。core はなぞる所の芯（thin）、
    shade はなぞる所だけの濃さ（0〜1）、off は手本の線全部の縁の表（edge_table）、mine_edge はなぞる所の縁の表、
    ink は手本の線の画素、widest は太さの上限"""
    from atelier.paint.brush import PRESETS
    from atelier.paint.tool_ops import BRUSH_OF, Op
    py, px = np.divmod(pc.pix, shape[1])
    y0, x0 = int(py.min()), int(px.min())
    own = np.zeros((int(py.max()) - y0 + 1, int(px.max()) - x0 + 1), bool)
    own[py - y0, px - x0] = True
    box = (slice(y0, y0 + own.shape[0]), slice(x0, x0 + own.shape[1]))
    mine = core[box] & own
    solid = own & (shade[box] >= HALF)
    brush = next((b for b in PRESETS if b.name == BRUSH_OF.get(tool, "")), None)
    lo, _hi = tool_motion.size_range_px(tool, px_mm)
    covered = np.zeros(own.shape, bool)   # 引いた線の穂先が覆う画素
    kept, ops = [], []

    def draw(pts, half, spot):
        if len(pts) > 1 and not np.any(pts != pts[0]):
            pts, half = pts[:1], half[:1]   # 動かない道は点。線として引くと、筆圧の強弱の無い線になる
        kept.append((pts, half))
        covered[spot] = True
        # 点 1 つの跡は、丸 1 つをそのままの大きさで置く（点は重ならないので、線のようには太らない）
        dia = np.maximum(2.0 * half, 0.5) if len(pts) == 1 else dab_for(2.0 * half, brush)
        size = max(min(1.0, lo), min(float(dia.max()), widest))
        if brush is not None and brush.size_pressure:
            share = np.clip(dia / size, float(brush.min_size), 1.0)
            pr = share ** (1.0 / float(getattr(brush, "size_curve", 1.0)))
        else:
            pr = np.ones(len(pts))
        # 手本の線の形（入りの細さも）は直径に入っているので、穂先の入り（描き始めの細い先）を付け直さない
        lead = float(brush.taper) * size + 1.0 if brush is not None and brush.taper > 0 else 0.0
        ops.append(Op(tool, color, size, pts, pr, "line", lead=lead))

    def take(found: list):
        for bare in found:
            pts, tied = _tied(bare + (x0, y0), kept, own, (x0, y0))
            pts, half = measure(pts, tied, own, (x0, y0), shade, off, ink, mine_edge)
            spot = _stamp(own.shape, pts - (x0, y0), half + TOUCH)
            if kept and int((spot & solid & ~covered).sum()) < GAIN_LEAST:
                continue
            draw(pts, half, spot)

    take(_paths(mine))
    # trace は、道から 3 升までのかけらを道の持ち物にする（枝にしない）。細い線から出る短い枝や、線の合流した先の短い所は、
    # どの道の穂先も届かないので、穂先の外に残った芯をもう一度道にして引く
    left = mine & ~covered
    if left.any():
        take(_paths(left))
    # 太い線の丸い先や角の外側は、滑らかにした道の穂先が届かずに残る。そこへ置ける丸のうち、残りをいちばん覆う丸まで、
    # 近い道から短く引き足す
    for spots, gain in _corners(solid & ~covered, own, mine_edge, (x0, y0)):
        if kept and gain >= CORNER_LEAST:
            at, r = spots
            every, wide = np.vstack([k[0] for k in kept]), np.concatenate([k[1] for k in kept])
            j = int(np.argmin(np.hypot(every[:, 0] - at[0], every[:, 1] - at[1])))
            pts, half = np.stack([every[j], at]), np.array([min(wide[j], r), r])
            draw(pts, half, _stamp(own.shape, pts - (x0, y0), half + TOUCH))
    return ops


def _corners(left, own, mine_edge, origin) -> list:
    """穂先の届いていない画素 left の塊ごとに、線の外へ出ずに置ける丸のうち、残りをいちばん多く覆う丸を選ぶ。
    返すのは ((真ん中の点, 半径), 新しく覆える画素の数) の列。1 つの丸で足りない塊は、足りるまで丸を足す"""
    from atelier.paint.stroke_marks import label
    out = []
    lab, n = label(left)
    if not n:
        return out
    oy, ox = np.nonzero(own)
    room = reach(np.stack([ox + origin[0], oy + origin[1]], 1), mine_edge)
    for k in (np.flatnonzero(np.bincount(lab.ravel(), minlength=n + 1)[1:] >= CORNER_LEAST) + 1).tolist():
        ly, lx = np.nonzero(lab == k)
        most = float(room.max()) + 1.0
        near = np.flatnonzero((ox >= lx.min() - most) & (ox <= lx.max() + most) & (oy >= ly.min() - most) & (oy <= ly.max() + most))
        while len(lx) >= CORNER_LEAST:
            hit = np.hypot(ox[near][:, None] - lx[None, :], oy[near][:, None] - ly[None, :]) <= room[near][:, None] + TOUCH
            gain = hit.sum(axis=1)
            best = int(np.argmax(gain + room[near] / (most + 1.0)))   # 同じ数なら大きい丸
            if gain[best] < CORNER_LEAST:
                break
            at = np.array([ox[near[best]] + origin[0], oy[near[best]] + origin[1]], np.float64)
            out.append(((at, max(float(room[near[best]]), RADIUS_LEAST)), int(gain[best])))
            lx, ly = lx[~hit[best]], ly[~hit[best]]
    return out


def _touches(mask, pix) -> bool:
    """画素 pix（平らな番号）のどれかが、mask の画素と 8 近傍で隣り合うか"""
    h, w = mask.shape
    y, x = np.divmod(np.asarray(pix), w)
    return any(bool(mask[np.clip(y + dy, 0, h - 1), np.clip(x + dx, 0, w - 1)].any()) for dy in (-1, 0, 1) for dx in (-1, 0, 1))


def _footprint(ops: list, shape, brush) -> np.ndarray:
    """操作の穂先が通る所と、その 1 画素のまわり（bool）。点ごとの穂先の太さ（筆圧で細くなる所は細い）で測る"""
    from atelier.paint.brush import pressure_width
    from atelier.paint.line_ops import NEAR_PX
    out = np.zeros(shape, bool)
    for op in ops:
        wide = np.array([1.0 if brush is None else pressure_width(brush, float(p)) for p in op.pressures])
        out |= _stamp(shape, op.points, op.size * wide / 2.0 + NEAR_PX)
    return out


def _faint(key, colors, shade, paper_rgb) -> tuple:
    """線の色の系統 key（紙は -1）から、薄い線だけを、その濃さの色の系統に分けた (key, colors)。
    split は灰色の線と黒い線を同じ無彩色の系統にまとめ、系統の色はいちばん多い濃い線の色になる。分けずに引くと、薄い灰色の線が
    黒い線になり、濃さが半分に届かない線は全部が縁とみなされて太さも測れない"""
    from PIL import Image, ImageFilter
    from atelier.paint.stroke_marks import label
    level = Image.fromarray(np.rint(shade * 255).astype(np.uint8))
    peak = np.asarray(level.filter(ImageFilter.MaxFilter(2 * FAINT_NEAR + 1))).astype(np.float32) / 255.0
    lab, n = label((key >= 0) & (peak < FAINT))
    if not n:
        return key, colors
    key, colors, seen = key.copy(), list(colors), {}
    flat = lab.ravel()
    order = np.argsort(flat, kind="stable")
    ends = np.cumsum(np.bincount(flat, minlength=n + 1))
    for i in range(1, n + 1):
        pix = order[ends[i - 1]:ends[i]]
        if len(pix) < FAINT_LEAST:
            continue
        k = int(np.bincount(key.flat[pix]).argmax())
        step = max(1, int(round(float(np.median(peak.flat[pix])) * FAINT_STEPS)))
        if (k, step) not in seen:
            part = step / FAINT_STEPS
            seen[(k, step)] = len(colors)
            colors.append(tuple(int(round(p + (c - p) * part)) for p, c in zip(paper_rgb, colors[k])))
        key.flat[pix] = seen[(k, step)]
    return key, colors


def traced_ops(sample, tool: str = "pen", color=None, start=(0.0, 0.0), only=None, wide: float = 1.0,
               size_cap: float | None = None) -> list:
    """sample（PIL の絵か RGB の配列）の線を、手本の線の太さのまま引く操作の列。only を渡すと、その画素（bool の配列）だけを描く
    （色と線の縁は、only で切る前の絵から決める。なぞる所の縁の薄い画素の色で線を引かず、切り口の先の線へ穂先をつなぐ）。
    太さは道具の実物の幅の wide 倍まで受ける（描く側のストロークで描いた同じ工程の線と同じ。pro_layers.PLAN_WIDE）"""
    from atelier.paint.brush import PRESETS
    from atelier.paint.line_ops import BIG_FIRST, SHORT_PX, bands, big_then_near, drop_covered
    from atelier.paint.tool_fit import distance_to, fit_ops, solid_share
    from atelier.paint.tool_ops import BRUSH_OF
    A = rgb_on_white(sample).copy()
    h, w = A.shape[:2]
    ink = ink_mask(A)
    if not ink.any():
        return []
    lm = lum(A)
    paper = float(np.percentile(lm, 90))
    A[~ink] = 255   # 線とみるのは十分に暗い所だけ（line_ops と同じ物差し）
    px_mm = tool_motion.px_per_mm((w, h))
    marks = split(A, np.full_like(A, 255), px_mm)
    if marks.mode == "none":
        return []
    key = np.where(ink, marks.key, -1)
    wanted = key >= 0 if only is None else (key >= 0) & np.asarray(only, bool)
    if not wanted.any():
        return []
    colors = marks.colors

    def shade_of(key, colors):
        solid = np.array([c[0] * 0.299 + c[1] * 0.587 + c[2] * 0.114 for c in colors], np.float32)
        out = np.clip((paper - lm) / np.maximum(paper - solid[np.maximum(key, 0)], 1.0), 0.0, 1.0).astype(np.float32)
        out[key < 0] = 0.0
        return out

    # 線の濃さ（0〜1）。紙の明るさを 0、その線の色（色の系統ごとの 1 色）を 1 とする。縁の画素の濃さは、線がその画素を覆う割合
    shade = shade_of(key, colors)
    if color is None:   # 1 本の鉛筆・色鉛筆で引く線は、芯の 1 色のまま
        key, colors = _faint(key, colors, shade, (paper, paper, paper))
        shade = shade_of(key, colors)
    off = edge_table(shade)
    by_color: dict = {}
    for k in np.unique(key[wanted]).tolist():
        by_color.setdefault(tuple(color) if color is not None else colors[k], []).append(k)
    area = {c: np.isin(key, ks) & wanted for c, ks in by_color.items()}
    _lo, hi = tool_motion.size_range_px(tool, px_mm)
    hi *= max(1.0, float(wide))
    if size_cap is not None:
        hi = min(hi, float(size_cap))
    brush = next((b for b in PRESETS if b.name == BRUSH_OF.get(tool, "")), None)
    widest = hi * LINE_WIDE
    if size_cap is not None:
        widest = min(widest, float(size_cap))
    lane = hi * (solid_share(brush) if brush is not None else 1.0)
    ops = []
    cur = np.asarray(start, np.float64)
    for c in sorted(by_color, key=lambda c_: -int(area[c_].sum())):
        first = len(ops)
        fat = fat_part(area[c], widest)   # 線 1 本では引けない太い所（塗った瞳、黒く塗った髪）
        lines = area[c] & ~fat
        core = thin(lines)
        own_shade = np.where(lines, shade, np.float32(0.0))
        own_edge = edge_table(own_shade)
        found = pieces(np.where(lines, 0, -1).astype(np.int32), ["line"], 1)
        # 残す線の縁にくっついた 1〜2 画素のかけらは、手本の縁の揺れ。筆を出すと、線の脇に黒い点が付く
        rest = ink & ~area[c]
        found = [pc for pc in found if len(pc.pix) >= GAIN_LEAST or not _touches(rest, pc.pix)]
        if ops:
            # 先に描いた色の線の縁にある、色の違う小さなかけらには筆を出さない（隣の線を引けば同じ所に色が付く。line_ops の
            # drop_covered と同じ考え）
            near = _footprint(ops, (h, w), brush)
            found = [pc for pc in found if pc.span >= SHORT_PX or not near.flat[pc.pix].all()]
        # ラフ画（鉛筆）は人と同じく大きな形から描き、細かい所はあとにする。ほかの線の道具は近い順（line_ops と同じ）
        for pc in (big_then_near(found, cur) if tool in BIG_FIRST else order_near(found, cur)):
            got = spine_ops(pc, (h, w), core, own_shade, off, own_edge, ink, tool, c, px_mm, widest)
            ops += got
            if got:
                cur = got[-1].points[-1]
        if fat.any():
            rows = [stroke_to_op(st, tool, c, "line", w, size_cap=size_cap, px_mm=px_mm, wide=wide)
                    for st in bands(pieces(np.where(fat, 0, -1).astype(np.int32), ["fill"], 1), (h, w), lane, cur)]
            ops += drop_covered(rows, (h, w))   # 帯の端の短い切れ端は、隣の帯を引けば同じ所に色が付く
            cur = ops[-1].points[-1]
        if tool not in BIG_FIRST and len(ops) - first > 1:
            # 線の密集した所は、その場所の線を全部描き終えてから、近い次の場所へ移る（line_ops と同じ順）
            part = ops[first:]
            seq = order_by_place([o.points[0] for o in part], [o.points[-1] for o in part],
                                 [o.points[len(o.points) // 2] for o in part], (w, h),
                                 start=ops[first - 1].points[-1] if first else start)
            ops[first:] = [part[i] for i in seq]
            cur = ops[-1].points[-1]
    if ops:
        # はみ出さない: 手本の線（とその 1 画素のまわり）の外には穂先を掛けない（line_ops と同じ守り）
        from atelier.paint.stroke_marks import dilate
        ops = fit_ops(ops, distance_to(~dilate(ink, 1), widest / 2.0 + 3), {b.name: b for b in PRESETS})
    return ops
