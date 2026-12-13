"""Pro の色の工程（塗り・影・明暗・ハイライト・仕上げ）の筆の運びを、人の塗り方で作る。

人の塗り方（docs/knowledge/tech/2026-12-13-paint-layers.md）:
- 描いた物（線・前の工程の色）は消さない。上のレイヤーに重ねて描く。影は暗くする所だけ、ハイライトは明るくする所だけに置く
- 大きな面を太い筆で、形の流れに沿って、色ごとにざっくり塗ってから、残った所だけを中くらいの筆の少ない手数で直す。
  細い筆の短いストロークを積み上げて合わせない（10 塗るのに 1 を 10 回ではなく、9 と 1）。区画を 1 つずつ埋め切らない
- 下塗りの「透明部分をロック」「クリッピング」と同じく、筆は塗る物の形の中だけに色を置く（はみ出しを消して整えない）

前の作り（0.1.306〜0.1.308）は、筆の 1 色（ならした手本の色）を、手本に近づく画素だけに置いた。筆の丸の中で置く画素と
置かない画素がまだらになり（水玉のように見えた）、太い筆が 1 秒ほどで絵全体を塗ってから、細い筆の何千本もの短い
ストロークで残りを拾った。ここでは次の形にする。
- 塗る所は、ならした今の見え方と、ならした手本の差が NEED を超える所（模型の絵の粒の違いで、まだらな塗る所を作らない）
- 1 本のストロークは、始めの所の手本の色を筆の色とし、筆の丸の中で、塗る所かつ手本の色が筆の色と TOL の内の画素に、
  その画素の手本の色を置く（形の中だけに置く。置いた画素は手本そのものなので、見え方が手本から遠ざかる画素は出ない）
- 太い筆は、筆の丸の多くが塗る所に入る所（大きな面）からだけ始める。細かい所は細い筆に残す
- 紙の白に戻す（色の上に紙の白を置く）画素は塗る所に入れない（消しゴムと同じになる）。ハイライトの工程だけは白い光を置ける
使うのは numpy だけ（配る版に scipy は入っていない）。
"""
from __future__ import annotations

import math

import numpy as np

TOL = (72, 48)             # 段ごとの、筆の色と同じ物とみる手本の色の差（ならした色の各色の差の最大。太い筆ほど広く。私の推測）
NEED = 6                   # ならした今の見え方と手本の差がこれを超える所を塗る（模型の絵の粒は 4〜6 ほど違う。私の推測）
SIZES = (1.0, 0.55)        # 大きく塗る段の筆の半径（基の半径に掛ける）。私の推測
FIT = 0.35                 # 大きく塗る段で、筆の丸の中の塗る所の割合がこれ以上の所からだけ始める（私の推測）
KEEP = 0.15                # 大きく塗るストロークは、筆の丸の中の塗る所の割合がこれを下回るまで伸ばす（塗った所の上を少し越えてよい）
MAX_STEPS = 40             # 1 本のストロークの区切りの数の上限（筆の半径ほどずつ進む）
MEND = 0.3                 # 直しの筆の半径（基の半径に掛ける）。大きく塗った残りだけを、色を問わず手本の色で拾う
REACH = 3.0                # 直しのストロークは、次の残りが筆の半径のこの倍より近ければ筆を上げずにそこまで運ぶ
NEAR_PICK = 8              # 次のストロークは、今の筆の近い順のこの数の候補からばらばらに選ぶ
FINISH = 8                 # 描き終わりに残してよい手本との差（refine_ops.FINISH_TOL と同じ）
SHARP = 24                 # 1 画素の差がこれを超える所は、ならした差によらず塗る（模型の絵の粒より大きい差。私の推測）
PAPER = 250                # 紙の白とみる明るさ（各色の最小）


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


def todo_of(cur, goal, allow_white=False):
    """塗る所: ならした見え方の差が NEED を超える画素。色の上に紙の白を置く画素は入れない（allow_white の工程だけ置く）"""
    diff = np.abs(_blur(cur, 1) - _blur(goal, 1)).max(axis=2)
    # ならすと細い角や 1 画素の色の境目の違いが薄まるので、1 画素で SHARP より違う所も塗る（粒の揺れはこれより小さい）
    todo = (diff > NEED) | (np.abs(cur - goal).max(axis=2) > SHARP)
    # 1 画素で FINISH より違う画素も塗る（描き終わりが手本と見分けられないように）。離れた点は、細い筆が形の流れに沿って
    # 長く伸ばすストロークの通り道で一緒に拾う（点ごとに筆を置き直さない）
    todo |= np.abs(cur - goal).max(axis=2) > FINISH
    if not allow_white:
        todo &= ~((goal.min(axis=2) >= PAPER) & (cur.min(axis=2) < PAPER))
    return todo


