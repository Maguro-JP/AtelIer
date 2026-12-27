"""直した所とまわりのつなぎ目（Pro モード）。

囲みの中だけを差し替える直しは、中の形が良くなっても、囲みの縁で絵を分けることがある。縁をまたぐ線が切れる、まわりと色の段が付く、
背景の模様が中だけ消える、消したはずの古い線の切れ端が残る。手の形や汚れの重さ（phase_dirt）は 1 枚ずつの物差しなので、
どれも見えず、分かれた絵がそのまま次の工程へ渡った。ここでは、直した所の縁のまわりだけを見て、4 つを別々に数える。

- cuts: 縁の段差と、縁の近くで薄れて消える線。段差は、縁のすぐ外とすぐ内の 1 画素の帯を、まわりの帯の傾きから先を読んで重ね、重ならない
  所を数える（_faults）。なじませて重ねた直しは、外から入った線が縁の近くで薄くなる所を数える（_cuts）。どちらも、直す前の絵の同じ所に
  あった線の終わりと角は除く。新しい輪郭は、縁でも同じ濃さで続くので数えない
- steps: 縁の内と外の色の段。間に線や物の境目がある所は、形の境目なので数えない
- plain: 縁の外にある細かい模様が、同じ色の面の続きなのに中で消えた所
- scraps: 直す前の線の、つながる先の無くなった切れ端と、薄い跡と、縁の近くに増えた点

直す前の絵に最初からあった切れは old に分ける。直しが作った物ではないが、正しくはないので、直す所として渡す。
"""
from __future__ import annotations

import math

# 数字はどれも、直しの見本と手で作った絵で、つながった直しと分かれた直しが分かれる値にした（私の推測を含む）
AROUND = 40       # 直した所のまわりを、この幅まで見る（画素）
ZONE_IN = 20      # つなぎ目とみる、縁から内側への幅。模型の描き直しは縁の内側 12 画素ほどで元の絵へなじませる
ZONE_OUT = 5      # 縁から外側への幅
SMOOTH = 3.7      # 段を測る所の、隣の画素との色の差の上限（これより強ければ、線か物の境目がある）
EDGE = 6.0        # 境目とみる、隣の画素との色の差（ならした絵で）
FADED = 0.3       # 追っている境目が、始めのこの割合より弱くなったら、消えたとみる
FAULT = 14.0      # 縁のすぐ外とすぐ内の帯が重ならない分（色の差、0〜120）が、まわりと直す前の絵よりこれを超えたら段差
SLIDE = 6         # 帯を重ねるとき、縁に沿ってずらす幅の上限（画素）。縁を斜めにまたぐ線の、2 画素先までの横の動き
DIP, DIP_WAS = 0.6, 0.8   # 外から入った線が始めの DIP より薄くなり、直す前の絵では DIP_WAS より濃いままなら、縁で切れている
FIRST = 9         # 縁から内側へこの幅までは、外から入った線がそのまま続くはずの所（描き直しをなじませている幅）
SIDES = 14.0      # 境目の両側の色がこれより違えば、面と面の境目（同じ面の上の線ではない）
PEN_LOW, PEN_HIGH = 9.0, 20.0   # 線とみる、両脇より暗い差（弱い所と、線 1 本に 1 か所は要る強い所）
GAP_DARK = 0.35   # 切れ口の間の暗さが、線のこの割合より弱ければ、線が抜けている
MOVED = 14        # 直しで動いた線の、前からあった切れとみる離れ
GAP = 24          # 向かい合う切れ口をつなぐ、離れの上限
STEP = 6.0        # 縁の内と外の色の差が、まわりの色の変わり方よりこれを超えて開いたら段
STEP_RUN = 14     # 段は、縁に沿ってこれだけ続くときに数える
GRAIN = 1.0       # 模様とみる、細かい明暗の幅の下限
GRAIN_KEEP = 0.5  # 中の模様が、外のこの割合より弱ければ、消えたとみる
GRAIN_LEAST = 150 # 模様の消えた面として数える画素の数
TRACE_LEAST = 3.0 # 消した線の薄い跡とみる、色の段の下限
TRACE = 14        # 消した線の薄い跡は、これだけ続くときに数える
SIDE_LEAST = 200  # 短い辺がこれより小さい絵は測らない（線 1 本が数画素の絵では、線と切れ端の区別が付かない。phase_dirt と同じ）
SAME_AS = 12.0    # 縁の片側が、つないで確かめたときの絵のまま変わっていないとみる、色の差の上限
SLIP = 14.0       # 前の直しの縁で、内と外が重ならないとみる色の差
SLIP_MORE = 2.0   # 縁の上の食い違いが、縁でない平行な線の上の数のこの倍（に 2 を足した数）以上なら、直しの食い違い
SLIP_FLAT = 0.35  # 縁に触れるだけの線とみる、縁をまたぐ向きの割合
SLIP_FAR = 18     # 食い違った相手の線を探す、縁に沿った幅
SLIP_INK = 40.0   # 食い違いを数える線・境目の、まわりとの色の差の下限
SLIP_SAME = 0.4   # ずらして重ねた残りが、ずらさないときのこの割合より小さければ、同じ線が横へずれている
KINDS = {"cuts": "切れた線", "steps": "色の段", "plain": "消えた模様", "scraps": "古い線の残り"}


