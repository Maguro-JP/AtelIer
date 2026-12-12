"""Pro の線画の線の元: 描き終わりの参照の絵（模型の絵）の輪郭と中の線を測り、1 本ずつなぞる道にする。

前の線画（figure_ink.paths の folds=False）は、アタリの近く（4〜5 画素）に 45% 以上乗る長い線だけを残した。
アタリは形の目安なので、顔・目・口・髪の束・服のしわ・指のような中の線はアタリの近くに無く、ほとんど捨てられた。
残った線も 480 画素に縮めた絵から測り、ならしと間引きを掛けてから元の大きさへ戻していたので、元の線から
数画素ずれた。参照の絵の線（正解）に対して、線画の線が重なる割合（再現率）は 0.44〜0.71 だった（tests/test_trace_lines.py）。

ここでは参照の絵を元の大きさのまま測る。線の元は、色の境目（各色のエッジ検出）と、周りより暗い細い線
（phase_tools.lines_from）を合わせ、小さな穴を埋めて細線化した物。
点・短い切れ端・縁の毛羽を落とし、残った線を画素の並びのまま 1 本ずつ道にする（ならしは 1 画素の段を消すだけ）。
ラフ画とアタリの線は参照の絵に無いので、線画に入らない。"""
from __future__ import annotations

import math

LIMIT = 1024          # 測る絵の長い辺の上限（これより大きい絵だけ縮める。縮めるとなぞる道が元の線からずれる）
EDGE_SIGMA = 1.4      # 色の境目を測るぼかしの幅（画素）。jpg のむらを境目にしない（私の推測）
EDGE_LOW, EDGE_HIGH = 0.07, 0.16   # 色の境目の強さ（0〜1 の色の差）。背景のなだらかな色の移りを境目にしない（私の推測）
DARK = 100            # 暗い線: lines_from の絵でこれより暗い画素を線とみる（私の推測）
HOLE = 10             # 線に囲まれたこれ以下の画素の穴は埋める（境目と暗い線が 1〜2 画素ずれて並んだ所の小さな輪を 1 本にする）
MIN_PIECE = 0.025     # つながった線の長さがこの割合（短い辺）より短い物は点・切れ端として描かない
SPUR = 0.012          # 分かれ目から出るこれより短い枝は縁の毛羽として払う
MIN_CHAIN = 7         # 分かれ目どうしを結ぶこれより短い線（画素）は、隣の線と重なるだけなので描かない
STUB = 0.035         # 片方の端が浮いた（どこにもつながらない）これより短い線（割合、短い辺）は、線から生えた切れ端なので描かない
SMOOTH = 1            # 画素の並びをならす幅（画素）。1 画素の段を消すだけで、形の曲がりは変えない
MAJOR = 0.075         # この割合より長い線を主の線（濃い線）にする。ほかは形の補足
DOUBLE = 3            # 長い線のこの画素の内を並んで走る短い線は、同じ線の 2 本目として描かない（境目と暗い線が並んだ所）
DOUBLE_SHARE = 0.5    # 短い線の点のこの割合より多くが長い線の近くなら 2 本目とみる
TOLERANCE = 2         # 測るときの許し（画素）。なぞった道が元の線からこの内にあれば重なったとみる


def _work(reference):
    from PIL import Image

    w, h = reference.size
    scale = min(1.0, LIMIT / max(w, h))
    if scale >= 1.0:
        return reference.convert("RGB"), 1.0
    size = (max(2, round(w * scale)), max(2, round(h * scale)))
    return reference.convert("RGB").resize(size, Image.Resampling.LANCZOS), scale


def source(reference):
    """参照の絵の線（正解）: 色の境目と暗い線を合わせて細線化し、点・切れ端・毛羽を落とした 1 画素の線（bool の配列、測った大きさ）"""
    import numpy as np
    from scipy import ndimage
    from skimage.feature import canny
    from skimage.morphology import skeletonize

    from atelier.ai import figure_ink
    from atelier.ai import phase_tools as pt

    rgb, _ = _work(reference)
    a = np.asarray(rgb, np.float32) / 255.0
    edges = np.logical_or.reduce([
        canny(a[..., c], sigma=EDGE_SIGMA, low_threshold=EDGE_LOW, high_threshold=EDGE_HIGH) for c in range(3)])
    dark = np.asarray(pt.lines_from(rgb).convert("L")) < DARK
    # 太らせてから細線化すると、近くを並ぶ線どうしが梯子と網になり、目と口が塊に潰れた。太らせず、小さな穴だけを埋める
    lines = edges | dark
    holes, _ = ndimage.label(ndimage.binary_fill_holes(lines) & ~lines)
    small = np.bincount(holes.ravel()) <= HOLE   # scikit-image の版で remove_small_holes の引数が変わったので自分で数える
    small[0] = False
    lines |= small[holes]
    skeleton = skeletonize(lines)
    u = min(skeleton.shape)
    skeleton = figure_ink._prune_spurs(skeleton, SPUR * u)
    label, n = ndimage.label(skeleton, structure=np.ones((3, 3), bool))
    if not n:
        return skeleton
    size = np.bincount(label.ravel())
    size[0] = 0
    return np.isin(label, np.flatnonzero(size >= MIN_PIECE * u))


