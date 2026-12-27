"""読んだ筋のうち、人が線として引かない物（影と光の境、つやの縁、二重線、宙に浮いた切れ端）を外す。

値はどれも私の推測。
"""
from __future__ import annotations

import numpy as np

from atelier.dev.pro_flow.line_borders import at_size, at_size_lab, hue_turn, like_face
from atelier.dev.pro_flow.line_paths import SHORT, bow_of, headings, is_mouth, length_of, spans, steady

SHADE_DEEP, SHADE_ALIKE, SHADE_STEP, SHADE_FREE = 3.0, 8.0, 25.0, 60.0   # 影の境とみる、筋の浅さ（明るさ）、両脇の色みの差、明るさの差、道の途中でも切る長さ
LIP = (22.0, 0.33)   # 唇の縁とみる、暗い側の赤みの強さと、端から端までの長さ（鼻と口の所の半径の倍。短い物は唇の照りの縁）
FLAT, SPREAD = 1.0, 1.5   # 鼻と口の所で、影の境とみる谷の浅さ（明るさ）と、暗い側が続いているとみる広がり（鼻と口の所の半径の倍）
BETWEEN, DOUBLE = 10.0, 5.6   # 2 本の線に挟まれたとみる距離と、二重線とみる距離
CLOSE = 9.0           # 込み合った所で、弱い方を間引く隣との距離
EDGE = (20.0, 32.0)   # 物の縁とみる、両脇の色みの差と明るさの差
SEEN = 5.0            # 線のまわりに、これより大きい色の違いが無ければ、元の絵に無い線とみる
SCRAP = (24.0, 32.0)  # 宙に浮いた切れ端とみる長さ。はっきり濃い線（髪に近い口）は短い方で見る
CRUMB = (24.0, 36.0)  # 何にもつながらない切れ端とみる長さ（はっきり濃い線、薄い線）
WHITE = 91.0          # 明るい髪の中の、白く光ったつやとみる明るさの下限
PALE_HAIR = 70.0      # 金髪や白髪のように明るい髪とみる、まわりの明るさの真ん中の下限
DARK_HAIR = 40.0      # 黒い髪とみる明るさの上限
OUTLINED = 8.5        # 髪飾りとみる、縁のまわりがまわりの髪より暗い度合い（明るさ）。飾りには描かれた輪郭か落ちた影があり、つやには無い
RIND = 3.0            # 人物の外の輪郭とみる、縁からの深さ（元の絵の画素）
DASH = 0.075          # 宙に浮いた切れ端とみる、縦横のまっすぐな線の長さの上限（絵の短い辺の倍）
SKIN_ALIKE, SKIN_STEP, SKIN_TURN = 28.0, 38.0, 10.0   # 両脇とも肌の色で、色の濃さ・明るさ・色みの差がこれより小さい段は影の境とみる
                      # （ももと首の影は、色の濃さも変わる。手と、肌に近い色の壁との境は、色みが変わる）


