"""手が袖口から出る所の形。袖口の縁の曲線、腕の輪郭が袖口を離れる 2 点、腕の太さ、袖口の下の陰、輪郭の線の濃さと太さを、元の絵から測る。

描き直した手を、元の袖口へ隙間も段も無くつなぐための物差し。袖口の縁の線は袖の物とし、手の側からは触らない。"""
from __future__ import annotations

from dataclasses import dataclass

BEND = 0.35, 0.08      # 袖口の縁の、手の側と袖の側へのふくらみの上限。袖口の半分の幅に対する割合（腕の輪郭まで含めて曲げない）


@dataclass
class Cuff:
    down: object        # 絵の各画素の、袖口の縁からの長さ（画素。手の側が +）
    across: object      # 腕を横切る向きの位置（画素）
    left: float         # 袖口の所の、腕の輪郭の線の真ん中（across の値）
    right: float
    thick: float        # 腕の太さ（画素）
    skin: object        # 古い手と、袖口までの腕の肌の画素
    shades: object      # 袖口から何画素下かごとの、肌の色（陰）
    earth: object = None      # 確かに地の色の画素（手と袖のまわりだけ）
    alike: bool = False       # 袖口の布が肌に近い色か
    aside: object = None      # 横へ曲がった古い手が、袖口の縁の延長より袖の側へ出ている所。袖ではないので消す

    def along(self, length: float):
        return self.down / length


@dataclass
class Ink:
    """元の手の縁の線。lined が偽なら、縁を線で描かない絵"""
    color: object
    width: float        # 太さ（画素）
    lined: bool
    share: float = 0.0  # 線が見えた縁の割合


def _flesh(lab, own):
    """肌の色の所（影も含む。線と白い布は除く）。own は確かに手の画素"""
    import numpy as np
    from scipy import ndimage
    v = lab[own]
    skin = np.median(v[v[:, 0] >= np.percentile(v[:, 0], 40)], 0)
    tint = float(np.hypot(*skin[1:])) or 1.0
    soft = np.stack([ndimage.gaussian_filter(lab[..., c], 0.6) for c in range(3)], 2)
    like = (soft[..., 1:] @ (skin[1:] / tint) > 0.45 * tint) & (soft[..., 0] > 0.5 * skin[0])
    line = ndimage.grey_closing(soft[..., 0], size=(7, 7)) - soft[..., 0]
    return like & (line < 9)


def _ground(lab, sure, reach: float):
    """地の色のおおよそ。確かに地の画素だけから、なだらかに広げる"""
    import numpy as np
    from scipy import ndimage
    out, have = np.zeros_like(lab), np.zeros(sure.shape)
    for s in (0.3 * reach, 0.8 * reach, 2 * reach):
        w = ndimage.gaussian_filter(sure.astype(np.float64), s)
        k = np.clip(w / 0.1, 0, 1) * (1 - have)
        out += np.stack([ndimage.gaussian_filter(lab[..., c] * sure, s) for c in range(3)], 2) / np.maximum(w, 1e-6)[..., None] * k[..., None]
        have += k
    return out / np.maximum(have, 1e-3)[..., None]


def _run(ok, gap: int = 4):
    """真の並びの、一番長い続き（gap までの切れ目は続きとみる）の初めと終わり"""
    best, begin, last = (0, 0), None, None
    for i, v in enumerate(ok):
        if not v:
            continue
        if last is None or i - last > gap:
            begin = i
        last = i
        best = max(best, (last - begin, begin))
    return best[1], best[1] + best[0]


UNLIKE = 6.0     # 同じ明るさの所で比べた色みの違いがこれより大きければ、手とは別の布とみる（私の推測）


