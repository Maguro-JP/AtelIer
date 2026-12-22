"""絵に描かれた線の芯を測る: 周りより暗い細い谷の、いちばん深い所をたどった 1 画素の線。

色の境目（エッジ検出）を細線化した線では、描かれた 1 本の線が両脇の 2 本の境目になり、細線化で潰れて網になった。
そのため、全身の絵の目・鼻・口が切れ端になり、指先が尖った。ここでは明るさ（Lab の L）の曲がりの大きさを
太さの違う 3 つのぼかしで測り、谷を横切る向きでいちばん深い画素だけを残すので、描かれた 1 本が 1 本のまま取れる。"""
from __future__ import annotations

WIDTHS = (0.8, 1.2, 1.8)   # 測る線の太さ（ぼかしの幅、画素）。細い線（鼻・口・指の間）から服の輪郭まで（私の推測）
WEAK, STRONG = 0.8, 2.4    # 谷の深さ。STRONG の所から始め、WEAK まで続く所を同じ線としてたどる（私の推測）
WIDER = 1.15               # 太いぼかしの測りを採るのは、細い方よりこの倍より深いときだけ（細い線の位置をずらさない）
SPUR = 4                   # 線の脇の、これより短い枝（画素）は毛羽として払う
LEAST = 6                  # つながった線の長さがこれより短い物（画素）は点として描かない


def depth(reference):
    """谷の深さ（float の配列、絵の大きさ）と、谷を横切る向きでいちばん深い画素（bool の配列）"""
    import numpy as np
    from scipy import ndimage
    from skimage import color

    light = color.rgb2lab(np.asarray(reference.convert("RGB"), np.float32) / 255.0)[..., 0]
    best = angle = None
    for width in WIDTHS:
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


def skeleton(reference):
    """描かれた線の芯（bool の配列、絵の大きさ）"""
    import numpy as np
    from scipy import ndimage
    from skimage.filters import apply_hysteresis_threshold
    from skimage.morphology import skeletonize

    from atelier.ai import figure_ink

    value, top = depth(reference)
    lines = apply_hysteresis_threshold(np.where(top, value, 0.0), WEAK, STRONG)
    holes, _ = ndimage.label(ndimage.binary_fill_holes(lines) & ~lines)
    small = np.bincount(holes.ravel()) <= 3   # 斜めの線の段の隙間だけを埋める
    small[0] = False
    thin = figure_ink._prune_spurs(skeletonize(lines | small[holes]), SPUR)
    label, count = ndimage.label(thin, structure=np.ones((3, 3), bool))
    if not count:
        return thin
    size = np.bincount(label.ravel())
    size[0] = 0
    return np.isin(label, np.flatnonzero(size >= LEAST))
