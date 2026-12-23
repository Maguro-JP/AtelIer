"""線の道の組を、囲みの中だけ別の組に差し替える。

線画を直すと、直した所の道だけが古くなる。絵の全部を画素からなぞり直すと、目・口・前髪のような細かい線が、直していない所でも
落ちた（B-518）。直していない所の道はそのまま持ち、直した所の道だけを差し替えて、境目でつなぐ。"""
from __future__ import annotations

import math

JOIN = 6.0       # 境目でつなぐ、切り口どうしの離れの上限（画素。私の推測）
SPECK = 5.0      # なぞり直した道のうち、これより短い物は引かない（画素。trace_lines.CORE_LEAST と同じ。太いペンでは点に見える。B-523）
SHORT = 3.0      # つながらなかった切れ端のうち、これより短い物は引かない（画素。私の推測）


def _runs(path, inside, want):
    """道のうち、囲みの中（want が偽なら外）を走る続きごとの [点の列, 始まりが切り口か, 終わりが切り口か]"""
    h, w = inside.shape
    out, cur, last = [], [], len(path) - 1
    for i, p in enumerate(path):
        y, x = min(max(round(p[1]), 0), h - 1), min(max(round(p[0]), 0), w - 1)
        if bool(inside[y, x]) == want:
            if not cur:
                out.append([cur := [], i > 0, False])
            cur.append(p)
        elif cur:
            out[-1][2] = True
            cur = []
    if out and cur and out[-1][0] and out[-1][0][-1] is path[last]:
        out[-1][2] = False
    return out


def _dense(path):
    """点の間を 1 画素より細かくした道（点の間が広い道でも、囲みの境目で切れるようにする）"""
    out = [tuple(path[0][:2])]
    for a, b in zip(path, path[1:]):
        n = max(1, math.ceil(math.dist(a[:2], b[:2])))
        out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1)]
    return out


def _length(path):
    return sum(math.dist(a[:2], b[:2]) for a, b in zip(path, path[1:]))


def splice(old, old_major, new, new_major, inside):
    """old の道の囲みの外と、new の道の囲みの中を合わせた (道の組, 主の線の数)。inside は bool の配列。
    囲みに触らない old の道は、同じ物をそのまま返す。道の種類（顔の線の印）は残す"""
    whole, parts = [], []   # parts は [点の列, 始まりが切り口か, 終わりが切り口か, 種類, 主の線か]
    for paths, major, want in ((old, old_major, False), (new, new_major, True)):
        for n, path in enumerate(paths):
            if len(path) < 2 or (want and _length(path) < SPECK):
                continue
            runs = _runs(_dense(path), inside, want)
            if len(runs) == 1 and not runs[0][1] and not runs[0][2]:
                whole.append((path, n < major))
            else:
                parts += [[*r, type(path), n < major, want] for r in runs]
    # 切り口どうしを、近い組から 1 対 1 でつなぐ（外の道と中の道の組だけ）
    ends = [(i, e) for i, p in enumerate(parts) for e in (0, 1) if p[1 + e]]
    tip = {(i, e): parts[i][0][-e] for i, e in ends}
    pairs = sorted((math.dist(tip[a], tip[b]), a, b) for a in ends for b in ends
                   if not parts[a[0]][5] and parts[b[0]][5] and math.dist(tip[a], tip[b]) <= JOIN)
    link = {}
    for _d, a, b in pairs:
        if a not in link and b not in link:
            link[a], link[b] = b, a
    seen = set()

    def walk(i, enter):
        """切り口 enter から入って、つながる先まで順に並べた (点の列, 番号の列)"""
        pts, ids = [], []
        while i not in seen:
            seen.add(i)
            ids.append(i)
            pts += parts[i][0] if enter == 0 else parts[i][0][::-1]
            nxt = link.get((i, 1 - enter))
            if nxt is None:
                break
            i, enter = nxt
        return pts, ids

    starts = [(i, e) for i in range(len(parts)) for e in (0, 1) if (i, e) not in link]
    for i, e in starts + [(i, 0) for i in range(len(parts))]:   # 最後は、両端ともつながった輪
        if i in seen:
            continue
        pts, ids = walk(i, e)
        if len(pts) < 2 or (len(ids) == 1 and _length(pts) < SHORT):
            continue
        kind = next((parts[k][3] for k in ids if parts[k][3] is not list), list)
        whole.append((kind(pts), any(parts[k][4] for k in ids)))
    whole.sort(key=lambda t: not t[1])   # 主の線が先（並びの決まり。同じ組の中の順は変えない）
    return [p for p, _ in whole], sum(m for _, m in whole)