def cloth_in(big, mine, way):
    """手の画素に混ざった、袖口の布の画素。部位分けは肌色の編み地を肌と読むことがあり、そのまま直すと袖口が消えた。
    袖の側にあり、線で手と仕切られ、同じ明るさの所の色みが手と違う塊だけを布とみる。肌は陰ほど赤くなるので、明るさをそろえずに比べると布と見分けられない"""
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab
    out = np.zeros(mine.shape, bool)
    ys, xs = np.nonzero(mine)
    if len(ys) < 100:
        return out
    cut = (slice(max(0, ys.min() - 9), ys.max() + 10), slice(max(0, xs.min() - 9), xs.max() + 10))
    lab, own = rgb2lab(np.asarray(big.convert("RGB"))[cut]), mine[cut]
    light = ndimage.gaussian_filter(lab[..., 0], 0.6)
    line = ndimage.grey_closing(light, size=(9, 9)) - light > 5
    part, n = ndimage.label(own & ~ndimage.binary_dilation(line))
    size = np.bincount(part.ravel(), minlength=n + 1)
    size[0] = 0
    if n < 2:
        return out
    yy, xx = np.mgrid[0:own.shape[0], 0:own.shape[1]]
    along = xx * way[0] + yy * way[1]
    big_ones = [k for k in range(1, n + 1) if size[k] > 0.12 * size.max()]
    hand = max(big_ones, key=lambda k: along[part == k].mean())      # 一番先の大きい塊が手
    step = (lab[..., 0] // 5).astype(int)

    def apart(k):
        """同じ明るさどうしで比べた、手との色みの違い。同じ明るさの所がほとんど無ければ 0（分からない）"""
        got = []
        for v in np.unique(step[part == k]):
            mine_, theirs = lab[(part == k) & (step == v), 1:], lab[(part == hand) & (step == v), 1:]
            if len(mine_) > 15 and len(theirs) > 15:
                got.append((len(mine_), float(np.linalg.norm(np.median(mine_, 0) - np.median(theirs, 0)))))
        total = sum(g[0] for g in got)
        return sum(g[0] * g[1] for g in got) / total if total > 0.3 * size[k] else 0.0
    odd = [k for k in big_ones if k != hand and apart(k) > UNLIKE]
    if odd:
        _d, (iy, ix) = ndimage.distance_transform_edt(~np.isin(part, big_ones), return_indices=True)
        out[cut] = own & (np.isin(part[iy, ix], odd) | line & (ndimage.distance_transform_edt(~np.isin(part, odd)) < 4.5))      # 袖口の縁の線は、袖の物
    return out


def measure(big, mine, arm, cloth):
    """袖口の形（Cuff）。測れなければ None。mine は手の画素、arm は肘から手首への向き、cloth は服の画素（部位分け）"""
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab
    ys, xs = np.nonzero(mine)
    if len(ys) < 100 or cloth is None:
        return None
    reach = max(np.ptp(ys), np.ptp(xs))
    x0, y0 = max(0, xs.min() - reach), max(0, ys.min() - reach)
    at = (slice(y0, ys.max() + reach), slice(x0, xs.max() + reach))
    rgb = np.asarray(big.convert("RGB"))[at]
    lab, own, cloth = rgb2lab(rgb), mine[at], cloth[at]
    deep = ndimage.binary_erosion(own, iterations=3)
    if deep.sum() < 50:
        return None
    flesh = _flesh(lab, deep)
    over = own & cloth & ~flesh      # 手の形の読みが袖口の布まで入った所。色と部位分けの両方が布と言う所だけを外す
    if 40 < over.sum() < 0.4 * own.sum():
        own = ndimage.binary_opening(own & ~ndimage.binary_opening(over, iterations=1), iterations=1)
        deep = ndimage.binary_erosion(own, iterations=3)
        if deep.sum() < 50:
            return None
        flesh = _flesh(lab, deep)
    yy, xx = np.mgrid[0:big.height, 0:big.width]
    way = np.asarray(arm, float)
    along, across = xx * way[0] + yy * way[1], -xx * way[1] + yy * way[0]
    a, c = along[at], across[at]
    inside = ndimage.distance_transform_edt(own)
    first = np.percentile(a[own], 0.5)
    thick = 2 * float(np.percentile(inside[own & (a < first + 0.45 * reach)], 98))
    like = flesh | deep
    # 肌に近い色の編み地の袖口は、色では手と見分けられない。そのときだけ、部位分けが服と言う所を肌とみない
    # （白い袖口では、部位分けの縁の方が数画素ずれるので、色で決め、奥だけを除く）
    sleeve = cloth & (ndimage.distance_transform_edt(~own) < 0.4 * thick)
    alike = bool(sleeve.any() and like[sleeve].mean() > 0.4)
    like &= ndimage.distance_transform_edt(cloth) < (1.5 if alike else 0.15 * thick)
    sure = ~cloth & ~own & (ndimage.distance_transform_edt(~cloth) > 0.4 * thick) & (ndimage.distance_transform_edt(~own) > 0.2 * thick)
    earth = np.linalg.norm(lab - _ground(lab, sure, thick), axis=2) < 9 if sure.sum() > 200 else np.zeros(own.shape, bool)
    earth &= ndimage.distance_transform_edt(cloth) < 3      # 服の内側は、地と似た色（光の当たった白い袖口）でも地ではない
    line = ndimage.grey_closing(ndimage.gaussian_filter(lab[..., 0], 0.6), size=(9, 9)) - ndimage.gaussian_filter(lab[..., 0], 0.6) > 9
    # 手の画素から袖の向きへ 1 列ずつたどる。陰の肌は手に入れ、その先が袖に着く列だけを、袖口の縁とみる（地に着く列は、手の輪郭）
    places = np.arange(np.floor(c[own].min()), np.ceil(c[own].max()) + 1)
    tops, sleeved, skin = np.full(len(places), np.nan), np.zeros(len(places), bool), own.copy()

    def spot(v, d):
        x, y = d * way[0] - v * way[1] - x0, d * way[1] + v * way[0] - y0
        x, y = np.rint(x).astype(int), np.rint(y).astype(int)
        fits = (x >= 0) & (y >= 0) & (x < own.shape[1]) & (y < own.shape[0])
        return y[fits], x[fits]
    for i, v in enumerate(places):
        col = own & (np.abs(c - v) < 0.8)
        if not col.any():
            continue
        top = a[col].min()
        y, x = spot(v, top - np.arange(0, 0.8 * thick, 0.5))
        same = like[y, x] & ~earth[y, x]
        same[:4] = True
        stop = len(same) if same.all() else int(np.argmin(same))
        if 0.5 * stop < 0.75 * thick:
            top -= 0.5 * stop
            skin[y[:stop], x[:stop]] = True
        tops[i] = top
        y, x = spot(v, top - np.arange(2, 1.1 * thick, 0.5))
        first = slice(0, int(0.7 * thick))      # 初めの 0.35 本分に地が見えれば、そこは袖口ではなく腕の輪郭
        sleeved[i] = (cloth[y, x] & ~earth[y, x]).any() and (earth[y, x] & ~line[y, x])[first].sum() < 4
    lo, hi = _run(sleeved)
    if hi - lo < 0.3 * thick:
        return None
    use = np.arange(lo, hi + 1)
    use = use[np.isfinite(tops[use])]
    middle, half = places[use].mean(), max(np.ptp(places[use]) / 2, 1.0)
    t, y = (places[use] - middle) / half, tops[use]
    # 腕の輪郭や指まで袖口に数えた列が混ざるので、3 点を通るゆるい曲線のうち、一番多くの列が乗る物を選ぶ
    rng, best = np.random.default_rng(1), (0, None)
    for _ in range(400):
        pick = np.sort(rng.choice(len(t), 3, replace=False))
        if np.diff(t[pick]).min() < 0.12:
            continue
        curve = np.polyfit(t[pick], y[pick], 2)
        if not -BEND[0] * half < curve[0] < BEND[1] * half:
            continue
        sits = int((np.abs(y - np.polyval(curve, t)) < 1.3).sum())
        if sits > best[0]:
            best = sits, curve
    if best[0] < max(6, 0.25 * thick):
        return None
    trust = np.abs(y - np.polyval(best[1], t)) < 2.0
    curve = np.polyfit(t[trust], y[trust], 2) if np.ptp(t[trust]) > 0.3 else best[1]
    near = np.zeros(len(places), bool)
    above = y - np.polyval(curve, t)
    near[use] = (above > -7) & (above < 0.2 * thick)      # 輪郭のすぐ内側は陰が濃く、少し下で止まる。袖口の角は、曲線より袖の側へ上がる（ずれは _hem が直す）
    lo, hi = _run(near)
    s = (across - middle) / half
    held = np.clip(s, (places[lo] - middle) / half, (places[hi] - middle) / half)
    down = along - np.polyval(curve, held)      # 腕の外では、腕に直角に延ばす（縁の傾きのまま延ばすと、袖口の角を切った）
    d, light = down[at], ndimage.gaussian_filter(lab[..., 0], 0.7)
    # 袖口の縁の線は袖の物。列ごとに線を横切って明るさを読み、線の下の縁を、手の始まりとする（1 本の曲線では、縁の端で数画素ずれた）
    down = down - _hem(light, d, c, places[lo:hi + 1])[np.clip(np.rint(across - places[lo]).astype(int), 0, hi - lo)]
    d = down[at]
    skin = ndimage.binary_opening(ndimage.binary_closing(skin, iterations=2) & (d > -1), iterations=1) | (own & (d > 0))
    sides = []
    for edge, side in ((places[lo], -1), (places[hi], 1)):
        band = (d > 1) & (d < 0.12 * thick + 3)
        step = [light[band & ((c - edge) * side >= k) & ((c - edge) * side < k + 1)] for k in range(-3, 11)]
        step = np.array([v.mean() if v.size else 255.0 for v in step])
        at_line = 0.0
        for k in range(1, len(step) - 1):      # 腕の輪郭の線は、腕から出て初めの暗い谷。線が無ければ、地へ移る真ん中
            if step[0] - step[k] > 8 and (step[k + 1] > step[k] + 2 or step[k] - step[k + 1] < 0.15 * (step[0] - step[k])):
                at_line = k - 2.5
                break
        # 袖口の縁の端より外へは、腕を出さない
        above = (d > -5) & (d < -2)
        for k in np.arange(-4, at_line + 1, 1.0):
            col = above & (np.abs((c - edge) * side - k) < 1)
            if col.any() and earth[col].mean() > 0.6:
                at_line = min(at_line, k - 1.5)
                break
        sides.append(edge + side * at_line)
    deepest = int(0.9 * thick)
    core = ndimage.binary_erosion(skin, iterations=2) & (c > places[lo] + 2) & (c < places[hi] - 2)
    tone = np.median(rgb[deep & (lab[..., 0] >= np.percentile(lab[..., 0][deep], 40))], 0)
    shades, last = np.zeros((deepest, 3), np.float32), None
    for k in range(deepest):
        v = rgb[core & (np.abs(d - k) < 1.5)]
        last = np.median(v, 0) if len(v) > 5 else last
        shades[k] = tone if last is None else last
    calm = np.clip(np.arange(deepest) / (0.5 * thick), 0, 1)[:, None]      # 陰は袖口のすぐ下だけ。その先は、手の肌の色へなだらかに移す
    shades = np.stack([ndimage.gaussian_filter1d(shades[:, i], 1.5, mode="nearest") for i in range(3)], 1)
    shades = shades + (tone - shades) * calm * calm * (3 - 2 * calm)
    whole = np.zeros(mine.shape, bool)
    whole[at] = skin
    bare = np.zeros(mine.shape, bool)
    bare[at] = ndimage.binary_opening(earth & ~own, iterations=1)
    beside = np.zeros(mine.shape, bool)
    # 袖口の縁の線は残す。布からの離れごとに見て、半分より多くが線の所までが縁の線で、その先の線は、布から出る古い手の輪郭
    gap, edge_width, side = np.ceil(ndimage.distance_transform_edt(~cloth)), 0, ndimage.binary_dilation(own, iterations=3) & (d <= 1) & ((c < sides[0]) | (c > sides[1]))
    for k in range(1, 5):
        ring = side & (gap == k)
        if ring.any() and line[ring].mean() > 0.5:
            edge_width = k
    hem = line & (gap <= edge_width)
    out = own & ~cloth & ~hem & (d <= 1) & ((c < sides[0]) | (c > sides[1]))
    beside[at] = ndimage.binary_dilation(ndimage.binary_opening(out, iterations=1), iterations=8) & ~cloth & ~hem & (d <= 1)      # 手の外側の縁の線まで
    return Cuff(down.astype(np.float32), across.astype(np.float32), float(sides[0]), float(sides[1]), thick, whole, shades, bare, alike, beside)


def _hem(light, d, c, places):
    """列ごとの、袖口の縁の線の下の縁（d の値）。線の無い列は、隣の列からつなぐ"""
    import numpy as np
    from scipy import ndimage
    rows = np.arange(-8, 5)
    out = np.full(len(places), np.nan)
    for i, v in enumerate(places):
        col = np.abs(c - v) < 1.2
        row = np.array([light[col & (np.abs(d - r) < 0.7)].mean() if (col & (np.abs(d - r) < 0.7)).any() else np.nan for r in rows])
        if np.isnan(row).any():
            continue
        best = None
        for k in range(2, len(rows) - 2):
            wall = min(row[max(0, k - 5):k].max(), row[k + 1:k + 5].max())
            if row[k] == row[k - 1:k + 2].min() and wall - row[k] > 7 and (best is None or wall - row[k] > best[0]):
                best = wall - row[k], k, wall
        if best is None:
            continue
        k, half = best[1], (row[best[1]] + best[2]) / 2
        while k < len(rows) - 1 and row[k] < half:
            k += 1
        out[i] = rows[k]
    known = np.isfinite(out)
    if known.sum() < max(4, 0.2 * len(places)):
        return np.zeros(len(places), np.float32)
    out = np.interp(np.arange(len(places)), np.nonzero(known)[0], out[known])
    return ndimage.gaussian_filter1d(ndimage.median_filter(out, 9, mode="nearest"), 1.5, mode="nearest").astype(np.float32)


def ink(big, mine, skip=None) -> Ink:
    """手の縁の線の色と太さ。縁を横切って明るさを読み、両側より暗い谷を線とみる。skip は見ない所（袖など）"""
    import numpy as np
    from scipy import ndimage
    from skimage.measure import find_contours
    rgb = np.asarray(big.convert("RGB"), np.float32)
    ys, xs = np.nonzero(mine)
    at = (slice(max(0, ys.min() - 20), ys.max() + 20), slice(max(0, xs.min() - 20), xs.max() + 20))
    m, a = mine[at], rgb[at]
    soft = ndimage.gaussian_filter((ndimage.distance_transform_edt(m) - ndimage.distance_transform_edt(~m)).astype(np.float32), 1.5)
    gy, gx = np.gradient(soft)
    away, light = np.arange(-6, 9, 0.5), a @ (0.3, 0.59, 0.11)
    dips, wides, colors, total = [], [], [], 0
    for way in find_contours(np.pad(soft, 1, constant_values=-9), 0):
        way = way[::2] - 1
        g = np.stack([ndimage.map_coordinates(v, way.T, order=1) for v in (gy, gx)], 1)
        g /= np.maximum(np.linalg.norm(g, axis=1), 1e-6)[:, None]
        spots = way[:, None] - g[:, None] * away[None, :, None]
        row = ndimage.map_coordinates(light, [spots[..., 0], spots[..., 1]], order=1, mode="nearest")
        if skip is not None:
            bad = ndimage.map_coordinates(skip[at].astype(np.float32), [spots[..., 0], spots[..., 1]], order=0).max(1) > 0
            row, spots = row[~bad], spots[~bad]
        for v, s in zip(row, spots):
            total += 1
            i = 4 + int(np.argmin(v[4:-6]))
            wall = min(v[:i].max(), v[i + 1:].max()) if 0 < i < len(v) - 1 else v[i]
            if wall - v[i] < 10:
                continue
            under = v < (wall + v[i]) / 2
            left = i - np.argmin(under[i::-1])
            right = i + np.argmin(under[i:])
            dips.append(v[i])
            wides.append((right - left - 1) * 0.5)
            q = np.clip(np.rint(s[i]).astype(int), 0, np.array(m.shape) - 1)
            colors.append(a[q[0], q[1]])
    if len(dips) < 12:
        return Ink(np.zeros(3), 0.0, False, len(dips) / max(1, total))
    dips, colors = np.array(dips), np.array(colors)
    dark = dips <= np.percentile(dips, 60)
    return Ink(np.median(colors[dark], 0), float(np.median(wides)), len(dips) > 0.4 * total, len(dips) / total)
