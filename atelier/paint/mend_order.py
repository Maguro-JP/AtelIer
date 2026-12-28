"""線の直しの順を決める。間違えた線を 1 本ぶん消したら、すぐその場に正しい線を引き、それから次の 1 本へ進む。

消す線（紙の色の覆い・消しゴム）を初めにまとめて置くと、描く前に全部消したように見え、消えたままの所が絵じゅうに残る。
長い線は、覆いの切れ目（長くても PIECE 画素）ごとに区切り、区切りごとに「その場の消し → その場の線」を繰り返す。引く線の無い消し（余分な線）は、一番近い線を
引く番の直前に 1 本ずつ置く。
"""
from __future__ import annotations

import numpy as np

PIECE = 128.0   # 1 回に消して引き直す長さの目安（画素。短い髪の線 1 本ほど。私の推測）
SHORT = 8.0    # 消す線を区切るとき、これより短い切れ端は作らない（画素。点を打たない。私の推測）
FAR = 24.0     # 引く線からこれより離れた消しは、引き直す線の無い余分な線とみて、区切らずに 1 本で消す（画素。私の推測）
BLEED = 1.0    # 穂先の縁のにじみが、線の太さの外へ届く幅（画素。私の推測）


def dots(op) -> tuple:
    """1 本の道を 1 画素ほどの間の点にする。返すのは (道のり, 点)"""
    at = np.linspace(0.0, op.length, max(2, int(op.length) + 1))
    return at, np.column_stack([np.interp(at, op.arc, op.points[:, k]) for k in (0, 1)])


def part(op, a: float, b: float):
    """1 本の、道のり a から b まで。筆圧と太さは変えない。途中から始まる分は、線の始めからの長さ（lead）を持たせる（穂先の入りを
    やり直さない）"""
    from atelier.paint.tool_ops import Op
    if a <= 0.0 and b >= op.length:
        return op
    at = np.concatenate([[a], op.arc[(op.arc > a) & (op.arc < b)], [b]])
    pts = np.column_stack([np.interp(at, op.arc, op.points[:, k]) for k in (0, 1)])
    return Op(op.tool, op.color, op.size, pts, np.interp(at, op.arc, op.pressures), op.kind, group=op.group, lead=op.lead + a)


def _tree(draws: list):
    """引く線の全部の点の木と、点ごとの線の番号・道のり"""
    from scipy.spatial import cKDTree
    paths = [dots(op) for op in draws]
    who = np.repeat(np.arange(len(draws)), [len(p) for _at, p in paths])
    return cKDTree(np.concatenate([p for _at, p in paths])), who, np.concatenate([at for at, _p in paths])


def _bits(op, tree, who, arcs) -> list:
    """覆い 1 本を、その場の引く線ごとに区切る。返すのは [(引く線の番号, その線の道のりの始め, 終わり, 覆いの切れ端)]。
    引く線の無い余分な線は、区切らずに (番号, 一番近い道のり, None, 覆い) の 1 つにする"""
    at, mine = dots(op)
    far, k = tree.query(mine)
    if float(np.median(far)) > FAR:
        n = k[int(np.argmin(far))]
        return [(int(who[n]), float(arcs[n]), None, op)]
    i, s = who[k], arcs[k]
    cuts = [0]
    turn = (np.diff(i) != 0) | (np.abs(np.diff(s)) > SHORT)   # 近い線が替わる所・同じ線の離れた所へ移る所
    for c in range(1, len(at)):
        if (turn[c - 1] and at[c] - at[cuts[-1]] >= SHORT or at[c] - at[cuts[-1]] >= PIECE) and op.length - at[c] >= SHORT:
            cuts.append(c)
    out = []
    for a, b in zip(cuts, cuts[1:] + [len(at) - 1]):
        own = int(np.bincount(i[a:b + 1]).argmax())
        near = s[a:b + 1][i[a:b + 1] == own]
        out.append((own, float(near.min()), float(near.max()), part(op, float(at[a]), float(at[b]))))
    return out


def woven(covers: list, draws: list) -> list:
    """間違えた線を覆う線 covers と、今の手本の線 draws を、1 本ぶんずつ「覆う → すぐそこを引く」順に並べる。draws の順は変えない。
    どの 1 本も手本と合っている画素を変えない（line_aim）頼みに使う。覆いが、先に引いた線の上を通ってもよい"""
    if not covers or not draws:
        return covers + draws
    tree, who, arcs = _tree(draws)
    mine: dict = {}   # 引く線の番号 → その線のそばの覆い
    for op in covers:
        for own, a, b, bit in _bits(op, tree, who, arcs):
            mine.setdefault(own, []).append((a, b, bit))
    out = []
    for i, op in enumerate(draws):
        groups = []   # [区切りの始め, 覆いの終わり, 覆いの表]。覆いの切れ目で引く線も区切る
        for a, b, bit in sorted(mine.get(i, ()), key=lambda g: g[0]):
            if b is None and groups:
                groups[-1][2].insert(0, bit)   # 引く線の無い余分な線は、その場の消しと引きの間に挟まない（消した所を待たせない）
                continue
            b = a if b is None else b
            if groups and (a < groups[-1][1] and a - groups[-1][0] < PIECE or a - groups[-1][0] < 2 * SHORT):
                groups[-1][1] = max(groups[-1][1], b)
                groups[-1][2].append(bit)
            else:
                groups.append([a, b, [bit]])
        if len(groups) > 1 and op.length - groups[-1][0] < 2 * SHORT:
            last = groups.pop()   # 引く線の終わりの短い切れ端は分けない
            groups[-1][2] += last[2]
        starts = [0.0] + [g[0] for g in groups[1:]] + [op.length]
        for g, a, b in zip(groups or [[0, 0, []]], starts, starts[1:]):
            out += g[2] + [part(op, a, b)]
    return out


def beside(rubs: list, draws: list) -> list:
    """消しゴムの線 rubs と描き足す線 draws を、消したらすぐそこを描く順に並べる。消しゴムは描いた線も消すので、穂先が掛かる線の
    うち一番先に引く線の直前に置く（引いた線をあとから削らない）。どの線にも掛からない消しは、一番近い線の直前に置く"""
    if not rubs or not draws:
        return rubs + draws
    from scipy.spatial import cKDTree
    tree, who, _arcs = _tree(draws)
    half = np.array([float(op.size) / 2.0 for op in draws])
    before: dict = {}
    for op in rubs:
        _at, mine = dots(op)
        r = float(op.size) / 2.0 + BLEED
        close = tree.sparse_distance_matrix(cKDTree(mine), r + float(half.max()), output_type="coo_matrix")
        hit = who[close.row][close.data <= r + half[who[close.row]]]
        if len(hit):
            at = int(hit.min())
        else:
            far, k = tree.query(mine)
            at = int(who[k[int(np.argmin(far))]])
        before.setdefault(at, []).append(op)
    out = []
    for i, op in enumerate(draws):
        out += before.get(i, []) + [op]
    return out
