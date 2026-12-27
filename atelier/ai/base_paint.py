"""Pro の塗り以降で崩れた形を、元の絵（土台）の色で上から塗り重ねて直す計算。模型は呼ばない。

塗り以降の工程は元の絵の色を写すので、元の絵には無い形の崩れは、面をまとめる計算が細い所（指、目、口、小物）を潰した物である。
前の工程の絵や線だけの絵へ戻すと、合っている所まで消える。模型で描き直すと別の形の手になる。どちらもせず、崩れた囲みの中の、
元の絵と色が違う所だけに、元の絵の色を細かい段に分けて置く。違う所だけに置くので、元の絵から遠ざかる画素は無い。
"""
from __future__ import annotations

STEP = 8     # 色を分ける段（RGB の 0〜255）。本物の上げた手で、くっついた指が離れて読める粗さ（完全に元の画素にはしない）
FAR = 8      # 囲みの中で塗り重ねる色の差（RGB のどれか）。これ以内の差は目で見分けにくいので、置き直さない（私の推測）
FAR_ALL = 24   # 囲めない崩れ（物・人数）のときに、絵の全体から塗り重ねる所を拾う差。面にまとめた陰の揺れは残す（私の推測）
FAR_LOST = 60   # 囲みの外で、形が消えたとみる差。5 枚の普通の下塗りで、これより違う所は細い縁がほとんどだった（消した目は 90 より違う）
NEAR = 1     # 明暗から後で、置いた色の周りの、元の絵と違うとみる差。明暗を終えた面は元の絵との差が 1 までなので、壊れていない面へは広がらない
CORE = 4     # 形が消えたとみる固まりの芯（縁を 1 画素ずつ削って残る画素の数）。面をまとめた縁の細い違いは芯が残らず、
#              消えた指 1 本は 142、消えた目は 148 残った。小さすぎて拾っても、元の絵の色に近づくだけで絵は悪くならない
EDGE = 8     # 線・縁とみる明るさの勾配（Sobel を 8 で割った物。私の推測）
EDGE_KEPT = 0.5   # 筆のあとに残った勾配が、前のこの割合に満たなければ線・縁が消えたとみる。画風の筆は濃さの半分しか置かないので線は透けて残る
LOST_LINE = 8     # 消えた線の画素がこれだけ固まっていれば、形が潰れたとみる。4 枚の絵に油彩・水彩・ガッシュ・セルの筆を全部掛けて、固まりは最大 2 画素だった


def _pair(image, reference):
    import numpy as np
    from PIL import Image

    ref = reference.convert("RGB")
    if ref.size != image.size:
        ref = ref.resize(image.size, Image.Resampling.LANCZOS)
    return np.asarray(image.convert("RGB"), np.int16), np.asarray(ref, np.int16)


def _away(image, reference):
    """画素ごとの、元の絵との色の差（RGB のうち一番大きい差）"""
    import numpy as np

    a, b = _pair(image, reference)
    return np.abs(a - b).max(axis=2)


def differs(image, reference):
    """元の絵の色と、目で見分けられるほど違う画素（真偽の配列）"""
    return _away(image, reference) > FAR


def _clip(box, size):
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    return max(0, x0), max(0, y0), min(size[0], x1), min(size[1], y1)


def same_place(image, reference, box) -> bool:
    """囲みの中の全部の画素が、元の絵と同じ（差が FAR 以内）か。同じ絵なら、手・足・顔の読みは元の絵の読みに合わせてよい。
    違う画素の割合では許さない。指 1 本は囲みの 1% ほどしかなく、割合で許すと、消えた指を「元の絵と同じ」と読んで隠した（B-833）"""
    x0, y0, x1, y1 = _clip(box, image.size)
    if x1 <= x0 or y1 <= y0:
        return False
    return not (_away(image, reference)[y0:y1, x0:x1] > FAR).any()


def _solid(strong):
    """真の画素の固まりのうち、芯（CORE）のある物だけ。1 つも無ければ None"""
    import numpy as np
    from scipy import ndimage

    labels, count = ndimage.label(strong)
    if not count:
        return None
    cores = np.bincount(labels[ndimage.binary_erosion(strong)], minlength=count + 1)
    cores[0] = 0
    solid = (cores >= CORE)[labels]
    return solid if solid.any() else None


def _with_edge(places, d):
    """縁のにじんだ画素も一緒に塗る"""
    from scipy import ndimage

    return None if places is None else ndimage.binary_dilation(places, iterations=3) & (d > FAR)


