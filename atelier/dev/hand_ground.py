"""古い手を消した所の地。周りの地の続きを、隣の地の小さな写しを継いで作る。

ぼかした色で埋めると、手をまたぐ線がぼけ、布目が消え、戸の濃淡に斜めの筋が残った。写しは明るさの段差（隣の画素との差）で継ぐので、
周りのなだらかな色の変化はそのまま続き、継ぎ目も出ない。"""
from __future__ import annotations

HALF = 3           # 写しの半分の幅（7 画素の正方形）
DRIFT = 14.0       # 写し元と写し先で、明るさがこれだけ違っても同じ模様とみる（地のなだらかな濃淡の分）
RING = 0.45        # 消す所を囲む輪のうち、地が見えている割合の下限。これより少なければ、続きを決められない（私の推測）


def readable(hole, avoid) -> float:
    """消す所のすぐ外の輪のうち、地が見えている割合"""
    from scipy import ndimage
    ring = ndimage.binary_dilation(hole, iterations=6) & ~ndimage.binary_dilation(hole, iterations=2)
    return float((ring & ~avoid).sum() / max(1, ring.sum()))


HOLD = 0.04        # 写しの色そのものへ寄せる強さ。段差だけで解くと、線の継ぎ目の食い違いが、まわりへ広くにじむ


def _harmonic(b, hole, known, gx=None, gy=None, near=None, hold=HOLD):
    """hole の中を、段差が gx・gy（無ければ 0）に一番近く、色が near から離れない色で埋める。known でも hole でもない所とは、つながない"""
    import numpy as np
    from scipy import sparse
    from scipy.sparse.linalg import splu
    h, w = hole.shape
    number = np.full(h * w, -1)
    inside = np.nonzero(hole.ravel())[0]
    number[inside] = np.arange(len(inside))
    flat, ok, n = b.reshape(-1, b.shape[2]), known.ravel(), len(inside)
    diagonal, right = np.full(n, 1e-6), np.zeros((n, b.shape[2]))
    rows, cols = [], []
    y, x = np.divmod(inside, w)
    for dy, dx, g, sign in ((0, 1, gx, 1), (0, -1, gx, -1), (1, 0, gy, 1), (-1, 0, gy, -1)):
        yy, xx = y + dy, x + dx
        fits = (yy >= 0) & (yy < h) & (xx >= 0) & (xx < w)
        at = np.where(fits, yy * w + xx, 0)
        inner, edge = fits & (number[at] >= 0), fits & ok[at] & (number[at] < 0)
        diagonal += inner | edge
        rows.append(np.nonzero(inner)[0])
        cols.append(number[at[inner]])
        right[edge] += flat[at[edge]]
        if g is not None:      # 段差は、左（上）の画素の所に持つ
            step = g.reshape(-1, b.shape[2])[inside if sign > 0 else at]
            right -= sign * step * (inner | edge)[:, None]
    if near is not None:
        hold = hold + 0.5 * np.maximum(0, 4 - np.round(diagonal))      # 袖に接して隣の少ない画素は、段差の誤りが積もって暗い点になる
        diagonal += hold
        right += hold[:, None] * near.reshape(-1, b.shape[2])[inside]
    rows, cols = np.concatenate(rows), np.concatenate(cols)
    m = sparse.csc_matrix((np.concatenate([diagonal, -np.ones(len(rows))]), (np.concatenate([np.arange(n), rows]), np.concatenate([np.arange(n), cols]))), shape=(n, n))
    out = b.copy()
    out.reshape(-1, b.shape[2])[inside] = splu(m).solve(right)
    return out


def _spread(b, good):
    """地の画素の色を、近い所からなだらかに広げた物"""
    import numpy as np
    from scipy import ndimage
    near = ndimage.distance_transform_edt(~good, return_distances=False, return_indices=True)
    out, have = b[near[0], near[1]] * 1e-2, np.full(good.shape, 1e-2, np.float32)      # 地から遠い所は、一番近い地の色
    for s in (2, 6, 18, 54):
        w = ndimage.gaussian_filter(good.astype(np.float32), s)
        k = np.clip(w / 0.1, 0, 1) * (1 - have)
        out += np.stack([ndimage.gaussian_filter(b[..., c] * good, s) for c in range(3)], 2) / np.maximum(w, 1e-6)[..., None] * k[..., None]
        have += k
    return out / have[..., None]


