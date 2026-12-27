"""直した手とそのまわりを、出来上がりの絵の画素から検品する。

手の形だけを見ると、古い手を消した跡、途中で切れた手首の線、浮いた指の切れ端、腕に合わない大きさが残っても通った。
比べる相手は元の絵ではなく、まわりの地・腕の太さ・4 本の指という、正しい手なら満たす物にする。"""
from __future__ import annotations

SPECK = 9.0       # まわりのなだらかな色からの、Lab の違い。これより大きい点や線を、消し残しの疑いとみる（私の推測）
BROKEN = 0.06     # 手の縁の線が見えない所の、縁の長さに対する割合の上限（私の推測）
SIZE = 1.1, 1.75  # 手のひらの長さの、腕の太さに対する割合。描くときの範囲（1.25〜1.6）より少し広い


def _lab(rgb):
    from skimage.color import rgb2lab
    return rgb2lab(rgb)


def remains(image, whole, old, length: float, least: int = 6):
    """古い手を消した所に残った、点・線の切れ端の画素（真偽の配列）。消した所の外へ続く線（戸の縁、服のひだ）は、背景の物なので数えない"""
    import numpy as np
    from scipy import ndimage
    ys, xs = np.nonzero(old)
    seen = np.zeros(old.shape, bool)
    if not len(ys):
        return seen
    m = max(12, round(0.5 * length))
    cut = (slice(max(0, ys.min() - m), ys.max() + m), slice(max(0, xs.min() - m), xs.max() + m))
    hand, gone = ndimage.binary_dilation(whole[cut], iterations=3), old[cut]
    lab = _lab(np.asarray(image.convert("RGB"))[cut])
    near = np.where(hand[..., None], np.nan, lab)
    r = max(3, round(0.08 * length))
    ground = np.stack([_median(near[..., c], r) for c in range(3)], 2)
    odd = _unlike(lab, ground, 2 * r)
    ring = ndimage.binary_dilation(gone, iterations=m // 2) & ~gone & ~hand
    rough = float(np.percentile(odd[ring], 90)) if ring.sum() > 50 else 0.0      # 布目や木目の、もともとの細かさ
    part, n = ndimage.label((odd > max(SPECK, 1.5 * rough)) & ~hand, np.ones((3, 3)))
    size = np.bincount(part.ravel(), minlength=n + 1)
    out = np.bincount(part[~ndimage.binary_dilation(gone, iterations=2)], minlength=n + 1)
    own = (size >= least) & (out < 4)
    own[0] = False
    seen[cut] = own[part]
    return seen


def _median(v, r: int):
    """手の画素（nan）を飛ばした、まわりの真ん中の値。速さのため、1 つおきに読む"""
    import warnings
    import numpy as np
    from numpy.lib.stride_tricks import sliding_window_view
    wide = np.pad(v, r, constant_values=np.nan)
    seen = sliding_window_view(wide, (2 * r + 1, 2 * r + 1))[..., ::2, ::2].reshape(*v.shape, -1)
    out = np.empty(v.shape)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)      # 手の真ん中では、まわりが全部飛ばされる
        for i in range(0, v.shape[0], 32):
            out[i:i + 32] = np.nanmedian(seen[i:i + 32], axis=2)
    return np.where(np.isnan(out), np.nan_to_num(v), out)


def _unlike(lab, ground, r: int):
    """まわりの地の、どの色とも違う度合い。両側の地の色と、その 2 色の間の色（壁と戸の境目のぼけ）は、地の色とみる"""
    import numpy as np
    out = np.linalg.norm(lab - ground, axis=2)
    h, w = out.shape
    yy, xx = np.mgrid[0:h, 0:w]
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        a, b = (ground[np.clip(yy + k * dy * r, 0, h - 1), np.clip(xx + k * dx * r, 0, w - 1)] for k in (-1, 1))
        t = np.clip(((lab - a) * (b - a)).sum(2) / np.maximum(((b - a) ** 2).sum(2), 1e-6), 0, 1)[..., None]
        out = np.minimum(out, np.linalg.norm(lab - a - t * (b - a), axis=2))
    return out


