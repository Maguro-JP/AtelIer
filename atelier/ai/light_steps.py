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
BAND_REACH = 3        # split: 境目の画素の色を探す近さ（画素。境目のぼけの幅より少し広く。私の推測）
CHROMA_STEP = 0.06    # split: 隣の画素と色味（r, g, b の割合）がこれより違えば色の境目（私の推測）
BAND_WIDTH = 2        # split: 紙と線の芯の際から、境目のぼけとみる幅（画素。私の推測）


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
    紙と線（暗い画素）は「塗り」のまま変えない。

    周りの明るさは、色の境目（色味の段差と、紙・線の際）で区切った面ごとに測る。前は境目をまたいで絵全体をぼかして
    測ったので、隣り合う色（髪と肌、服と服）の明るさが混ざり、境目に沿って明るい帯・暗い帯が残った（塗りの段で
    塗り残しや線のように見え、ハイライトの段まで消えなかった）。境目の画素（色の段差の中間の画素）は、線の芯を越えない
    近くの面か紙の色のうち元の色に近い色で塗り、線の際と隣の色の際まで塗りを届かせる（人が塗りを線の下まで少し重ねるのと同じ）。境目の画素の
    元の色は、暗ければ影、そうでなければハイライトの段で戻す"""
    img = picture.convert("RGB")
    a = np.asarray(img, np.float32)
    h, w = a.shape[:2]
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    k = max(2, min(w, h) // 20)
    corners = np.concatenate([a[:k, :k].reshape(-1, 3), a[:k, -k:].reshape(-1, 3),
                              a[-k:, :k].reshape(-1, 3), a[-k:, -k:].reshape(-1, 3)])
    paper = np.median(corners, axis=0)
    paint = (np.abs(a - paper).max(axis=2) > PAPER_NEAR) & (lum >= LINE_DARK)
    edge = _color_edges(a, paint)
    face = paint & ~edge
    sigma = max(2.0, min(w, h) / 24.0)
    around = _around_by_face(lum, face, sigma)
    d = lum - around
    shade = face & (d < -SPLIT_SHADE)
    high = face & (d > SPLIT_SHADE)
    mid = face & ~shade & ~high & (np.abs(d) > SPLIT_TONE)
    lit = shade | high | mid
    flat = a.copy()
    ratio = around / np.maximum(lum, 1.0)
    flat[lit] = np.clip(a[lit] * ratio[lit][:, None], 0, 255)
    flat = np.round(flat).astype(np.uint8)
    orig = np.asarray(img)
    # 境目の画素は、近く（BAND_REACH 画素の内）の面か紙のうち、元の色に一番近い塗りの色にする。一番近い画素の色に
    # するだけでは、色の段差の中間の画素が反対側の面や紙の色になり、境目に細い塗り残しの線が出た。
    # 線の芯（暗い画素）は線のまま
    band = edge & paint
    if band.any() and face.any():
        flat[band] = _band_colors(a, flat, band, face | (~paint & (lum >= LINE_DARK) & ~edge), face,
                                  lum < LINE_DARK)
    dark = band & (lum < flat.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32))
    shaded = flat.copy()
    shaded[shade | dark] = orig[shade | dark]
    toned = shaded.copy()
    toned[mid] = orig[mid]
    return {"塗り": Image.fromarray(flat), "影": Image.fromarray(shaded), "明暗": Image.fromarray(toned),
            "ハイライト": img.copy()}


def _band_colors(a: np.ndarray, flat: np.ndarray, band: np.ndarray, settled: np.ndarray,
                 face: np.ndarray, core: np.ndarray) -> np.ndarray:
    """band の各画素に置く色。BAND_REACH 画素の内の settled（面と紙）の塗りの色のうち、元の色（a）に一番近い色。
    線の芯（core）を越えた向こうの色は選ばない（線の内側のぼけの画素が、線の外の紙の色になると、線と塗りの間に
    細い塗り残しが出た）。内に無ければ一番近い面の色"""
    from scipy import ndimage
    ys, xs = np.nonzero(band)
    h, w = band.shape
    src = a[ys, xs]
    best = np.full(len(ys), np.inf, np.float32)
    got = np.zeros((len(ys), 3), np.uint8)
    for dy in range(-BAND_REACH, BAND_REACH + 1):
        for dx in range(-BAND_REACH, BAND_REACH + 1):
            yy, xx = ys + dy, xs + dx
            ok = (yy >= 0) & (yy < h) & (xx >= 0) & (xx < w)
            ok[ok] = settled[yy[ok], xx[ok]]
            for f in (1 / 3, 2 / 3):   # 間に線の芯があれば、向こう側の色
                my, mx = ys + round(dy * f), xs + round(dx * f)
                inside = ok & (my >= 0) & (my < h) & (mx >= 0) & (mx < w)
                ok[inside] &= ~core[my[inside], mx[inside]]
            if not ok.any():
                continue
            cand = flat[yy[ok], xx[ok]]
            # 色の差を先に、同じくらいなら近い方（距離を小さく足す）
            cost = np.abs(cand.astype(np.float32) - src[ok]).max(axis=1) + 0.5 * np.hypot(dy, dx)
            take = cost < best[ok]
            idx = np.nonzero(ok)[0][take]
            best[idx] = cost[take]
            got[idx] = cand[take]
    left = ~np.isfinite(best)
    if left.any():
        _, (iy, ix) = ndimage.distance_transform_edt(~face, return_indices=True)
        got[left] = flat[iy[ys[left], xs[left]], ix[ys[left], xs[left]]]
    return got


def _color_edges(a: np.ndarray, paint: np.ndarray) -> np.ndarray:
    """色の境目の画素。上下左右の隣と色味（明るさを除いた色の割合）が CHROMA_STEP より違う画素と、紙・線の芯に接する
    画素の、BAND_WIDTH 画素の周り（境目のぼけの幅）。明るさだけが変わる所（同じ色の影の段差、なだらかな明暗）は
    境目にしない（境目にすると、影が面として固有色に残り、影の段に分けられなかった）"""
    from scipy import ndimage
    chroma = a / np.maximum(a.sum(axis=2, keepdims=True), 1.0)
    step = np.zeros(a.shape[:2], bool)
    dx = np.abs(chroma[:, 1:] - chroma[:, :-1]).max(axis=2) > CHROMA_STEP
    dy = np.abs(chroma[1:] - chroma[:-1]).max(axis=2) > CHROMA_STEP
    step[:, 1:] |= dx
    step[:, :-1] |= dx
    step[1:] |= dy
    step[:-1] |= dy
    step = ndimage.binary_dilation(step, iterations=1) | ndimage.binary_dilation(~paint, iterations=BAND_WIDTH)
    return step & paint


def _around_by_face(lum: np.ndarray, face: np.ndarray, sigma: float) -> np.ndarray:
    """面（境目で区切ったつながり）ごとに、その面の中だけで測った周りの明るさ。面の外の画素は混ぜない"""
    from scipy import ndimage
    around = lum.copy()
    lab, n = ndimage.label(face)
    if not n:
        return around
    reach = int(np.ceil(4 * sigma))
    for k, box in enumerate(ndimage.find_objects(lab), 1):
        if box is None:
            continue
        ys, xs = box
        y0, y1 = max(0, ys.start - reach), min(lum.shape[0], ys.stop + reach)
        x0, x1 = max(0, xs.start - reach), min(lum.shape[1], xs.stop + reach)
        m = lab[y0:y1, x0:x1] == k
        if m.sum() < 30:
            around[y0:y1, x0:x1][m] = float(lum[y0:y1, x0:x1][m].mean())
            continue
        wsum = ndimage.gaussian_filter(m.astype(np.float32), sigma)
        got = ndimage.gaussian_filter(lum[y0:y1, x0:x1] * m, sigma) / np.maximum(wsum, 1e-3)
        around[y0:y1, x0:x1][m] = got[m]
    return around