def lost_places(image, reference, parts=(), skip=None, everywhere=True):
    """工程の計算で形が消えた所（真偽の配列）。無ければ None。検品の読みを使わず、元の絵との色の差の固まりだけで決める。
    指が 1 本消えた手や、顔を見つけられない絵の消えた目は、検品が崩れと読まないことがある。
    parts（元の絵の手・足・顔の囲み）の中は小さい差から、外ははっきりした差だけを拾う（everywhere が偽なら、外は見ない）。skip の画素は数えない"""
    import numpy as np

    d = _away(image, reference)
    if skip is not None:
        d = np.where(skip, 0, d)
    inside = np.zeros(d.shape, bool)
    for box in parts:
        x0, y0, x1, y1 = _clip(box, image.size)
        inside[y0:y1, x0:x1] = True
    strong = inside & (d > FAR_ALL)
    if everywhere:
        strong |= d > FAR_LOST
    return _with_edge(_solid(strong), d)


def pushed_away(before, image, reference):
    """元の絵へ寄せるだけの計算（影・明暗・ハイライト）が、入り口の絵 before より元の絵から遠ざけた所（真偽の配列）。無ければ None。
    寄せる計算で遠ざかった画素は、囲みの有無や検品の読みに関わらず壊れた所である（B-836）。7 枚の普通の絵では 1 画素も無かった"""
    d = _away(image, reference)
    return _with_edge(_solid(d - _away(before, reference) > FAR), d)


def _slope(image):
    import numpy as np
    from scipy import ndimage

    lum = np.asarray(image.convert("RGB"), np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    return np.hypot(ndimage.sobel(lum, 0), ndimage.sobel(lum, 1)) / 8.0


def touched(before, image):
    """計算が変えた画素（真偽の配列）"""
    return _away(image, before) > 0


def crushed(before, image, reference):
    """元の絵に無い色を置く計算（画風の筆、網点）が、元の絵にある線と縁を消した所（真偽の配列）。無ければ None。
    元の絵との色の差では、良い筆と潰れた形を分けられない。良い筆は下の線を透かして残し、潰す計算は線ごと消すので、線と縁が残ったかで見分ける。
    返すのは、消えた線とつながる、その計算が変えた所だけ。離れた所の筆は含めない"""
    import numpy as np
    from scipy import ndimage

    had, ref = _slope(before), reference if reference.size == image.size else reference.convert("RGB").resize(image.size)
    gone = (had > EDGE) & (ndimage.maximum_filter(_slope(ref), 3) > EDGE) & (ndimage.maximum_filter(_slope(image), 3) < had * EDGE_KEPT)
    labels, count = ndimage.label(ndimage.binary_dilation(gone, iterations=2))
    if not count:
        return None
    size = np.bincount(labels[gone], minlength=count + 1)
    size[0] = 0
    gone = gone & (size >= LOST_LINE)[labels] & touched(before, image)
    if not gone.any():
        return None
    return ndimage.binary_propagation(gone, structure=np.ones((3, 3), bool), mask=touched(before, image))


def repaint(image, reference, boxes=None, hold=None, ink=None, area=None, fine=False, within=None):
    """囲み（boxes。None なら絵の全体）か、area（真偽の配列）の中の、元の絵と色が違う所を、元の絵の色を細かく分けた色で塗り重ねる。
    hold（真偽の配列）の画素と、囲みの外は 1 画素も変えない。ink（清書の線の画素）は、元の絵の色が明るくても線の暗さを残す。
    fine（明暗から後）なら、色を段に分けずに置き、違う所の続きも差が無くなる所まで塗る。後の工程は小さい差をならさないので、
    段と、塗った所の縁の差が、等高線のような縞になって仕上がりまで残った（B-835）。
    within（真偽の配列）は、続きを塗ってよい所の限り（仕上げでは、潰した計算が変えた所。前の段の良い筆へ続きを広げない）。返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage

    a, b = _pair(image, reference)
    far = FAR if area is not None or boxes is not None else FAR_ALL
    if area is None:
        area = np.zeros(a.shape[:2], bool)
        if boxes is None:
            area[:] = True
        for box in boxes or ():
            x0, y0, x1, y1 = _clip(box, image.size)
            area[y0:y1, x0:x1] = True
    within = area if boxes is not None else np.ones(area.shape, bool) if within is None else within | area
    if hold is not None:
        area, within = area & ~hold, within & ~hold
    d = np.abs(a - b).max(axis=2)
    area = area & (d > far)
    if not area.any():
        return image, 0
    if fine:
        area = ndimage.binary_propagation(area, mask=within & (d > NEAR))
    paint = b[area]
    if not fine:
        keys = (paint // STEP) @ np.array([1024, 32, 1])
        _names, of, count = np.unique(keys, return_inverse=True, return_counts=True)
        paint = np.stack([np.rint(np.bincount(of, paint[:, c]) / count)[of] for c in range(3)], axis=1).astype(np.int16)
    if ink is not None:
        line = ink[area]
        paint[line] = np.minimum(paint[line], a[area][line])
    out = a.copy()
    out[area] = paint
    px = int((out != a).any(axis=2).sum())
    return (Image.fromarray(out.astype(np.uint8), "RGB"), px) if px else (image, 0)