def gaps(image, whole, where, ink) -> float:
    """手の縁のうち、縁の線が見えない長さの割合。where は見る所（袖口より手の側）。縁を線で描かない絵では 0"""
    import numpy as np
    from scipy import ndimage
    if not ink.lined:
        return 0.0
    edge = whole & ~ndimage.binary_erosion(whole) & where
    if edge.sum() < 10:
        return 1.0
    ys, xs = np.nonzero(whole)
    cut = (slice(max(0, ys.min() - 6), ys.max() + 7), slice(max(0, xs.min() - 6), xs.max() + 7))
    light = np.asarray(image.convert("RGB"), np.float32)[cut] @ np.float32((0.3, 0.59, 0.11))
    skin = float(np.median(light[ndimage.binary_erosion(whole[cut], iterations=3)]))
    dark = float(np.float32(ink.color) @ np.float32((0.3, 0.59, 0.11)))
    seen = ndimage.minimum_filter(light, size=2 * round(ink.width) + 3) < skin - 0.4 * (skin - dark)
    return round(float(1 - seen[edge[cut]].mean()), 3)


def bare(image, whole, cuff) -> int:
    """袖口の測り違いで残る崩れの画素の数。袖口の縁より袖の側に残った古い肌、新しい手首より外にあった元の腕の肌、手の届いていない袖口を数える。
    袖に付いた切れ端は、消した所の外まで続くので remains では見つからない"""
    import numpy as np
    from scipy import ndimage
    from atelier.dev.hand_cuff import _flesh
    ys, xs = np.nonzero(whole)
    cut = (slice(max(0, ys.min() - 12), ys.max() + 1), slice(max(0, xs.min() - 12), xs.max() + 12))
    down, hand = cuff.down[cut], whole[cut]
    off = np.abs(cuff.across[cut] - (cuff.left + cuff.right) / 2) - (cuff.right - cuff.left) / 2      # 手首の外が +
    skin = _flesh(_lab(np.asarray(image.convert("RGB"))[cut]), ndimage.binary_erosion(hand, iterations=3))
    # 肌に近い色の布の袖口では、残った肌と布を見分けられないので、数えない
    above = (not cuff.alike) & skin & (down > -7) & (down < -1) & (off < -2)
    # すぐ上が地の列は、横へ曲がった手の甲で、袖口から出た腕ではない
    col = np.rint(cuff.across[cut] - cuff.across[cut].min()).astype(int)
    over = (down > -7) & (down < -2)
    share = np.bincount(col[over], (cuff.earth | cuff.aside)[cut][over], col.max() + 1) / np.maximum(np.bincount(col[over], minlength=col.max() + 1), 1)
    outside = cuff.skin[cut] & (down > 0) & (down < 5) & (off > 2) & (share[col] < 0.3)
    empty = (down > 1.5) & (down < 4) & (off < -2) & ~hand
    return int(above.sum() + outside.sum() + empty.sum())


def across(image, points, whole) -> int:
    """開いた手の、指の途中を横に切る弧の上に見える、指の本数"""
    import numpy as np
    from scipy import ndimage
    p = np.asarray(points, float)[:, :2]
    lab = _lab(np.asarray(image.convert("RGB")))
    skin = np.median(lab[ndimage.binary_erosion(whole, iterations=4)], 0)
    mid = (p[[5, 9, 13, 17]] + 0.75 * (p[[8, 12, 16, 20]] - p[[5, 9, 13, 17]]))
    first, last = mid[0] + 0.45 * (mid[0] - mid[1]), mid[3] + 0.45 * (mid[3] - mid[2])
    line = np.vstack([first, mid, last])
    at = np.linspace(0, 5, 400)
    x, y = (np.interp(at, range(6), line[:, c]) for c in (0, 1))
    seen = np.stack([ndimage.map_coordinates(lab[..., c], [y, x], order=1) for c in range(3)], 1)
    like = np.linalg.norm((seen - skin) * (0.7, 1, 1), axis=1) < 14
    # 肌に近い色の壁を指と数えない
    like &= ndimage.map_coordinates(whole.astype(np.float32), [y, x], order=0) > 0
    part, n = ndimage.label(ndimage.binary_opening(like, iterations=4))
    return int(n)


def flaws(image, whole, old, length: float, ink, where, thick: float = 0.0) -> list[str]:
    """残っている崩れ。無ければ空"""
    out = []
    left, cut = int(remains(image, whole, old, length).sum()), gaps(image, whole, where, ink)
    if left:
        out.append(f"消した所に跡か切れ端が残った（{left} 画素）")
    if cut > BROKEN:
        out.append(f"手の縁の線が途切れている（{cut}）")
    if thick and not SIZE[0] <= length / thick <= SIZE[1]:
        out.append(f"手の大きさが腕に合わない（腕の太さの {length / thick:.2f} 倍）")
    return out
