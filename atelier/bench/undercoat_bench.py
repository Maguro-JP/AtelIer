"""下塗りの手本（pro_layers.layer_target の「塗り」）の形の崩れを数える台。面ごとの平均の色の差では、縁の欠けも髪の色の抜けも見えなかった。

数えるのは 3 つ（どれも元の工程の絵と比べる。0 に近いほど元の形）。
- edge_off_px: 元の絵のはっきりした輪郭から、下塗りの色の境目までの距離の平均（画素。20 で頭打ち）
- hole_px: 元の絵で暗い面（黒い髪・黒い服）の中の、下塗りが明るくなった塊の画素（HOLE_LEAST 画素以上の塊）
- false_edge_px: 元の絵には色の境目が無い所に、下塗りが作った境目の画素（なだらかな壁の段）

使い方: python3 -m atelier.bench.undercoat_bench 工程の絵.png 下塗り.png [下塗り2.png ...]"""
from __future__ import annotations

import sys

import numpy as np

STEP = 6.0         # 色の境目とみる、隣の画素との差（Lab。私の推測）
CONTOUR = 10.0     # 元の絵の輪郭とみる、ならした絵の勾配（Lab／画素。私の推測）
DARK = 32.0        # 暗い面とみる明るさの上限（Lab の L。私の推測）
LIGHTER = 12.0     # 色が抜けたとみる、元より明るい差（Lab の L。私の推測）
HOLE_LEAST = 30    # hole_px に数える塊の大きさの下限（画素。私の推測）
FAR = 3            # 元の絵の境目からこれより離れた境目を、元に無い境目とみる（画素。私の推測）


def _off(d: np.ndarray) -> np.ndarray:
    return np.sqrt((d ** 2).sum(axis=2))


def shape_defects(picture, under) -> dict:
    """工程の絵 picture と、下塗りの絵 under（同じ大きさ）の 3 つの数"""
    from scipy import ndimage
    from skimage.color import rgb2lab
    a, o = (rgb2lab(np.asarray(im.convert("RGB"), np.float32) / 255.0) for im in (picture, under))
    made = np.zeros(a.shape[:2], bool)
    made[:-1] |= _off(np.diff(o, axis=0)) > STEP
    made[:, :-1] |= _off(np.diff(o, axis=1)) > STEP
    # 元の絵の境目はにじむので、前後 2 画素の差で見る
    there = np.zeros_like(made)
    there[2:-2] |= _off(a[4:] - a[:-4]) > STEP
    there[:, 2:-2] |= _off(a[:, 4:] - a[:, :-4]) > STEP
    calm = ndimage.median_filter(a, (5, 5, 1))
    slope = np.sqrt(sum(ndimage.gaussian_gradient_magnitude(calm[..., c], 1.0) ** 2 for c in range(3)))
    contour = (slope > CONTOUR) & (slope >= ndimage.maximum_filter(slope, 3))
    dark = ndimage.binary_opening(ndimage.gaussian_filter(a[..., 0], 1.0) < DARK, iterations=3)
    holes, n = ndimage.label(dark & (o[..., 0] - a[..., 0] > LIGHTER))
    size = np.bincount(holes.ravel(), minlength=n + 1)[1:]
    off = np.minimum(ndimage.distance_transform_edt(~made), 20) if made.any() else np.full(made.shape, 20.0)
    away = ndimage.distance_transform_edt(~there) if there.any() else np.full(made.shape, np.inf)
    return {"edge_off_px": round(float(off[contour].mean()), 2) if contour.any() else 0.0,
            "hole_px": int(size[size >= HOLE_LEAST].sum()), "false_edge_px": int((made & (away > FAR)).sum())}


def main(argv) -> int:
    from PIL import Image
    if len(argv) < 2:
        print(__doc__)
        return 2
    picture = Image.open(argv[0])
    for path in argv[1:]:
        print(path, shape_defects(picture, Image.open(path)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
