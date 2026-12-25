"""絵に描かれた線の芯を測る: 周りより暗い細い谷の、いちばん深い所をたどった 1 画素の線。

色の境目（エッジ検出）を細線化した線では、描かれた 1 本の線が両脇の 2 本の境目になり、細線化で潰れて網になった。
そのため、全身の絵の目・鼻・口が切れ端になり、指先が尖った。ここでは明るさ（Lab の L）の曲がりの大きさを
太さの違う 3 つのぼかしで測り、谷を横切る向きでいちばん深い画素だけを残すので、描かれた 1 本が 1 本のまま取れる。"""
from __future__ import annotations

import math

WIDTHS = (0.8, 1.2, 1.8)   # 測る線の太さ（ぼかしの幅、画素）。細い線（鼻・口・指の間）から服の輪郭まで（私の推測）
WIDER = 1.15               # 太いぼかしの測りを採るのは、細い方よりこの倍より深いときだけ（細い線の位置をずらさない）
WEAK, STRONG = 0.8, 2.4    # 谷の深さ。STRONG の所から始め、WEAK まで続く所を同じ線としてたどる（私の推測）
FINE = 3                   # 絵を何倍に拡大して芯をたどるか。元の大きさでは、1〜2 画素おきに並ぶ線（まつ毛、前髪、格子）が細線化で混ざる（私の推測）
JOIN = 3                   # 芯の飛びを埋める幅（拡大した絵の画素。元の絵の 1 画素）
SPUR = 4                   # 線の脇の、これより短い枝（画素）は毛羽として払う
LEAST = 6                  # つながった線の長さがこれより短い物（画素）は点として描かない
SIDE = 2.5                 # 線の両脇の明るさを読む距離（画素。私の推測）
DRAWN = 2.0                # 真ん中が両脇よりこれ（Lab の L）以上暗い所を、描かれた線とみる（私の推測）
SHIFT = 3.5                # 色の段の縁を探す距離の上限（画素。太いぼかしで測った谷のずれより少し長く）
STEP_LONG = 24             # 段の縁へ寄せるのは、これより長い線（画素）だけ。小さな線は隣の段へ引かれて形が崩れた（私の推測）
TURN = 9                   # 折り返しを見る腕の長さ（拡大した絵の画素。私の推測）
DIM = 30.0                 # 周りの明るさ（Lab の L）がこれより小さい所を、暗い布や髪の中とみる（私の推測）
DIM_WEAK, DIM_STRONG = 0.3, 0.9   # 暗い所の谷の深さ。線はそれ以上暗くなれないので、明るい所と同じ深さにはならない（紺の上着の合わせで 0.9〜1.6。私の推測）
DIM_DRAWN = 1.2            # 暗い所で描かれた線とみる、両脇との明るさの差（合わせ・ポケットの縁・ひだで 1.3〜2.9、影の境は 0.8 以下。私の推測）
DIM_LEAST = 0.05           # 暗い所の浅い線は、これより長い物だけを拾う（割合、短い辺。布のむらと jpg のむらを拾わない。私の推測）
DIM_GAP = 0.021            # 向きの揃った浅い線の切れをつなぐ距離の上限（割合、短い辺。trace_lines.LAST_GAP と同じ）
DIM_FAR = 3                # もう取れた線からこの画素の内の浅い谷は、同じ線の裾とみる
DIM_SIDE = 1.0             # 片側にだけ並ぶ境を別の物の縁とみる、両脇の明るさ（Lab の L）の差（アーチの縁で 0.5〜2.6、紺の布で 0.2〜0.9。私の推測）
EIGHT = [[1, 1, 1]] * 3     # 斜めの隣もつながりとみる


def depth(reference, scale=1):
    """谷の深さ（float の配列、絵の大きさ）と、谷を横切る向きでいちばん深い画素（bool の配列）"""
    import numpy as np
    from scipy import ndimage
    from skimage import color

    light = color.rgb2lab(np.asarray(reference.convert("RGB"), np.float32) / 255.0)[..., 0]
    best = angle = None
    for width in (scale * w for w in WIDTHS):
        xx, yy, xy = (ndimage.gaussian_filter(light, width, order=o) for o in ((0, 2), (2, 0), (1, 1)))
        value = ((xx + yy) / 2 + np.sqrt(((xx - yy) / 2) ** 2 + xy ** 2)) * width ** 2
        across = 0.5 * np.arctan2(2 * xy, xx - yy)
        if best is None:
            best, angle = value, across
        else:
            wider = value > best * WIDER
            best, angle = np.where(wider, value, best), np.where(wider, across, angle)
    rows, cols = np.mgrid[:light.shape[0], :light.shape[1]].astype(np.float32)
    dx, dy = np.cos(angle), np.sin(angle)

    def beside(step):
        return ndimage.map_coordinates(best, [rows + step * dy, cols + step * dx], order=1, mode="nearest")
    return best, (best >= beside(1)) & (best >= beside(-1))


