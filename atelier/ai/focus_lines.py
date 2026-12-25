"""ぼけた背景の、形にならない線を外す。

ピントの外れた背景（玉ぼけ、にじんだ木）には物の縁が無い。色の移り変わりをなぞると、意味の無い輪や短い切れ端が
背景に浮いた（B-501）。人は、ぼけた所を線で描かず、塗りのにじみで描く。線ごとに、元の絵の縁の幅を線と直角に測り、
その絵のほかの線よりずっと幅の広い所を走る線を外す。長くて色の差のある線（ぼけた生け垣の上の端など）は、物の形なので残す。
"""
from __future__ import annotations

REACH = 12           # 線の両脇を測る距離（画素、短い辺 832 のとき。私の推測）
NEAR = 4             # 線の縁を探す距離（同じ。私の推測）
SOFT = 5.0           # 縁の幅がこれ以上ならぼけた縁（画素、短い辺 832 のとき。くっきりした線は 2〜4。私の推測）
SOFTER = 1.6         # その絵の線の幅の中央の、これ倍以上であること（絵の全体が柔らかい絵では外さない。私の推測）
FAINT = 3.0          # 縁の一番急な所の色の差（Lab、1 画素あたり）がこれより小さい線は、長くても物の縁とみない（私の推測）
HARD = 8.0           # 一番急な所の色の差がこれ以上なら、くっきりした縁（ぼけた背景の縁は 7.6 まで。私の推測）
DRAWN = 2.5          # 線の所が、両脇（NEAR 画素）よりこれ（Lab の L）以上暗ければ、元の絵に描かれた線とみて残す（私の推測）
REACHES = 4.0        # 両端がくっきりした線からこの画素（短い辺 832 のとき）の内にある線は、くっきりした物の続きとして残す（私の推測）
STRAIGHT = 0.06      # 両端を結ぶ直線からの離れが、両端の間のこの割合までを、まっすぐとみる（私の推測）
LONG = 0.15          # これより長く（短い辺の割合）、色の差のある線は残す（私の推測）


def widths(reference, paths):
    """線ごとの（縁の幅、一番急な所の色の差、長さ、両脇より暗い量）。幅と長さは短い辺 832 の画素。短くて測れない線は None"""
    import numpy as np
    from scipy.ndimage import gaussian_filter, map_coordinates
    from skimage.color import rgb2lab

    from atelier.ai import stroke_shapes as sh
    # 1 画素より細かく刻まない。短い辺 512 の絵を 0.6 画素ずつ測ると、くっきりした縁も幅が 4 から 7 に広がり、
    # 瓶の首・棚の縁・胸の布の境・下まぶたの線まで、ぼけた縁として外れた（B-660）
    scale = max(1.0, min(reference.size) / 832)
    long = 832 / min(reference.size)
    lab = rgb2lab(np.asarray(reference.convert("RGB")))
    lab = np.stack([gaussian_filter(lab[..., c], 0.7) for c in range(3)], -1)
    off = np.arange(-REACH, REACH + 1) * scale
    out = []
    for path in paths:
        q = np.asarray(sh.densify([tuple(map(float, z[:2])) for z in path], 2.0 * scale), np.float64)[:, :2]
        if len(q) < 3:
            out.append(None)
            continue
        smooth = np.stack([gaussian_filter(q[:, i], 2, mode="nearest") for i in (0, 1)], 1)
        t = np.gradient(smooth, axis=0)
        t /= np.maximum(np.hypot(*t.T), 1e-9)[:, None]
        at = q[:, None, :] + np.stack([-t[:, 1], t[:, 0]], 1)[:, None, :] * off[None, :, None]
        color = np.stack([map_coordinates(lab[..., c], [at[..., 1], at[..., 0]], order=1, mode="nearest") for c in range(3)], -1)
        step = np.linalg.norm(np.diff(color, axis=1), axis=-1)
        near = step[:, REACH - NEAR:REACH + NEAR]
        peak, where = near.max(1), near.argmax(1) + REACH - NEAR
        wide = []
        for row, top, k in zip(step, peak, where):
            a = b = int(k)   # 一番急な所の半分より急な続きを、縁の幅とする
            while a > 0 and row[a - 1] >= 0.5 * top:
                a -= 1
            while b < len(row) - 1 and row[b + 1] >= 0.5 * top:
                b += 1
            wide.append(b - a + 1)
        light = color[..., 0]
        valley = np.minimum(light[:, REACH - NEAR], light[:, REACH + NEAR]) - light[:, REACH - 1:REACH + 2].min(1)
        out.append((float(np.median(wide)), float(np.median(peak)), 2.0 * scale * long * len(q), float(np.median(valley))))
    return out