def no_shine(paths, picture, face, unit, body=None):
    """髪のつや（まわりが暗い、髪の中の小さい明るい所）の縁を引いた、筋の無い線を外す。つやの帯が、れんがや小さな輪の並びになった。
    body は人物の画素。頭の外の輪郭と、輪郭から出た飾りは、つやの縁ではない"""
    from scipy import ndimage as nd
    from atelier.ai import subject_shape
    lab = at_size_lab(picture)
    light = nd.gaussian_filter(lab[..., 0], 0.7)
    (y, x), r = face
    y, x, gap = y / 4, x / 4, r / 0.42 / 4   # 目の間。目の真ん中は、口のある所から 0.55 倍だけ上
    top, low = max(0, int(y - 2.6 * gap)), max(0, int(y - 0.75 * gap))
    left, right = max(0, int(x - 1.5 * gap)), int(x + 1.5 * gap)
    part = light[top:low, left:right]
    if min(part.shape) < 12:
        return paths
    around = nd.median_filter(part[::2, ::2], max(5, int(0.35 * gap)))   # まわりの髪の明るさ。髪の全体が明るい絵でも、つやだけが浮く
    around = np.repeat(np.repeat(around, 2, 0), 2, 1)[:part.shape[0], :part.shape[1]]
    warm, face_like = (v[top:low, left:right] for v in (subject_shape.skin(at_size(picture)), like_face(lab, y, x, 0.15 * gap)))
    shine = np.zeros(light.shape, bool)
    hair, pale = np.percentile(part, 30), np.median(around) > PALE_HAIR
    if hair < DARK_HAIR:   # 黒い髪のつやは肌の色の範囲に入ることがある。明るい髪では、つやではなく光の当たった束の縁まで外れるので、色の範囲で見る
        warm = warm & face_like
    for lit, skin, most in ((np.maximum(around + 4, WHITE) if pale else around + 8, face_like, 0.06), (np.full(part.shape, hair + 8), warm, 0.5)):   # 明るい髪の中の小さなつや、暗い髪のつや
        marks, n = nd.label(part > lit)
        bare = nd.mean(skin, marks, np.arange(n + 1))
        for i, where in enumerate(nd.find_objects(marks), 1):
            y0, x0 = (max(0, w.start - 3) for w in where)
            box = np.s_[y0:where[0].stop + 3, x0:where[1].stop + 3]
            one = marks[box] == i
            ring = nd.binary_dilation(one, iterations=2) & ~one
            at_edge = where[0].start == 0 or where[1].start == 0 or where[1].stop == part.shape[1] or where[0].stop == part.shape[0]
            if np.percentile(part[box][ring], 20) < np.median(around[box][one]) - OUTLINED:
                continue
            if not at_edge and bare[i] < 0.4 and one.sum() < most * gap * gap and np.mean(part[box][ring] < lit[box][ring]) > 0.8:
                shine[top:low, left:right][box] |= one
    if not shine.any():
        return paths

    def drop(p):   # つやの帯の切れ端に残った、小さな輪
        at = p / 4
        inside = (at[:, 0] > top) & (at[:, 0] < low) & (at[:, 1] > left) & (at[:, 1] < right)
        size = length_of(p)
        return np.median(_at_points(deep, at)) > RIND and size < 4 * gap and np.hypot(*(p[0] - p[-1])) < 0.7 * size and inside.all() and nd.map_coordinates(near, at.T, order=1).min() < 6
    near = nd.distance_transform_edt(~shine)
    deep = nd.distance_transform_edt(body) if body is not None else np.full(light.shape, 99.0)
    kept = []
    for p, band in paths:
        if drop(p):
            continue
        q = (p + 0.5) / 4 - 0.5
        head = headings(p)
        side = np.stack([-head[:, 1], head[:, 0]], 1)
        a, b, mid = (nd.map_coordinates(light, (q + k * side).T, order=1, mode="nearest") for k in (2.5, -2.5, 0))
        rim = (_at_points(near, q) < 2.5) & (_at_points(deep, q) > RIND) & (np.minimum(a, b) - mid < 2)
        rim = steady(rim, 3 * unit)
        way = np.abs(p[-1] - p[0])
        if length_of(p) > 1.5 * r and rim.mean() < 0.3 or length_of(p) > 0.8 * r and way[0] > max(way[1], 0.75 * length_of(p)):   # つやのそばを通るだけの頭の輪郭と、光の当たった長い毛束の縁。つやの帯は頭を横切り、毛束は縦に流れる
            rim[:] = False
        kept += [(p[s:e], band[s:e]) for s, e in spans(~rim) if length_of(p[s:e]) > (SHORT * unit if rim.any() else 0)]
    return kept


def _at_points(a, q):
    from scipy import ndimage as nd
    return nd.map_coordinates(a, q.T, order=1, mode="nearest")


