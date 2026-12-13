"""道具の穂先を、描いてはいけない所に掛けない（はみ出さない）ように、操作（tool_ops.Op）の太さと筆圧を合わせる。

人は塗る所の縁では筆を立てて細くし、隣の色や紙の白に掛からないように運ぶ。はみ出してから消しゴムで消すと、
消しゴムが隣の正しい色まで削り、また描き直すことになった（描いてから消す動き）。そこで、描く前に
「描いてはいけない所（forbidden）」までの距離を測り、穂先の丸（点の縁の薄い所まで）がそこに届かないように、
点ごとの筆圧で穂先を細くする。細くできない所（筆の一番細い太さでも届く所）は、そこで筆を上げてストロークを切る。
切った所に残った塗り残しは、比べたあと（refine_ops）に細い道具で描き足す。

点の丸の縁: brush.Dabs._make の点は、半径 R の外で濃さ 0、半径 R·(1+硬さ)/2 で半分。だから描いてはいけない画素の
真ん中が R より遠ければ、その画素には色が付かない（画素の広がりの分 MARGIN を引く）。
距離は正方形と十字を交互に使って太らせた回数（八角形で近い距離。scipy は配る版に無いので numpy だけで測る）。
"""
from __future__ import annotations

import numpy as np

from atelier.paint.stroke_marks import _shift_or

MARGIN = 0.6    # 描いてはいけない画素の真ん中から、穂先の丸の縁までに空ける幅（画素の広がりと点の位置の端数）


def _grow(mask: np.ndarray, square: bool) -> np.ndarray:
    if square:
        return _shift_or(_shift_or(mask, 1, 0), 1, 1)
    out = _shift_or(mask, 1, 0)
    out |= _shift_or(mask, 1, 1)
    return out


def distance_to(forbidden: np.ndarray, rmax: float) -> np.ndarray:
    """画素ごとの、描いてはいけない画素（bool）までの距離（画素。描いてはいけない画素は 0）。rmax より遠い所は rmax + 1"""
    forbidden = np.asarray(forbidden, bool)
    h, w = forbidden.shape
    far = float(rmax) + 1.0
    dist = np.full((h, w), far, np.float32)
    if not forbidden.any():
        return dist
    dist[forbidden] = 0.0
    reach = forbidden.copy()
    k = 0
    while k < int(np.ceil(rmax)) + 1:
        k += 1
        nxt = _grow(reach, square=(k % 2 == 0))
        new = nxt & ~reach
        if not new.any():
            break
        dist[new] = float(k)
        reach = nxt
    return dist


def solid_share(brush) -> float:
    """点の半径のうち、1 つの点でほぼ塗りつぶせる所の割合（硬さから。縁の薄い所を除く）"""
    h = max(0.0, min(1.0, float(getattr(brush, "hardness", 1.0))))
    return max(0.3, (1.0 + h) / 2.0 - 0.35 * (1.0 - h))


