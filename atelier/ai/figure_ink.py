"""Continuous pen strokes for figure edges measured against the accepted sketch."""
from __future__ import annotations

import math

from atelier import figure
from atelier.ai import stroke_shapes as sh


def _cells(mask):
    """真の画素の (y, x) の集まり。numpy の数ではなく Python の整数で持つ（比べる・引くのが数倍速い）"""
    import numpy as np

    y, x = np.nonzero(mask)
    return set(zip(y.tolist(), x.tolist()))


def _chains(mask, neighbors=None):
    """Follow each skeleton edge once, favoring a smooth continuation at junctions. neighbors は測り終えた隣の表（_neighbors_of）"""
    neighbors = _neighbors_of(_cells(mask)) if neighbors is None else neighbors

    def edge(a, b):
        return (a, b) if a < b else (b, a)
    unseen = {edge(a, b) for a, adjacent in neighbors.items() for b in adjacent}

    def walk(a, b):
        path = [a, b]
        unseen.remove(edge(a, b))
        while b != path[0]:
            choices = [c for c in neighbors[b] if edge(b, c) in unseen]
            if not choices:
                break
            dy, dx = b[0] - a[0], b[1] - a[1]

            def alignment(c):
                ny, nx = c[0] - b[0], c[1] - b[1]
                return (dy * ny + dx * nx) / math.hypot(ny, nx)

            c = max(choices, key=alignment)
            if len(neighbors[b]) > 2 and alignment(c) < 0.5:
                break
            unseen.remove(edge(b, c))
            path.append(c)
            a, b = b, c
        return path

    for node in sorted(neighbors, key=lambda point: (len(neighbors[point]) != 1, point)):
        if len(neighbors[node]) == 2:
            continue
        for other in neighbors[node]:
            if edge(node, other) in unseen:
                yield walk(node, other)
    while unseen:
        yield walk(*min(unseen))


# 線画の線の掃除（2026-12-12、利用者の指摘「糸くず、ナメクジ」）。縁を細線化しただけの線は、縁の毛羽が枝になり、
# 陰の縁が 1〜2% の長さのかけらになり、色の縁が濃い線の両脇に並んで縁を 2 本で取った。人がペンで引く線にするため、
# 枝を払い、点の並びをならし、切れ目をつなぎ、並んだ 2 本目と短いかけらを捨てる。長さはどれも作業の絵の短い辺の倍（私の推測）
SPUR = 0.03          # 分かれ目から出るこれより短い枝（縁の毛羽）は払う
SMOOTH = 0.01        # 点の並びをならす幅（画素のぎざぎざを消し、形の曲がりは残す）
JOIN_GAP = 0.02      # 端と端がこれより近く、向きが続く線は 1 本につなぐ
DOUBLE_GAP = 0.012   # 長い線のこの内側を並んで走る短い線は、同じ縁の 2 本目として捨てる
SHORTEST = 0.025     # これより短いかけらは線にしない
SHORTEST_RETRY = 0.035
SHORTEST_INK = 0.04  # 出来ている線の絵には陰と服のしわの細かい線が多く、2.5% からでは切れ端が線の 2〜3 割になった
COLOR_EDGE_SIDE = 480  # 色の境目を測る細かさ: 長い辺のこの割合（1/COLOR_EDGE_SIDE）をぼかしの 1 画素とする。線そのものは元の大きさで測る
EVERY_INK = 190       # 描き上げた線画の、墨とみる明るさ（補足の薄い灰の線も入る。私の推測）
EVERY_SPUR = 4        # 描き上げた線画の細線化で払う枝の長さ（画素。線の太さほど。私の推測）
EVERY_SMOOTH = 3      # 描き上げた線画の道をならす幅（画素。私の推測）
MENDED_SEED = 215     # 模型が描いた線画の、線の芯とみる明るさ（小さい顔の口は薄い灰で描かれる。本物の模型の顔 3 枚で決めた）
MENDED_FAINT = 238    # 芯から続いていれば線とみる明るさ（点線の切れ目に残った薄い線をたどる。同上）
MENDED_JOIN = 9       # 点線の端どうしをつなぐ離れ（画素。同上）
MENDED_LEAST = 9      # ほかの線に触れず、これより短い切れ端は引かない（画素。同上）
MENDED_MAJOR = 110    # 線の真ん中がこれより暗ければ主の線、明るければ細い補足の線で引く（同上）
MENDED_ROOM = 4       # 直した所のまわりに足す余白（画素。線 1 本の太さより広く取る）
EVERY_JOIN = 4        # 描き上げた線画の道をつなぐ端どうしの離れ（画素。私の推測）
FAINT_SHARE = 0.5    # 短い線は、点のこの割合より多くが濃い線の上に無ければ捨てる