def no_dashes(paths, size, face, unit):
    """どこにもつながらずに宙に浮いた、縦か横のまっすぐな短い線（壁の板目や窓のにじみの切れ端）を外す。
    同じ形の線は髪の筋にもあるので、頭のまわりでは外さない。size は絵の短い辺（4 倍の絵の画素）"""
    from scipy.spatial import cKDTree
    if len(paths) < 2:
        return paths
    owner = np.concatenate([np.full(len(p), i) for i, (p, _b) in enumerate(paths)])
    tree = cKDTree(np.concatenate([p for p, _b in paths]))
    kept = []
    for i, (p, band) in enumerate(paths):
        long, way = length_of(p), np.abs(p[-1] - p[0])
        head = face is not None and np.hypot(*(p[len(p) // 2] - face[0])) < 6.5 * face[1]
        if not head and long < DASH * size and min(way) < 0.06 * max(way) and bow_of(p) < 0.03 * long:
            if not any(owner[j] != i for e in (0, -1) for j in tree.query_ball_point(p[e], 5 * unit)):
                continue
        kept.append((p, band))
    return kept


def on_picture(paths, lab, unit, face=None):
    """元の絵に見える違いの無い所（平らな壁、髪のなだらかな面）を走る線を切り落とす"""
    from scipy import ndimage as nd
    small = nd.gaussian_filter(lab[::4, ::4], (0.7, 0.7, 0))   # 元の絵の画素に戻して見る
    around = sum((nd.maximum_filter(small[..., c], 5) - nd.minimum_filter(small[..., c], 5)) ** 2 for c in range(3)) ** 0.5
    kept = []
    for p, band in paths:
        shown = steady(nd.map_coordinates(around, p.T / 4, order=1, mode="nearest") > SEEN, 4 * unit)
        if shown.all() or is_mouth(p, face):
            kept.append((p, band))
        else:
            kept += [(p[s:e], band[s:e]) for s, e in spans(shown) if length_of(p[s:e]) > 2 * SHORT * unit]
    return kept


def _spreads(p, light, a, b, side, unit, face):
    """鼻と口の所の段 p の暗い側が、そこを越えて広がっているか。落ちた影や頬の陰は顔の外の方まで続き、開いた口の中は閉じている。
    a と b は両脇の明るさ、side は横の向き"""
    from scipy import ndimage as nd
    (y, x), r = face
    y0, x0 = max(0, int(y - SPREAD * r)), max(0, int(x - SPREAD * r))
    part = nd.gaussian_filter(light[y0:int(y + SPREAD * r) + 1, x0:int(x + SPREAD * r) + 1], unit)
    marks, _n = nd.label(part < (np.median(a) + np.median(b)) / 2)
    at = (p + np.where(a < b, 1, -1)[:, None] * 4 * unit * side - (y0, x0)).round().astype(int).clip(0, np.array(part.shape) - 1)
    here = marks[tuple(at.T)]
    if not here.any():
        return False
    rows, cols = np.nonzero(marks == np.bincount(here[here > 0]).argmax())
    return np.hypot(rows + y0 - y, cols + x0 - x).max() > 0.93 * SPREAD * r


def no_shades(paths, lab, unit, deep=1.0, face=None, skin=None):
    """描かれた線ではない道（影と光の境、照りの縁、隣の線の写り）を、点ごとに見て切り落とす。
    描かれた線は両脇のどちらより暗い。そうでない（浅い）所のうち、次の物を線にしない。
    - 両脇が同じ色みで明るさの差も小さく、端が抜けているか、道の全部がそう見える所（服と髪の影の境）
    - 並んだ 2 本の線の間に挟まれた所（指の照りの縁）と、深い線のすぐ脇を並んで走る所（二重線）
    柱や床のまっすぐな長い線は残す。deep はこの絵の線のふつうの深さ（はっきり描かれた絵を 1 とする）。
    skin は肌の割合（元の絵の大きさ）。両脇とも肌の段は、色みが少し変わっていても影の境とみる。
    鼻と口は薄く描いてあるので、谷が無く、暗い側が顔に広がる段だけを影の境とみる"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    paths = [(p, band) for p, band in paths if len(p) > 3]
    if len(paths) < 2:
        return paths
    soft = [nd.gaussian_filter(lab[..., c], 1.0) for c in range(3)]
    whole = [p for p, _b in paths]
    owner = np.concatenate([np.full(len(p), i) for i, p in enumerate(whole)])
    along = np.concatenate([np.arange(len(p)) for p in whole])
    every, way = np.concatenate(whole), np.concatenate([headings(p) for p in whole])
    side = np.stack([-way[:, 1], way[:, 0]], 1)

    def seen(r):
        return np.stack([nd.map_coordinates(c, (every + r * side).T, order=1, mode="nearest") for c in soft])

    def ease(x):
        return np.concatenate([nd.gaussian_filter1d(x[at[i]:at[i + 1]], 5 * unit, mode="nearest")
                               for i in range(len(whole))])
    at = np.concatenate([[0], np.cumsum([len(p) for p in whole])])
    a, b = (np.mean([seen(k * r * unit) for r in (3, 4, 5)], 0) for k in (1, -1))
    valley = ease(np.minimum(a[0], b[0]) - np.minimum.reduce([seen(r * 0.5 * unit)[0] for r in (-1, 0, 1)]))
    shallow = valley < SHADE_DEEP * deep
    hue, step = ease(np.hypot(a[1] - b[1], a[2] - b[2])), ease(np.abs(a[0] - b[0]))
    alike = (hue < SHADE_ALIKE) & (step < SHADE_STEP)
    if skin is not None:
        both = np.minimum(*(nd.map_coordinates(skin, (every + k * 5 * unit * side).T / 4, order=1, mode="nearest") for k in (1, -1)))
        alike |= (both > 0.5) & (hue < SKIN_ALIKE) & (step < SKIN_STEP) & (ease(hue_turn(a[1:], b[1:])) < SKIN_TURN)
    tree = cKDTree(every)
    far, near = tree.query(every, k=64, distance_upper_bound=BETWEEN * unit)
    here = np.minimum(near, len(every) - 1)
    apart = every[here] - every[:, None]
    off = (apart * side[:, None]).sum(-1)
    beside = (np.isfinite(far) & (np.abs((way[here] * way[:, None]).sum(-1)) > 0.85) & (np.abs(off) > 0.8 * far) & (far > 1.5)
              & ((owner[here] != owner[:, None]) | (np.abs(along[here] - along[:, None]) > 4 * BETWEEN * unit)))
    between = (beside & (off > 0)).any(1) & (beside & (off < 0)).any(1)
    double = (beside & (far < DOUBLE * unit) & (valley[here] > valley[:, None] + 2 * deep)).any(1)
    extra = shallow & (between | double) & (hue < EDGE[0]) & (step < EDGE[1])   # 両脇が大きく違えば、込んでいても物の縁
    kept = []
    for i, (p, band) in enumerate(paths):
        k = slice(at[i], at[i + 1])
        size = length_of(p)
        if is_mouth(p, face):   # 薄く描いてあるので、浅さだけでは影と見分けない
            if np.median(valley[k]) > FLAT or not _spreads(p, soft[0], a[0][k], b[0][k], side[k], unit, face):
                kept.append((p, band))
            else:   # 顔の影が唇にかかると、唇の縁も暗い側が広がって見える。赤みの違う所は唇の縁なので残す
                red = steady(np.where(a[0][k] < b[0][k], 1, -1) * (a[1][k] - b[1][k]) > LIP[0], 3 * unit)
                kept += [(p[s:e], band[s:e]) for s, e in spans(red) if np.hypot(*(p[e - 1] - p[s])) > LIP[1] * face[1]]
            continue
        if size > SHADE_FREE * unit and np.hypot(*(p[-1] - p[0])) > 0.995 * size and not extra[k].mean() > 0.6:
            kept.append((p, band))
            continue
        loose = [all(owner[j] == i for j in tree.query_ball_point(p[-e], 6 * unit)) for e in (0, 1)]
        shade = steady(shallow[k] & alike[k], 3 * unit)
        bad = steady(extra[k], 3 * unit)
        for s, e in spans(shade):
            open_end = (s == 0 and loose[0]) or (e == len(p) and loose[1])
            if open_end or e - s > 0.7 * len(p) or e - s > SHADE_FREE * unit:
                bad[s:e] = True
        if not bad.any():
            kept.append((p, band))
            continue
        kept += [(p[s:e], band[s:e]) for s, e in spans(~bad) if length_of(p[s:e]) > SHORT * unit]
    return thinned(no_scraps(kept, unit, face), unit)


def thinned(paths, unit):
    """込み合った所の、隣より弱く短い線を間引く（髪の筋）。弱い線から順に、外しても隣の強い線が残る所だけを外す"""
    from scipy.spatial import cKDTree
    if len(paths) < 2:
        return paths
    whole = [p for p, _b in paths]
    owner = np.concatenate([np.full(len(p), i) for i, p in enumerate(whole)])
    every, way = np.concatenate(whole), np.concatenate([headings(p) for p in whole])
    far, near = cKDTree(every).query(every, k=40, distance_upper_bound=CLOSE * unit)
    here = np.minimum(near, len(every) - 1)
    same = np.isfinite(far) & (owner[here] != owner[:, None]) & (np.abs((way[here] * way[:, None]).sum(-1)) > 0.85)
    score = np.array([float(np.median(b[:, 0])) * min(1.0, 0.3 + length_of(p) / (100 * unit)) for p, b in paths])
    alive = np.ones(len(paths), bool)
    start = np.concatenate([[0], np.cumsum([len(p) for p in whole])])
    for i in np.argsort(score):
        k = slice(start[i], start[i + 1])
        rival = owner[here[k]]
        if (same[k] & alive[rival] & (score[rival] > 1.15 * score[i])).any(1).mean() > 0.6:
            alive[i] = False
    return [q for q, ok in zip(paths, alive) if ok]


def no_scraps(paths, unit, face=None):
    """ほかの線に囲まれて宙に浮いた、短い切れ端を外す（髪の間の点、照りのかけら）。まわりに線の無い短い線（鼻、口）は残す"""
    from scipy.spatial import cKDTree
    if len(paths) < 2:
        return paths
    owner = np.concatenate([np.full(len(p), i) for i, (p, _b) in enumerate(paths)])
    tree = cKDTree(np.concatenate([p for p, _b in paths]))
    kept = []
    for i, (p, band) in enumerate(paths):
        inside = face is not None and np.hypot(*(p[len(p) // 2] - face[0])) < face[1]
        if not inside and length_of(p) < SCRAP[float(np.median(band[:, 0])) < 0.8] * unit:
            def others(q, r):
                return any(owner[j] != i for j in tree.query_ball_point(q, r * unit))
            if not others(p[0], 4) and not others(p[-1], 4) and others(p[len(p) // 2], SCRAP[1]):
                continue
        kept.append((p, band))
    return kept


def no_crumbs(paths, unit, face=None):
    """最後まで何にもつながらなかった短い切れ端を外す。小さな輪（ボタン、目）と、鼻と口は残す"""
    from scipy.spatial import cKDTree
    if len(paths) < 2:
        return paths
    owner = np.concatenate([np.full(len(p), i) for i, (p, _b) in enumerate(paths)])
    tree = cKDTree(np.concatenate([p for p, _b in paths]))
    kept = []
    for i, (p, band) in enumerate(paths):
        size = length_of(p)
        ring = np.hypot(*(p[0] - p[-1])) < 0.25 * size
        if not ring and not is_mouth(p, face) and size < CRUMB[float(np.median(band[:, 0])) < 0.8] * unit:
            if not any(owner[j] != i for e in (0, -1) for j in tree.query_ball_point(p[e], 3 * unit)):
                continue
        kept.append((p, band))
    return kept
