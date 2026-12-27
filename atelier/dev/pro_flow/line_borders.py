"""暗い筋の無い、ぼけた物の境（窓の光の縁、台、棚、離れた袖）の線を、両脇の色の違いから起こす。

値はどれも私の推測。
"""
from __future__ import annotations

import numpy as np

from atelier.dev.pro_flow.line_paths import (bow_of, bridge, chains, crests, headings, is_mouth, length_of, no_spurs, pair_up,
                                             reach_out, resample, ruled, smooth, spans, steady, tallest)

FLAT = 1.2            # 縁の無い所とみる、色の変わり方の上限（Lab／画素）
STEP_SOFT = 2.0       # 物の境を測るときのぼかし（元の絵の画素）
STEP_SEEN = (0.9, 2.0)   # 物の境とみる色の段の傾き（Lab／画素）。濃い方がどこかにあり、薄い方まで続く所
FOLD = 0.25           # 折り返している道とみる、弦からのふくらみ（長さの倍）
SHARP, FULL_STEP = 28.0, 35.0   # 物の縁とみる、すぐ脇の色の違いと、ぼやけた縁の両脇の色の違い（Lab）
BEATEN = 44.0         # 物の縁の途中の抜けを、つないでよい長さ（元の絵の画素）
STEP_CLEAR = 4.5      # もう線のある所とみる距離（元の絵の画素）


