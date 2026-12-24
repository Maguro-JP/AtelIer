"""場面（人物のいない部屋・廊下・風景）の線画の道の仕上げ: 弱い縁で切れた端を、元の絵の同じ縁に沿ってつなぐ。

trace_lines の色の境は、絵全体で同じ強さのしきい値で拾う。家具の角の下や陰の中では、物の縁が同じ辺の途中で弱くなり、そこで線が切れた。
しきい値を下げると壁の濃淡まで線になるので、すでにある線の浮いた端からだけ、周りより強い縁をたどる（B-550）。
線は足すだけで、消さない（日だまりの縁を外す処理は、戸棚の板の辺や壁の絵の地平線まで光と読んだのでやめた）。
人物の絵の線はここを通らない"""
from __future__ import annotations

import math

from atelier.ai import trace_lines

REACH = 0.08       # 浮いた端から探す距離の上限（割合、短い辺。768 画素の絵で 61 画素。私の推測）
TOUCH = 3          # ほかの線がこの画素の内にある端は、つながっている端とみる（絵の縁も同じ）
STEP_SIGMA = 1.2   # 色の変わり方を測るぼかし（画素。trace_lines の EDGE_SIGMA より細かく、縁の真上を通す。私の推測）
WEAK = 0.7         # 縁とみる色の変わり方の下限（Lab、1 画素あたり。私の推測）
OVER = 1.5         # 縁とみる強さの、周り（26 画素四方の中央値）との比の下限。布や木目のむらを縁と読まない（私の推測）
SHARE = 0.75       # つなぐ道の画素のうち、縁の上にある割合の下限（私の推測）
BACK = -0.35       # 端の向きとの揃い（cos）がこれより小さい、後ろへ戻る道は探さない（角は 110 度まで曲がれる。私の推測）
DETOUR = 1.35      # つなぐ道の長さの、両端の間に対する比の上限（私の推測）
SIDE = 4           # 線の両脇の面の色を測る、線からの離れ（画素。私の推測）
RUN = 14           # つなぐ前の線の、色を比べる終わりの長さ（画素。私の推測）
SAME = 0.5         # 同じ縁とみる、色の変わる向きの揃い（cos。60 度まで。私の推測）


def _color_change(reference):
    """1 画素あたりの色の変わり方（Lab）と、少しならした絵の色（Lab）"""
    import numpy as np
    from scipy.ndimage import gaussian_filter
    from skimage.color import rgb2lab

    lab = rgb2lab(np.asarray(reference.convert("RGB"), np.float32) / 255.0)
    total = sum(gaussian_filter(lab[..., c], STEP_SIGMA, order=order) ** 2 for c in range(3) for order in ((0, 1), (1, 0)))
    return np.sqrt(np.asarray(total)), gaussian_filter(lab, (1, 1, 0))


def _across(color, path):
    """道の点ごとの、左の面・線の上・右の面の色（Lab）"""
    import numpy as np
    from scipy.ndimage import map_coordinates

    at = np.asarray(trace_lines._dense(path), float)
    i = np.arange(len(at))
    way = at[np.minimum(i + 3, len(at) - 1)] - at[np.maximum(i - 3, 0)]
    way /= np.maximum(np.hypot(*way.T), 1e-6)[:, None]
    return [np.stack([map_coordinates(color[..., c], [at[:, 1] + way[:, 0] * off, at[:, 0] - way[:, 1] * off], order=1, mode="nearest")
                      for c in range(3)], 1) for off in (-SIDE, 0, SIDE)]


def same_edge(color, path, added):
    """path の終わりから延びる added が、path と同じ縁の続きか。
    縁の強さだけをたどると、窓の先からアーチへ、壁飾りから板の継ぎ目へと、触れ合う別の物の縁へ乗り移る。同じ縁なら、弱くなっても、
    片側の面からもう片側の面への色の変わり方（どちらが明るいか、線の上だけが暗いか）の向きは続くので、数画素ごとに向きを比べる"""
    import numpy as np

    def alike(a, b):
        return a @ b >= SAME * np.linalg.norm(a) * np.linalg.norm(b)

    left, on, right = _across(color, added)
    if len(left) <= 2 * SIDE:
        return True   # 両端の線の色が混ざって測れない、短いすき間
    left, on, right = (part[2:-3] for part in (left, on, right))   # 行き先の線の色が混ざる所は比べない
    was_left, was_on, was_right = (part[-RUN:].mean(0) for part in _across(color, path))
    was = np.r_[was_left - was_on, was_right - was_on]
    for some in np.array_split(np.arange(len(left)), max(1, round(len(left) / 7))):
        a, line, b = left[some].mean(0), on[some].mean(0), right[some].mean(0)
        if not alike(np.r_[a - line, b - line], was) or not alike(a - b, was_left - was_right):
            return False
    return True


