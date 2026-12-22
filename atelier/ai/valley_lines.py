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


def strokes(reference):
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
        return []
    size = np.bincount(label.ravel())
    size[0] = 0
    thin = np.isin(label, np.flatnonzero(size >= LEAST * FINE))
    around = ndimage.convolve(thin.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") - 1
    forks, many = ndimage.label(thin & (around >= 3), structure=EIGHT)
    middle = ndimage.center_of_mass(forks > 0, forks, range(1, many + 1)) if many else []
    found = []
    for path in figure_ink._chains(thin & (forks == 0)):
        points = [(float(y), float(x)) for y, x in path]
        sides = [bool(_fork_beside(forks, path[end])) for end in (0, -1)]
        if sides[0] != sides[1] and len(path) < SPUR * FINE:
            continue   # 分かれ目から出て途中で終わる短い枝（毛羽）
        if len(path) > 2 and math.dist(path[0], path[-1]) <= 1.5 and not _fork_beside(forks, path[0]):
            points.append(points[0])
        else:
            for end, put in ((0, 0), (-1, len(points) + 1)):
                near = _fork_beside(forks, path[end])
                if near:
                    points.insert(put, middle[near - 1])
        if len(points) >= 2:
            found.append([((x + 0.5) / FINE - 0.5, (y + 0.5) / FINE - 0.5)
                          for y, x in figure_ink._smooth(points, FINE)])
    return found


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
