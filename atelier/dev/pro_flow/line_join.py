"""途中で切れた線の端を、絵に残る跡（暗い筋か、両脇の色の違い）をたどって、次の線までつなぐ。

まっすぐ・なめらかな曲線で結ぶ `line_paths.bridge` は、間が曲がっていると外れるか、つなげない。
ここでは、端から先の跡の濃い所を通る一番近い道を探す。跡の無い所は通らないので、絵に無い線は足さない。
値はどれも私の推測。長さは、断りが無ければ元の絵の画素。
"""
from __future__ import annotations

import numpy as np

from atelier.dev.pro_flow.line_paths import length_of, resample, smooth, way_out

LONGEST = 34.0       # たどる長さの上限
LEAST = 10.0         # これより短い線の端からは、たどらない（切れ端どうしがつながって網目になった）
TRACE = (0.42, 0.2)  # たどる道の跡の濃さの下限（平均と、薄い方から 1/5 の所）
FLOOR = 0.7          # 跡とみる色の変わり方の、平らな所での下限（Lab／画素）
ROOM = 2.0           # 端のまわりで、もうつながっているとみる距離
BEND = 0.45          # 端の向きと、たどり始めの向きの揃い方の下限（cos）
TURNED = 0.55        # たどる道の、端の向きとの揃い方の下限（cos）
NEAR = 1.0           # これより近い線へは、折れていてもつなぐ
WANDER = 1.5         # 道の長さは、両端の間のこの倍まで
FAINT = (0.6, 0.55)  # つながない道の、跡の濃さの平均の上限と、なめらかな曲線からの揺れの下限（元の絵の 2 倍の画素）