def _at(dist: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """点の位置の距離を、まわりの 4 画素の真ん中の距離から線形に補って読む。一番近い画素の値で読むと、点が画素の中で
    描いてはいけない側へ寄っている分（最大 0.7 画素）を見落とし、隣の白い画素に薄い色が付いた"""
    h, w = dist.shape
    x = np.clip(pts[:, 0], 0.0, w - 1.0)
    y = np.clip(pts[:, 1], 0.0, h - 1.0)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
    fx, fy = x - x0, y - y0
    top = dist[y0, x0] * (1 - fx) + dist[y0, x1] * fx
    bot = dist[y1, x0] * (1 - fx) + dist[y1, x1] * fx
    return top * (1 - fy) + bot * fy


def densify(points: np.ndarray, pressures: np.ndarray, step: float):
    """点の間を step 画素より細かくする（間の点でも穂先の太さを確かめるため）"""
    if len(points) < 2:
        return points, pressures
    # 区間ごとの Python の繰り返しをやめ、全部の区間を 1 度に作る（式は区間ごとと同じなので値も同じ）。
    # 実寸の絵の描き足しでは 1 回に数千本の操作があり、区間ごとの繰り返しが目立った
    a, b = points[:-1], points[1:]
    d = b - a
    n = np.maximum(1, np.ceil(np.hypot(d[:, 0], d[:, 1]) / max(0.5, step)).astype(np.int64))
    seg = np.repeat(np.arange(len(n)), n)
    k = np.arange(len(seg)) - np.repeat(np.cumsum(n) - n, n) + 1
    t = k / n[seg]
    pr = np.asarray(pressures)
    out_p = a[seg] + d[seg] * t[:, None]
    out_r = pr[:-1][seg] + (pr[1:] - pr[:-1])[seg] * t
    return np.vstack([points[:1], out_p]), np.concatenate([pressures[:1], out_r])


def fit_ops(ops: list, dist: np.ndarray, brushes: dict) -> list:
    """ops を、描いてはいけない所までの距離 dist に合わせる。brushes は {ブラシの名前: brush.Brush}（PRESETS）。
    穂先が届いてしまう所は、そこだけ細い太さに替えたストロークにする（筆を上げて、細い筆で続きを運ぶ）。太さは 2 倍ごとの段で
    分け、同じ段の続く所を 1 本にする。筆圧は変えない（筆圧を下げて細くすると、筆圧で濃さの変わる筆は色が薄くなり、
    縁に薄い筋が残った）。点の一番細い太さ（0.5 画素）でも届く所では筆を上げる。返すのは新しい操作の列（色・道具は変えない）"""
    from atelier.paint.tool_ops import Op
    out = []
    for op in ops:
        b = brushes.get(op.brush)
        if b is None:
            out.append(op)
            continue
        R = op.size / 2.0
        pts, prs = densify(op.points, op.pressures, max(0.75, R / 3.0))
        pts = steer(dist, pts)
        room = np.maximum(0.0, _at(dist, pts) - MARGIN)    # その点で穂先の丸に許される半径
        k = np.maximum(float(b.min_size), prs) if b.size_pressure else np.ones(len(prs))
        size_i = np.minimum(op.size, 2.0 * room / np.maximum(k, 1e-6))
        if np.all(size_i >= op.size - 1e-9):
            out.append(op)
            continue
        ok = size_i * k >= 0.5
        band = np.where(size_i >= op.size - 1e-9, 99, np.floor(np.log2(np.maximum(size_i, 0.25))))
        band[~ok] = -99
        if op.kind == "fill":
            # 塗りは、区間ごとに自分の太さより短い所だけを細い方へそろえる。1 本の筆の太さ（太い筆で 36 画素ほど）より短い所を
            # 全部そろえると、形の中ほどの太い区間まで縁の細い区間にそろい、脚や髪の面が 1 画素の筆だけで塗られた
            # （そのあとの描き足しと画素合わせが細い筆で何千本も往復し、プリンターの印字のように見えた）
            band = merge_short_runs(band, pts, SHORT_RUN_PX, full=op.size)
        else:
            band = merge_short_runs(band, pts, max(SHORT_RUN_PX, op.size))
        start = 0
        for i in range(1, len(pts) + 1):
            if i < len(pts) and band[i] == band[start]:
                continue
            if band[start] != -99:
                s = float(op.size if band[start] == 99 else max(0.5, size_i[start:i].min()))
                out.append(Op(op.tool, op.color, s, pts[start:i], prs[start:i], op.kind))
            start = i
    return out


STEER_TO = 1.0    # 描いてはいけない所までの距離がこれより近い点は、遠ざかる向きへずらす（私の推測の値）
STEER_MAX = 1.0   # 1 つの点をずらす道のりの上限（画素）。縁を通る線が形から離れない


def steer(dist: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """縁を通る道の点のうち、描いてはいけない所にほとんど触れる点を、離れる向きへ少しだけずらす（人が縁で筆先を内へ寄せる）。
    前は、そういう点で 1〜3 画素ずつ筆を上げ、縁の一周が 1 画素ほどの短いかけらに切れて、点を打って飛び回るように見えた"""
    pts = np.asarray(pts, np.float64).copy()
    if not len(pts):
        return pts
    h_ = 0.5
    for _ in range(int(STEER_MAX / 0.25)):
        d = _at(dist, pts)
        low = d < STEER_TO
        if not low.any():
            break
        p = pts[low]
        m = len(p)
        # 4 つの向きの読みを 1 回にまとめる（_at は点ごとの式なので、まとめても値は同じ）
        v = _at(dist, np.concatenate([p + (h_, 0.0), p - (h_, 0.0), p + (0.0, h_), p - (0.0, h_)]))
        gx = v[:m] - v[m:2 * m]
        gy = v[2 * m:3 * m] - v[3 * m:]
        n = np.hypot(gx, gy)
        move = n > 1e-6
        idx = np.nonzero(low)[0][move]
        pts[idx, 0] += 0.25 * gx[move] / n[move]
        pts[idx, 1] += 0.25 * gy[move] / n[move]
    return pts


SHORT_RUN_PX = 4.0   # 太さを替えて切った区間がこれより短ければ、隣の細い方の区間に入れる（1 本の線を短いかけらに切らない）


def merge_short_runs(band: np.ndarray, pts: np.ndarray, shortest: float = SHORT_RUN_PX, full: float | None = None) -> np.ndarray:
    """太さの段（band）の続く区間のうち、道のりが shortest（既定は SHORT_RUN_PX。fit_ops は筆の太さ）より短い所を、隣の区間の細い方（段の小さい方）にそろえる。
    筆を上げる所（-99）は変えない（そこは一番細い太さでも届く所）。細い方へそろえるので、はみ出しは増えない。
    full（元の太さ）を渡すと、区間ごとの長さの下限を、その区間の太さ（段 b は 2**b 画素、99 は full）の 1.5 倍（full まで）と
    shortest の大きい方にする（太さの 1 倍では、太い区間が短いかけらの点になって増えた。1.5 は私の推測）"""
    band = band.copy()
    if len(band) < 3:
        return band
    seg = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    for _ in range(4):
        cuts = np.nonzero(np.diff(band))[0] + 1
        starts = np.concatenate([[0], cuts])
        ends = np.concatenate([cuts, [len(band)]])
        changed = False
        for i, (a, b) in enumerate(zip(starts, ends)):
            if band[a] == -99 or len(starts) == 1:
                continue
            need = shortest if full is None else max(shortest, min(full, 1.5 * (full if band[a] == 99 else 2.0 ** band[a])))
            if seg[b - 1] - seg[a] >= need:
                continue
            nb = [band[starts[i - 1]]] if i > 0 else []
            nb += [band[starts[i + 1]]] if i + 1 < len(starts) else []
            nb = [v for v in nb if v != -99]
            if not nb:
                continue
            v = min(nb + [band[a]])
            if v != band[a]:
                band[a:b] = v
                changed = True
            elif any(x != v for x in nb):
                continue
        if not changed:
            break
    return band


def _runs(ok: np.ndarray):
    """True の続く区間 [(始め, 終わり)]"""
    if not len(ok):
        return []
    edges = np.diff(np.concatenate([[0], ok.astype(np.int8), [0]]))
    starts = np.nonzero(edges == 1)[0]
    ends = np.nonzero(edges == -1)[0]
    return list(zip(starts.tolist(), ends.tolist()))