def lines(b, hole, good):
    """消す所をまたぐ線（柱や戸の縁）を、両側からまっすぐつないだ色と、つなげた所の確かさ（0〜1）。

    写しだけでは、またぐ線の途中に手掛かりが無く、線の無い地で埋まった。線を横切る色の並びが両側で同じ向きだけを、線とみる"""
    import numpy as np
    from scipy import ndimage
    ys, xs = np.nonzero(hole)
    ok = ndimage.binary_erosion(good, iterations=1)
    plain = np.stack([ndimage.gaussian_filter(b[..., c], 0.5) for c in range(3)], 2)
    wide = np.maximum(ndimage.gaussian_filter(ok.astype(np.float32), 14), 1e-4)
    soft = plain - np.stack([ndimage.gaussian_filter(plain[..., c] * ok, 14) / wide for c in range(3)], 2)
    best, color = np.zeros(len(ys), np.float32), np.zeros((len(ys), 3), np.float32)
    far, offs = int(2.2 * max(np.ptp(ys), np.ptp(xs), 8)) // 2, np.arange(-6, 7, 1.0)

    def at(image, spots):
        return np.stack([ndimage.map_coordinates(image[..., c], spots, order=1, mode="nearest") for c in range(3)], -1)
    for turn in [*range(-12, 13, 1), *range(78, 103, 1)]:
        dy, dx = np.cos(np.radians(turn)), np.sin(np.radians(turn))
        reach = []
        for way in (1, -1):
            dist, wait = np.full(len(ys), np.inf, np.float32), np.arange(len(ys))
            for t in range(1, far):
                if not len(wait):
                    break
                y, x = np.rint(ys[wait] + way * t * dy).astype(int), np.rint(xs[wait] + way * t * dx).astype(int)
                inside = (y >= 0) & (x >= 0) & (y < hole.shape[0]) & (x < hole.shape[1])
                wait, y, x = wait[inside], y[inside], x[inside]
                out = ~hole[y, x]
                hit = out & ok[y, x]
                dist[wait[hit]] = t
                wait = wait[~(out & ~good[y, x]) & ~hit]      # 服や体に当たった側は、地の色が分からない
            reach.append(dist)
        both = np.nonzero(np.isfinite(reach[0]) & np.isfinite(reach[1]))[0]
        if not len(both):
            continue
        rows, sure = [], np.ones(len(both), np.float32)
        for way, dist in zip((1, -1), reach):
            each = []
            for more in (3, 6, 9):      # 1 か所だけの並びでは、模様の粒を線と読む
                spots = np.stack([ys[both] + way * (dist[both] + more) * dy, xs[both] + way * (dist[both] + more) * dx])
                each.append(at(soft, spots[:, :, None] + np.stack([-dx * offs, dy * offs])[:, None]))
                sure *= ndimage.map_coordinates(ok.astype(np.float32), spots, order=1, cval=0) > 0.9
            rows.append(np.mean(each, 0))
        one, two = rows
        a, c = one - one.mean(1, keepdims=True), two - two.mean(1, keepdims=True)
        height = np.sqrt((a ** 2).sum(2).mean(1)), np.sqrt((c ** 2).sum(2).mean(1))
        like = (a * c).sum((1, 2)) / np.maximum(np.sqrt((a ** 2).sum((1, 2)) * (c ** 2).sum((1, 2))), 1e-3)
        k = sure * np.clip((like - 0.75) / 0.15, 0, 1) * np.clip((np.minimum(*height) - 2.0) / 2.5, 0, 1) * (1.0 - 0.01 * min(abs(turn), abs(turn - 90)))
        won = k > best[both]
        i = both[won]
        if not len(i):
            continue
        share = (reach[1][i] / (reach[0][i] + reach[1][i]))[:, None]
        ends = []
        for way, dist in zip((1, -1), reach):
            ends.append(np.mean([at(plain, np.stack([ys[i] + way * (dist[i] + more) * dy, xs[i] + way * (dist[i] + more) * dx])) for more in (3, 6, 9)], 0))
        color[i], best[i] = ends[0] * share + ends[1] * (1 - share), k[won]
    out, much = b.copy(), np.zeros(hole.shape, np.float32)
    out[ys, xs], much[ys, xs] = color, best
    return out, much