def plan(before, target, radius: float, seed: int = 7, allow_white: bool = False, under=None):
    """before（今の見え方）を target（手本）にする筆の運び。返すのは運びを順に出すジェネレーター:
    ("lift",)  筆を上げる
    ("move", (x, y, 半径), 置いた画素の番号, [(始め, 終わり, 半径)], 色)  筆先がそこまで進み、その区切りで画素を置いた（無くてもよい）。
    置いた画素は、その画素の手本の色にする（呼び手が手本から作ったレイヤーの画素を写す）。1 つの画素は 1 回で手本の量を置き、
    薄い色を何度も重ねて合わせない。
    under は上のレイヤーの線に隠れる所（bool の配列）。線の下と線の縁のにじみは、隣の面を塗る筆が色を問わずに一緒に置く。

    運びは人の効率の良い塗り方にする（10 塗るのに 1 を 10 回ではなく、9 と 1、11 に 1 直し）:
    1. 大きく塗る: 太い筆 2 段で、形の流れに沿って長く塗る。色の幅を広く取り、塗り終えた所の上を少し越えて伸ばしてよい
       （塗る所の外の画素は変えないので、越えても絵は変わらない）
    2. 直す: 残った所だけを、中くらいの筆で色を問わずに拾う。近くの残りは筆を上げずにつないで 1 本で拾う
    前は太い筆の後に細い筆 2 段を重ね、一番細い筆（半径 2.7 画素ほど）の短いストロークを何百本も置いて残りを合わせた
    （256×384 の影の工程で 662 本のうち 632 本が一番細い筆）"""
    cur = np.array(before, np.int16)
    goal = np.asarray(target, np.int16)
    h, w = goal.shape[:2]
    rng = np.random.default_rng(seed)
    left = todo_of(cur, goal, allow_white)   # 塗る所（置いたら外す）
    ref = _blur(goal, 1)                     # 同じ物かを見る色（粒をならした手本）
    under = np.zeros((h, w), bool) if under is None or np.shape(under) != (h, w) else np.asarray(under, bool)
    pos = None
    for stage, k in enumerate(SIZES):
        if not left.any():
            break
        r = max(1.5, float(radius) * k)
        tol = TOL[stage]
        fx, fy = _flow(_blur(goal, max(1, int(round(r)))), r)[:2]
        fit = _blur(left.astype(np.float32), max(1, int(round(r * 0.7))))
        ok = left & (fit >= FIT)
        if not ok.any():
            continue
        # 始めの候補: 筆の半径ほどの升ごとに、筆の丸の多くが塗る所に入る画素（升は候補を選ぶためだけ。たどる順は下で決める）
        cell = max(1, int(round(r)))
        ys, xs = np.nonzero(ok)
        key = (ys // cell) * (w // cell + 2) + xs // cell
        order = np.lexsort((-fit[ys, xs], key))
        _, first = np.unique(key[order], return_index=True)
        cand = order[first]
        cx, cy = xs[cand], ys[cand]
        # 色の近い候補をまとめ、広い色から塗る（人は 1 色を取ったら、その色の所をざっくり塗る）
        col = (ref[cy, cx] // 40).astype(np.int64)
        ckey = (col[:, 0] * 8 + col[:, 1]) * 8 + col[:, 2]
        groups = sorted(set(ckey.tolist()), key=lambda g: -int((ckey == g).sum()))
        for g in groups:
            rest = np.nonzero(ckey == g)[0]
            while len(rest):
                if pos is None:
                    j = rest[rng.integers(len(rest))]
                else:
                    d = (cx[rest] - pos[0]) ** 2 + (cy[rest] - pos[1]) ** 2
                    near = rest[np.argpartition(d, NEAR_PICK)[:NEAR_PICK]] if len(rest) > NEAR_PICK else rest
                    j = near[rng.integers(len(near))]
                rest = rest[rest != j]
                x0, y0 = int(cx[j]), int(cy[j])
                if not left[y0, x0]:
                    continue   # 前のストロークが塗った
                color = ref[y0, x0]
                pts = _stroke_path(x0, y0, r, color, ref, fx, fy, tol, w, h, fit, KEEP, under)
                events = list(_lay(pts, r, color, left, ref, tol, w, h, under))
                while len(events) > 1 and not len(events[-1][2]):
                    events.pop()   # 何も置かない終わりの区切りは筆を運ばない
                if not any(len(e[2]) for e in events):
                    continue
                if pos is not None:
                    yield ("lift",)
                yield from events
                pos = events[-1][1][:2]
    yield from _mend(left, ref, max(1.5, float(radius) * MEND), w, h, pos)


def _mend(left, ref, r, w, h, pos):
    """大きく塗った残り（left）を直す運び。筆の丸の中の残りは、色を問わずその画素の手本の色にする。
    次の残りが REACH × 半径より近ければ、筆を上げずにそこへ向かって半径の 0.9 倍ずつ進み、遠ければ筆を上げて一番近い残りへ移る"""
    step = max(1.0, r * 0.9)
    reach = r * REACH
    while left.any():
        ys, xs = np.nonzero(left)
        i = 0 if pos is None else int(np.argmin((xs - pos[0]) ** 2 + (ys - pos[1]) ** 2))
        x, y = float(xs[i]), float(ys[i])
        ctuple = tuple(int(round(float(v))) for v in ref[int(y), int(x)])
        if pos is not None:
            yield ("lift",)
        idx = _seg(left, (x, y), (x, y), r, w, h)
        yield ("move", (x, y, float(r)), idx, [((x, y), (x, y), float(r))] if len(idx) else [], ctuple)
        for _ in range(MAX_STEPS * 4):
            x0, x1 = max(0, int(x - reach) - 1), min(w, int(x + reach) + 2)
            y0, y1 = max(0, int(y - reach) - 1), min(h, int(y + reach) + 2)
            sy, sx = np.nonzero(left[y0:y1, x0:x1])
            if not len(sy):
                break
            d2 = (sx + x0 - x) ** 2 + (sy + y0 - y) ** 2
            k = int(np.argmin(d2))
            dist = math.sqrt(float(d2[k]))
            if dist > reach:
                break
            tx, ty = float(sx[k] + x0), float(sy[k] + y0)
            # 残りが筆の丸の縁に入るところまで進む（1 区切りは半径の 0.9 倍まで）
            go = min(step, max(1.0, dist - r * 0.8))
            nx, ny = x + (tx - x) * go / dist, y + (ty - y) * go / dist
            idx = _seg(left, (x, y), (nx, ny), r, w, h)
            yield ("move", (nx, ny, float(r)), idx, [((x, y), (nx, ny), float(r))] if len(idx) else [], ctuple)
            x, y = nx, ny
        pos = (x, y)


def _seg(left, a, b, r, w, h, keep=None):
    """a から b へ筆（半径 r）を運んだ区切りの丸の中で、left の画素（keep があれば keep も満たす物）の番号。置いたら left から外す"""
    x0 = max(0, int(math.floor(min(a[0], b[0]) - r)))
    y0 = max(0, int(math.floor(min(a[1], b[1]) - r)))
    x1 = min(w, int(math.ceil(max(a[0], b[0]) + r)) + 1)
    y1 = min(h, int(math.ceil(max(a[1], b[1]) + r)) + 1)
    if x1 <= x0 or y1 <= y0:
        return np.zeros(0, np.int64)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    ddx, ddy = b[0] - a[0], b[1] - a[1]
    n = ddx * ddx + ddy * ddy
    t = np.clip(((xx - a[0]) * ddx + (yy - a[1]) * ddy) / n, 0.0, 1.0) if n else 0.0
    inside = (xx - (a[0] + t * ddx)) ** 2 + (yy - (a[1] + t * ddy)) ** 2 <= r * r
    m = inside & left[y0:y1, x0:x1]
    if keep is not None:
        m &= keep(y0, y1, x0, x1)
    ys, xs = np.nonzero(m)
    idx = (ys + y0) * w + (xs + x0)
    left.reshape(-1)[idx] = False
    return idx


def _stroke_path(x0, y0, r, color, ref, fx, fy, tol, w, h, fit, least, under):
    """(x0, y0) から、形の流れに沿って曲がりながら伸ばすストロークの点の並び。色が筆の色から tol より離れたら止め、
    筆の丸の中の塗る所の割合（fit）が least を下回ったら止める（塗り終えた所の上を筆が這わない）"""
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
        if (np.abs(ref[jy, jx] - color).max() > tol and not under[jy, jx]) or fit[jy, jx] < least:
            break
        x, y, dx, dy = nx, ny, vx, vy
        pts.append((x, y))
    return pts


def _lay(pts, r, color, left, ref, tol, w, h, under):
    """点の並びを筆でたどり、区切りごとに置いた画素を出す。置くのは筆の丸の中の、塗る所（left）で手本の色が筆の色と
    tol の内の画素。置いた画素は left から外す"""
    prev = pts[0]
    ctuple = tuple(int(round(float(v))) for v in color)
    yield ("move", (float(prev[0]), float(prev[1]), float(r)), np.zeros(0, np.int64), [], ctuple)   # 筆を置く所
    seq = pts if len(pts) > 1 else [pts[0], pts[0]]
    for p in seq[1:]:
        a, b = prev, p
        idx = _seg(left, a, b, r, w, h,
                   keep=lambda y0, y1, x0, x1: (np.abs(ref[y0:y1, x0:x1] - color).max(axis=2) <= tol) | under[y0:y1, x0:x1])
        yield ("move", (float(b[0]), float(b[1]), float(r)), idx, [(tuple(a), tuple(b), float(r))] if len(idx) else [], ctuple)
        prev = p
