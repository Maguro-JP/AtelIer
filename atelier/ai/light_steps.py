"""塗りのあとの影・明暗・ハイライトを、それぞれ別の工程（別のレイヤー）として描くための画素の計算。

人の描き方では、塗り（固有色）の上に、影・明暗・ハイライトを別のレイヤーで描き足す。前は Pro の影とハイライトが
「塗り」のレイヤーに描き込まれ、Plus は影もハイライトも入った生成の絵をそのまま「塗り」に置いていた。
これでは利用者が影だけを薄くする・ハイライトだけを消すことができない。

- Pro（atelier/ai/phases.py）: tone と highlight が、塗った絵に明暗とハイライトを描き足す（影は phase_tools.shade_second）
- Plus（atelier/ai/plus_pipeline.py）: split が、生成した色の絵を「塗り（陰影を抜いた固有色）」「影」「明暗」「ハイライト」の
  積み重ねの 4 枚に分ける。4 枚目は元の絵と同じなので、重ねた見え方は生成の絵から変わらない

値はどれも私の推測。窓はどれも普通のレイヤーに置くので、利用者は不透明度と表示を変えられる。
"""
from __future__ import annotations

import numpy as np
from PIL import Image

ASSUMED_LIGHT = {"readable": True, "dx": -1.0, "dy": -1.0, "side": "左", "assumed": True}   # 光の向きが読めないときの光（左上から。私の推測）
TONE_STEP = 0.07      # 明暗: 主役の光の側の端で明るくし、影の側の端で暗くする割合
LINE_DARK = 70        # これより暗い画素は線とみて、明暗とハイライトで変えない
HIGH_SHARE = 0.10     # ハイライト: 光の側の面のうち、明るい方からこの割合を光らせる
HIGH_MIX = 0.4        # ハイライト: 白へ寄せる割合
SPLIT_SHADE = 12      # split: 周りの明るさよりこれだけ暗い所を影、明るい所をハイライトとみる（0〜255）
SPLIT_TONE = 3        # split: 周りの明るさとの差がこれを超える残りを明暗とみる
PAPER_NEAR = 24       # split: 紙の色との差がこれ以下の所は紙（どの工程でも変えない）


def light_or_assumed(lit: dict | None) -> dict:
    """光の向き。読めなければ左上からの光とする（影・明暗・ハイライトを、光が読めない絵でも描けるように）"""
    lit = lit or {}
    return lit if lit.get("readable") else dict(ASSUMED_LIGHT)


def _subject(image, subject):
    from atelier.ai import phase_tools as pt
    if subject is not None:
        return np.asarray(subject, bool)
    try:
        return np.asarray(pt.subject_mask(image), bool)
    except Exception:   # noqa: BLE001  主役の形が取れない絵は、紙でない所を主役とみる
        return np.asarray(pt.silhouette(image), bool)


def _toward_light(m: np.ndarray, lit: dict) -> np.ndarray | None:
    """主役の中の、光の側へ進むほど大きい -1〜1 の値（画素ごと）。主役が小さすぎれば None"""
    ys, xs = np.nonzero(m)
    if len(xs) < 50:
        return None
    h, w = m.shape
    cx, cy = xs.mean(), ys.mean()
    half_w = max(1.0, (xs.max() - xs.min() + 1) / 2.0)
    half_h = max(1.0, (ys.max() - ys.min() + 1) / 2.0)
    lx = 1.0 if lit.get("dx", 0) > 0 else -1.0
    ly = 1.0 if lit.get("dy", 0) > 0 else -1.0
    gx = (np.arange(w, dtype=np.float32)[None, :] - cx) / half_w * lx
    gy = (np.arange(h, dtype=np.float32)[:, None] - cy) / half_h * ly
    return np.clip((gx + 0.6 * gy) / 1.6, -1.0, 1.0)