def _cells(points, shape):
    import numpy as np

    x, y = np.rint(np.asarray(trace_lines._dense(points))).astype(int).T
    return y.clip(0, shape[0] - 1), x.clip(0, shape[1] - 1)


def _heading(path, reach=8.0):
    """道の終わりの向き（長さ 1）"""
    k, run = len(path) - 1, 0.0
    while k > 0 and run < reach:
        run += math.dist(path[k][:2], path[k - 1][:2])
        k -= 1
    dx, dy = path[-1][0] - path[k][0], path[-1][1] - path[k][1]
    long = math.hypot(dx, dy) or 1.0
    return dx / long, dy / long


def join(reference, paths):
    """paths の浮いた端（ほかの線にも絵の縁にも触れない端）を、元の絵の縁に沿って、いちばん近い線か絵の縁まで延ばした物。並びと本数は変えない。
    たどる先に縁が続いていないか、別の物の縁へ乗り移るなら延ばさない"""
    import numpy as np
    from scipy.ndimage import median_filter
    from skimage.graph import MCP_Geometric

    paths = [[tuple(p[:2]) for p in path] for path in paths]
    change, color = _color_change(reference)
    h, w = shape = change.shape
    reach = max(4, int(REACH * min(h, w)))
    around = np.repeat(np.repeat(median_filter(change[::2, ::2], 13), 2, 0), 2, 1)[:h, :w]
    level = np.maximum(around * OVER, WEAK)
    edge = change >= level
    cost = (0.15 + np.clip(change / level, 0.0, 2.5) / 2.5) ** -1.5
    owner = np.full(shape, -1)
    for i, path in enumerate(paths):
        owner[_cells(path, shape)] = i
    for i in range(len(paths)):
        if math.dist(paths[i][0], paths[i][-1]) < TOUCH:
            continue   # 閉じた輪
        for at_end in (False, True):
            path = paths[i] if at_end else paths[i][::-1]
            x, y = (int(round(v)) for v in path[-1])
            if min(x, y, w - 1 - x, h - 1 - y) <= TOUCH:
                continue
            by = owner[max(0, y - TOUCH):y + TOUCH + 1, max(0, x - TOUCH):x + TOUCH + 1]
            if ((by >= 0) & (by != i)).any():
                continue
            top, left = max(0, y - reach), max(0, x - reach)
            box = slice(top, y + reach + 1), slice(left, x + reach + 1)
            local, mine = cost[box].copy(), owner[box]
            yy, xx = np.indices(local.shape)
            dy, dx = yy + top - y, xx + left - x
            far = np.hypot(dx, dy)
            tx, ty = _heading(path)
            # 自分の線は、端に続く所だけを避ける。輪になりかけた 1 本の線（箱の一周）は、角で向かい合う自分の反対の端へつなぐ
            tail = np.zeros(shape, bool)
            tail[tuple(part[::-1][:2 * reach] for part in _cells(path, shape))] = True
            tail = tail[box]
            local[(far > 1.5) & ((dx * tx + dy * ty < BACK * far) | tail | (far > reach))] = -1.0   # MCP は負の画素を通らない
            search = MCP_Geometric(local)
            spent, _ = search.find_costs([(y - top, x - left)])
            goal = (mine >= 0) & ~tail
            goal |= (yy + top == 0) | (xx + left == 0) | (yy + top == h - 1) | (xx + left == w - 1)
            goal &= np.isfinite(spent)
            if not goal.any():
                continue
            found = search.traceback(np.unravel_index(np.where(goal, spent, np.inf).argmin(), spent.shape))
            ys, xs = np.asarray(found).T
            ys, xs = ys + top, xs + left
            run = float(np.hypot(np.diff(ys), np.diff(xs)).sum())
            if run > DETOUR * math.hypot(ys[-1] - ys[0], xs[-1] - xs[0]) + TOUCH or edge[ys, xs].mean() < SHARE:
                continue
            added = trace_lines.fit([path[-1]] + [(float(a), float(b)) for a, b in zip(xs[1:], ys[1:])])   # 画素の段を消す
            if not same_edge(color, path, added):
                continue
            path = path + added[1:]
            paths[i] = path if at_end else path[::-1]
            free = owner[ys, xs] < 0
            owner[ys[free], xs[free]] = i
    return paths
