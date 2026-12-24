"""場面（人物のいない部屋・廊下・風景）の線画の道の仕上げ: 弱い縁で切れた端を元の絵の縁に沿ってつなぎ、日だまりの縁を外す。

trace_lines の色の境は、絵全体で同じ強さのしきい値で拾う。家具の角の下や陰の中では、物の縁が同じ辺の途中で弱くなり、そこで線が切れた。
しきい値を下げると壁の濃淡まで線になるので、すでにある線の浮いた端からだけ、周りより強い縁をたどる（B-550）。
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

LIGHT_LEVELS = range(60, 96, 3)   # 日だまりを探す明るさ（Lab の L）の段
LIGHT_EDGE = 4.2   # 塊の縁にも中にも、これより強い色の変わり（Lab、1 画素あたり）がほとんど無ければ光とみる。寝室の布の日だまりが 3.6、
                   # 同じ絵の枕・電灯・椅子の座面が 4.7 以上（私の推測）
LIGHT_PEAK = 5.0   # 塊の中が縁よりこれ（L）以上明るい（淡いむらを塊と数えない。私の推測）
LIGHT_SMALL, LIGHT_BIG = 0.02, 0.01   # 塊の大きさ: 一辺の下限（割合、短い辺）と、広さの上限（割合、絵の広さ。私の推測）
LIGHT_RIM = 6      # 塊からこの画素の内を通る線を、塊の縁とみる
LIGHT_ON = 0.6     # 線の点のこの割合より多くが塊の縁なら引かない（私の推測）
LIGHT_FLAT = 0.05  # 弦からの離れがこの割合より小さく、塊の外まで続く線は、まっすぐな物の辺とみて残す（日だまりの縁は丸い。私の推測）
LIGHT_DRAWN = 2.0  # 両脇よりこれ（L）以上暗い線は描かれた線（タイルの目地、布の縫い目）とみて残す（私の推測）


def _color_change(reference):
    """1 画素あたりの色の変わり方（Lab）と、少しならした明るさ"""
    import numpy as np
    from scipy.ndimage import gaussian_filter
    from skimage.color import rgb2lab

    lab = rgb2lab(np.asarray(reference.convert("RGB"), np.float32) / 255.0)
    total = sum(gaussian_filter(lab[..., c], STEP_SIGMA, order=order) ** 2 for c in range(3) for order in ((0, 1), (1, 0)))
    return np.sqrt(np.asarray(total)), gaussian_filter(lab[..., 0], 1.5)


def light_spots(reference):
    """日だまり（周りじゅうへ、縁を持たずに暗くなる明るい塊）の所（bool の配列）。
    1 本の線の両脇だけを見ると、寝台の下のぼけた角と日だまりの縁は同じ坂に見えるので、塊の周りと中の全部に縁が無いことで見分ける"""
    import numpy as np
    from scipy.ndimage import binary_dilation, binary_fill_holes, find_objects, label, maximum_filter

    change, light = _color_change(reference)
    change = maximum_filter(change, 5)
    h, w = light.shape
    found = np.zeros((h, w), bool)
    rim = LIGHT_RIM
    for level in LIGHT_LEVELS:
        groups, count = label(light > level)
        sizes = np.bincount(groups.ravel(), minlength=count + 1)
        boxes = find_objects(groups)
        for i in np.flatnonzero((sizes >= (LIGHT_SMALL * min(h, w)) ** 2) & (sizes <= LIGHT_BIG * w * h)):
            if i == 0:
                continue
            down, across = boxes[i - 1]
            if down.start < rim or across.start < rim or down.stop > h - rim or across.stop > w - rim:
                continue   # 絵の縁で切れた塊は、周りじゅうを見られない
            box = slice(down.start - rim, down.stop + rim), slice(across.start - rim, across.stop + rim)
            spot = binary_fill_holes(groups[box] == i)
            if (np.percentile(change[box][binary_dilation(spot, iterations=2)], 90) < LIGHT_EDGE
                    and np.percentile(light[box][spot], 95) - level >= LIGHT_PEAK):
                found[box] |= spot
    return found


def _straight(path):
    (ax, ay), (bx, by) = path[0][:2], path[-1][:2]
    chord = math.dist((ax, ay), (bx, by))
    return chord > 1.0 and max(abs((p[0] - ax) * (by - ay) - (p[1] - ay) * (bx - ax)) for p in path) / chord < LIGHT_FLAT * chord


def without_light(reference, paths, spots=None):
    """paths から、日だまりの縁と、日だまりの中の線を外した物。塊の外まで続くまっすぐな線と、描かれた暗い線は残す"""
    import numpy as np
    from scipy.ndimage import binary_dilation

    from atelier.ai import valley_lines

    spots = light_spots(reference) if spots is None else spots
    if not spots.any():
        return list(paths)
    h, w = spots.shape
    near = binary_dilation(spots, iterations=LIGHT_RIM)
    kept = []
    for path in paths:
        x, y = np.rint(np.asarray(trace_lines._dense(path))).astype(int).T
        on = near[y.clip(0, h - 1), x.clip(0, w - 1)]
        side = _straight(path) and not on.all()   # 物の辺は塊の外まで続く。塊の縁に収まる短い線は、丸い縁の一部でもまっすぐに見える
        if on.mean() > LIGHT_ON and not side and valley_lines.darkness(reference.convert("RGB"), [path])[0] < LIGHT_DRAWN:
            continue
        kept.append(path)
    return kept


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


def join(reference, paths, avoid=None):
    """paths の浮いた端（ほかの線にも絵の縁にも触れない端）を、元の絵の縁に沿って、いちばん近い線か絵の縁まで延ばした物。並びと本数は変えない。
    たどる先に縁が続いていなければ延ばさない。avoid（bool の配列）の所は通らない"""
    import numpy as np
    from scipy.ndimage import median_filter
    from skimage.graph import MCP_Geometric

    paths = [[tuple(p[:2]) for p in path] for path in paths]
    change, _ = _color_change(reference)
    h, w = shape = change.shape
    reach = max(4, int(REACH * min(h, w)))
    around = np.repeat(np.repeat(median_filter(change[::2, ::2], 13), 2, 0), 2, 1)[:h, :w]
    level = np.maximum(around * OVER, WEAK)
    edge = change >= level
    cost = (0.15 + np.clip(change / level, 0.0, 2.5) / 2.5) ** -1.5
    if avoid is not None:
        cost[avoid] = -1.0   # MCP は負の画素を通らない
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
            local[(far > 1.5) & ((dx * tx + dy * ty < BACK * far) | tail | (far > reach))] = -1.0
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
            path = path + added[1:]
            paths[i] = path if at_end else path[::-1]
            free = owner[ys, xs] < 0
            owner[ys[free], xs[free]] = i
    return paths


def finish(reference, paths, major):
    """場面の線画の道（前から major 本が主の線）の仕上げ。返りは（道、主の線の数）"""
    spots = light_spots(reference)
    main, rest = without_light(reference, paths[:major], spots), without_light(reference, paths[major:], spots)
    return join(reference, main + rest, avoid=spots), len(main)
