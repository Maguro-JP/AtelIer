"""Pro の塗り以降で崩れた形を、元の絵（土台）の色で上から塗り重ねて直す計算。模型は呼ばない。

塗り以降の工程は元の絵の色を写すので、元の絵には無い形の崩れは、面をまとめる計算が細い所（指、目、口）を潰した物である。
前の工程の絵や線だけの絵へ戻すと、合っている所まで消える。模型で描き直すと別の形の手になる。どちらもせず、崩れた囲みの中の、
元の絵と色が違う所だけに、元の絵の色を細かい段に分けて置く。違う所だけに置くので、元の絵から遠ざかる画素は無い。
"""
from __future__ import annotations

STEP = 8     # 色を分ける段（RGB の 0〜255）。本物の上げた手で、くっついた指が離れて読める粗さ（完全に元の画素にはしない）
FAR = 8      # 囲みの中で塗り重ねる色の差（RGB のどれか）。これ以内の差は目で見分けにくいので、置き直さない（私の推測）
FAR_ALL = 24   # 囲めない崩れ（物・人数）のときに、絵の全体から塗り重ねる所を拾う差。面にまとめた陰の揺れは残す（私の推測）
# 元の絵と同じ絵とみる、囲みの中の違う画素（FAR より大きい差）の割合。本物の 1 回の絵の手で測った。指の間を潰した下塗りは
# 0.05〜0.09、指の形が元の絵と同じ影から後は 0.014 以下、塗り重ねた後は 0。その間に置き、潰れた手を「同じ」と読んで隠さない
SAME_SHARE = 0.02


def _pair(image, reference):
    import numpy as np
    from PIL import Image

    ref = reference.convert("RGB")
    if ref.size != image.size:
        ref = ref.resize(image.size, Image.Resampling.LANCZOS)
    return np.asarray(image.convert("RGB"), np.int16), np.asarray(ref, np.int16)


def _clip(box, size):
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    return max(0, x0), max(0, y0), min(size[0], x1), min(size[1], y1)


def same_place(image, reference, box) -> bool:
    """囲みの中が、元の絵とほぼ同じ画素か。同じ絵なら、手・足・顔の読みは元の絵の読みに合わせてよい"""
    import numpy as np

    x0, y0, x1, y1 = _clip(box, image.size)
    if x1 <= x0 or y1 <= y0:
        return False
    a, b = _pair(image, reference)
    d = np.abs(a[y0:y1, x0:x1] - b[y0:y1, x0:x1]).max(axis=2)
    return bool((d > FAR).mean() <= SAME_SHARE)


def repaint(image, reference, boxes=None, hold=None, ink=None):
    """囲み（boxes。None なら絵の全体）の中の、元の絵と色が違う所を、元の絵の色を細かく分けた色で塗り重ねる。
    hold（真偽の配列）の画素と、囲みの外は 1 画素も変えない。ink（清書の線の画素）は、元の絵の色が明るくても線の暗さを残す。
    返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image

    a, b = _pair(image, reference)
    area = np.zeros(a.shape[:2], bool)
    if boxes is None:
        area[:] = True
    for box in boxes or ():
        x0, y0, x1, y1 = _clip(box, image.size)
        area[y0:y1, x0:x1] = True
    if hold is not None:
        area &= ~hold
    area &= np.abs(a - b).max(axis=2) > (FAR_ALL if boxes is None else FAR)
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
