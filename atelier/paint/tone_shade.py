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

SKIN = (11, 12, 13, 14, 15)                # 部位の番号（部位分けの模型の番号）: 顔・脚・腕
HAIR = (2,)
WORN = (1, 3, 4, 5, 6, 7, 8, 9, 10, 16, 17)   # 帽子・眼鏡・服・靴・かばん・マフラー
SURE = 1 / 160     # 部位の境からこれ（絵の短い辺の割合）より離れた所だけを、部位が確かな所とみる
ALIKE = 0.06       # 線で囲まれた物どうしの明るさの差がこれより小さければ、同じ布とみて同じ段にする
OTHER = 0.22       # まわりとの明るさの差がこれより大きければ、別の物とみる
RIM = 1 / 150      # これ（絵の短い辺の割合）より細い明るい所は、縁に当たった光とみる
GLOSS = 0.10       # 髪の中で、これより狭い明るいまとまりは、つやとして白く残す（髪の広さの割合）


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


def _in_lines(parts, ink):
    """部位の番号 parts の境を、清書の線に合わせた物。部位分けの境は線から数画素ずれ、そのまま使うとトーンが線からはみ出す"""
    from scipy import ndimage
    from skimage.segmentation import watershed
    parts = np.asarray(parts, np.int32)
    sure = max(2, round(min(parts.shape) * SURE))
    marks = np.zeros_like(parts)
    for k in np.unique(parts):
        marks[ndimage.binary_erosion(parts == k, iterations=sure, border_value=1)] = k + 1
    far = ndimage.distance_transform_edt(~ink)
    return watershed(-np.minimum(far, sure * 2.0), marks) - 1   # 線から離れた所から広げ、線の上で出会わせる


def _by_parts(level, parts, faces, even, label):
    """部位ごとに段をそろえる。肌は紙の白、髪は 1 つの段とつや、服は線で囲まれた物ごとに、明るさの近い物どうしを同じ段にする。
    明るさが大きく違う所（黒い上着の中の白いシャツ、肌と読まれた黒い靴下）は、別の物なので段を変えない"""
    from scipy import ndimage
    level = level.copy()
    skin = np.isin(parts, SKIN)
    if skin.any():
        usual = float(np.median(even[skin]))
        level[skin & (even > usual - OTHER)] = 0
    rim = max(3.0, min(level.shape) * RIM)
    for k in np.unique(parts[np.isin(parts, HAIR + WORN)]):
        whole = parts == k
        if k in HAIR:
            dark, usual = np.percentile(even[whole], (25, 50))
            # 光の当たった側が広いと、黒い髪の半分が白い紙のまま残る。黒い髪は、暗い側の段を髪の段にする
            main = _level_of(dark if dark < CUTS[2] else usual)
            spots = label(np.where(whole, level + 1, 0), connectivity=1, background=0)
            size = np.bincount(spots.ravel())
            edge = np.zeros(len(size), bool)
            edge[np.unique(spots[whole & ~ndimage.binary_erosion(whole, iterations=3)])] = True
            gloss = np.zeros(len(size), bool)
            first = ndimage.minimum(level, spots, np.arange(len(size)))
            gloss[(first <= 1) & ~edge & (size < GLOSS * whole.sum())] = main >= 2
            level = np.where(whole, np.where(gloss[spots], 0, main), level)
            continue
        own = np.where(whole, faces, 0)
        ids = np.unique(own[own > 0])
        ids = ids[np.bincount(own.ravel())[ids] >= TINY]
        if not len(ids):
            continue
        usual = np.asarray(ndimage.median(even, own, ids))
        order = np.argsort(usual)
        groups = np.split(order, np.flatnonzero(np.diff(usual[order]) > ALIKE) + 1)
        for group in groups:
            mine = np.isin(own, ids[group])
            light = float(np.median(even[mine]))
            apart = mine & (np.abs(even - light) > OTHER)
            # 物の縁の細い光と、線のにじみは別の物ではない。太さのある所だけを残す
            core = ndimage.distance_transform_edt(apart) > rim
            kept = ndimage.binary_propagation(core, mask=apart)
            level[mine & ~kept] = _level_of(light)
    return level


def _level_of(light):
    return int(len(CUTS) - np.digitize(light, CUTS[::-1]))


def shade(picture, ink, parts=None) -> tuple:
    """picture（塗り終わりの絵）と ink（線の画素。bool）から、(濃さ uint8、貼る 1 枚ごとの番号 int32) を返す。
    番号は 0 が紙のまま。同じ番号の所は、同じトーンの 1 枚で貼る。parts は体と服の部位の番号（読めない絵では None）"""
    from scipy import ndimage
    from skimage.measure import label
    rgb = np.asarray(picture.convert("RGB"), np.float32)
    ink = np.asarray(ink, bool)
    h, w = ink.shape
    faces, n = ndimage.label(~ink)
    if parts is not None and np.isin(parts, SKIN + HAIR + WORN).any():
        parts = _in_lines(parts, ink)
        body = parts > 0   # 線が開いていて、体と背景が同じ面につながる所を、部位の境で分ける
        faces, n = ndimage.label(~ink & body)
        behind, more = ndimage.label(~ink & ~body)
        faces, n = np.where(behind > 0, behind + n, faces), n + more
    else:
        parts = None
    light = _clear_of_lines(rgb @ W8, ink, faces)
    light = np.asarray(Image.fromarray(np.uint8(np.clip(light, 0, 255))).filter(ImageFilter.MedianFilter(7)), np.float32)
    light = ndimage.gaussian_filter(light, 1.0)
    even = _even_light(light)
    level = np.digitize(even, CUTS[::-1])          # 0 が一番暗い
    level = len(CUTS) - level                      # 0 が紙の白、4 がベタ
    level = _tidy(level, faces, n, even, max(TINY, SMALL * h * w), label)
    if parts is not None:
        level = _by_parts(level, parts, faces, even, label)
        faces = np.where(parts > 0, 0, faces)   # グラデーションのトーンは背景だけ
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
