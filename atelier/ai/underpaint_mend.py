"""Pro の下塗りの直し方のうち、塗り分け（flat_color）をやり直さずに、崩れの所だけを塗り直すもの。

塗り分けの直し方 3 つ（面に分ける・縁を守る・線を手がかりにする）は、どれも絵全体の塗り分けを作り直す。崩れが一部の色の
間違い（手本と違う色の塊）のときは、塗り分けを何度作り直しても同じ所で同じ色を選び、進みが止まった。ここでは、前の下塗りを
土台にして、手本と色が大きく違う所（崩れの所）だけを塗り直す。囲みの外の画素は変えない。1 つの塊（1 ストローク）は 1 色で塗る。

直し方は 4 つあり、進みが止まったら次へ移る（phases.recover_phase）。
- 狭く: 崩れの所だけを塗り直す
- 広く: 崩れの所の周りまで広げて塗り直す（縁に残った間違いの色も覆う）
- 色を測り直す: 崩れの所の中を手本の色の違いで分け、分けた所ごとに手本の色を取り直す
- 筆を変える: 丸い筆で、崩れの所の穴と隙間を埋める形にして塗り直す
"""
from __future__ import annotations

# 手本と下塗りの色の差（RGB のどれかの差）がこれより大きい画素を、崩れの所とみる（私の推測）。
# 塗り分けは手本の陰を 1 色にまとめるので、陰の差（多くは 60 ほどまで）は崩れに数えない
MEND_DIFF = 96
# 崩れの所が絵のこれより広いときは、一部の崩れではない（絵全体の塗りの違い）。ここの直し方では塗り直さない。
# 絵全体を塗り直すと、元の絵の土台が崩れる（利用者の決めたこと: 直すのは崩れの所だけ）。値は私の推測
MEND_MOST = 0.2
# 1 画素の粒は崩れに数えない（塗り分けの境目の揺れ）
MEND_SPECK = 3

METHODS = ("狭く", "広く", "色を測り直す", "筆を変える")
SAY = {
    "狭く": "崩れの所だけを狭く塗り直します",
    "広く": "崩れの所の周りまで広げて塗り直します",
    "色を測り直す": "崩れの所で手本の色を取り直して塗り直します",
    "筆を変える": "丸い筆に替えて、崩れの所の穴と隙間ごと塗り直します",
}


def _arrays(fill, reference):
    import numpy as np
    from PIL import Image

    a = np.asarray(fill.convert("RGB"), dtype=np.int16)
    ref = reference.convert("RGB")
    if ref.size != fill.size:
        ref = ref.resize(fill.size, Image.Resampling.BOX)
    return a, np.asarray(ref, dtype=np.int16)


def flaw_mask(fill, reference):
    """手本と色が大きく違う所（崩れの所）。無いか、絵の MEND_MOST より広ければ None（ここの直し方を使わない）"""
    import numpy as np
    from scipy.ndimage import label

    if fill is None or reference is None:
        return None
    a, b = _arrays(fill, reference)
    mask = np.abs(a - b).max(axis=2) > MEND_DIFF
    labels, n = label(mask)
    if n:
        sizes = np.bincount(labels.ravel())
        mask = sizes[labels] >= MEND_SPECK
        mask &= labels > 0
    total = int(mask.sum())
    if not total or total > MEND_MOST * mask.size:
        return None
    return mask


def mend(fill, reference, method):
    """前の下塗り fill の崩れの所だけを、手本 reference の色で塗り直した絵。使えなければ None。
    塗るのは崩れの所（method で広げた範囲）だけで、外の画素は fill のまま"""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import binary_closing, binary_dilation, label

    mask = flaw_mask(fill, reference)
    if mask is None:
        return None
    a, b = _arrays(fill, reference)
    r = max(2, round(min(fill.size) / 32))
    if method == "広く":
        mask = binary_dilation(mask, iterations=r)
    elif method == "筆を変える":
        yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
        disk = (xx * xx + yy * yy) <= r * r
        mask = binary_closing(np.pad(mask, r), structure=disk)[r:-r, r:-r] | mask
        mask = binary_dilation(mask, iterations=1)
    elif method not in ("狭く", "色を測り直す"):
        raise ValueError(method)
    out = a.copy()
    labels, n = label(mask)
    if method == "色を測り直す":
        # 手本の色を 32 段に丸めた違いで、塊をさらに分ける（分けた所ごとに 1 色）
        key = (b[..., 0] // 32) * 64 + (b[..., 1] // 32) * 8 + (b[..., 2] // 32)
        pieces = np.zeros(mask.shape, np.int64)
        next_id = 1
        for k in range(1, n + 1):
            part = labels == k
            for v in np.unique(key[part]):
                sub, m = label(part & (key == v))
                for j in range(1, m + 1):
                    pieces[sub == j] = next_id
                    next_id += 1
        labels, n = pieces, next_id - 1
    for k in range(1, n + 1):
        part = labels == k
        out[part] = np.median(b[part], axis=0).round().astype(np.int16)
    if np.array_equal(out, a):
        return None
    return Image.fromarray(out.astype(np.uint8), "RGB")