def blurred(got, known):
    """ぼけた物の縁とみる線かどうか。got は 1 本、known はその絵の全部の線の widths の値"""
    import statistics
    seen = [g[0] for g in known if g is not None and g[1] >= FAINT]
    return got is not None and bool(seen) and got[0] >= max(SOFT, SOFTER * statistics.median(seen)) and got[1] < HARD and got[3] < DRAWN


def _held(paths, keep, near, size):
    """線ごとに、離れた両端の片方が残す線（keep）から、もう片方も残す線か絵の端から、near 画素の内にある、まっすぐな線か。
    脚の輪郭の間に渡る、スカートの落ちた影の境は、両端が輪郭に届いていても丸みに沿って曲がるので、部屋の物の縁と分かれる"""
    import math

    from scipy.spatial import cKDTree

    from atelier.ai import stroke_shapes as sh
    spots = [q[:2] for path, k in zip(paths, keep) if k and len(path) >= 2 for q in sh.densify([tuple(map(float, z[:2])) for z in path], 1.0)]
    if not spots:
        return [False] * len(paths)
    tree = cKDTree(spots)
    out = []
    for path, k in zip(paths, keep):
        if k or len(path) < 2 or math.dist(path[0][:2], path[-1][:2]) <= 2 * near:
            out.append(False)
            continue
        ends = [path[0][:2], path[-1][:2]]
        (ax, ay), (bx, by) = ends
        far = math.dist(*ends)
        if max(abs((bx - ax) * (q[1] - ay) - (by - ay) * (q[0] - ax)) for q in path) > STRAIGHT * far * far:
            out.append(False)
            continue
        on = tree.query(ends)[0] <= near
        edge = [min(x, y, size[0] - 1 - x, size[1] - 1 - y) <= near for x, y in ends]
        out.append(bool(on.any() and (on[0] or edge[0]) and (on[1] or edge[1])))
    return out


def sharp(reference, paths, major, size=None):
    """ぼけた所の線を外した (道, 主の線の数)。paths は size（線画の紙）の座標。目・口などの印の線には触れない"""
    import statistics
    w, h = size or reference.size
    kx, ky = reference.width / w, reference.height / h
    paths = list(paths)
    got = widths(reference, [[(p[0] * kx, p[1] * ky) for p in path] for path in paths])
    known = [g[0] for g in got if g and g[1] >= FAINT]
    if not known:
        return paths, major
    least = max(SOFT, SOFTER * statistics.median(known))
    keep = [getattr(path, "mark", False) or g is None or g[0] < least or g[1] >= HARD or g[3] >= DRAWN
            or (g[1] >= FAINT and g[2] > LONG * 832)
            for path, g in zip(paths, got)]
    # 巾木や棚の縁のように、手前の物で区切られた短い線は、縁が柔らかくても物の形。ぼけた玉の輪は、くっきりした線の間を渡さない
    clear = [k and g is not None and g[0] < least for k, g in zip(keep, got)]
    held = _held([[(p[0] * kx, p[1] * ky) for p in path] for path in paths], clear, REACHES * max(1.0, min(reference.size) / 832), reference.size)
    keep = [k or (g is not None and g[1] >= FAINT and near) for k, g, near in zip(keep, got, held)]
    return [p for p, k in zip(paths, keep) if k], sum(keep[:major])