def at_size(picture):
    return picture.convert("RGB").resize((picture.width // 4, picture.height // 4), 4)   # 4 = BOX


def at_size_lab(picture):
    from skimage.color import rgb2lab
    return rgb2lab(np.asarray(at_size(picture))).astype(np.float32)


def skin_share(picture):
    """肌の画素の割合（元の絵の大きさ、0〜1）。肌に近い色の壁と床は、広く平らに続くので外す"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    from atelier.ai import subject_shape
    small = at_size(picture)
    return nd.gaussian_filter((subject_shape.skin(small) & ~broad_plain(rgb2lab(np.asarray(small)))).astype(np.float32), 1.0)


def broad_plain(lab, body=None):
    """壁・床・空のように、縁に仕切られずに広く続く所（真偽の配列、lab と同じ大きさ）。
    body（人物の体のある所）を渡すと、体に多く載る広い所（上着など）は除く"""
    from scipy import ndimage as nd
    steep = np.sqrt(sum(nd.gaussian_gradient_magnitude(lab[..., c], 1.0) ** 2 for c in range(3)))
    marks, n = nd.label(steep < FLAT)
    size = np.bincount(marks.ravel(), minlength=n + 1)
    big = size > 0.03 * marks.size
    frame = np.concatenate([marks[0], marks[-1], marks[:, 0], marks[:, -1]])
    big |= (np.bincount(frame, minlength=n + 1) > 0.02 * len(frame)) & (size > 0.002 * marks.size)
    big[0] = False
    if body is not None:
        big &= np.bincount(marks[body], minlength=n + 1) < 0.35 * size
    return nd.binary_dilation(big[marks], iterations=4)


def _step_lines(lab):
    """ぼけた色の段の、一番急な所をつないだ道（lab と同じ大きさの画素）"""
    from scipy import ndimage as nd
    from skimage.morphology import skeletonize
    tall, across = ([nd.gaussian_filter(lab[..., c], STEP_SOFT, order=o, mode="nearest") for c in range(3)] for o in ((1, 0), (0, 1)))
    yy, xx, xy = sum(v * v for v in tall), sum(v * v for v in across), sum(a * b for a, b in zip(tall, across))
    steep = np.sqrt((yy + xx) / 2 + np.hypot((xx - yy) / 2, xy))
    turn = 0.5 * np.arctan2(2 * xy, xx - yy)
    on, dy, dx = crests(steep, np.sin(turn), np.cos(turn), STEP_SEEN[0])
    marks, _n = nd.label(on, np.ones((3, 3), int))
    good = tallest(steep, marks) > STEP_SEEN[1]
    good[0] = False
    lines = [np.array([(y + dy[y, x] * on[y, x], x + dx[y, x] * on[y, x]) for y, x in c]) for c in chains(skeletonize(good[marks]))]
    lines = bridge(pair_up(no_spurs(lines, 5.0), 3.0), steep, 8.0, 0.5 * STEP_SEEN[0])
    return [smooth(q, 3.0) for q in lines if length_of(q) > 36]


def hue_turn(one, two):
    """2 つの色（a, b）の、濃さではなく色みの違い"""
    return np.abs(one[0] * two[1] - one[1] * two[0]) / np.maximum(np.maximum(np.hypot(*one), np.hypot(*two)), 1.0)


def _is_border(p, soft, wide, skin):
    """色の段の道 p が物の境か。同じ物の中の影と照りの境は、色みが変わらず、まっすぐでも長くもない。
    wide は壁や床のように広く続く所。どちらの脇もそうでなければ、服や足の中の影とみて、はっきり違う色だけを境とする。
    skin は肌の割合。両脇とも肌の長い段は、ももや腕の影"""
    from scipy import ndimage as nd
    size, bow = length_of(p), bow_of(p)
    inner = ((p > 6) & (p < np.array(wide.shape) - 7)).all(1)   # 絵の縁のきわは、外側の色を測れない
    p = p[inner] if inner.sum() > 20 else p
    head = headings(p)
    side = np.stack([-head[:, 1], head[:, 0]], 1)

    def at(a, r):
        return nd.map_coordinates(a, (p + r * side).T, order=1, mode="nearest")
    one, two = (np.array([np.median(at(c, r)) for c in soft]) for r in (6.0, -6.0))
    step, hue = abs(one[0] - two[0]), float(np.hypot(*(one[1:] - two[1:])))
    turned = float(hue_turn(one[1:], two[1:]))
    if max(np.median(at(wide, 6.0)), np.median(at(wide, -6.0))) < 0.5:
        limb = min(np.median(at(skin, 6.0)), np.median(at(skin, -6.0))) > 0.5
        if limb and not (bow < 0.012 * size and size > 0.3 * min(wide.shape)):   # まっすぐで長い段は、肌に近い色の柱と壁
            return turned > 8 and step + hue > 30
        return (turned > 8 and step + hue > 30) or (size > 0.17 * min(wide.shape) and bow < 0.08 * size and step + hue > 10)
    straight = bow < 0.012 * size
    if straight and ((size > 100 and step + hue > 9) or (size > 45 and turned > 6 and step + hue > 13)):
        return True
    return ((size > 45 and turned > 6 and step + hue > 20)
            or (turned > 4.5 and step > 20) or (size > 90 and bow < 0.08 * size and step + hue > 10))


def _is_outline(p, fine):
    """色の段の道 p が、まわりとはっきり違う物の縁か。白い鳥と緑の葉のように片方に色みが無くても、胴のように大きく曲がっていても、
    すぐ脇で色が大きく変わる所は物の縁。ぼやけた縁は、長くなだらかに続く所だけを物の縁とみる（ぼけた光の玉は丸い）。
    fine は `line_support.softened` の色"""
    from atelier.dev.pro_flow import line_support
    seen = line_support.across(p, fine, 8.0)
    far = float(np.linalg.norm(np.median(seen[:, :5].mean(1) - seen[:, -5:].mean(1), 0)))
    size = length_of(p)
    near = far * min(1.0, float(np.median(line_support.crisp(p, fine))))   # 両脇が同じ色の線の肩は、段ではない
    return near > SHARP or (far > FULL_STEP and size > 45 and bow_of(p) < 0.08 * size)


def _unfold(q):
    """折り返す道（台の手前と奥の縁など）を、折り返しで分けた道。まるごと測ると、曲がりすぎた線にみえて物の境から落ちる"""
    if len(q) < 60 or bow_of(q) < FOLD * length_of(q):
        return [q]
    way = q[-1] - q[0]
    size = float(np.hypot(*way))
    far = np.abs((q - q[0]) @ np.array([-way[1], way[0]])) / size if size > 4 else np.hypot(*(q - q[0]).T)
    k = int(far.argmax())
    return [*_unfold(q[:k + 1]), *_unfold(q[k:])] if 0 < k < len(q) - 1 else [q]


def with_borders(paths, picture, person=False, face=None):
    """ぼけた物の境（窓の光の縁、台、棚、離れた袖）に線を足す。暗い筋が無く、網の図にも薄くしか出ないので、
    筋と図だけで引くと、窓の上の辺や袖の外の輪郭が丸ごと抜けた。もう線のある所には足さない。picture は 4 倍に広げた絵"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    from atelier.dev.pro_flow import line_support
    lab = at_size_lab(picture)
    h, w = lab.shape[:2]
    if min(h, w) < 48:
        return paths
    soft = [nd.gaussian_filter(lab[..., c], STEP_SOFT) for c in range(3)]
    wide = broad_plain(lab).astype(np.float32) if person else np.ones((h, w), np.float32)   # 人物の無い絵は、物が大きく映るので見分けない
    skin = skin_share(picture) if person else np.zeros((h, w), np.float32)
    have = cKDTree((np.concatenate([p for p, _b in paths]) + 0.5) / 4 - 0.5) if paths else None
    added, outer, fine = [], [], line_support.softened(lab)   # 人物の外の輪郭は `figure_edge.with_rim` が引く
    for q in _step_lines(lab):
        clear = (q > 2).all(1) & (q < (h - 3, w - 3)).all(1)
        if have is not None:
            clear &= have.query(q)[0] > STEP_CLEAR
        for part in (part for s, e in spans(steady(clear, 2)) for part in _unfold(q[s:e]) if length_of(part) > 28):
            if not person and _is_outline(part, fine):
                outer.append(part)
            elif _is_border(part, soft, wide, skin):
                added.append(part)
    # 物の縁は、すぐ外のもっと急な縁（ぼけた光の玉など）に負けて途中が抜けるので、同じ色の変わり方が続く所をつなぐ
    added += bridge(outer, np.zeros((h, w), np.float32), BEATEN, 0.0, check=line_support.same_line(fine, 1))
    if not added:
        return paths
    usual = np.median(np.concatenate([b for _p, b in paths]), 0) if paths else np.array([0.6, 5.0])
    every = [(resample((q + 0.5) * 4 - 0.5), None) for q in added]
    every = [(p, np.tile(np.minimum(usual, (0.6, 6.0)), (len(p), 1))) for p, _b in every]
    points, bands = (np.concatenate([x[k] for x in (*paths, *every)]) for k in (0, 1))
    blank = np.zeros((h * 4, w * 4), np.float32)
    mouth = [is_mouth(p, face) for p, _b in paths]
    check = line_support.same_line(fine, 4)
    lines = reach_out(bridge([p for p, _b in (*[q for q, m in zip(paths, mouth) if not m], *every)], blank, 28.0, 0.0, check=check), blank.shape, 28.0, check)
    near = cKDTree(points)
    out = [q for q, m in zip(paths, mouth) if m]   # 鼻と口は、足した線とつながない
    for q in lines:
        p = ruled(resample(q), 2.0)
        out.append((p, bands[near.query(p)[1]]))
    return out


def like_face(lab, y, x, r):
    """(y, x) のまわり r の、頬から鼻の肌の色に近い画素。茶色や金色の髪は、色の範囲だけでは肌と見分けられない"""
    y, x, r = int(np.clip(y, 0, lab.shape[0] - 2)), int(np.clip(x, 0, lab.shape[1] - 2)), max(2, int(r))
    skin = np.median(lab[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].reshape(-1, 3), 0)
    return np.hypot(0.6 * (lab[..., 0] - skin[0]), np.hypot(lab[..., 1] - skin[1], lab[..., 2] - skin[2])) < 16
