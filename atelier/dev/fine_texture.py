"""広げた絵に、元の絵の細かい模様（布目、紙の目、編み目の粒）を戻す。

拡大の模型は、線の縁を整える代わりに、淡い細かい模様を汚れとみて平らにする。元の絵と、広げた絵を元の大きさへ縮めた物の差が、
消えた模様なので、それを広げて足す。線の縁に足すと元のぎざぎざまで戻るので、縁から離れた淡い模様だけに足す。計算だけで、描く模型は使わない。"""
from __future__ import annotations

EDGE = 10.0        # 隣の画素との明るさの差（元の絵を少しぼかした物）がこれより大きい所は、線の縁とみて足さない（私の推測）
MOST = 14.0        # 足す模様の強さの上限。これより強い差は、模様ではなく線の形の違い（私の推測）
AWAY = 2.0         # 縁から離す幅（元の絵の画素）


def restore(base, big):
    """base の細かい模様を戻した big（同じ大きさの RGB の絵）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    a = np.asarray(base.convert("RGB"), np.float32)
    small = np.asarray(big.convert("RGB").resize(base.size, Image.Resampling.BOX if big.width % base.width == 0 else Image.Resampling.LANCZOS), np.float32)
    lost = a - small
    lost -= np.stack([ndimage.gaussian_filter(lost[..., c], 4.0) for c in range(3)], 2)    # 広い色の違いは模様ではない
    soft = np.stack([ndimage.gaussian_filter(a[..., c], 1.2) for c in range(3)], 2)
    step = np.max([np.hypot(ndimage.sobel(soft[..., c], 0), ndimage.sobel(soft[..., c], 1)) / 4 for c in range(3)], 0)
    # 縁の近くは、離れるほど戻す
    calm = np.clip(ndimage.distance_transform_edt(step < EDGE) / AWAY - 1, 0, 1)
    size = np.abs(lost).max(2)
    calm = ndimage.gaussian_filter(calm * np.clip(2 - size / MOST, 0, 1), 0.7)
    add = lost * calm[..., None]
    grown = np.stack([np.asarray(Image.fromarray(add[..., c]).resize(big.size, Image.Resampling.BICUBIC)) for c in range(3)], 2)
    return Image.fromarray(np.clip(np.rint(np.asarray(big.convert("RGB"), np.float32) + grown), 0, 255).astype(np.uint8))
