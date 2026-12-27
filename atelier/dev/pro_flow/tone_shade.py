"""線で囲まれた面と影のまとまりごとに、貼るトーンの濃さを決める計算。画面も絵の模型も使わない。

漫画のトーンは、面ごとに 1 枚を選んで貼る。画素の明るさをそのまま点の大きさにすると、縁のにじみと粒まで点になり、写真の網点に見える。
ここでは明るさを段（紙の白・薄い・中・濃い・ベタ）に分け、線で囲まれた面の中の影のまとまりごとに 1 つの段にそろえる。
段の境に元の絵の縁が無い広い所（空、壁の光）だけは、点の大きさをなめらかに変えるグラデーションのトーンにする。

線は清書のレイヤーの物だけを使い、明るさは塗り終わりの絵から読む。値はどれも私の推測で、人物・動物・室内・車の絵で見て決めた。
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

W8 = np.array([0.299, 0.587, 0.114], np.float32)
DENSE = (0.0, 0.15, 0.35, 0.55, 1.0)       # 段ごとの、点が紙を覆う割合（紙の白・薄い・中・濃い・ベタ）
CUTS = (0.70, 0.52, 0.34, 0.15)            # 段の境の明るさ（0〜1。_even_light でそろえた値）
SPREAD = 0.5       # 絵の明るさの幅を、紙の白から黒までへ広げる割合（暗い室内が全部ベタにならず、明るい絵が全部白にならない）
SMALL = 1 / 2500   # これより狭いまとまりは、周りの段に入れる（絵の広さの割合）
TINY = 40          # 線で囲まれた、これより狭い面には貼らない（画素。点が 1 つも入らない）
WHOLE = 0.85       # 面のこの割合が同じ段なら、面の全部をその段にする
THIN = 6.0         # 線からこれより離れた画素の無い所は、細い面とみる（画素）
BUNDLE = 4.0       # 細い面の並びの明るさをならす広さ（画素）
BUNDLE_AREA = 90   # 細い面の並びとみる広さの下限（画素）
SOFT = 1.6         # 段の境の明るさの傾き（1 画素あたり。0〜255）がこれより緩ければ、縁の無い所とみる
FADE_AREA = 1 / 60 # グラデーションのトーンにする広さの下限（絵の広さの割合）
FADE_MOST = 0.62   # グラデーションの一番濃い所（ベタにしない）
FADE_LEAST = 0.05  # グラデーションで、これより薄い所は紙のまま（消えかけた点を残さない）


def _even_light(light):
    """明るさ（0〜255）を、絵の幅に合わせて 0〜1 にそろえた値"""
    lo, hi = np.percentile(light, (3, 97))
    wide = np.clip((light - lo) / max(hi - lo, 60.0), 0, 1)
    return SPREAD * wide + (1 - SPREAD) * light / 255.0


def _under_lines(values, ink, by=2):
    """線の画素（と、にじみの by 画素）を、近くの線でない画素の値で埋めた物"""
    from scipy import ndimage
    wall = ndimage.binary_dilation(ink, iterations=by) if by else ink
    if wall.all() or not wall.any():
        return values
    near = ndimage.distance_transform_edt(wall, return_distances=False, return_indices=True)
    return values[tuple(near)]


def _clear_of_lines(light, ink, faces, by=2):
    """線と、そのにじみの画素の明るさを、同じ面の中の線から離れた画素の値で埋めた物。
    線と線の間の細い面（髪の束など）には離れた画素が無いので、そこは元の明るさのままにする（外の明るい背景で埋めない）"""
    from scipy import ndimage
    wall = ndimage.binary_dilation(ink, iterations=by)
    if wall.all() or not wall.any():
        return light
    near = tuple(ndimage.distance_transform_edt(wall, return_distances=False, return_indices=True))
    clear = np.where(faces[near] == faces, light[near], light)
    # 細い面の並ぶ所（髪の束、布の細かなひだ）では、線が暗い所を覆い、線の間には光だけが残る。
    # そこだけは線の下の色も合わせて、束のまとまりとしての明るさを読む
    thin = _thin(ink)
    if thin.any():
        both = (thin | ink).astype(np.float32)
        soft = ndimage.gaussian_filter(light * both, BUNDLE) / np.maximum(ndimage.gaussian_filter(both, BUNDLE), 1e-3)
        clear = np.where(thin, soft, clear)
    return _under_lines(clear, ink, 0)


def _thin(ink):
    """線と線の間の、狭い所のまとまり（bool）。束の線は先が開いて広い面とつながるので、面ごとではなく所ごとに見る"""
    from scipy import ndimage
    inner = ndimage.distance_transform_edt(~ink) > THIN
    if not inner.any():
        return ~ink
    narrow = (ndimage.distance_transform_edt(~inner) > THIN + 1) & ~ink
    lab, n = ndimage.label(narrow, np.ones((3, 3)))
    some = np.bincount(lab.ravel(), minlength=n + 1) >= BUNDLE_AREA   # 広い面の角にできる小さな残りは数えない
    some[0] = False
    return some[lab]


def shade(picture, ink) -> tuple:
    """picture（塗り終わりの絵）と ink（線の画素。bool）から、(濃さ uint8、貼る 1 枚ごとの番号 int32) を返す。
    番号は 0 が紙のまま。同じ番号の所は、同じトーンの 1 枚で貼る"""
    from scipy import ndimage
    from skimage.measure import label
    rgb = np.asarray(picture.convert("RGB"), np.float32)
    ink = np.asarray(ink, bool)
    h, w = ink.shape
    faces, n = ndimage.label(~ink)
    light = _clear_of_lines(rgb @ W8, ink, faces)
    light = np.asarray(Image.fromarray(np.uint8(np.clip(light, 0, 255))).filter(ImageFilter.MedianFilter(7)), np.float32)
    light = ndimage.gaussian_filter(light, 1.0)
    even = _even_light(light)
    level = np.digitize(even, CUTS[::-1])          # 0 が一番暗い
    level = len(CUTS) - level                      # 0 が紙の白、4 がベタ
    level = _tidy(level, faces, n, even, max(TINY, SMALL * h * w), label)
    fade = _fading(level, np.where(_thin(ink), 0, faces), light, h * w, label)   # ならした細い所の境は、縁の無い境に数えない
    dense = np.asarray(DENSE, np.float32)[level]
    kind = level.astype(np.int32)
    for k, where in enumerate(fade):
        # 縁を越えて混ぜずに、その広さの中だけでならした明るさから、点の大きさをなめらかに決める
        part = where.astype(np.float32)
        reach = max(4.0, min(h, w) / 90)
        soft = ndimage.gaussian_filter(even * part, reach) / np.maximum(ndimage.gaussian_filter(part, reach), 1e-3)
        got = np.interp(soft, _middles()[::-1], DENSE[::-1])
        got = np.minimum(got, FADE_MOST)
        dense = np.where(where, np.where(got < FADE_LEAST, 0, got), dense)
        kind[where] = 10 + k
    dense, kind = _under_lines(dense, ink, 0), _under_lines(kind, ink, 0)
    amount = np.uint8(np.round(dense * 255))
    kind = np.where(amount > 0, kind, 0)
    return amount, kind


def _middles():
    """段の真ん中の明るさ（濃さが段の値になる明るさ）。明るい順"""
    c = CUTS
    return np.array([c[0] + 0.06, (c[0] + c[1]) / 2, (c[1] + c[2]) / 2, (c[2] + c[3]) / 2, c[3] / 3])


def _tidy(level, faces, n, even, least, label):
    """狭いまとまりを、同じ面の近い段に入れる。ほとんどが 1 つの段の面は、その段だけにする"""
    from scipy import ndimage
    level = level.copy()
    for _turn in range(2):
        some = label(faces.astype(np.int64) * 8 + level + 1, connectivity=1, background=0)
        some = np.where(faces > 0, some, 0)
        area = np.bincount(some.ravel())
        big = area >= least
        big[0] = False
        keep = big[some]
        if keep.any():
            near = ndimage.distance_transform_edt(~keep, return_distances=False, return_indices=True)
            same = (faces[tuple(near)] == faces) & (faces > 0)
            level = np.where(same, level[tuple(near)], level)
            # まとまりの残らない狭い面は、面の明るさの平均で 1 つの段にする
            alone = (faces > 0) & ~same
        else:
            alone = faces > 0
        size = np.bincount(faces.ravel(), minlength=n + 1)
        mean = np.bincount(faces.ravel(), even.ravel(), n + 1) / np.maximum(size, 1)
        own = len(CUTS) - np.digitize(mean, CUTS[::-1])
        own[size < TINY] = 0
        level = np.where(alone, own[faces], level)
    counts = np.stack([np.bincount(faces.ravel(), (level == k).ravel(), n + 1) for k in range(len(DENSE))], 1)
    top = counts.argmax(1)
    most = counts.max(1) >= WHOLE * counts.sum(1)
    level = np.where((faces > 0) & most[faces], top[faces], level)
    return _under_lines(level, faces == 0, 0)


def _fading(level, faces, light, whole, label):
    """縁の無い段の境でつながる広い所 [bool]。グラデーションのトーンを貼る"""
    from scipy import ndimage
    some = np.where(faces > 0, label(faces.astype(np.int64) * 8 + level + 1, connectivity=1, background=0), 0)
    n = int(some.max()) + 1
    slope = ndimage.gaussian_gradient_magnitude(light, 2.0)
    pairs, slopes = [], []
    for a, b in ((np.s_[1:, :], np.s_[:-1, :]), (np.s_[:, 1:], np.s_[:, :-1])):
        i, j = some[a].ravel(), some[b].ravel()
        on = (i != j) & (i > 0) & (j > 0) & (faces[a].ravel() == faces[b].ravel())
        pairs.append(np.minimum(i[on], j[on]).astype(np.int64) * n + np.maximum(i[on], j[on]))
        slopes.append(np.maximum(slope[a].ravel()[on], slope[b].ravel()[on]))
    pairs, slopes = np.concatenate(pairs), np.concatenate(slopes)
    if not len(pairs):
        return []
    key, back = np.unique(pairs, return_inverse=True)
    count = np.bincount(back)
    mean = np.bincount(back, slopes) / count
    soft = key[mean < SOFT]
    area = np.bincount(some.ravel(), minlength=n)
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    i, j = soft // n, soft % n
    enough = (area[i] >= FADE_AREA * whole / 4) & (area[j] >= FADE_AREA * whole / 4)
    i, j = i[enough], j[enough]
    if not len(i):
        return []
    _k, group = connected_components(coo_matrix((np.ones(len(i)), (i, j)), (n, n)), directed=False)
    out = []
    for g in np.unique(group[i]):
        mine = group == g
        if area[mine].sum() >= FADE_AREA * whole:
            out.append(mine[some] & (some > 0))
    return out