def _neighbors_of(cells):
    out = {}
    for y, x in cells:
        adjacent = []
        for dy, dx in ((-1, 0), (0, -1), (0, 1), (1, 0), (-1, -1), (-1, 1), (1, -1), (1, 1)):
            node = (y + dy, x + dx)
            if node in cells and not (dy and dx and ((y + dy, x) in cells or (y, x + dx) in cells)):
                adjacent.append(node)
        out[y, x] = adjacent
    return out


def _prune_spurs(mask, longest):
    """分かれ目から端まで longest より短い枝を払う（縁の毛羽）。払うと分かれ目が消えて新しい枝が見えるので 3 回まで繰り返す"""
    mask = mask.copy()
    for _ in range(3):
        nb = _neighbors_of(_cells(mask))
        cut = False
        for path in list(_chains(mask, nb)):
            if len(path) < 2:
                continue
            if len(nb.get(path[0], ())) != 1:
                path = path[::-1]
            if len(nb.get(path[0], ())) != 1:
                continue   # 端の無い線（輪、分かれ目どうしの線）は枝ではない
            # 端から最初の分かれ目までが枝。線が分かれ目を通り抜けていても、払うのは端の側だけ（通り抜けた先は切らない）
            fork = next((k for k in range(1, len(path)) if len(nb.get(path[k], ())) >= 3), None)
            if fork is None:
                continue
            if sum(math.dist(a, b) for a, b in zip(path[:fork + 1], path[1:fork + 1])) >= longest:
                continue
            for y, x in path[:fork]:
                mask[y, x] = False
            cut = True
        if not cut:
            break
    return mask


def _smooth(pixels, width):
    """画素の並び（y, x）を、幅 width の移動平均でならした点の並び（浮動小数）。端は動かさない（つなぎ目がずれない）"""
    import numpy as np

    p = np.asarray(pixels, dtype=float)
    k = int(round(width))
    if len(p) < 5 or k < 1:
        return [tuple(q) for q in p]
    closed = len(p) > 3 and math.dist(p[0], p[-1]) <= 1.5
    if closed:
        pad = np.concatenate([p[-k:], p, p[:k]])
    else:
        pad = np.concatenate([np.repeat(p[:1], k, 0), p, np.repeat(p[-1:], k, 0)])
    kernel = np.ones(2 * k + 1) / (2 * k + 1)
    out = np.stack([np.convolve(pad[:, c], kernel, mode="valid") for c in range(2)], 1)
    if not closed:
        out[0], out[-1] = p[0], p[-1]
    return [tuple(q) for q in out]


def _tangent(path, at_end, reach=6):
    a = path[-1] if at_end else path[0]
    b = path[max(0, len(path) - 1 - reach)] if at_end else path[min(len(path) - 1, reach)]
    d = math.dist(a, b) or 1.0
    return ((a[0] - b[0]) / d, (a[1] - b[1]) / d)   # 端から外へ向く


