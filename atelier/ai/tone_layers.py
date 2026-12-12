"""塗りのあとの影・明暗・ハイライトを、別々の工程の絵に分ける（Pro と Plus で同じ物を使う）。

人は、色を置いた（塗り）あとに、影を置き、明暗（中間の調子）を整え、最後にハイライトを入れる。
前は、影とハイライトを塗りや仕上げの中で一緒に描き込み、レイヤーの欄では 1 枚の「塗り」にしか見えなかった。
ここでは、塗りの絵 flat と、目指す陰影の付いた絵 target を比べ、変わる画素を 3 つに分ける:
- 影: target が塗りより一段暗くなる所
- ハイライト: target が塗りより一段明るくなる所
- 明暗: そのほかの、塗りと違う所（中間の調子の差）
3 つは重ならないので、工程の絵を順に重ねると、どのレイヤーも自分の工程で筆が置いた画素だけを持ち、
最後の絵は target と画素まで同じになる。keep（線の所など、変えない所）の画素は、どの工程でも変えない。
"""
from __future__ import annotations

import numpy as np
from PIL import Image

STEP = 12     # 塗りより明るさがこれだけ下がる（上がる）所を影（ハイライト）にする（0〜255。私の推測の値）
SAME = 3      # 塗りとの差がこれ以下の画素は変えない（JPEG などの揺れ。私の推測の値）
NAMES = ("影", "明暗", "ハイライト")   # 工程の順（清書 → 塗り → 影 → 明暗 → ハイライト → 仕上げ）
LUMA = np.array([0.299, 0.587, 0.114], np.float32)


def masks(flat: Image.Image, target: Image.Image, keep=None) -> dict:
    """影・明暗・ハイライトで筆を置く画素（どれも bool の配列。重ならない）"""
    a = np.asarray(flat.convert("RGB"), np.float32)
    t = np.asarray(target.convert("RGB").resize(flat.size), np.float32)
    changed = np.abs(t - a).max(axis=2) > SAME
    if keep is not None:
        changed &= ~np.asarray(keep, bool)
    d = t @ LUMA - a @ LUMA
    shadow = changed & (d <= -STEP)
    light = changed & (d >= STEP)
    return {"影": shadow, "明暗": changed & ~shadow & ~light, "ハイライト": light}


def stages(flat: Image.Image, target: Image.Image, keep=None) -> list:
    """[(工程の名前, 工程の絵, 筆を置いた画素の数)] を工程の順に。工程の絵は、前の工程の絵にその工程の画素だけを置いた物"""
    got = masks(flat, target, keep)
    t = np.asarray(target.convert("RGB").resize(flat.size), np.uint8)
    cur = np.asarray(flat.convert("RGB"), np.uint8).copy()
    out = []
    for name in NAMES:
        m = got[name]
        cur = cur.copy()
        cur[m] = t[m]
        out.append((name, Image.fromarray(cur, "RGB"), int(m.sum())))
    return out


def ink_mask(image: Image.Image, dark: int = 70) -> np.ndarray:
    """線（暗く色の薄い画素）の所。塗りの工程と同じく、線の上には影も光も置かない"""
    a = np.asarray(image.convert("RGB"), np.int16)
    return (a.max(axis=2) < dark) | ((a @ np.array([299, 587, 114]) // 1000 < dark + 20) & (a.max(axis=2) - a.min(axis=2) < 24))


def flatten(image: Image.Image, keep=None) -> Image.Image:
    """陰影の付いた絵から、塗り（固有色だけの絵）を作る。色の塊ごとに中くらいの明るさの色で塗る。
    keep（線の所）は元の画素のまま残す（塗りで線を消さない）"""
    from scipy import ndimage
    from skimage.segmentation import felzenszwalb

    rgb = np.asarray(image.convert("RGB"))
    work = rgb
    scale = 1.0
    if max(rgb.shape[:2]) > 640:
        scale = 640 / max(rgb.shape[:2])
        work = np.asarray(image.convert("RGB").resize((max(2, round(rgb.shape[1] * scale)), max(2, round(rgb.shape[0] * scale))),
                                                     Image.Resampling.BOX))
    regions = felzenszwalb(work, scale=220, sigma=0.9, min_size=max(30, work.shape[0] * work.shape[1] // 2500))
    if scale != 1.0:
        regions = np.asarray(Image.fromarray(regions.astype(np.int32)).resize((rgb.shape[1], rgb.shape[0]), Image.Resampling.NEAREST))
    out = rgb.copy()
    ids = np.unique(regions)
    for c in range(3):
        med = ndimage.median(rgb[..., c].astype(np.float32), labels=regions, index=ids)
        lut = np.zeros(int(ids.max()) + 1, np.float32)
        lut[ids] = med
        out[..., c] = np.clip(np.round(lut[regions]), 0, 255).astype(np.uint8)
    if keep is not None:
        k = np.asarray(keep, bool)
        out[k] = rgb[k]
    return Image.fromarray(out, "RGB")