def _rgb(image):
    import numpy as np
    return np.asarray(image.convert("RGB"), np.float32)


def _lum(a):
    import numpy as np
    return a @ np.array([0.299, 0.587, 0.114], np.float32)


def _region(before, after, mask):
    """直しの縁を持つ面。囲みがあれば囲みそのもの（線の絵では変わるのは線の画素だけで、変わった画素の縁をたどると線の縁を直しの縁と
    読み違える）。無ければ、変わった画素をつないだ面"""
    import numpy as np
    from scipy import ndimage
    moved = np.abs(before - after).max(axis=2) > 0
    if mask is not None:
        return mask if (moved & mask).any() else np.zeros_like(mask)
    if not moved.any():
        return moved
    solid = ndimage.binary_closing(np.pad(moved, 14), structure=_disk(6), iterations=2)[14:-14, 14:-14] | moved
    return ndimage.binary_fill_holes(solid)


def _window(region, size):
    import numpy as np
    ys, xs = np.nonzero(region)
    return (max(0, int(xs.min()) - AROUND), max(0, int(ys.min()) - AROUND),
            min(size[0], int(xs.max()) + AROUND + 1), min(size[1], int(ys.max()) + AROUND + 1))


class _Look:
    """1 枚の絵の境目。slope は隣との色の差（ならした絵で）、way は境目に沿う向き"""

    def __init__(self, a):
        import numpy as np
        from scipy import ndimage
        self.raw = a
        self.soft = np.stack([ndimage.gaussian_filter(a[..., c], 0.8) for c in range(3)], axis=2)
        gy = np.stack([ndimage.sobel(self.soft[..., c], axis=0) for c in range(3)], axis=2) / 8
        gx = np.stack([ndimage.sobel(self.soft[..., c], axis=1) for c in range(3)], axis=2) / 8
        # 3 つの色をまとめた境目の向き（色ごとに向きが逆でも打ち消し合わない）
        jxx, jyy, jxy = (gx * gx).sum(axis=2), (gy * gy).sum(axis=2), (gx * gy).sum(axis=2)
        jxx, jyy, jxy = (ndimage.gaussian_filter(v, 1.2) for v in (jxx, jyy, jxy))
        self.slope = np.sqrt(np.maximum(jxx + jyy, 0))
        turn = 0.5 * np.arctan2(2 * jxy, jxx - jyy) + math.pi / 2
        self.way = np.stack([np.cos(turn), np.sin(turn)], axis=2)
        self.high = ndimage.maximum_filter(self.slope, footprint=_disk(3))

    def at(self, a, x, y):
        h, w = a.shape[:2]
        return a[min(max(int(round(y)), 0), h - 1), min(max(int(round(x)), 0), w - 1)]

    def blend(self, x, y):
        """小数の位置の境目の強さ"""
        h, w = self.slope.shape
        x, y = min(max(x, 0.0), w - 1.001), min(max(y, 0.0), h - 1.001)
        i, j = int(x), int(y)
        u, v, s = x - i, y - j, self.slope
        return (s[j, i] * (1 - u) + s[j, i + 1] * u) * (1 - v) + (s[j + 1, i] * (1 - u) + s[j + 1, i + 1] * u) * v

    def follow(self, x, y, dx, dy, most):
        """境目を (x, y) から向き (dx, dy) へ追う。返すのは (通った点の列, 終わり方)。終わり方は、続いた（空）、平らな所で消えた（"dead"）、
        別の境目に突き当たったか角を曲がった（"met"）"""
        start = self.blend(x, y)
        path, weak = [(x, y)], 0
        for _ in range(most):
            nx, ny = x + dx, y + dy
            best = max(((self.blend(nx - dy * k, ny + dx * k) - 0.04 * abs(k) * start, k) for k in (-1.5, -1, -0.5, 0, 0.5, 1, 1.5)))[1]
            x, y = nx - dy * best, ny + dx * best
            if not (0 <= x < self.slope.shape[1] and 0 <= y < self.slope.shape[0]):
                return path, ""
            path.append((x, y))
            if self.blend(x, y) < FADED * start:
                if self.at(self.high, x, y) > FADED * 1.5 * start:   # 別の境目に突き当たった、角を曲がった
                    return path[:-1], "met"
                weak += 1
                if weak >= 3:
                    return path[:-3] or path[:1], "dead"
                continue
            weak = 0
            wx, wy = self.at(self.way, x, y)
            if wx * dx + wy * dy < 0:
                wx, wy = -wx, -wy
            if wx * dx + wy * dy > 0.5:
                dx, dy = dx * 0.5 + wx * 0.5, dy * 0.5 + wy * 0.5
                n = math.hypot(dx, dy)
                dx, dy = dx / n, dy / n
        return path, ""

    def sides(self, x, y, dx, dy) -> float:
        """境目の両側の色の差（5 画素離れた所）。面と面の境目なら大きく、同じ面の上の線なら小さい"""
        import numpy as np
        return float(np.abs(self.at(self.soft, x - dy * 5, y + dx * 5) - self.at(self.soft, x + dy * 5, y - dx * 5)).max())