def _join(chains, gap):
    """端と端が gap より近く、向きがまっすぐ続く線を 1 本につなぐ（途切れた輪郭を 1 本の線にする）。
    毎回、全部の組のうち一番近い組からつなぐ。前は毎回すべての組を比べ直していて（線の数の 3 乗）、元の大きさの絵で
    線が数千本になると終わらなかった。端を gap の升に入れて近い端だけを比べ、つないだ線の組だけを測り直す（結果は同じ）"""
    import heapq

    chains = {k: list(c) for k, c in enumerate(c for c in chains if len(c) >= 2)}
    version = dict.fromkeys(chains, 0)
    size = max(gap, 1e-9)
    grid = {}

    def cell(p):
        return int(math.floor(p[0] / size)), int(math.floor(p[1] / size))

    def ends(k):
        c = chains[k]
        return ((True, c[-1]), (False, c[0]))

    def place(k, add):
        for _, p in ends(k):
            bucket = grid.setdefault(cell(p), set())
            (bucket.add if add else bucket.discard)(k)

    def pair(i, j, ea, eb):
        """i < j の組の、つなげるなら距離（つなげないなら None）。前の総当たりと同じ決まり"""
        a, b = chains[i], chains[j]
        pa, pb = (a[-1] if ea else a[0]), (b[-1] if eb else b[0])
        d = math.dist(pa, pb)
        if d > gap:
            return None
        ta, tb = _tangent(a, ea), _tangent(b, eb)
        if d > 0.5:
            v = ((pb[0] - pa[0]) / d, (pb[1] - pa[1]) / d)
            if ta[0] * v[0] + ta[1] * v[1] < 0.7 or -(tb[0] * v[0] + tb[1] * v[1]) < 0.7:
                return None
        elif ta[0] * tb[0] + ta[1] * tb[1] > -0.7:
            return None
        return d

    heap = []

    def push_for(k):
        near = set()
        for _, p in ends(k):
            cy, cx = cell(p)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    near |= grid.get((cy + dy, cx + dx), set())
        near.discard(k)
        for other in near:
            i, j = min(k, other), max(k, other)
            for ea in (True, False):
                for eb in (True, False):
                    d = pair(i, j, ea, eb)
                    if d is not None:
                        # 同じ距離なら、前の総当たりで先に見つかった組（並びの前の線、端は後ろの端から）を採る
                        heapq.heappush(heap, (d, i, j, not ea, not eb, version[i], version[j]))

    for k in chains:
        place(k, True)
    for k in list(chains):
        push_for(k)
    while heap:
        d, i, j, nea, neb, vi, vj = heapq.heappop(heap)
        if i not in chains or j not in chains or version[i] != vi or version[j] != vj:
            continue
        ea, eb = not nea, not neb
        place(i, False)
        place(j, False)
        a, b = chains[i], chains[j]
        a = a if ea else a[::-1]
        b = b if not eb else b[::-1]
        chains[i] = a + b
        del chains[j]
        version[i] += 1
        place(i, True)
        push_for(i)
    return [chains[k] for k in sorted(chains)]