def paths(reference):
    """参照の絵の線を 1 本ずつなぞる道（元の大きさの (x, y) の点の列）と、主の線の数。主の線（長い線）を先に並べる"""
    from atelier.ai import figure_ink
    from atelier.ai import stroke_shapes as sh

    skeleton = source(reference)
    if not skeleton.any():
        return [], 0
    w, h = reference.size
    sh_, sw = skeleton.shape
    u = min(sw, sh_)
    sx, sy = (w - 1) / max(1, sw - 1), (h - 1) / max(1, sh_ - 1)
    found = []
    for pixels in figure_ink._chains(skeleton):
        if len(pixels) < 2:
            continue
        length = sum(math.dist(a, b) for a, b in zip(pixels, pixels[1:]))
        ends = [len(_around(skeleton, p)) for p in (pixels[0], pixels[-1])]
        if length < MIN_CHAIN and min(ends) >= 3:
            continue   # 分かれ目どうしの短いつなぎ（隣の線と重なる 2 本目になる）
        if length < STUB * u and min(ends) <= 1:
            continue   # 線から生えた短い切れ端（清書も残さないので、線画にだけ浮く）
        smooth = figure_ink._smooth(pixels, SMOOTH)
        points = sh.rdp([(float(x * sx), float(y * sy)) for y, x in smooth], 0.5)
        if len(set(points)) < 2:
            continue
        found.append((length >= MAJOR * u, length, points))
    found = _drop_doubles(found, (w, h))
    found.sort(key=lambda item: (not item[0], -item[1], item[2][0][1], item[2][0][0]))
    return [p for _, _, p in found], sum(major for major, _, _ in found)


def _drop_doubles(found, size):
    """長い線から順に置き、点の半分より多くが置いた線の DOUBLE 画素の内を走る線は捨てる（同じ線を 2 本で引かない）"""
    import numpy as np

    from atelier.ai import stroke_shapes as sh

    w, h = size
    near = np.zeros((h, w), bool)   # 置いた線から DOUBLE 画素の内（線を置くたびに円を押して広げる。絵全体を測り直さない）
    disk = [(dy, dx) for dy in range(-DOUBLE, DOUBLE + 1) for dx in range(-DOUBLE, DOUBLE + 1) if dy * dy + dx * dx <= DOUBLE * DOUBLE]
    kept = []
    for item in sorted(found, key=lambda item: -item[1]):
        p = np.rint(sh.densify(item[2], 1.0) + [item[2][-1]]).astype(int)
        xs, ys = p[:, 0].clip(0, w - 1), p[:, 1].clip(0, h - 1)
        if kept and float(near[ys, xs].mean()) > DOUBLE_SHARE:
            continue
        kept.append(item)
        for dy, dx in disk:
            near[(ys + dy).clip(0, h - 1), (xs + dx).clip(0, w - 1)] = True
    return kept


def _around(mask, point):
    y, x = point
    h, w = mask.shape
    return {(y + dy, x + dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1)
            if (dy or dx) and 0 <= y + dy < h and 0 <= x + dx < w and mask[y + dy, x + dx]}


def agreement(line_art, reference) -> dict:
    """線画の線が参照の絵の線（正解）にどれだけ重なるか。
    recall は正解の線のうち線画の線から TOLERANCE 画素の内にある割合、precision は線画の線（細線化）のうち
    正解の線から TOLERANCE 画素の内にある割合"""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt
    from skimage.morphology import skeletonize

    truth = source(reference)
    size = (truth.shape[1], truth.shape[0])
    ink = np.asarray(line_art.convert("L").resize(size, Image.Resampling.BOX)) < 200
    drawn = skeletonize(ink)
    if not truth.any() or not drawn.any():
        return {"recall": 0.0, "precision": 0.0, "truth": int(truth.sum()), "drawn": int(drawn.sum())}
    near_ink = distance_transform_edt(~ink) <= TOLERANCE
    near_truth = distance_transform_edt(~truth) <= TOLERANCE
    return {"recall": round(float((truth & near_ink).sum() / truth.sum()), 3),
            "precision": round(float((drawn & near_truth).sum() / drawn.sum()), 3),
            "truth": int(truth.sum()), "drawn": int(drawn.sum())}
