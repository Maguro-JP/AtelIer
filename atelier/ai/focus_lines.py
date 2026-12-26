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
PALE = 3.5           # 一番急な所の色の差がこれより小さい縁を、淡い縁（木漏れ日、床と壁の影）とみる（巾木と窓の枠は 3.6〜11、床の影は 2.0〜3.4。私の推測）
PALE_SHARE = 0.6     # 淡い縁とみるのは、その絵の線の急さの中央の、これ倍より緩いときだけ（私の推測）
HARD = 8.0           # 一番急な所の色の差がこれ以上なら、くっきりした縁（ぼけた背景の縁は 7.6 まで。私の推測）
DRAWN = 2.5          # 線の所が、両脇（NEAR 画素）よりこれ（Lab の L）以上暗ければ、元の絵に描かれた線とみて残す（私の推測）
REACHES = 4.0        # 両端がくっきりした線からこの画素（短い辺 832 のとき）の内にある線は、くっきりした物の続きとして残す（私の推測）
STRAIGHT = 0.06      # 両端を結ぶ直線からの離れが、両端の間のこの割合までを、まっすぐとみる（私の推測）
LONG = 0.15          # これより長く（短い辺の割合）、色の差のある線は残す（私の推測）
LONG_BEND = 0.15      # 長いぼけた線を残すのは、両端を結ぶ直線からの離れが、両端の間のこの割合までの物だけ（日だまりの縁は 0.22〜0.42。私の推測）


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


def pale(got):
    """淡い縁とみる線か（1 本の widths の値）。描かれた筋（両脇より暗い線）は、淡くても入れない"""
    return got is not None and got[1] < PALE and got[3] < DRAWN


def _pale_rooms(reference, lines, got, marks):
    """線ごとの、人の外の淡い縁（壁と床に落ちた影、道の木漏れ日、遠くのぼけた枝葉）をなぞった線か。濃く引くと物の形に見える。
    まっすぐで、両端が残す線か絵の端に届く物は、柔らかくても物の縁（黒板の枠の上の縁）なので入れない。
    人の外と言えるのは、部位分けで分かるときだけ（色から分けた形は、背景と近い色の脚を背景に数える）"""
    import statistics

    from atelier.ai import trace_lines
    steep = [g[1] for g in got if g]
    if not steep:
        return [False] * len(lines)
    # 絵の全体が淡い絵（水彩のような絵）では、淡い縁も物の縁
    usual = statistics.median(steep)
    rooms = trace_lines._rooms(reference, lines)
    keep = [mark or not (out and pale(g) and g[1] < PALE_SHARE * usual) for g, out, mark in zip(got, rooms, marks)]
    if all(keep):
        return [False] * len(lines)
    held = _held(lines, keep, REACHES * max(1.0, min(reference.size) / 832), reference.size)
    return [not k and not h for k, h in zip(keep, held)]


def _bow(path):
    """両端を結ぶ直線からの離れの最大の、両端の間に対する割合"""
    import math
    (ax, ay), (bx, by) = path[0][:2], path[-1][:2]
    far = math.dist((ax, ay), (bx, by))
    return max(abs((bx - ax) * (q[1] - ay) - (by - ay) * (q[0] - ax)) for q in path) / max(far, 1e-6) ** 2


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
        if _bow(path) > STRAIGHT:
            out.append(False)
            continue
        on = tree.query(ends)[0] <= near
        edge = [min(x, y, size[0] - 1 - x, size[1] - 1 - y) <= near for x, y in ends]
        out.append(bool(on.any() and (on[0] or edge[0]) and (on[1] or edge[1])))
    return out


def sharp(reference, paths, major, size=None):
    """ぼけた所と、人の外の影の境の線を外した (道, 主の線の数)。paths は size（線画の紙）の座標。目・口などの印の線には触れない"""
    import statistics
    w, h = size or reference.size
    kx, ky = reference.width / w, reference.height / h
    paths = list(paths)
    got = widths(reference, [[(p[0] * kx, p[1] * ky) for p in path] for path in paths])
    known = [g[0] for g in got if g and g[1] >= FAINT]
    if not known:
        return paths, major
    least = max(SOFT, SOFTER * statistics.median(known))
    # 日だまりの丸い縁は、つながって長くなっても物の縁ではない。残す長い線は、生け垣の上の端や棚のような、まっすぐ渡る物だけ
    keep = [getattr(path, "mark", False) or g is None or g[0] < least or g[1] >= HARD or g[3] >= DRAWN
            or (g[1] >= FAINT and g[2] > LONG * 832 and _bow(path) <= LONG_BEND)
            for path, g in zip(paths, got)]
    # 巾木や棚の縁のように、手前の物で区切られた短い線は、縁が柔らかくても物の形。ぼけた玉の輪は、くっきりした線の間を渡さない
    clear = [k and g is not None and g[0] < least for k, g in zip(keep, got)]
    at = [[(p[0] * kx, p[1] * ky) for p in path] for path in paths]
    held = _held(at, clear, REACHES * max(1.0, min(reference.size) / 832), reference.size)
    keep = [k or (g is not None and g[1] >= FAINT and near) for k, g, near in zip(keep, got, held)]
    shadow = _pale_rooms(reference, at, got, [getattr(path, "mark", False) for path in paths])
    keep = [k and not s for k, s in zip(keep, shadow)]
    return [p for p, k in zip(paths, keep) if k], sum(keep[:major])