def strokes(reference, edges=None):
    """描かれた線の芯をたどった道の並び（元の大きさの (x, y) の点の列）。分かれ目で区切り、分かれ目の点は区切った道の全部が持つ"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from skimage.filters import apply_hysteresis_threshold
    from skimage.morphology import skeletonize

    from atelier.ai import figure_ink

    rgb = reference.convert("RGB")
    value, top = depth(rgb.resize((rgb.width * FINE, rgb.height * FINE), Image.Resampling.BICUBIC), FINE)
    lines = apply_hysteresis_threshold(np.where(top, value, 0.0), WEAK, STRONG)
    # 測る太さの替わる所と線の交わる所では、谷の芯が少し飛んで線が割れる。谷が続いている所だけを埋める
    disk = np.hypot(*np.ogrid[-JOIN:JOIN + 1, -JOIN:JOIN + 1]) <= JOIN
    lines |= ndimage.binary_closing(lines, disk) & (value > WEAK)
    thin = skeletonize(lines)
    label, count = ndimage.label(thin, structure=EIGHT)
    if not count:
        return _dim(rgb, value, top, [], edges)
    size = np.bincount(label.ravel())
    size[0] = 0
    thin = np.isin(label, np.flatnonzero(size >= LEAST * FINE))
    around = ndimage.convolve(thin.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") - 1
    forks, many = ndimage.label(thin & (around >= 3), structure=EIGHT)
    middle = ndimage.center_of_mass(forks > 0, forks, range(1, many + 1)) if many else []
    pieces = []   # (点の列, 始まりの分かれ目の番号, 終わりの分かれ目の番号)。番号 0 は分かれ目に触れない端
    for path in figure_ink._chains(thin & (forks == 0)):
        points = [(float(y), float(x)) for y, x in path]
        first, last = _fork_beside(forks, path[0]), _fork_beside(forks, path[-1])
        if bool(first) != bool(last) and len(path) < SPUR * FINE:
            continue   # 分かれ目から出て途中で終わる短い枝（毛羽）
        if len(path) > 2 and math.dist(path[0], path[-1]) <= 1.5 and not first:
            points.append(points[0])
            first = last = 0
        else:
            points = ([middle[first - 1]] if first else []) + points + ([middle[last - 1]] if last else [])
        if len(points) >= 2:
            pieces.append((points, first or 0, last or 0))
    found = [[((x + 0.5) / FINE - 0.5, (y + 0.5) / FINE - 0.5) for y, x in figure_ink._smooth(points, FINE)]
             for points in _through(pieces)]
    found = _onto_steps(rgb, found)
    return found + _dim(rgb, value, top, found, edges)


def _dim(rgb, value, top, found, edges=None):
    """暗い布と髪の中に描かれた線（紺の上着の合わせ、ポケットの上の縁、ひだ）の道。明るい所と同じ深さを求めると、暗い色の服は中の線が
    全部落ち、外の輪郭だけになる。浅い谷には影の境と布のむらも入るので、両脇のどちらよりも暗く、長く続く物だけを拾う。
    線の無い所の補いなので、隣に別の物の縁（edges、色の境）が並ぶ所には引かない（光ったアーチの縁が、脇の暗い溝に押しのけられて消えた）"""
    import numpy as np
    from scipy import ndimage
    from skimage import color
    from skimage.filters import apply_hysteresis_threshold
    from skimage.morphology import skeletonize

    from atelier.ai import figure_ink, trace_lines

    light = color.rgb2lab(np.asarray(rgb, np.float32) / 255.0)[..., 0]
    dark = ndimage.maximum_filter(ndimage.gaussian_filter(light, 1.5), 9) < DIM   # 明るい物との境の脇は入れない
    if not dark.any():
        return []
    if found:
        dark &= ndimage.distance_transform_edt(~skeleton(rgb, found)) > DIM_FAR
    if edges is not None and edges.any():
        if found:
            edges = edges & (ndimage.distance_transform_edt(~skeleton(rgb, found)) > trace_lines.EDGE_NEAR)   # 描かれた線の縁は線にならない
        label, count = ndimage.label(edges, structure=EIGHT)
        size = np.bincount(label.ravel())
        size[0] = 0
        edges = np.isin(label, np.flatnonzero(size >= trace_lines.EDGE_LEAST * min(rgb.size)))
    wide = np.ones((FINE, FINE), bool)
    dark = np.kron(dark, wide)
    lines = apply_hysteresis_threshold(np.where(top & dark, value, 0.0), DIM_WEAK, DIM_STRONG)
    disk = np.hypot(*np.ogrid[-JOIN:JOIN + 1, -JOIN:JOIN + 1]) <= JOIN
    lines |= ndimage.binary_closing(lines, disk) & (value > DIM_WEAK) & dark
    unit = min(rgb.size)
    runs = [[((x + 0.5) / FINE - 0.5, (y + 0.5) / FINE - 0.5) for y, x in figure_ink._smooth(path, FINE)]
            for path in figure_ink._chains(skeletonize(lines)) if len(path) >= LEAST * FINE]
    runs = [run for run, deep in zip(runs, darkness(rgb, runs)) if deep >= DIM_DRAWN]
    if edges is not None and edges.any():
        runs = [part for run in runs for part in _clear_of(run, edges, light, trace_lines.EDGE_NEAR)]
    runs = trace_lines._link(runs, DIM_GAP * unit, trace_lines.CORE_TURN)
    return [run for run in runs if sum(math.dist(a, b) for a, b in zip(run, run[1:])) >= DIM_LEAST * unit]


def _clear_of(run, edges, light, near):
    """浅い線（run）のうち、片側にだけ色の境が並ぶ所を除いた残り。描かれた線は自分の縁が両脇に対で出る。境が片側だけで、そちらの明るさも
    反対側と違えば、隣の別の物の縁（浅い線は、自分の縁の片方を色の境として拾えないことがある。そのときは両脇が同じ布の明るさ）"""
    import numpy as np
    from scipy import ndimage

    if len(run) < 4:
        return [run]
    at = np.asarray(run, np.float64)
    way = np.gradient(ndimage.gaussian_filter1d(at, 3.0 * FINE, axis=0, mode="nearest"), axis=0)
    way /= np.maximum(np.hypot(way[:, 0], way[:, 1]), 1e-6)[:, None]
    wide = ndimage.binary_dilation(edges)   # 斜めの 1 画素の線を、測る点がすり抜けないように
    h, w = edges.shape
    light = ndimage.gaussian_filter(light, 0.6)
    sides, glow = [], []
    for turn in (1.0, -1.0):
        seen, high = np.zeros(len(at), bool), np.zeros(len(at))
        for step in np.arange(1.0, near + 0.1, 0.5):
            x = np.rint(at[:, 0] - turn * step * way[:, 1]).astype(int).clip(0, w - 1)
            y = np.rint(at[:, 1] + turn * step * way[:, 0]).astype(int).clip(0, h - 1)
            seen |= wide[y, x]
            high = np.maximum(high, light[y, x])
        sides.append(seen)
        glow.append(high)
    other = (sides[0] != sides[1]) & (np.abs(glow[0] - glow[1]) > DIM_SIDE)
    beside = ndimage.median_filter(other.astype(np.uint8), 4 * int(near) * FINE + 1, mode="nearest") > 0
    parts = np.split(np.arange(len(at)), np.flatnonzero(np.diff(beside.astype(int)) != 0) + 1)
    return [[run[k] for k in part] for part in parts if not beside[part[0]] and len(part) >= LEAST * FINE]


def _turns_back(line, more):
    """line の終わりから more の始まりへ、直角より鋭く折り返すか（どちらも (y, x) の点の列）"""
    a, b, c = line[-min(len(line), TURN)], line[-1], more[min(len(more), TURN) - 1]
    return (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < 0


def _through(pieces):
    """線が 2 本しか集まらない所で切れた道を 1 本に戻した点の列。細線化した線の斜めの角は 3 つの画素が隣り合い、分かれ目に見える。
    そこで切ったままでは、ボタンや瞳の小さな丸が 10 個ほどの切れ端になり、2 本目とみなされて半分が消えた"""
    from collections import Counter

    meets = Counter(k for _, first, last in pieces for k in (first, last) if k)
    waiting = {k: None for k, n in meets.items() if n == 2}
    done = {}
    for at, (points, first, last) in enumerate(pieces):
        points, whole = list(points), False
        while not whole:
            whole = True
            for end in (first, last):
                other = waiting.get(end)
                if end and other in done:
                    more, a, b = done[other]
                    more, b = (more, b) if a == end else (more[::-1], a)
                    ahead = points if end == last else points[::-1]
                    if _turns_back(ahead, more):
                        waiting.pop(end)   # 折り返す角は、別の 2 本の線の端（髪の先とまぶた）が出会った所
                        continue
                    done.pop(other)
                    points, first = ahead, first if end == last else last
                    points, last, whole = points + more[1:], b, False
                    waiting.pop(end)
                    break
        for end in (first, last):
            if end in waiting:
                waiting[end] = at
        done[at] = (points, first, last)
    return [points for points, _, _ in done.values()]


def _sides(reference, points):
    """道の点ごとの、線を横切る向き・両脇（SIDE 画素）の明るさ・真ん中の明るさを読む物（明るさは 1 画素足らずぼかした Lab の L）"""
    import numpy as np
    from scipy import ndimage
    from skimage import color

    light = ndimage.gaussian_filter(color.rgb2lab(np.asarray(reference.convert("RGB"), np.float32) / 255.0)[..., 0], 0.6)
    ats, sides = [], []
    for path in points:
        at = np.asarray(path, np.float64)
        along = np.gradient(at, axis=0)
        along /= np.maximum(np.hypot(*along.T), 1e-9)[:, None]
        ats.append(at)
        sides.append(np.stack([-along[:, 1], along[:, 0]], 1))
    if not ats:
        return
    all_at, all_across = np.concatenate(ats), np.concatenate(sides)
    whole = {}   # 同じ離れで読む明るさは、全部の道をまとめて 1 回で読む（道ごとに読むと数千回に分かれ、表の筆と順番待ちになった）

    def look(step, at, across):
        spot = at + np.multiply(step, across.T).T
        return ndimage.map_coordinates(light, [spot[:, 1], spot[:, 0]], order=1, mode="nearest")
    start = 0
    for at, across in zip(ats, sides):
        def read(step, at=at, across=across, span=slice(start, start + len(at))):
            if np.ndim(step):
                return look(step, at, across)
            if step not in whole:
                whole[step] = look(step, all_at, all_across)
            return whole[step][span].copy()
        yield at, across, read
        start += len(at)


def _onto_steps(reference, found):
    """線の無い色の段（片側だけが明るい所）では、谷の芯が段の暗い側へ 2〜3 画素ずれる。その点を、明るさがいちばん急に変わる所へ寄せる"""
    import numpy as np
    from scipy import ndimage

    out = []
    for at, across, read in _sides(reference, found):
        middle, one, other = read(0.0), read(SIDE), read(-SIDE)
        step = np.minimum(one, other) - middle < DRAWN
        if len(at) < STEP_LONG * FINE or step.mean() < 0.5:
            out.append([(float(x), float(y)) for x, y in at])   # 目・口・ボタンのような小さな線と、描かれた線は動かさない
            continue
        steps = np.arange(0.0, SHIFT + 0.01, 0.5)
        way = np.where(one > other, 1.0, -1.0)
        rise = np.stack([read(way * (d + 0.5)) - read(way * (d - 0.5)) for d in steps])
        move = np.where(step, steps[rise.argmax(0)], 0.0) * way
        if len(move) >= 9:
            move = ndimage.gaussian_filter1d(ndimage.median_filter(move, 9, mode="nearest"), 2.0, mode="nearest")
        out.append([(float(x), float(y)) for x, y in at + move[:, None] * across])
    return out


def darkness(reference, found):
    """道ごとに、線の真ん中が両脇のどちらよりもどれだけ暗いか（Lab の L、道の点の中央の値）。線の無い色の段は 0 以下になる"""
    import numpy as np

    return [float(np.median(np.minimum(read(SIDE), read(-SIDE)) - read(0.0))) for _, _, read in _sides(reference, found)]


def drawn(reference, found):
    """元の絵に線として描かれた所（bool の配列）: 真ん中が両脇のどちらよりも暗い点と、その周り 2 画素。線の無い色の段は入らない"""
    import numpy as np
    from scipy import ndimage

    mask = np.zeros((reference.height, reference.width), bool)
    for at, _across, read in _sides(reference, found):
        dark = np.minimum(read(SIDE), read(-SIDE)) - read(0.0) >= DRAWN
        dark = ndimage.median_filter(dark.astype(np.uint8), 9, mode="nearest") > 0
        x, y = np.rint(at[dark]).astype(int).T if dark.any() else (np.zeros(0, int),) * 2
        mask[y.clip(0, reference.height - 1), x.clip(0, reference.width - 1)] = True
    return ndimage.binary_dilation(mask, np.ones((5, 5), bool)) if mask.any() else mask


def _fork_beside(forks, cell):
    """画素 cell の隣にある分かれ目の番号（無ければ 0）"""
    y, x = cell
    return int(forks[max(0, y - 1):y + 2, max(0, x - 1):x + 2].max())


def skeleton(reference, found=None):
    """描かれた線の芯（bool の配列、絵の大きさ）"""
    import numpy as np
    from PIL import Image, ImageDraw

    sheet = Image.new("1", reference.size, 0)
    pen = ImageDraw.Draw(sheet)
    for points in strokes(reference) if found is None else found:
        pen.line([(round(x), round(y)) for x, y in points], fill=1, width=1)
    return np.asarray(sheet).copy()
