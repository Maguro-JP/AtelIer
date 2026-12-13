"""Pro の色の工程（塗り・影・明暗・ハイライト・仕上げ）の筆の運びを、人の塗り方で作る。

前は Plus の塗り（plus_reveal.ColorReplay）の運びを使っていた。色ごと・形ごとに 1 つの区画を縁から内へ帯で埋め切ってから
次の区画へ移り、最後に 1 画素の筆で残りを拾うので、区画を順に埋めるプリンターのような動きに見えた。
ここでは人と同じく、太い筆から細い筆へ、絵全体に何度も重ねて塗る（絵を描く手順をまねる手法の、太さを替えて重ねる
ストローク。A. Hertzmann, "Painterly Rendering with Curved Brush Strokes of Multiple Sizes", SIGGRAPH 1998 を元にした）。
- 筆の太さごとに 1 回ずつ、絵全体を塗る（太い筆でざっくり → 細い筆で整える）。1 つの区画を塗り切ってから次へ、をしない
- 1 本のストロークは、形の流れ（色の境目の向きを広くならした向き。髪の流れ、服のしわ、体の丸み）に沿って曲がりながら伸びる
- 筆の色は、そのストロークの始めの所の手本の色（筆の太さでならした色）の 1 色。色の違う所に来たら筆を上げる
- 筆が置くのは、塗る所（手本と今の見え方が違う所）の中で、筆の色が手本の色に TOL の内で近く、今の色より手本に近づく画素だけ。
  今の色を手本から遠ざける画素（前の工程の色を消す・壊す所）には置かない
- 次のストロークは、今の筆の近くの候補からばらばらに選ぶ（升や行の順にたどらない）
- 細い筆は、手本との差が NEED[-1]（refine_ops.FINISH_TOL と同じ 8）を超える画素が無くなるまで重ねる。それより小さい差は
  目で見分けにくいので残す。最後に残りを一度に置く・1 画素の筆で拾い回る動きはしない（どの色も筆で塗る）
使うのは numpy だけ（配る版に scipy は入っていない）。
"""
from __future__ import annotations

import math

import numpy as np

TOL = (56, 36, 22, 14)     # 筆の太さの段ごとの、筆の色と手本の色の差の上限（各色の差の最大。太い筆ほど広く。私の推測）
NEED = (40, 24, 14, 2)     # 段ごとの、塗る所とみる手本との差（これより違う画素だけを塗る）。最後の段を 8 にすると、なめらかな面に筆ごとの 8 までの色の段が帯や斜めの筋として見えた（256×384 で帯の画素 1387、2 で 0。私の推測の値）
SIZES = (1.0, 0.55, 0.3, 0.16)   # 段ごとの筆の半径（基の半径に掛ける）。私の推測
MAX_STEPS = 14             # 1 本のストロークの区切りの数の上限（筆の半径ほどずつ進む）
FINE_MOST = 50             # 最後の細い筆を重ねる回数の、機械が止まったときだけの安全の上限（ふつうは 2〜3 回で塗る所が無くなる）
NEAR_PICK = 8              # 次のストロークは、今の筆の近い順のこの数の候補からばらばらに選ぶ


def _blur(a: np.ndarray, r: int) -> np.ndarray:
    """箱のならしを 2 回（ガウスに近い）。a は (h, w) か (h, w, c) の float"""
    r = int(r)
    if r < 1:
        return a.astype(np.float32)
    out = a.astype(np.float32)
    for _ in range(2):
        for axis in (0, 1):
            n = out.shape[axis]
            pad = [(0, 0)] * out.ndim
            pad[axis] = (r + 1, r)
            c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis, dtype=np.float64)
            hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
            lo = np.take(c, np.arange(0, n), axis=axis)
            out = ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return out