def _disk(r):
    import numpy as np
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r + 1


class _Pen:
    """1 枚の絵の、両脇より暗い線。depth は暗さ、thin は 1 画素に細めた芯"""

    def __init__(self, look):
        from scipy import ndimage
        from skimage.filters import apply_hysteresis_threshold
        from skimage.morphology import skeletonize
        lum = _lum(look.soft)
        self.depth = ndimage.grey_closing(lum, footprint=_disk(4)) - lum
        self.thin = skeletonize(apply_hysteresis_threshold(self.depth, PEN_LOW, PEN_HIGH))
        self.near = ndimage.distance_transform_edt(~self.thin)

    def ends(self):
        """行き止まりの (x, y, 外向きの向き x, y, 線の暗さ)"""
        import numpy as np
        from scipy import ndimage
        around = ndimage.convolve(self.thin.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") - self.thin
        out = []
        for y, x in np.argwhere(self.thin & (around == 1)):
            path, seen = [(int(x), int(y))], {(int(x), int(y))}
            while len(path) < 14:
                cx, cy = path[-1]
                more = [(cx + i, cy + j) for j in (-1, 0, 1) for i in (-1, 0, 1) if (cx + i, cy + j) not in seen
                        and 0 <= cx + i < self.thin.shape[1] and 0 <= cy + j < self.thin.shape[0] and self.thin[cy + j, cx + i]]
                if len(more) != 1 and len(path) > 1:
                    if not more or max(abs(more[0][0] - m[0]) + abs(more[0][1] - m[1]) for m in more) > 1:
                        break
                if not more:
                    break
                seen.update(more)
                path.append(more[0])
            if len(path) < 7:
                continue
            (u, v), (p, q) = path[0], path[min(len(path) - 1, 9)]
            n = math.hypot(u - p, v - q)
            out.append((u, v, (u - p) / n, (v - q) / n, float(np.median([self.depth[j, i] for i, j in path[2:]]))))
        return out


def _gaps(pen, zone) -> list:
    """輪郭の線が、短い所だけ抜けた切れ口の組 [(x, y, x, y)]。向かい合い、間に線の暗さがほとんど残っていない物"""
    out, ends = [], pen.ends()
    for i, p in enumerate(ends):
        for q in ends[i + 1:]:
            vx, vy = q[0] - p[0], q[1] - p[1]
            far = math.hypot(vx, vy)
            if not 3 <= far <= GAP or not (zone[p[1], p[0]] or zone[q[1], q[0]]):
                continue
            vx, vy = vx / far, vy / far
            if p[2] * vx + p[3] * vy < 0.85 or q[2] * vx + q[3] * vy > -0.85:
                continue
            # 2 つの切れ口を結ぶ所の左右 2 画素までで、一番暗い線を見る（曲がった線でも拾う）
            least = min(max(float(pen.depth[min(max(int(round(p[1] + vy * t + vx * k)), 0), pen.depth.shape[0] - 1),
                                            min(max(int(round(p[0] + vx * t - vy * k)), 0), pen.depth.shape[1] - 1)]) for k in (-2, -1, 0, 1, 2))
                        for t in range(2, int(far) - 1)) if far >= 5 else PEN_LOW
            if least < GAP_DARK * min(p[4], q[4]):
                out.append((p[0], p[1], q[0], q[1]))
    return out


def _starts(look, ring, gx, gy, inward):
    """縁に沿った帯 ring の上で、縁をまたぐ向きの境目の点 [(x, y, dx, dy)]。1 本の境目から 1 つ"""
    import numpy as np
    out = []
    ys, xs = np.nonzero(ring & (look.slope > EDGE))
    for k in np.argsort(-look.slope[ys, xs]):
        x, y = int(xs[k]), int(ys[k])
        if any(abs(x - u[0]) < 5 and abs(y - u[1]) < 5 for u in out):
            continue
        dx, dy = look.way[y, x]
        across = (dx * gx[y, x] + dy * gy[y, x]) * inward
        if abs(across) < 0.45:
            continue
        out.append((x, y, dx, dy) if across > 0 else (x, y, -dx, -dy))
    return out


def _rim(solid) -> list:
    """直した所の縁に沿った点の列 [(y, x, 内向きの向き y, x)]。1 画素おき"""
    import numpy as np
    from scipy import ndimage
    from skimage.measure import find_contours
    depth = np.where(solid, ndimage.distance_transform_edt(solid) - 0.5, 0.5 - ndimage.distance_transform_edt(~solid))
    gy, gx = np.gradient(ndimage.gaussian_filter(depth, 2.0))
    out = []
    for line in find_contours(depth, 0.0):
        far = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
        if far[-1] < 30:
            continue
        s = np.arange(0, far[-1])
        y, x = np.interp(s, far, line[:, 0]), np.interp(s, far, line[:, 1])
        if np.allclose(line[0], line[-1]):
            y, x = (ndimage.gaussian_filter1d(v, 1.5, mode="wrap") for v in (y, x))
        ny, nx = (ndimage.gaussian_filter1d(ndimage.map_coordinates(g, [y, x], order=1), 2, mode="wrap") for g in (gy, gx))
        size = np.hypot(nx, ny) + 1e-6
        out.append((y, x, ny / size, nx / size))
    return out


def _fault(a, rim, at: float = 0.0):
    """縁に沿った点ごとの、縁（at 画素だけ内へ寄せた所）のすぐ外とすぐ内の帯の重ならない分。縁を斜めにまたぐ線は、外どうし・内どうしの
    帯の傾きから先を読むので、つながっていれば重なる。直す前の絵が無くても測れる"""
    import numpy as np
    from scipy import ndimage
    y, x, ny, nx = rim
    t = np.array([-3, -1, 1, 3], np.float32)[:, None] + at
    rows = np.stack([ndimage.map_coordinates(a[..., c], [y + ny * t, x + nx * t], order=1, mode="nearest") for c in range(3)], axis=2)

    def slid(p, q):
        out = []
        for k in range(-SLIDE, SLIDE + 1):
            half = k // 2
            out.append(ndimage.gaussian_filter1d(np.minimum(np.abs(np.roll(rows[q], half - k, 0) - np.roll(rows[p], half, 0)).max(axis=1), 120), 3.0, mode="wrap"))
        return np.array(out)
    over, outer, inner = slid(1, 2), slid(0, 1), slid(2, 3)
    prior = np.abs(np.arange(-SLIDE, SLIDE + 1))[:, None] * 0.3
    ways, n = ((outer + prior).argmin(axis=0), (inner + prior).argmin(axis=0)), np.arange(len(y))
    least = np.min([over[np.clip(k + j, 0, 2 * SLIDE), n] for k in ways for j in (-1, 0, 1)], axis=0)
    return least - np.maximum(outer.min(axis=0), inner.min(axis=0))


def _faults(others, after, solid):
    """(縁の段差 [(x, y)], 縁の全部で足した、重ならない分)。others は、縁で切り替わっていない絵（直す前の絵、模型の描いた絵）。その絵でも同じ所で終わる線・曲がる角は、
    直しの段差ではない"""
    import numpy as np
    from scipy import ndimage
    out, rough = [], 0.0
    for rim in _rim(solid):
        now = _fault(after, rim)
        for other in others:
            now = np.minimum(now, now - ndimage.maximum_filter1d(_fault(other, rim), 9, mode="wrap"))
        rough += float(np.maximum(now - FAULT / 4, 0).sum())
        hit = now > FAULT
        for k in np.argsort(-now):
            if not hit[k]:
                break
            out.append((float(rim[1][k]), float(rim[0][k])))
            near = np.abs(np.arange(len(hit)) - k)
            hit &= np.minimum(near, len(hit) - near) > 9
    return out, rough


def _cuts(others, new, depth):
    """(新しい切れ, 前からの切れ)。どれも、消えた所の (x, y)。others は、縁で切り替わっていない絵（_faults と同じ）の境目"""
    import numpy as np
    from scipy import ndimage
    soft = ndimage.gaussian_filter(depth, 2.0)
    gy, gx = np.gradient(soft)
    size = np.hypot(gx, gy) + 1e-6
    gx, gy = gx / size, gy / size
    fresh, stale = [], []
    most = ZONE_IN + 2
    for x, y, dx, dy in _starts(new, (depth > -5) & (depth <= -3), gx, gy, 1):
        start = new.blend(x, y)
        if start <= 10:
            continue
        path, end = new.follow(x, y, dx, dy, most)
        weak = [q for q in path if new.at(depth, *q) <= ZONE_IN - 6 and new.blend(*q) < DIP * start]
        if not weak and end == "dead" and new.at(depth, *path[-1]) <= ZONE_IN - 6:
            weak = [path[-1]]
        if not weak:
            continue
        spot, seen, kept = min(weak, key=lambda q: new.blend(*q)), False, True
        for other in others:
            if not 0.6 * start < other.blend(x, y) < start / 0.6:
                continue   # この絵には、同じ所に線が無い
            seen = True
            was, gone = other.follow(x, y, dx, dy, most)
            if gone and end == gone == "dead" and abs(len(was) - len(path)) <= 4 and new.sides(x, y, dx, dy) > SIDES:
                stale.append(path[-1])
            kept &= not gone and min(other.blend(*q) for q in was) > DIP_WAS * other.blend(x, y)
        if seen and kept:   # 縁で切り替わっていない絵では、薄れも終わりもしない線
            fresh.append(spot)
    return fresh, stale


def _steps(a, b, depth, solid):
    """縁に沿って続く色の段の画素（真偽の配列）"""
    import numpy as np
    from scipy import ndimage
    soft = ndimage.gaussian_filter(depth, 2.0)
    gy, gx = np.gradient(soft)
    size = np.hypot(gx, gy) + 1e-6
    ys, xs = np.nonzero(solid & (depth <= 1.0))
    out = np.zeros(solid.shape, bool)
    if not len(ys):
        return out
    nx, ny = gx[ys, xs] / size[ys, xs], gy[ys, xs] / size[ys, xs]
    t = np.arange(-15, 19)
    calm_b = np.stack([ndimage.gaussian_filter(b[..., c], 1.0) for c in range(3)], axis=2)
    calm_a = np.stack([ndimage.gaussian_filter(a[..., c], 1.0) for c in range(3)], axis=2)
    where = [ys[:, None] + ny[:, None] * t, xs[:, None] + nx[:, None] * t]
    inside = (where[0] >= 0) & (where[0] < solid.shape[0]) & (where[1] >= 0) & (where[1] < solid.shape[1])

    def read(img):
        return np.stack([ndimage.map_coordinates(img[..., c], where, order=1, mode="nearest") for c in range(3)], axis=2)
    after, before = read(calm_b), read(calm_a)

    def mean(v, lo, hi):
        return v[:, (t >= lo) & (t <= hi)].mean(axis=1)
    jump = mean(after, 13, 17) - mean(after, -6, -2)
    outer, inner = mean(after, -6, -2) - mean(after, -15, -11), mean(after, 16, 18) - mean(after, 12, 14)
    slope = np.abs(np.diff(after, axis=1)).max(axis=2)
    # 縁の外から中までに、線や物の境目が 1 つも無い所だけ
    even = (slope.max(axis=1) < SMOOTH) & inside.all(axis=1)
    big = np.abs(jump).max(axis=1)
    # 段は、縁のなじませた幅でだけ色が変わる。外も中も同じように変わり続ける所は、もとからの明るさの移り変わり
    even &= np.maximum(np.abs(outer).max(axis=1), np.abs(inner).max(axis=1)) < big / 3
    was = mean(before, 13, 17) - mean(before, -6, -2)
    even_before = np.abs(np.diff(before, axis=1)).max(axis=2).max(axis=1) < SMOOTH
    extra = np.where(even_before, np.minimum(big, np.abs(jump - was).max(axis=1)), big)
    hit = even & (extra > STEP)
    out[ys[hit], xs[hit]] = True
    joined = ndimage.binary_dilation(out, iterations=2)
    lab, n = ndimage.label(joined, structure=np.ones((3, 3), bool))
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        part = out[sl] & (lab[sl] == k)
        if part.sum() < STEP_RUN:
            out[sl][lab[sl] == k] = False
    return out


def _plain(b, depth, new):
    """外の模様が、同じ色の面の続きなのに中で消えた画素"""
    import numpy as np
    from scipy import ndimage
    lum = _lum(b)
    grain = np.abs(lum - ndimage.gaussian_filter(lum, 2.0))
    calm = ~ndimage.binary_dilation(new.slope > EDGE, iterations=4)
    out_side, in_side = calm & (depth < 0), calm & (depth > 10)

    def spread(v, where, s):
        w = ndimage.gaussian_filter(where.astype(np.float32), s)
        return ndimage.gaussian_filter(np.where(where, v, 0).astype(np.float32), s) / np.maximum(w, 1e-4), w
    g_out, w_out = spread(grain, out_side, 14)
    g_in, w_in = spread(grain, in_side, 4)
    same = np.ones(lum.shape, bool)
    for c in range(3):
        same &= np.abs(spread(b[..., c], out_side, 14)[0] - spread(b[..., c], in_side, 4)[0]) < 14
    hit = in_side & (w_out > 0.02) & (w_in > 0.3) & same & (g_out > GRAIN) & (g_in < GRAIN_KEEP * g_out)
    lab, n = ndimage.label(hit)
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    return (sizes >= GRAIN_LEAST)[lab]


def _scraps(a, b, old, new, depth, solid):
    """縁の近くに増えた点と、消した線の薄い跡の画素"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from atelier.ai import phase_dirt
    im_a, im_b = (Image.fromarray(np.clip(v, 0, 255).astype(np.uint8)) for v in (a, b))
    was = ndimage.binary_dilation(phase_dirt.dark_spots(im_a)[0] | phase_dirt.speck_mask(im_a)[0], iterations=2)
    # わずかな濃さの揺れで点と読まれたり読まれなかったりする、前からの模様は除く
    dots = (phase_dirt.dark_spots(im_b)[0] | phase_dirt.speck_mask(im_b)[0]) & ~was & (depth > 0) & (np.abs(a - b).max(axis=2) > 20)
    out = np.zeros(solid.shape, bool)
    lab, n = ndimage.label(dots, structure=np.ones((3, 3), bool))
    for k in range(1, n + 1):
        one = lab == k
        ring = ndimage.binary_dilation(one, iterations=6) & ~ndimage.binary_dilation(one, iterations=4)
        if (new.slope[ring] < EDGE).mean() > 0.95:   # まわりが平らな、離れた点だけ（線の一部は点ではない）
            out |= one
    # 薄い跡: 前の強い境目の所に、同じ向きの弱い段だけが続いている。近くに今の形の縁がある所は、その縁の影や光と区別できない
    gone = (old.slope > EDGE * 1.5) & (depth > 1) & (ndimage.maximum_filter(new.slope, size=35) < EDGE)
    ys, xs = np.nonzero(gone)
    if not len(ys):
        return out
    nx, ny = -old.way[ys, xs, 1], old.way[ys, xs, 0]

    def read(img, k):
        return np.stack([ndimage.map_coordinates(img[..., c], [ys + ny * k, xs + nx * k], order=1, mode="nearest") for c in range(3)], axis=1)
    then = read(old.soft, 3) - read(old.soft, -3)
    now = read(new.soft, 2.5) - read(new.soft, -2.5)
    drift = ((read(new.soft, 8) - read(new.soft, 3)) + (read(new.soft, -3) - read(new.soft, -8))) / 2
    now = now - drift
    size = np.linalg.norm(then, axis=1) + 1e-6
    along = (now * then).sum(axis=1) / size   # 前の段と同じ向きの成分
    hit = (np.abs(along) > TRACE_LEAST) & (np.abs(along) < 0.5 * size)
    for sign in (1, -1):
        trace = np.zeros(solid.shape, bool)
        trace[ys[hit & (along * sign > 0)], xs[hit & (along * sign > 0)]] = True
        lab, _n = ndimage.label(trace, structure=np.ones((3, 3), bool))
        for k, sl in enumerate(ndimage.find_objects(lab), 1):
            if max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) >= TRACE:
                out[sl] |= lab[sl] == k
    return out


def _box(ys, xs, x0, y0, pad=2):
    return (int(xs.min()) + x0 - pad, int(ys.min()) + y0 - pad, int(xs.max()) + x0 + 1 + pad, int(ys.max()) + y0 + 1 + pad)


def _boxes(mask, x0, y0, near=4):
    import numpy as np
    from scipy import ndimage
    if not mask.any():
        return []
    lab, n = ndimage.label(ndimage.binary_dilation(mask, iterations=near))
    return [_box(*np.nonzero(mask & (lab == k)), x0, y0) for k in range(1, n + 1)]


def measure(before, after, mask=None, drawn=None) -> dict:
    """直した所のつなぎ目を測る。返すのは {"cuts", "steps", "plain", "scraps", "old"}（どれも枠 (左, 上, 右, 下) の列）と
    "rough"（縁の食い違いを全部足した数。切れとは数えない小さい食い違いも、つなぎ方を比べるときに見る）。
    before・after は同じ大きさの絵、mask は直した囲み。drawn は、囲みの外側まで描いた模型の絵
    （外の線を中に合わせて動かした直しで渡す。動いた線は、直す前の絵の同じ所には無いので、模型の絵のほうと比べる）。大きさが違う絵と小さすぎる絵は測らない（"readable" が偽）"""
    import numpy as np
    from scipy import ndimage
    none = {**{k: [] for k in KINDS}, "old": [], "rough": 0.0}
    if before is None or after is None or before.size != after.size or min(after.size) < SIDE_LEAST:
        return {"readable": False, **none}
    a, b = _rgb(before), _rgb(after)
    solid = _region(a, b, None if mask is None else np.asarray(mask.convert("L").resize(after.size)) > 0)
    if not solid.any():
        return {"readable": True, **none}
    x0, y0, x1, y1 = _window(solid, after.size)
    a, b, solid = a[y0:y1, x0:x1], b[y0:y1, x0:x1], solid[y0:y1, x0:x1]
    d = a if drawn is None else _rgb(drawn.crop((x0, y0, x1, y1)))
    depth = np.where(solid, ndimage.distance_transform_edt(solid), -ndimage.distance_transform_edt(~solid)).astype(np.float32)
    old, new = _Look(a), _Look(b)
    fresh, stale = _cuts((old,) if drawn is None else (old, _Look(d)), new, depth)
    zone = depth > -ZONE_OUT
    ink_old, ink_new = _Pen(old), _Pen(new)

    def breaks(ink):
        return [((g[0] + g[2]) / 2, (g[1] + g[3]) / 2) for g in _gaps(ink, zone)]
    was = breaks(ink_old)
    stale += [mid for mid in breaks(ink_new) if any(math.hypot(mid[0] - u[0], mid[1] - u[1]) < MOVED for u in was)]
    steps, rough = _faults((a,) if drawn is None else (a, d), b, solid)
    fresh += [p for p in steps if not any(math.hypot(p[0] - u[0], p[1] - u[1]) < 6 for u in fresh)]

    def spans(cuts):
        return [(int(x) + x0 - 6, int(y) + y0 - 6, int(x) + x0 + 7, int(y) + y0 + 7) for x, y in cuts]
    return {"readable": True, "rough": rough, "cuts": spans(fresh), "old": spans(stale),
            "steps": _boxes(_steps(a, b, depth, solid), x0, y0), "plain": _boxes(_plain(b, depth, new), x0, y0),
            "scraps": _boxes(_scraps(a, b, old, new, depth, solid), x0, y0)}


def slips(image, seam, good=None) -> list:
    """前の直しの縁 seam に沿って、できあがった絵 image だけを見て、横へずれて食い違った線と境目 [(x, y)]。
    直す前の絵が無くても測れるので、あとの工程が、前の工程の直しの縁を確かめるのに使う。
    縁の外で見えている線が、縁のすぐ内では無くなり、少し離れた所に同じ線がある所を数える。1 枚の絵だけでは、線の終わりや斜線の束も
    同じ形に見えることがあるので、縁と平行な、縁でない線の上でも同じように数え、縁の上にだけ多いときに食い違いとする。
    食い違いが 1 本だけの所は、絵の形と区別できないので数えない（線の絵の 1 本の段差は line_steps が見る）。
    good は、その縁をつないで確かめたときの絵。渡すと、そこに同じ形であった線の終わりと角は絵の形と分かるので除き、縁の片側が good のまま
    変わっていない所では、1 本だけの食い違いも数える。描き直した絵や、線の絵と色の絵のように描き方の違う絵では、good に無い線の終わりや
    影があるので、1 本だけでは数えない"""
    import numpy as np
    from scipy import ndimage
    if min(image.size) < SIDE_LEAST:
        return []
    solid = np.asarray(seam.convert("L").resize(image.size)) > 127
    if not solid.any() or solid.all():
        return []
    x0, y0, x1, y1 = _window(solid, image.size)
    a, solid = _rgb(image.crop((x0, y0, x1, y1))), solid[y0:y1, x0:x1]
    known = None if good is None else _rgb((good if good.size == image.size else good.resize(image.size)).crop((x0, y0, x1, y1)))
    h, w = solid.shape
    out, look = [], None
    for rim in _rim(solid):
        y, x, ny, nx = rim
        n = len(y)
        if n < 4 * SLIP_FAR:
            continue
        beside = {at: _fault(a, rim, at) for at in (0.0, -2.0, 2.0)}
        if max(v.max() for v in beside.values()) <= SLIP:
            continue     # 縁の上に食い違いが 1 つも無ければ、平行な線と比べるまでもない（ほとんどの直しはここで終わる）
        beside.update({at: _fault(a, rim, at) for at in (-20.0, -16.0, -12.0, -8.0, 8.0, 12.0, 16.0, 20.0)})
        look = look or _Look(a)
        # あとの工程は線を引き直すので、同じ形でも縁からの離れが 2 画素ほど違う
        shape, kept = 0.0, np.zeros(n, bool)
        if known is not None:
            shape = ndimage.maximum_filter1d(np.max([_fault(known, rim, at) for at in (-2.0, 0.0, 2.0)], axis=0), 9, mode="wrap")
            # 縁の片側が good のまま変わっていない所では、good に無い食い違いはどれも新しい。絵の形かどうかを、ほかの線と比べるまでもない
            for t in ((-8, -6, -4, -2), (2, 4, 6, 8)):
                t = np.array(t, np.float32)[:, None]
                off = [np.stack([ndimage.map_coordinates(v[..., c], [y + ny * t, x + nx * t], order=1, mode="nearest") for c in range(3)]) for v in (a, known)]
                drawn = np.max([ndimage.maximum_filter1d(v, 17, mode="wrap") - ndimage.minimum_filter1d(v, 17, mode="wrap") for v in off[0].min(axis=1)], axis=0)
                # 何も描いていない紙が同じなだけの所は、変わっていない証拠にならない
                kept |= (ndimage.maximum_filter1d(np.abs(off[0] - off[1]).max(axis=(0, 1)), 17, mode="wrap") < SAME_AS) & (drawn > SLIP_INK)

        def along(at):
            """縁のその所の近くを、縁に沿って走る線が通っているか（点ごと）。縁に触れるだけの線は、少し進むだけで大きく横へ動いて見える"""
            iy, ix = np.clip(np.rint(y + ny * at), 0, h - 1).astype(int), np.clip(np.rint(x + nx * at), 0, w - 1).astype(int)
            flat = np.abs(look.way[iy, ix, 0] * nx + look.way[iy, ix, 1] * ny) < SLIP_FLAT
            return ndimage.maximum_filter1d((flat & (look.slope[iy, ix] > EDGE)).astype(np.uint8), 11, mode="wrap") > 0
        edge = (x < 4) | (y < 4) | (x > w - 5) | (y > h - 5)      # 絵の端

        def count(level):
            """縁から level だけ離れた線の上の、食い違いの所 [k]。縁のまわり 12 画素の平行な線でも同じだけ重ならない所は除く"""
            plain = ndimage.maximum_filter1d(np.max([beside[at] for at in beside if abs(at) != 2 and 6 < abs(at - level) < 14], axis=0), 25, mode="wrap")
            hits = []
            for at in (level, level - 2.0, level + 2.0):     # あとの工程は絵を引き直すので、縁は 2 画素ほど動く
                now = beside[at] if at in beside else _fault(a, rim, at)
                here = kept if level == 0 else np.zeros(n, bool)
                now = now - np.where(here, 0, np.maximum(plain, 0)) - (np.maximum(shape, 0) if level == 0 else 0)
                rows = [np.stack([ndimage.map_coordinates(a[..., c], [y + ny * t, x + nx * t], order=1, mode="nearest") for c in range(3)], axis=1)
                        for t in (at - 1.5, at + 1.5)]
                hit = (now > SLIP) & ~edge & (here | ~(along(at - 3.5) & along(at + 3.5)))
                for k in np.argsort(-now):
                    if now[k] <= SLIP:
                        break
                    if hit[k]:
                        near = np.abs(np.arange(n) - k)
                        hit &= np.minimum(near, n - near) > 9
                        if all(min(abs(k - q), n - abs(k - q)) > 12 for q in hits) and (here[k] or _slipped(rows, int(k), n)):
                            hits.append(int(k))
            return hits
        found = count(0.0)
        certain = [k for k in found if kept[k]]
        if len(found) - len(certain) < 2:
            out += [(float(x[k]) + x0, float(y[k]) + y0) for k in certain]
            continue
        usual = float(np.mean([len(count(v)) for v in (-12.0, 12.0)]))
        if len(found) - len(certain) < SLIP_MORE * usual + 2:
            found = certain
        if found:
            out += [(float(x[k]) + x0, float(y[k]) + y0) for k in found]
    return out


def _slipped(rows, k, n) -> bool:
    """縁の片側の、k のまわりの線の断面が、反対側では SLIP_FAR 画素までの別の所にそのままあるか"""
    import numpy as np
    span = np.arange(-6, 7)
    for p, q in (rows, rows[::-1]):
        for j in (-6, -3, 0, 3, 6):     # 食い違いの点は、線の中心から外れていることがある
            mine = p[(k + j + span) % n]
            if np.abs(mine - np.median(mine, axis=0)).max() < SLIP_INK:
                continue
            miss = np.array([np.abs(mine - q[(k + j + s + span) % n]).max(axis=1).mean() for s in range(-SLIP_FAR, SLIP_FAR + 1)])
            here = miss[SLIP_FAR - 1:SLIP_FAR + 2].min()
            s = int(miss.argmin()) - SLIP_FAR
            if abs(s) >= 2 and miss.min() < SLIP_SAME * here and here > SLIP_INK / 4:
                return True
    return False


def told(got) -> str:
    """測った結果を 1 行の言葉にする（つながっていれば空）"""
    return "、".join(f"{name} {len(got[k])} か所" for k, name in KINDS.items() if got.get(k))
