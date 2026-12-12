"""線画・清書のレイヤーの絵を数で測る（tests/test_pro_line_layers.py が使う）。

- 切れ端: 線のかたまり（つながった墨の画素）のうち、長さ（細線化した画素の数）が短い辺の 2% より短い物の数
- 点: 墨の画素が 6 つ以下のかたまりの数（切れ端にも数える）
- 二重線: ストロークのうち、点の 6 割以上が別のストロークの 2 画素の内側を並んで走る物の数
- 輪郭から離れた線: 墨の画素のうち、元の絵の縁（色の縁）から短い辺の 2% より遠い物の割合
- なぞった割合: 線画の墨の画素のうち、清書の墨の 2 画素の内側にある物の割合
- 行き渡り: 線画の墨がある升目（8×8）のうち、清書の墨もある升目の割合
"""
import math

import numpy as np

INK = 200   # これより暗い画素を墨とみる（白い紙の上の線の絵）


def ink(img) -> np.ndarray:
    return np.asarray(img.convert("L")) < INK


def pieces(img) -> dict:
    from scipy import ndimage
    from skimage.morphology import skeletonize

    m = ink(img)
    u = min(m.shape)
    lab, n = ndimage.label(m, structure=np.ones((3, 3)))
    if not n:
        return {"pieces": 0, "fragments": 0, "dots": 0}
    area = np.bincount(lab.ravel())[1:]
    skel = skeletonize(m)
    length = np.bincount(lab[skel], minlength=n + 1)[1:]
    return {"pieces": int(n), "fragments": int(((length < 0.02 * u) | (area <= 6)).sum()), "dots": int((area <= 6).sum())}


def doubled(strokes, size, gap=2) -> int:
    w, h = size
    owner = np.full((h, w), -1, int)
    samples = []
    for k, s in enumerate(strokes or ()):
        pts = [(float(p[0]), float(p[1])) for p in s["points"]]
        own = []
        for a, b in zip(pts, pts[1:]):
            n = max(1, int(math.dist(a, b)))
            for t in range(n):
                x = min(w - 1, max(0, round(a[0] + (b[0] - a[0]) * t / n)))
                y = min(h - 1, max(0, round(a[1] + (b[1] - a[1]) * t / n)))
                owner[y, x] = k
                own.append((x, y))
        samples.append(own)
    count = 0
    for k, own in enumerate(samples):
        if len(own) < 4:
            continue
        near = 0
        for x, y in own:
            box = owner[max(0, y - gap):y + gap + 1, max(0, x - gap):x + gap + 1]
            near += bool(((box >= 0) & (box != k)).any())
        count += near / len(own) >= 0.6
    return int(count)


def off_contour(img, reference) -> float:
    from scipy.ndimage import distance_transform_edt
    from skimage.feature import canny

    m = ink(img)
    if not m.any():
        return 0.0
    ref = np.asarray(reference.convert("RGB").resize(img.size), np.float32) / 255.0
    edges = np.logical_or.reduce([canny(ref[..., c], sigma=1.5, low_threshold=0.03, high_threshold=0.08) for c in range(3)])
    far = distance_transform_edt(~edges) > 0.02 * min(m.shape)
    return float((far & m).sum() / m.sum())


def covered(inked_lines, clean) -> float:
    from scipy.ndimage import distance_transform_edt

    a, b = ink(inked_lines), ink(clean.resize(inked_lines.size))
    if not a.any():
        return 0.0
    near = distance_transform_edt(~b) <= 2
    return float((a & near).sum() / a.sum())


def spread(inked_lines, clean, cell=8) -> float:
    a, b = ink(inked_lines), ink(clean.resize(inked_lines.size))
    h, w = a.shape
    hh, ww = h // cell * cell, w // cell * cell

    def cells(m):
        return m[:hh, :ww].reshape(hh // cell, cell, ww // cell, cell).any(axis=(1, 3))
    ca, cb = cells(a), cells(b)
    return float((ca & cb).sum() / max(1, ca.sum()))
