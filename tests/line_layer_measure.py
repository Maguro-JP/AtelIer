"""線画・清書のレイヤーの絵を数で測る（tests/test_pro_line_layers.py が使う）。

- 切れ端: 線のかたまり（つながった墨の画素）のうち、長さ（細線化した画素の数）が短い辺の 2% より短い物の数
- 点: 墨の画素が 6 つ以下のかたまりの数（切れ端にも数える）
- 二重線: ストロークのうち、長さの 6 割以上が、別の 1 本のストロークの 2 画素（と丸めの 1 画素）の内側を同じ向きに並んで走る物の数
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
    """二重線の数: 6 割より多くが、ほかの同じ 1 本の線の gap 画素（と丸めの 1 画素）の内を、同じ向きに並んで走る線。
    近くにほかの線があるだけでは数えない（小さい絵では、あごの輪郭に髪・首・襟の線が次々に触れ、指の間も 2 画素しか無く、
    元の絵にある別々の線が二重線に数えられた）。二重線を消す所を外した絵では、全身の絵で 9 本、狐の絵で 50 本を数える"""
    from scipy.spatial import cKDTree

    dense = []
    for s in strokes or ():
        pts = np.asarray([p[:2] for p in s["points"]], float)
        at = np.concatenate([[0.0], np.hypot(*np.diff(pts, axis=0).T).cumsum()]) if len(pts) > 1 else np.zeros(len(pts))
        if not len(at) or at[-1] < 4:
            dense.append(None)
            continue
        u = np.arange(0.0, at[-1], 1.0)
        q = np.stack([np.interp(u, at, pts[:, k]) for k in (0, 1)], 1)
        # 向きは前後 3 画素の幅で読む（1 画素の段の向きを読まない）
        t = q[np.minimum(np.arange(len(q)) + 3, len(q) - 1)] - q[np.maximum(np.arange(len(q)) - 3, 0)]
        dense.append((q, t / np.maximum(np.hypot(*t.T), 1e-9)[:, None]))
    trees = [None if d is None else cKDTree(d[0]) for d in dense]
    count = 0
    for k, own in enumerate(dense):
        if own is None:
            continue
        for j, tree in enumerate(trees):
            # 短い方を数える。長い線は、脇の短い 2 本目の分だけでは 6 割に届かない
            if j == k or tree is None or (len(dense[j][0]), -j) < (len(own[0]), -k):
                continue
            far, at = tree.query(own[0], distance_upper_bound=gap + 1)   # 1 は画素の丸めの分
            hit = np.isfinite(far)
            beside = np.zeros(len(far), bool)
            beside[hit] = np.abs((own[1][hit] * dense[j][1][at[hit]]).sum(1)) >= 0.9
            if beside.mean() >= 0.6:
                count += 1
                break
    return count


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