def _smaller(a, weight):
    import numpy as np
    h, w = weight.shape[0] // 2 * 2, weight.shape[1] // 2 * 2
    fold = lambda v: v[:h, :w].reshape(h // 2, 2, w // 2, 2, *v.shape[2:]).sum((1, 3))
    total = fold(weight.astype(np.float32))
    return fold(a * weight[..., None]) / np.maximum(total, 1e-6)[..., None], total


class _Copies:
    """写し先の点ごとに、一番似た写し元を持つ"""

    def __init__(self, hole, good, rng, before=None):
        import numpy as np
        from scipy import ndimage
        self.shape, self.rng = hole.shape, rng
        side = 2 * HALF + 1
        inner = np.zeros(hole.shape, bool)
        inner[HALF:-HALF, HALF:-HALF] = True
        self.source = ndimage.binary_erosion(good, np.ones((side, side))) & inner
        self.y, self.x = np.nonzero(ndimage.binary_dilation(hole, np.ones((side, side))) & inner)
        self.number = np.full(hole.shape, -1)
        self.number[self.y, self.x] = np.arange(len(self.y))
        self.all = np.argwhere(self.source)
        pick = self.all[rng.integers(len(self.all), size=len(self.y))]
        self.sy, self.sx = pick[:, 0], pick[:, 1]
        if before is not None:      # 半分の大きさで見つけた写し元から始める
            n = before.number[np.minimum(self.y // 2, before.shape[0] - 1), np.minimum(self.x // 2, before.shape[1] - 1)]
            sy, sx = 2 * before.sy[n] + self.y % 2, 2 * before.sx[n] + self.x % 2
            use = (n >= 0) & self.valid(sy, sx)
            self.sy, self.sx = np.where(use, sy, self.sy), np.where(use, sx, self.sx)
        d = np.arange(-HALF, HALF + 1)
        self.dy, self.dx = (v.ravel() for v in np.meshgrid(d, d, indexing="ij"))

    def valid(self, sy, sx):
        import numpy as np
        h, w = self.shape
        return (sy >= 0) & (sy < h) & (sx >= 0) & (sx < w) & self.source[np.clip(sy, 0, h - 1), np.clip(sx, 0, w - 1)]

    def cut(self, a, y, x):
        return a[y[:, None] + self.dy, x[:, None] + self.dx]

    def search(self, a, sure, turns: int, reach: float, line=None, much=None, busy=None):
        """a に似た写し元を探す。line と much は、またぐ線の色と、その確かさ。busy は、写し元の、まわりの地に比べた目立ち方"""
        import numpy as np
        if busy is not None:
            plain = 1 - np.clip(2 * much[self.y, self.x], 0, 1)
        if line is not None:
            guide, firm = self.cut(line, self.y, self.x), 3.0 * self.cut(much, self.y, self.x) / (2 * HALF + 1) ** 2
        want, weight = self.cut(a, self.y, self.x), self.cut(sure, self.y, self.x)
        weight = weight / weight.sum(1, keepdims=True)

        def far(sy, sx, i):
            seen = self.cut(a, sy, sx)
            gap = seen - want[i]
            mean = (gap * weight[i][..., None]).sum(1)
            gap = gap - np.clip(mean, -DRIFT, DRIFT)[:, None]
            away = np.hypot(sy - self.y[i], sx - self.x[i]) / reach
            held = 0.0 if line is None else ((((seen - guide[i]) ** 2).sum(2)) * firm[i]).sum(1)
            if busy is not None:
                held = held + busy[sy, sx] * plain[i]
            return ((gap ** 2).sum(2) * weight[i]).sum(1) + 0.02 * (mean ** 2).sum(1) + 0.6 * away + held, mean      # 同じくらい似ていれば、近い方

        every = np.arange(len(self.y))
        cost, _mean = far(self.sy, self.sx, every)

        def take(sy, sx, ok):
            i = np.nonzero(ok & self.valid(sy, sx))[0]
            if len(i):
                now, _mean = far(sy[i], sx[i], i)
                won = now < cost[i]
                i = i[won]
                cost[i], self.sy[i], self.sx[i] = now[won], sy[i], sx[i]

        for turn in range(turns):
            for jump in (4, 1) if turn % 2 else (8, 2, 1):
                for oy, ox in ((0, jump), (0, -jump), (jump, 0), (-jump, 0)):
                    y, x = np.clip(self.y + oy, 0, self.shape[0] - 1), np.clip(self.x + ox, 0, self.shape[1] - 1)
                    n = self.number[y, x]
                    take(self.sy[n] - oy, self.sx[n] - ox, n >= 0)
            r = reach
            while r > 1:
                take(self.sy + np.rint(self.rng.uniform(-r, r, len(self.y))).astype(int), self.sx + np.rint(self.rng.uniform(-r, r, len(self.y))).astype(int), every >= 0)
                r /= 2.5
        self.cost, mean = far(self.sy, self.sx, every)
        self.drift = -np.clip(mean, -DRIFT, DRIFT)

    def mixed(self, a, sharp: bool = False, drift=0.0):
        """写しを重ねた物（a は色でも段差でもよい）。sharp なら、真ん中の写しだけを使う（重ねると細かい模様が薄れる）"""
        import numpy as np
        if sharp:
            out = np.zeros_like(a)
            out[self.y, self.x] = a[self.sy, self.sx] + drift
            return out
        good = np.exp(-self.cost / (2 * max(4.0, float(np.percentile(self.cost, 60)))))[:, None] * np.exp(-(self.dy ** 2 + self.dx ** 2) / 8.0) + 1e-9      # どの写しも似ていない所が、黒く抜けない
        at = ((self.y[:, None] + self.dy) * self.shape[1] + self.x[:, None] + self.dx).ravel()
        total = np.bincount(at, good.ravel(), self.shape[0] * self.shape[1])
        value = self.cut(a, self.sy, self.sx) + (drift[:, None] if np.ndim(drift) else drift)
        out = [np.bincount(at, (value[..., c] * good).ravel(), len(total)) / np.maximum(total, 1e-12) for c in range(a.shape[2])]
        return np.stack(out, 1).reshape(a.shape).astype(np.float32)


def _busy(a, good, hole):
    """7 画素四方ごとの、なだらかな地から外れた強さ。まわりの地の普通の細かさを超える分だけを返す。
    写しどうしは似ているだけで釣り合うので、線の通っていない所に、線の写しが塊で居着くことがある"""
    import numpy as np
    from scipy import ndimage
    w = np.maximum(ndimage.gaussian_filter(good.astype(np.float32), 5), 1e-3)
    soft = np.stack([ndimage.gaussian_filter(a[..., c] * good, 5) / w for c in range(3)], 2)
    off = ndimage.uniform_filter(((a - soft) ** 2).sum(2) * good, 2 * HALF + 1)
    near = good & (ndimage.distance_transform_edt(~hole) < 0.5 * max(hole.shape))
    usual = np.percentile(off[near], 75) if near.any() else 0.0
    return np.maximum(0, off - 2 * usual).astype(np.float32)


ISLAND = 12.0     # まわりの色とこれより違う所を、浮いた塊とみる（私の推測）

STRAY = 0.03      # 埋めた所に対する、浮いた塊の割合の上限。居着いた線は 0.08、色の境目がある正しい地は 0.01 まで


def islands(done, hole) -> int:
    """埋めた所の中で、縁のどこにもつながらずに浮いている、まわりと違う色の画素の数。地の続きの線は、必ず縁まで届く"""
    import numpy as np
    from scipy import ndimage
    if not hole.any():
        return 0
    ys, xs = np.nonzero(hole)
    cut = (slice(max(0, ys.min() - 20), ys.max() + 20), slice(max(0, xs.min() - 20), xs.max() + 20))
    a, h = done[cut], hole[cut]
    size = max(9, int(ndimage.distance_transform_edt(h).max()) // 2 * 2 + 1)
    # 4 分の 1 の大きさで真ん中の値を取る（大きい枠の計算は遅い）
    small = np.stack([ndimage.median_filter(a[::4, ::4, c], max(5, size // 4 * 2 + 1)) for c in range(3)], 2)
    soft = np.stack([ndimage.zoom(small[..., c], (h.shape[0] / small.shape[0], h.shape[1] / small.shape[1]), order=1) for c in range(3)], 2)
    part, n = ndimage.label(np.abs(ndimage.gaussian_filter(a, (1, 1, 0)) - soft).max(2) > ISLAND)
    count = np.bincount(part[h], minlength=n + 1)
    count[np.unique(part[~ndimage.binary_erosion(h, iterations=3)])] = 0
    count[0] = 0
    return int(count[count > 30].sum())


def fill(image, hole, avoid):
    """hole の中を、周りの地の続きで埋めた RGB の配列（小数）。avoid は、地として写してはいけない所（袖、手、肌）。hole の外は変えない。

    写しは似た物どうしで釣り合うので、まれに、線の通っていない所へ線の写しが塊で居着く。そのときだけ、線の写しを抑えて作り直す
    （初めから抑えると、片側にしか見えない窓の縁などの続きがぼけた）"""
    done = _filled(image, hole, avoid, False)
    odd = islands(done, hole)
    if odd > STRAY * hole.sum():
        again = _filled(image, hole, avoid, True)
        if islands(again, hole) < odd:
            return again
    return done


def smooth(image, hole, avoid):
    """hole の中を、縁の色からなだらかにつないだ RGB の配列。写しで埋めると、また点が写ってくる小さな穴に使う"""
    import numpy as np
    a = np.asarray(image.convert("RGB"), np.float32)
    ys, xs = np.nonzero(hole)
    if not len(ys):
        return a
    cut = (slice(max(0, ys.min() - 4), ys.max() + 5), slice(max(0, xs.min() - 4), xs.max() + 5))
    out = a.copy()
    out[cut] = np.clip(_harmonic(a[cut], hole[cut], ~(hole | avoid)[cut]), 0, 255)
    return out


def _filled(image, hole, avoid, calm: bool):
    import numpy as np
    from scipy import ndimage
    a = np.asarray(image.convert("RGB"), np.float32)
    if not hole.any():
        return a
    ys, xs = np.nonzero(hole)
    m = int(max(48, 0.9 * max(np.ptp(ys), np.ptp(xs))))
    at = (slice(max(0, ys.min() - m), ys.max() + m), slice(max(0, xs.min() - m), xs.max() + m))
    b, h = a[at], hole[at]
    good = ndimage.binary_opening(~(h | avoid[at]), iterations=2)
    thick = float(ndimage.distance_transform_edt(h).max())
    line, much = lines(b, h, good)
    levels, image_, hole_, good_ = [], b, h.astype(np.float32), good.astype(np.float32)
    while True:
        levels.append((image_, hole_ > 0, (good_ > 0.99) & ~(hole_ > 0), line, much))
        if thick < 5 or min(hole_.shape) < 60 or len(levels) > 4:
            break
        image_, known = _smaller(image_, good_)
        line, total = _smaller(line, much)
        much = total / 4
        hole_ = _fold_any(hole_)
        good_, thick = known / 4, thick / 2
    rng, copies, now = np.random.default_rng(1), None, None
    for depth in range(len(levels) - 1, -1, -1):
        a_, h_, g_, line, much = levels[depth]
        if not ndimage.binary_erosion(g_, np.ones((2 * HALF + 1,) * 2))[HALF:-HALF, HALF:-HALF].any():
            continue
        fresh = _Copies(h_, g_, rng, copies)
        blank = ~(h_ | g_)      # 袖や手の画素は、写し先の見本にも使わない
        x = None
        if copies is None:
            x = _harmonic(a_, h_, g_, near=_spread(a_, g_))
            x = x + (line - x) * (much * h_)[..., None]
        if x is None:
            up = np.repeat(np.repeat(now, 2, 0), 2, 1)
            up = np.pad(up, ((0, max(0, h_.shape[0] - up.shape[0])), (0, max(0, h_.shape[1] - up.shape[1])), (0, 0)), "edge")[:h_.shape[0], :h_.shape[1]]
            x = np.where(h_[..., None], ndimage.gaussian_filter(up, (0.7, 0.7, 0)), a_)
        copies, inside = fresh, ndimage.distance_transform_edt(h_)
        sure = np.where(blank, 1e-4, np.maximum(0.25, 0.9 ** inside)).astype(np.float32)
        gx, gy = np.diff(a_, axis=1, append=a_[:, -1:]), np.diff(a_, axis=0, append=a_[-1:])
        busy = _busy(a_, g_, h_) if calm else None
        base = _spread(a_, g_)
        base = np.where(h_[..., None], base + (line - base) * much[..., None], a_)

        def near():
            """重ねた写しの色。広い明るさは、まわりの地から広げた色に合わせる（写しごとの明るさの差が積もると、平らな壁に薄い縦のむらが出た）"""
            if not calm:
                return copies.mixed(a_, drift=copies.drift)
            got = np.where(h_[..., None], copies.mixed(a_, drift=copies.drift), a_)
            known = ndimage.gaussian_filter((~blank).astype(np.float32), 6) + 1e-3
            off = np.stack([ndimage.gaussian_filter((base - got)[..., c] * ~blank, 6) / known for c in range(3)], 2)
            return got + np.clip(off, -DRIFT, DRIFT)
        for turn in range(5 if depth else 3):
            copies.search(x, sure, 3 if turn else 5, max(h_.shape) / 2, line, much, busy)
            # 探す途中で段差だけに任せると、食い違った写しの明るさが行き過ぎ、次の回でそれに似た線が選ばれて広がる
            x = _harmonic(a_, h_, g_, copies.mixed(gx), copies.mixed(gy), near(), 0.3 if calm else HOLD)
        if not depth:
            x = _harmonic(a_, h_, g_, copies.mixed(gx, True), copies.mixed(gy, True), near())
        now = x
    out = a.copy()
    if now is not None:
        out[at] = np.where(h[..., None], np.clip(now, 0, 255), b)
    return out


TRACE = 9.0       # 続きの色とこれより違う画素は、古い手の線かにじみ
MARGIN = 4        # 古い手の縁のにじみとして、まわりに足す幅（画素）


def without(image, old, avoid, allowed, length: float):
    """古い手 old を消した地（RGB の配列）と、変えた所。消してよいのは allowed の中だけ。まわりに読める地が足りなければ (None, None)

    広く消して続きを作り、元の絵と違う画素（縁の線、にじみ、外れた指）だけを古い手とみなして、もう一度そこだけを消す。
    初めから広く消すと、正しい地まで作り物になる"""
    import numpy as np
    from scipy import ndimage
    wide = ndimage.binary_dilation(old, iterations=max(8, round(0.16 * length))) & allowed & ~avoid
    wide |= old & allowed
    if readable(wide, avoid) < RING:
        return None, None
    was = np.asarray(image.convert("RGB"), np.float32)
    first = fill(image, wide, avoid)
    gap = np.abs(ndimage.gaussian_filter(was - first, (0.8, 0.8, 0))).max(2)
    near = ndimage.binary_dilation(old, iterations=2)
    part, _n = ndimage.label((gap > TRACE) & wide | near & allowed)
    kept = np.unique(part[near & allowed])
    trace = np.isin(part, kept[kept > 0])
    hole = ndimage.binary_dilation(trace, iterations=MARGIN) & allowed
    hole = ndimage.binary_fill_holes(hole) & allowed
    return fill(image, hole, avoid), hole


def _fold_any(v):
    h, w = v.shape[0] // 2 * 2, v.shape[1] // 2 * 2
    return v[:h, :w].reshape(h // 2, 2, w // 2, 2).max((1, 3))