def _flow(ref: np.ndarray, r: float):
    """形の流れの向き（画素ごとの単位の向き (dx, dy)）。色の境目に沿う向きを、筆の太さの 3 倍ほどでならす。
    境目から遠い平らな所も、近くの境目の向きを受け継ぐ"""
    g = ref.astype(np.float32)
    gy, gx = np.gradient(g, axis=(0, 1))
    jxx = (gx * gx).sum(axis=2)
    jxy = (gx * gy).sum(axis=2)
    jyy = (gy * gy).sum(axis=2)
    s = max(2, int(round(3 * r)))
    jxx, jxy, jyy = _blur(jxx, s), _blur(jxy, s), _blur(jyy, s)
    theta = 0.5 * np.arctan2(2 * jxy, jxx - jyy) + math.pi / 2   # 境目の向き（色の変わる向きと直角）
    strength = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2)
    return np.cos(theta), np.sin(theta), strength


def plan(before, target, radius: float, seed: int = 7):
    """before（今の見え方）を target（手本）にする筆の運び。返すのは運びを順に出すジェネレーター:
    ("lift",)  筆を上げる
    ("move", (x, y, 半径), 置いた画素の番号, [(始め, 終わり, 半径)], 色)  筆先がそこまで進み、その区切りで画素を置いた（無くてもよい）"""
    cur = np.array(before, np.int16)
    goal = np.asarray(target, np.int16)
    h, w = goal.shape[:2]
    rng = np.random.default_rng(seed)
    pos = None
    # 最後の細い筆は、塗る所が無くなるまで重ねる（1 回目の候補の升に始めの点が無かった所を拾う）。最後の段は始めの画素の
    # 手本の色で塗るので、1 回ごとに候補の画素は必ず塗られ、塗る所は減り続ける。FINE_MOST は機械が止まったときだけの安全の上限
    def stages():
        yield from enumerate(SIZES)
        for _ in range(FINE_MOST):
            if not (np.abs(cur - goal).max(axis=2) > NEED[-1]).any():
                return
            yield len(SIZES) - 1, SIZES[-1]
    for stage, k in stages():
        r = max(1.5, float(radius) * k)
        tol, need = TOL[stage], NEED[stage]
        last = stage == len(SIZES) - 1
        # 最後の細い筆は手本の色そのもので塗る（ならした色では 1〜2 画素の線や境目のぼけに届かない）
        ref = goal.astype(np.float32) if last else _blur(goal, max(1, int(round(r / 2))))
        fx, fy, _ = _flow(_blur(goal, max(1, int(round(r)))), r)
        err = np.abs(cur - goal).max(axis=2)
        todo = err > need
        if not todo.any():
            continue
        # 始めの候補: 筆の半径ほどの升ごとに、手本との差の一番大きい画素（升は候補を選ぶためだけ。たどる順は下で決める）
        cell = max(1, int(round(r)))
        ys, xs = np.nonzero(todo)
        key = (ys // cell) * (w // cell + 2) + xs // cell
        order = np.lexsort((-err[ys, xs], key))
        _, first = np.unique(key[order], return_index=True)
        cand = order[first]
        cx, cy = xs[cand].astype(np.float64), ys[cand].astype(np.float64)
        # 色の近い候補をまとめ、広い色から塗る（人は 1 色を取ったら、その色の所をざっくり塗る）
        col = (ref[cy.astype(int), cx.astype(int)] // 40).astype(np.int64)
        ckey = (col[:, 0] * 8 + col[:, 1]) * 8 + col[:, 2]
        groups = sorted(set(ckey.tolist()), key=lambda g: -int((ckey == g).sum()))
        for g in groups:
            left = np.nonzero(ckey == g)[0]
            while len(left):
                if pos is None:
                    j = left[rng.integers(len(left))]
                else:
                    d = (cx[left] - pos[0]) ** 2 + (cy[left] - pos[1]) ** 2
                    near = left[np.argpartition(d, NEAR_PICK)[:NEAR_PICK]] if len(left) > NEAR_PICK else left
                    j = near[rng.integers(len(near))]
                left = left[left != j]
                x0, y0 = int(cx[j]), int(cy[j])
                if np.abs(cur[y0, x0] - goal[y0, x0]).max() <= need:
                    continue   # 前のストロークが塗った
                color = np.clip(np.round(ref[y0, x0]), 0, 255).astype(np.int16)
                pts = _stroke_path(x0, y0, r, color, ref, fx, fy, tol, w, h)
                events = list(_lay(pts, r, color, cur, goal, tol, need, w, h))
                if not any(len(e[2]) for e in events):
                    continue
                if pos is not None:
                    yield ("lift",)
                yield from events
                pos = pts[-1]


def _stroke_path(x0, y0, r, color, ref, fx, fy, tol, w, h):
    """(x0, y0) から、形の流れに沿って曲がりながら伸ばすストロークの点の並び。色が筆の色から tol より離れたら止める"""
    pts = [(float(x0), float(y0))]
    dx = dy = 0.0
    x, y = float(x0), float(y0)
    step = max(1.0, r * 0.9)
    for _ in range(MAX_STEPS):
        ix, iy = int(round(x)), int(round(y))
        vx, vy = float(fx[iy, ix]), float(fy[iy, ix])
        if dx * vx + dy * vy < 0:
            vx, vy = -vx, -vy   # 向きは前の区切りの向きにそろえる（行ったり来たりしない）
        if dx or dy:
            vx, vy = 0.6 * vx + 0.4 * dx, 0.6 * vy + 0.4 * dy   # 急に曲がらない
            n = math.hypot(vx, vy) or 1.0
            vx, vy = vx / n, vy / n
        nx, ny = x + vx * step, y + vy * step
        jx, jy = int(round(nx)), int(round(ny))
        if not (0 <= jx < w and 0 <= jy < h):
            break
        if np.abs(ref[jy, jx] - color).max() > tol:
            break
        x, y, dx, dy = nx, ny, vx, vy
        pts.append((x, y))
    return pts


def _lay(pts, r, color, cur, goal, tol, need, w, h):
    """点の並びを筆でたどり、区切りごとに置いた画素を出す。cur をその場で塗る"""
    flat_cur = cur.reshape(-1, 3)
    prev = pts[0]
    ctuple = tuple(int(v) for v in color)
    yield ("move", (float(prev[0]), float(prev[1]), float(r)), np.zeros(0, np.int64), [], ctuple)   # 筆を置く所
    seq = pts if len(pts) > 1 else [pts[0], pts[0]]
    for p in seq[1:]:
        a, b = prev, p
        x0 = max(0, int(math.floor(min(a[0], b[0]) - r)))
        y0 = max(0, int(math.floor(min(a[1], b[1]) - r)))
        x1 = min(w, int(math.ceil(max(a[0], b[0]) + r)) + 1)
        y1 = min(h, int(math.ceil(max(a[1], b[1]) + r)) + 1)
        idx = np.zeros(0, np.int64)
        if x1 > x0 and y1 > y0:
            yy, xx = np.mgrid[y0:y1, x0:x1]
            ddx, ddy = b[0] - a[0], b[1] - a[1]
            n = ddx * ddx + ddy * ddy
            t = np.clip(((xx - a[0]) * ddx + (yy - a[1]) * ddy) / n, 0.0, 1.0) if n else 0.0
            inside = (xx - (a[0] + t * ddx)) ** 2 + (yy - (a[1] + t * ddy)) ** 2 <= r * r
            c = cur[y0:y1, x0:x1]
            g = goal[y0:y1, x0:x1]
            now_err = np.abs(c - g).max(axis=2)
            near = np.abs(g - color).max(axis=2)   # 筆の色と手本の差（画素ごと）
            # 置くのは今の色より手本に近づく画素だけ（各色の差の最大でも和でも）。前の工程の色を手本から遠ざけない
            closer = (near < now_err) & (np.abs(g - color).sum(axis=2) <= np.abs(c - g).sum(axis=2))
            ok = inside & (now_err > need) & (near <= tol) & closer
            ys, xs = np.nonzero(ok)
            idx = (ys + y0) * w + (xs + x0)
            flat_cur[idx] = color
        yield ("move", (float(b[0]), float(b[1]), float(r)), idx, [(tuple(a), tuple(b), float(r))] if len(idx) else [], ctuple)
        prev = p