def tone(image, lit: dict, subject=None, keep=None):
    """明暗: 光の向きに沿って、主役の光の側を少し明るく、影の側を少し暗くする（面の明るさの流れ）。
    線（暗い画素）と keep（顔など、真の所）は変えない。返すのは (絵, 変えた画素の数)"""
    from atelier.ai import phase_tools as pt
    img = image.convert("RGB")
    a = np.asarray(img, np.float32)
    m = _subject(img, subject)
    t = _toward_light(m, light_or_assumed(lit))
    if t is None:
        return image, 0
    lum = pt.luminance(img)
    # 紙（塗っていない所）は変えない。紙の近くの薄い画素を暗くすると、紙から浮いた点（ゴミ）が生まれた
    weight = m & (lum >= LINE_DARK) & np.asarray(pt.silhouette(img), bool)
    if keep is not None:
        weight &= ~np.asarray(keep, bool)
    factor = 1.0 + TONE_STEP * t * weight
    out = np.clip(a * factor[..., None], 0, 255).astype(np.uint8)
    hit = int((np.abs(out.astype(np.int16) - a.astype(np.int16)).max(axis=2) >= 2).sum())
    return Image.fromarray(out), hit


def highlight(image, lit: dict, subject=None, keep=None):
    """ハイライト: 主役の光の側の面のうち、明るい所だけを白へ寄せて光らせる。線と keep は変えない。
    返すのは (絵, 光らせた画素の数)"""
    from scipy import ndimage
    from atelier.ai import phase_tools as pt
    img = image.convert("RGB")
    a = np.asarray(img, np.float32)
    m = _subject(img, subject)
    t = _toward_light(m, light_or_assumed(lit))
    if t is None:
        return image, 0
    lum = pt.luminance(img)
    face = m & (t > 0.2) & (lum >= LINE_DARK)
    if keep is not None:
        face &= ~np.asarray(keep, bool)
    if face.sum() < 20:
        return image, 0
    edge = float(np.percentile(lum[face], 100 * (1 - HIGH_SHARE)))
    spot = face & (lum >= edge)
    spot = ndimage.binary_opening(spot) if spot.sum() > 200 else spot
    if not spot.any():
        return image, 0
    soft = np.clip(ndimage.gaussian_filter(spot.astype(np.float32), 0.8) * 1.5, 0, 1) * face
    out = a + (255.0 - a) * (HIGH_MIX * soft)[..., None]
    out = np.clip(np.round(out), 0, 255).astype(np.uint8)
    hit = int((np.abs(out.astype(np.int16) - a.astype(np.int16)).max(axis=2) >= 2).sum())
    return Image.fromarray(out), hit


def split(picture) -> dict:
    """色の絵を、塗り・影・明暗・ハイライトの積み重ねの 4 枚に分ける。返すのは {名前: 絵}。
    「塗り」は、影・明暗・ハイライトの画素を周りの明るさにそろえた固有色の絵。「影」は塗りに暗い所を戻した絵、
    「明暗」はさらに中くらいの明るさの流れを戻した絵、「ハイライト」は元の絵そのもの（重ねた見え方は元の絵と同じ）。
    紙と線（暗い画素）は「塗り」のまま変えない"""
    from scipy import ndimage
    img = picture.convert("RGB")
    a = np.asarray(img, np.float32)
    h, w = a.shape[:2]
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    k = max(2, min(w, h) // 20)
    corners = np.concatenate([a[:k, :k].reshape(-1, 3), a[:k, -k:].reshape(-1, 3),
                              a[-k:, :k].reshape(-1, 3), a[-k:, -k:].reshape(-1, 3)])
    paper = np.median(corners, axis=0)
    paint = (np.abs(a - paper).max(axis=2) > PAPER_NEAR) & (lum >= LINE_DARK)
    sigma = max(2.0, min(w, h) / 24.0)
    wsum = ndimage.gaussian_filter(paint.astype(np.float32), sigma)
    around = ndimage.gaussian_filter(lum * paint, sigma) / np.maximum(wsum, 1e-3)
    d = lum - around
    shade = paint & (d < -SPLIT_SHADE)
    high = paint & (d > SPLIT_SHADE)
    mid = paint & ~shade & ~high & (np.abs(d) > SPLIT_TONE)
    lit = shade | high | mid
    flat = a.copy()
    ratio = around / np.maximum(lum, 1.0)
    flat[lit] = np.clip(a[lit] * ratio[lit][:, None], 0, 255)
    flat = np.round(flat).astype(np.uint8)
    orig = np.asarray(img)
    shaded = flat.copy()
    shaded[shade] = orig[shade]
    toned = shaded.copy()
    toned[mid] = orig[mid]
    return {"塗り": Image.fromarray(flat), "影": Image.fromarray(shaded), "明暗": Image.fromarray(toned),
            "ハイライト": img.copy()}
