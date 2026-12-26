"""Pro の塗り以降で崩れた形を、元の絵（土台）の色で上から塗り重ねて直す計算。模型は呼ばない。

塗り以降の工程は元の絵の色を写すので、元の絵には無い形の崩れは、面をまとめる計算が細い所（指、目、口）を潰した物である。
前の工程の絵や線だけの絵へ戻すと、合っている所まで消える。模型で描き直すと別の形の手になる。どちらもせず、崩れた囲みの中の、
元の絵と色が違う所だけに、元の絵の色を細かい段に分けて置く。違う所だけに置くので、元の絵から遠ざかる画素は無い。
"""
from __future__ import annotations

STEP = 8     # 色を分ける段（RGB の 0〜255）。本物の上げた手で、くっついた指が離れて読める粗さ（完全に元の画素にはしない）
FAR = 8      # 囲みの中で塗り重ねる色の差（RGB のどれか）。これ以内の差は目で見分けにくいので、置き直さない（私の推測）
FAR_ALL = 24   # 囲めない崩れ（物・人数）のときに、絵の全体から塗り重ねる所を拾う差。面にまとめた陰の揺れは残す（私の推測）
FAR_LOST = 60   # 囲みの外で、形が消えたとみる差。5 枚の普通の下塗りで、これより違う所は細い縁がほとんどだった（消した目は 90 より違う）
CORE = 4     # 形が消えたとみる固まりの芯（縁を 1 画素ずつ削って残る画素の数）。面をまとめた縁の細い違いは芯が残らず、
#              消えた指 1 本は 142、消えた目は 148 残った。小さすぎて拾っても、元の絵の色に近づくだけで絵は悪くならない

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


def lost_places(image, reference, parts=(), skip=None, everywhere=True):
    """工程の計算で形が消えた所（真偽の配列）。無ければ None。検品の読みを使わず、元の絵との色の差の固まりだけで決める。
    指が 1 本消えた手や、顔を見つけられない絵の消えた目は、検品が崩れと読まないことがある。
    parts（元の絵の手・足・顔の囲み）の中は小さい差から、外ははっきりした差だけを拾う（everywhere が偽なら、外は見ない）。skip の画素は数えない"""
    import numpy as np
    from scipy import ndimage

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
    labels, count = ndimage.label(strong)
    if not count:
        return None
    cores = np.bincount(labels[ndimage.binary_erosion(strong)], minlength=count + 1)
    cores[0] = 0
    lost = (cores >= CORE)[labels]
    if not lost.any():
        return None
    return ndimage.binary_dilation(lost, iterations=3) & (d > FAR)   # 縁のにじんだ画素も一緒に塗る


def repaint(image, reference, boxes=None, hold=None, ink=None, area=None):
    """囲み（boxes。None なら絵の全体）か、area（真偽の配列）の中の、元の絵と色が違う所を、元の絵の色を細かく分けた色で塗り重ねる。
    hold（真偽の配列）の画素と、囲みの外は 1 画素も変えない。ink（清書の線の画素）は、元の絵の色が明るくても線の暗さを残す。
    返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image

    a, b = _pair(image, reference)
    far = FAR if area is not None or boxes is not None else FAR_ALL
    if area is None:
        area = np.zeros(a.shape[:2], bool)
        if boxes is None:
            area[:] = True
        for box in boxes or ():
            x0, y0, x1, y1 = _clip(box, image.size)
            area[y0:y1, x0:x1] = True
    if hold is not None:
        area = area & ~hold
    area = area & (np.abs(a - b).max(axis=2) > far)
    if not area.any():
        return image, 0
    want = b[area]
    keys = (want // STEP) @ np.array([1024, 32, 1])
    _names, of, count = np.unique(keys, return_inverse=True, return_counts=True)
    paint = np.stack([np.rint(np.bincount(of, want[:, c]) / count)[of] for c in range(3)], axis=1).astype(np.int16)
    if ink is not None:
        line = ink[area]
        paint[line] = np.minimum(paint[line], a[area][line])
    out = a.copy()
    out[area] = paint
    px = int((out != a).any(axis=2).sum())
    return (Image.fromarray(out.astype(np.uint8), "RGB"), px) if px else (image, 0)