def _drop_doubles(chains, gap):
    """長い線のすぐ脇（gap の内側）を並んで走る短い線は、同じ縁の 2 本目なので捨てる（縁を 2 本取らない）"""
    import numpy as np

    def length(c):
        return sum(math.dist(a, b) for a, b in zip(c, c[1:]))

    order = sorted(chains, key=length, reverse=True)
    kept, pts = [], np.zeros((0, 2))
    for c in order:
        arr = np.asarray(c, dtype=float)
        if len(pts):
            step = max(1, len(arr) // 40)
            probe = arr[::step]
            d = np.sqrt(((probe[:, None, :] - pts[None, :, :]) ** 2).sum(-1)).min(1)
            if (d <= gap).mean() >= 0.6:
                continue
        kept.append(c)
        pts = np.concatenate([pts, arr[:: max(1, len(arr) // 200)]])
    return kept


@figure.part("figure_ink.paths")
def paths(reference, draft, *, ink_only=False, trim_short=False, folds=True):
    """Measure the visible ink detail, keeping sketch-supported shapes first."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt
    from skimage.feature import canny
    from skimage.morphology import skeletonize

    from atelier.ai import phase_tools as pt

    w, h = draft.size
    scale = 1.0   # 元の大きさで測る（前は長い辺 480 画素に縮めて測り、実寸の絵では線の位置が 7 画素刻みに粗くなった）
    sw, sh_ = w, h
    rgb = reference.convert("RGB").resize((sw, sh_), Image.Resampling.BOX)
    fine = np.asarray(pt.lines_from(rgb).convert("L"))
    rough = np.asarray(draft.convert("L").resize((sw, sh_), Image.Resampling.BOX))
    if not (rough < 225).any():
        return [], 0
    near = distance_transform_edt(rough >= 225) <= max(2, 0.013 * min(sw, sh_))
    # A bright hand against a warm wall can have an edge in color with
    # almost no dark ink. Use those edges only near the accepted sketch.
    samples = np.asarray(rgb, dtype=np.float32) / 255.0
    # 色の境目のぼかしと、濃い線からの離れは、前の縮めた絵（長い辺 480 画素）での 1 画素と同じ広さにする。色の境目は濃い線の
    # 補いなので、元の大きさの細かさで拾うと頬の赤みや陰の縁まで線になり、目の線とつながって目が消えた（tests/test_lineart_layer_clean.py）
    blur = max(1.0, max(sw, sh_) / COLOR_EDGE_SIDE)
    color_edges = np.logical_or.reduce([
        canny(samples[..., channel], sigma=blur, low_threshold=0.035, high_threshold=0.075)
        for channel in range(3)
    ])
    dark = (fine < 128) | ((fine < 170) & near)
    separate = distance_transform_edt(~dark) > 1.3 * blur
    skeleton = skeletonize((fine < 150) if ink_only else (dark | (color_edges & near & separate)))
    found = _pen_paths(skeleton, fine, near, (w, h), scale, trim_short=trim_short, folds=folds)
    if folds:
        return found
    # 人物の線画（folds=False）だけ、顔と手の小さな形の線を足す。清書や場面の線は前のまま
    return _with_details(found, reference, pt.lines_from(reference.convert("RGB")))


def every_line(ink):
    """描き上げた線画の墨を、1 本も捨てずになぞった道。paths の掃除（並んで走る線・短い線を捨てる）は、絵から線を選ぶための物で、
    線画の墨に掛けると、袖口のような並んだ線が消えた（B-518）。払うのは、線の太さの中に出る細線化の枝だけ"""
    import numpy as np
    from skimage.morphology import skeletonize

    gray = np.asarray(ink.convert("L"))
    skeleton = _prune_spurs(skeletonize(gray < EVERY_INK), EVERY_SPUR)
    out = []
    for pixels in _join([_smooth(c, EVERY_SMOOTH) for c in _chains(skeleton)], EVERY_JOIN):
        path = sh.rdp([(float(x), float(y)) for y, x in pixels], 0.5)
        if len(set(path)) >= 2:
            out.append(path)
    return out


def mended_paths(ink):
    """模型が線画の上に描き直した絵を、ペンで引く道にする。模型の線は細かく切れた点線になるので、切れ目に残った薄い線をたどって
    1 本につなぎ、どの線にも触れない切れ端は引かない。模型の画素をそのまま線画に入れると、髪も口も点線になった"""
    import numpy as np
    from skimage.filters import apply_hysteresis_threshold
    from skimage.morphology import skeletonize

    dark = 255.0 - np.asarray(ink.convert("L")).astype(float)
    skeleton = _prune_spurs(skeletonize(apply_hysteresis_threshold(dark, 255 - MENDED_FAINT, 255 - MENDED_SEED)), EVERY_SPUR)
    chains = _join([_smooth(c, EVERY_SMOOTH) for c in _chains(skeleton)], MENDED_JOIN)
    ends = [(p, k) for k, c in enumerate(chains) for p in (c[0], c[-1])]
    out = []
    for k, chain in enumerate(chains):
        if sum(math.dist(a, b) for a, b in zip(chain, chain[1:])) < MENDED_LEAST and not any(
                other != k and math.dist(p, q) <= 2.5 for p in (chain[0], chain[-1]) for q, other in ends):
            continue
        out.append([(float(x), float(y)) for y, x in chain])
    return out


def by_weight(ink, paths):
    """道を、模型が濃く描いた主の線から先に並べ、(道, 主の線の数) を返す"""
    import numpy as np

    gray = np.asarray(ink.convert("L"))
    major, minor = [], []
    for path in paths:
        xs, ys = (np.clip(np.rint([p[k] for p in path]).astype(int), 0, gray.shape[1 - k] - 1) for k in (0, 1))
        (major if float(np.median(gray[ys, xs])) <= MENDED_MAJOR else minor).append(path)
    return major + minor, len(major)


def ink_paths(ink, *, trim_short=False, reference=None):
    """出来ている線の絵（白地に黒の線）を、paths と同じ掃除を通したペンの線にする。
    線の絵の細線化をそのまま線にすると、縁の毛羽・陰の縁のかけら・点・2 本取りがそのままペンの線になる（Plus の線画）"""
    import numpy as np
    from skimage.morphology import skeletonize

    w, h = ink.size
    scale = 1.0   # 元の大きさで測る（paths と同じ。縮めると線の位置が粗くなる）
    fine = np.asarray(ink.convert("L"))
    if not (fine < 150).any():
        return [], 0
    found = _pen_paths(skeletonize(fine < 150), fine, np.ones_like(fine, bool), (w, h), scale,
                       trim_short=trim_short, shortest=SHORTEST_INK, folds=False)
    return _with_details(found, reference, ink) if reference is not None else found


def _with_details(found, reference, ink):
    """顔と手の範囲の、短い目・口・指の線を足す（長い線の掃除の基準では切れ端として消える）。
    清書の工程に渡すため、輪郭の線と同じ濃い線（major）として、長い輪郭の線のすぐ後に置く"""
    from atelier.person import figure_details

    lines, major = found
    extra = figure_details.lines(reference, ink, lines)
    return lines[:major] + extra + lines[major:], major + len(extra)


def _pen_paths(skeleton, fine, near, size, scale, *, trim_short=False, shortest=SHORTEST, folds=True):
    """細線化した線から、枝を払い、ならし、つなぎ、2 本目とかけらを捨てたペンの線（元の大きさの x, y）"""
    from scipy.ndimage import binary_dilation

    w, h = size
    sh_, sw = skeleton.shape
    u = min(sw, sh_)
    inked = binary_dilation(fine < 150, iterations=1)
    skeleton = _prune_spurs(skeleton, SPUR * u)
    chains = _join([_smooth(pixels, SMOOTH * u) for pixels in _chains(skeleton)], JOIN_GAP * u)
    chains = [_smooth(c, SMOOTH * u) for c in _drop_doubles(chains, DOUBLE_GAP * u)]   # つなぎ目の折れもならす
    lengths = []
    scale_x, scale_y = (w - 1) / (sw - 1), (h - 1) / (sh_ - 1)
    for pixels in chains:
        length = sum(math.dist(a, b) for a, b in zip(pixels, pixels[1:]))
        if length < (max(shortest, SHORTEST_RETRY) if trim_short else shortest) * u:
            continue
        y = [min(sh_ - 1, max(0, round(py))) for py, _ in pixels]
        x = [min(sw - 1, max(0, round(px))) for _, px in pixels]
        direction = sh.rdp([(float(px * scale_x), float(py * scale_y)) for py, px in pixels], 0.9 / scale)
        if len(set(direction)) < 2:
            continue
        strong = length >= 0.075 * u
        if not strong and float(inked[y, x].mean()) < FAINT_SHARE:
            continue   # 濃い線の上に乗らない短い色の縁（肌の陰の境）は、ペンの線にしない
        anchored = float(near[y, x].mean()) >= 0.45
        if not folds and not (strong and anchored):
            continue   # 短い補足の線（服のしわ・陰の縁）は、線画では薄く細い線として浮くので描かない
        lengths.append((strong and anchored, length, direction))
    lengths.sort(key=lambda item: (not item[0], -item[1], item[2][0][1], item[2][0][0]))
    return [path for _, _, path in lengths], sum(major for major, _, _ in lengths)


def detail_area(labels):
    """The clothing and hair are eligible. Skin and background stay protected."""
    import numpy as np
    from atelier.ai.rough_blocks import LABEL_TO_BLOCK

    if labels is None:
        return None
    return np.isin(labels, [number for number, name in LABEL_TO_BLOCK.items() if name != "顔"])
