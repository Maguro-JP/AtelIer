"""下塗りの手本（pro_layers.layer_target の「塗り」）の形の崩れを数える台。面ごとの平均の色の差では、縁の欠けも髪の色の抜けも見えなかった。

数えるのは 4 つ（どれも元の工程の絵と比べる。0 に近いほど元の形）。
- edge_off_px: 元の絵のはっきりした輪郭から、下塗りの色の境目までの距離の平均（画素。20 で頭打ち）
- hole_px: 元の絵で暗い面（黒い髪・黒い服）の中の、下塗りが明るくなった塊の画素（HOLE_LEAST 画素以上の塊）
- false_edge_px: 元の絵には色の境目が無い所に、下塗りが作った境目の画素（なだらかな壁の段）
- band_px: 元の絵がなだらかな面の中で、色が段になって長く続く所の長さ（画素。積み重なった帯に見える）。元の絵にも
  同じ所に段があれば数えない

使い方: python3 -m atelier.bench.undercoat_bench 工程の絵.png 下塗り.png [下塗り2.png ...]"""
from __future__ import annotations

import sys

import numpy as np

STEP = 6.0         # 色の境目とみる、隣の画素との差（Lab。私の推測）
CONTOUR = 10.0     # 元の絵の輪郭とみる、ならした絵の勾配（Lab／画素。私の推測）
DARK = 32.0        # 暗い面とみる明るさの上限（Lab の L。私の推測）
LIGHTER = 12.0     # 色が抜けたとみる、元より明るい差（Lab の L。私の推測）
HOLE_LEAST = 30    # hole_px に数える塊の大きさの下限（画素。私の推測）
BAND_STEP = 0.8    # band_length: 帯の縁とみる段（Lab。両側 3 画素ずつの平均の差から、前後 6 画素の変わり方を引いた値が、元の絵の
                   # 近く 3 画素の同じ値をこれだけ超える所。私の推測）
BAND_CALM = 6.0    # band_length: なだらかな面とみる、元の絵の 7×7 の中の色の変わり方の上限（Lab。私の推測）
BAND_LEAST = 12    # band_length: 帯の縁に数える、続いた長さの下限（画素。粒と短い筆の縁は数えない。私の推測）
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


def _step(lab3: np.ndarray, axis: int) -> np.ndarray:
    """axis の向きの、画素の前 3 画素と後ろ 3 画素の平均の色の差（色ごと。縁に沿う向きにも 5 画素ならす）"""
    from scipy import ndimage
    along = ndimage.uniform_filter1d(lab3, 5, axis=1 - axis, mode="nearest")
    mean = ndimage.uniform_filter1d(along, 3, axis=axis, mode="nearest")
    return ndimage.shift(mean, [-2 if k == axis else 0 for k in range(3)], order=0, mode="nearest") - ndimage.shift(
        mean, [1 if k == axis else 0 for k in range(3)], order=0, mode="nearest")


def _rise(lab3: np.ndarray, axis: int) -> np.ndarray:
    """axis の向きの色の段の大きさ。前後 6 画素の変わり方の大きい方を引くので、なだらかに変わる面と、はっきりした縁の脇では 0 になる"""
    from scipy import ndimage
    s = np.sqrt((_step(lab3, axis) ** 2).sum(axis=2))
    near = [ndimage.shift(s, [w if k == axis else 0 for k in range(2)], order=0, mode="nearest") for w in (6, -6)]
    return np.maximum(s - np.maximum(*near), 0)


def band_map(picture, shown, step: float = BAND_STEP) -> np.ndarray:
    """shown の、帯の縁の画素（bool）。picture（元の絵）がなだらかな所だけを見る。なだらかに変わる面は段に数えない"""
    from scipy import ndimage
    from skimage.color import rgb2lab
    from skimage.measure import label
    a, o = (rgb2lab(np.asarray(im.convert("RGB"), np.float32) / 255.0).astype(np.float32) for im in (picture, shown))
    calm = np.ones(a.shape[:2], bool)
    found = np.zeros_like(calm)
    for axis in (0, 1):
        turn = np.sqrt((_step(a, axis) ** 2).sum(axis=2))
        calm &= ndimage.maximum_filter(turn, 7) <= BAND_CALM
        rise = _rise(o, axis)
        top = rise >= ndimage.maximum_filter1d(rise, 5, axis=axis)   # 段の一番急な所だけ（縁の太さを 1 画素にする）
        found |= top & (rise - ndimage.maximum_filter(_rise(a, axis), 7) > step)
    found &= calm
    ids = label(found, connectivity=2)
    boxes = ndimage.find_objects(ids)
    long = np.array([False] + [max(b[0].stop - b[0].start, b[1].stop - b[1].start) >= BAND_LEAST for b in boxes])
    return long[ids]


def band_length(picture, shown, step: float = BAND_STEP) -> int:
    """帯の縁の長さの合計（画素）"""
    return int(band_map(picture, shown, step).sum())


def main(argv) -> int:
    from PIL import Image
    if len(argv) < 2:
        print(__doc__)
        return 2
    picture = Image.open(argv[0])
    for path in argv[1:]:
        under = Image.open(path)
        print(path, {**shape_defects(picture, under), "band_px": band_length(picture, under)})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