def traces(picture, read=None):
    """跡の濃さ（0〜1、元の絵の 2 倍の大きさ）。まわりの色の変わり方に照らすので、暗い絵の薄い境も同じように見える。
    picture は 4 倍に広げた絵、read は網の図（同じ大きさ）"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    half = picture.convert("RGB").resize((picture.width // 2, picture.height // 2), 4)   # 4 = BOX
    lab = rgb2lab(np.asarray(half)).astype(np.float32)
    steep = np.sqrt(sum(nd.gaussian_gradient_magnitude(lab[..., c], 1.6) ** 2 for c in range(3)))   # Lab／画素（2 倍の絵）
    near = np.sqrt(nd.gaussian_filter(steep[::4, ::4] ** 2, 6, mode="nearest"))
    near = np.repeat(np.repeat(near, 4, 0), 4, 1)[:steep.shape[0], :steep.shape[1]]
    step = steep / np.maximum(2.2 * near, FLOOR)
    light = lab[..., 0]
    dip = np.maximum(*(nd.gaussian_filter(light, 1.4, order=o, mode="nearest") for o in ((2, 0), (0, 2)))) * 1.4 ** 2
    out = np.maximum(step, dip / np.maximum(1.5 * near, 1.2))
    if read is not None:
        out = np.maximum(out, read[::2, ::2][:out.shape[0], :out.shape[1]])
    return np.clip(out, 0, 1)


def join(paths, trace, unit=4.0, face=None):
    """paths [(点 (y, x), 濃さと太さ)] の宙に浮いた端を、跡をたどって次の線へつなぐ。unit は道の座標の倍率。
    face は鼻と口のある所。離して描いてある鼻と口は、つながない"""
    from scipy.spatial import cKDTree
    from skimage.graph import MCP_Geometric
    paths = [(p, b) for p, b in paths if len(p) > 1]
    if len(paths) < 2:
        return paths
    k = 2.0 / unit
    r = int(2 * LONGEST)
    h, w = trace.shape
    board = np.zeros((h, w), np.int32)
    every, owner, along = [], [], []
    for i, (p, _b) in enumerate(paths):
        q = resample(p * k)
        at = np.clip(np.rint(q).astype(int), 0, (h - 1, w - 1))
        board[at[:, 0], at[:, 1]] = i + 1
        every.append(q)
        owner.append(np.full(len(q), i))
        along.append(np.linspace(0, len(p) - 1, len(q)))
    owner, along, every = np.concatenate(owner), np.concatenate(along), np.concatenate(every)
    tree = cKDTree(every)
    found = []
    for i, (p, _b) in enumerate(paths):
        size = length_of(p) * k / 2
        if size < LEAST:
            continue
        for end in (0, 1):
            tip = p[-end] * k
            if not (4 < tip[0] < h - 5 and 4 < tip[1] < w - 5):
                continue
            if any(owner[j] != i for j in tree.query_ball_point(tip, 2 * ROOM)) or size * 2 > 40 and np.hypot(*(p[0] - p[-1])) * k < 4:
                continue
            if face is not None and np.hypot(*(p[-end] - face[0])) < 1.1 * face[1]:
                continue
            got = _seek(tip, way_out(p * k, end, 10.0), i, trace, board, r, MCP_Geometric)
            if got is not None:
                found.append((got[0], i, end, got[1]))
    out = [p for p, _b in paths]
    more = {}
    taken = set()
    for _cost, i, end, run in sorted(found, key=lambda f: f[0]):   # 確かな跡から。向こうの端から同じ所をつないであれば、二重に引かない
        a, b = run[0], run[-1]
        if any(np.hypot(*(a - d)) + np.hypot(*(b - c)) < 8 for c, d in taken):
            continue
        taken.add((tuple(a), tuple(b)))
        more[i, end] = run / k
    for (i, end), run in more.items():
        out[i] = np.concatenate([out[i], run[1:]]) if end else np.concatenate([run[:0:-1], out[i]])
    done = []
    for i, (p, band) in enumerate(paths):
        if (i, 0) not in more and (i, 1) not in more:
            done.append((p, band))
            continue
        head, tail = (len(more[i, e]) - 1 if (i, e) in more else 0 for e in (0, 1))
        wide = np.concatenate([np.repeat(_calm(band[:8]), head, 0), band, np.repeat(_calm(band[-8:]), tail, 0)])
        q = smooth(out[i], 1.2 * unit)
        u = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(out[i], axis=0).T))])
        v = np.linspace(0, u[-1], len(q))
        done.append((q, np.stack([np.interp(v, u, wide[:, c]) for c in range(wide.shape[1])], 1)))
    return done


def _calm(band):
    """端は抜けて細いので、つないだ先は、その手前の太さで引く"""
    return np.median(band, axis=0, keepdims=True)


def _seek(tip, way, own, trace, board, r, search):
    """端 tip から向き way へ、跡をたどって最初に当たる別の線までの (費用, 道)。無ければ None"""
    y, x = np.rint(tip).astype(int)
    y0, x0 = max(0, y - r), max(0, x - r)
    part = trace[y0:y + r + 1, x0:x + r + 1]
    lines = board[y0:y + r + 1, x0:x + r + 1]
    rows, cols = np.ogrid[y0:y0 + part.shape[0], x0:x0 + part.shape[1]]
    dy, dx = rows - tip[0], cols - tip[1]
    far = np.hypot(dy, dx)
    ahead = (dy * way[0] + dx * way[1]) >= BEND * far - 1.5
    cost = 1 / (0.04 + part ** 2)
    cost = np.where((far < 14) & ~ahead | (lines == own + 1) & (far > 2), -1, cost)   # 手前へは戻らない
    start = (y - y0, x - x0)
    cost[start] = 1
    goal = (lines > 0) & (lines != own + 1) & (far > 3)
    if not goal.any():
        return None
    graph = search(cost)
    total, _back = graph.find_costs([start])
    total = np.where(goal, total, np.inf)
    best = np.unravel_index(np.argmin(total), total.shape)
    if not np.isfinite(total[best]):
        return None
    run = np.array(graph.traceback(best), float)
    seen = part[tuple(run.astype(int).T)][1:-1]
    size, gap = length_of(run), float(np.hypot(*(run[-1] - run[0])))
    if len(seen) < 2 or size > 2 * LONGEST or size > WANDER * gap + 4:
        return None
    if seen.mean() < TRACE[0] or np.percentile(seen, 20) < TRACE[1]:
        return None
    if len(run) > 6 and seen.mean() < FAINT[0]:   # 薄い跡でふらつく道は、続きではなく、色むらを渡っている
        even = resample(run, 1.0)
        u = np.linspace(-1, 1, len(even))
        if np.sqrt(sum(np.mean((even[:, c] - np.polyval(np.polyfit(u, even[:, c], 2), u)) ** 2) for c in (0, 1))) > FAINT[1]:
            return None
    run += (y0, x0)
    run[0] = tip
    calm = resample(run, 6.0)
    step = np.diff(calm, axis=0)
    if size > 2 * NEAR and ((step @ way) / np.maximum(np.hypot(*step.T), 1e-6)).min() < TURNED:   # 折れ曲がって隣の線へ渡る道は、続きではない
        return None
    return float(total[best] / max(len(seen), 1)), run
