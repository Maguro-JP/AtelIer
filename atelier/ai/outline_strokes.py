"""線の絵の、主役の外の輪郭の線を、線 1 本ごとに太らせる。

前は、主役の縁の近くの画素を 1 つずつ選んで太らせていた。縁と線は画素ごとに近づいたり離れたりするので、1 本の線の途中で太い所と
細い所が短い間隔で入れ替わり、指の輪郭が点線に見えた。並んだ線は両方太り、指先は黒くつぶれかけた（B-763）。
人は、どの線が外の輪郭かを線 1 本で決め、力の入れ方を線に沿ってなめらかに変え、混んだ所は細く引く。ここでも同じ順で決める"""
from __future__ import annotations

WHOLE_SHARE = 0.6    # 線のこの割合より多くが外の輪郭に乗っていれば、1 本まるごと外の輪郭の線とみる（私の推測）
GAP_RUN = 14         # 外の輪郭から離れた所がこの長さ（画素、短い辺 768 画素の絵で）より短ければ、続いているとみる（私の推測）
LEAST_RUN = 24       # 中の線の一部だけが外の輪郭に乗るとき、太らせる長さの下限（画素、同上。私の推測）
EASE = 7.0           # 太さをならす幅（線に沿った画素、同上。私の推測）
TAPER = 14           # 線の端を細く抜く長さ（画素、同上。私の推測）
KEEP_GAP = 3.0       # 隣の線との間に残す紙の幅（画素。私の推測）
GAP_SHARE = 0.25     # 残す幅を除いた紙のうち、線 1 本の片側が使ってよい割合。両側の線が太っても半分は紙のまま残る（私の推測）
REACH = 16           # 隣の線を探す遠さ（画素、同上。私の推測）


def _runs(flag):
    """真の続く所の (始め, 終わり)"""
    import numpy as np
    edge = np.flatnonzero(np.diff(np.concatenate(([0], flag.astype(int), [0]))))
    return list(zip(edge[::2], edge[1::2]))


def _belongs(near, away, scale):
    """線の点ごとの「外の輪郭に乗っているか」（near）から、太らせる範囲を線の単位で決める。主役の外へ離れた所（away）は、
    輪郭から背景へ続く線（扉、床）なので入れない"""
    import numpy as np
    on = near.copy()
    for a, b in _runs(~near):
        if b - a < GAP_RUN * scale and a > 0 and b < len(near):
            on[a:b] = True
    if on.mean() >= WHOLE_SHARE:
        far = [(a, b) for a, b in _runs(~on) if b - a >= LEAST_RUN * scale]   # 長く離れる所（中へ入っていく線）だけは太らせない
        on = np.ones(len(on), bool)
        for a, b in far:
            on[a:b] = False
        return on & ~away
    for a, b in _runs(on):
        if b - a < LEAST_RUN * scale:
            on[a:b] = False
    return on & ~away


def _room(ink, dark, pts, normal, reach):
    """(線の太さ, 隣の線までの紙の幅の両側の狭い方)。どちらも画素で、線に直角に測る。斜めにも測ると、ほかの線とつながる所と
    線の曲がりで紙が狭く出て、そこだけ細くなり、太い所と細い所が入れ替わった。線の太さは、縁の薄い画素を濃さの分だけ数える。
    reach の中に隣の線が無ければ、紙の幅は reach"""
    import numpy as np
    from scipy import ndimage
    fine = 0.25
    steps = np.arange(0.0, reach + fine, fine)
    least = np.full(len(pts), float(reach))
    across = np.zeros(len(pts))
    for side in (1.0, -1.0):
        at = pts[:, None, :] + side * normal[:, None, :] * steps[None, :, None]
        y = np.clip(np.rint(at[..., 0]).astype(int), 0, ink.shape[0] - 1)
        x = np.clip(np.rint(at[..., 1]).astype(int), 0, ink.shape[1] - 1)
        hit = ink[y, x]
        left = np.cumsum(~hit, 1) > 0          # 自分の線を出た後
        again = left & hit                     # 隣の線に当たった
        first = np.where(again.any(1), again.argmax(1), len(steps))
        out = np.where(left.any(1), left.argmax(1), len(steps))
        least = np.minimum(least, np.where(first < len(steps), (first - out) * fine, reach))
        own = ndimage.map_coordinates(dark, [at[..., 0], at[..., 1]], order=1, mode="nearest") * ~left
        across += own.sum(1) / np.maximum(own.max(1), 1e-3) * fine
    return across, least


def _clashes(ink, grown):
    """太らせて、別々の線がつながった所と、線に囲まれた紙が無くなった所の画素"""
    import numpy as np
    from scipy import ndimage
    eight = np.ones((3, 3), bool)
    paper, n = ndimage.label(~ink)
    bad = np.zeros(ink.shape, bool)
    if n:
        left = np.bincount(paper[~grown], minlength=n + 1)
        bad |= (left[paper] == 0) & (paper > 0)
    lines, _n = ndimage.label(ink, structure=eight)
    near = lines[tuple(ndimage.distance_transform_edt(~ink, return_distances=False, return_indices=True))]   # 一番近い元の線
    here = np.where(grown, near, 0)
    top = ndimage.maximum_filter(here, 3)
    low = ndimage.minimum_filter(np.where(grown, near, np.iinfo(near.dtype).max), 3)
    return bad | (grown & (top != low))


def _strokes(ink, dark, shape, size=1.0):
    """外の輪郭の線を 1 本ずつ返す: (点の列, 太さの半分, ならした太さの半分, 線の濃さ, 外の輪郭に乗っているか,
    隣の線までの紙, 端までの遠さ, 端の扱い)"""
    import numpy as np
    from scipy import ndimage
    from skimage.morphology import skeletonize

    from atelier.ai import figure_ink
    scale = min(ink.shape) / 768.0 * size
    edge = shape & ~ndimage.binary_erosion(shape, border_value=1)
    if not edge.any() or not ink.any():
        return
    to_edge = ndimage.distance_transform_edt(~edge)
    beyond = ndimage.distance_transform_edt(~shape)
    deep = ndimage.distance_transform_edt(ink)
    core = ndimage.maximum_filter(dark, 3)
    bone = figure_ink._prune_spurs(skeletonize(ink), figure_ink.EVERY_SPUR)
    free = bone & (ndimage.convolve(bone.astype(int), np.ones((3, 3), int), mode="constant") <= 2)   # 線の端
    reach = max(6.0, REACH * scale)
    for chain in figure_ink._chains(bone):
        n = len(chain)
        if n < 3:
            continue
        cells = np.asarray(chain)
        deepest = deep[cells[:, 0], cells[:, 1]]
        on = _belongs(to_edge[cells[:, 0], cells[:, 1]] <= deepest + 1.5, beyond[cells[:, 0], cells[:, 1]] > deepest + 3.0, scale)
        if not on.any():
            continue
        closed = n > 8 and abs(cells[0] - cells[-1]).max() <= 1
        mode = "wrap" if closed else "nearest"
        pts = np.asarray(figure_ink._smooth(chain, 2))
        way = np.gradient(ndimage.gaussian_filter1d(pts, 2.0, axis=0, mode=mode), axis=0)
        way /= np.maximum(np.hypot(way[:, 0], way[:, 1]), 1e-6)[:, None]
        across, room = _room(ink, dark, pts, np.stack([-way[:, 1], way[:, 0]], 1), reach)
        wide = np.clip(across / 2, deepest - 1.0, deepest)   # 分かれ目では横の線まで測るので、芯の深さの範囲に収める
        k = np.arange(n, dtype=float)
        tail = np.full(n, np.inf)
        for end, far in ((cells[0], k), (cells[-1], n - 1 - k)):
            if not closed and free[end[0], end[1]]:
                tail = np.minimum(tail, far)
        ease = max(1.5, EASE * scale)
        tone = ndimage.gaussian_filter1d(core[cells[:, 0], cells[:, 1]], ease, mode=mode)
        yield pts, wide, ndimage.gaussian_filter1d(wide, ease, mode=mode), tone, on, room, tail, mode


def outline_width(ink, dark, shape, size=1.0):
    """外の輪郭の線の太さ（画素）の真ん中の値。太らせる余地の無い所（隣の線が近い所、細く抜く端）は、swell も太らせないので数えない。
    余地のある所が足りない絵（小さい人物など）は、外の輪郭の全部で測る。それも無ければ None。引数は swell と同じ"""
    import numpy as np
    scale = min(ink.shape) / 768.0 * size
    free, whole = [np.zeros(0)], [np.zeros(0)]
    for _pts, _wide, even, _tone, on, room, tail, _mode in _strokes(ink, dark, shape, size):
        whole.append(2.0 * even[on])
        free.append(2.0 * even[on & (room >= KEEP_GAP + 1.0 / GAP_SHARE) & (tail >= TAPER * scale)])
    for found in (np.concatenate(free), np.concatenate(whole)):
        if len(found) >= max(8, LEAST_RUN * scale):
            return float(np.median(found))
    return None


def swell(ink, dark, shape, r, size=1.0):
    """外の輪郭の線を太らせた濃さ（0〜1、画素ごと）。濃さは線ごとの元の濃さにする（絵全体で 1 つに決めると、薄い線が
    真っ黒な棒になる）。ink は線の画素、dark は線の濃さ（紙が 0）、shape は主役の形（輪郭の線まで含む）、
    r は太らせる幅、size は主役の大きさ（1 が絵の短い辺いっぱい）。0 の画素は変えない。元の線より細くはしない（呼ぶ側が元の線と重ねる）"""
    import numpy as np
    from scipy import ndimage
    strokes = list(_strokes(ink, dark, shape, size))
    held = np.zeros(ink.shape, bool)
    for _ in range(4):
        cover = _draw(strokes, ink.shape, r, held, size)
        clash = _clashes(ink, ink | (cover > 0.02))
        if not clash.any():
            return cover
        held |= ndimage.binary_dilation(clash, iterations=2 * r + 3)   # つながる・埋まる所は、線に沿って元の太さへ戻していく
    cover[held] = 0.0
    return cover


def _draw(strokes, area, r, held, size=1.0):
    """線を 1 本ずつ、太さを線に沿ってなめらかに変えて引く。held の画素を通る所は太らせない"""
    import numpy as np
    from scipy import ndimage
    scale = min(area) / 768.0 * size
    ease = max(1.5, EASE * scale)
    cover = np.zeros(area, np.float32)
    goal = (r + 1.5) * size   # 狙いの太さの半分（主役が絵いっぱいなら、検品の狙い 2r+3 と同じ）
    most = r * size           # 片側に足してよい幅
    for pts, wide, even, tone, on, room, tail, mode in strokes:
        spare = np.where(room >= max(6.0, REACH * scale), np.inf, np.maximum(room - KEEP_GAP, 0.0) * GAP_SHARE)
        free = on & ~held[np.rint(pts[:, 0]).astype(int), np.rint(pts[:, 1]).astype(int)]
        grow = np.minimum(np.clip(goal - even, 0.0, most), spare) * free
        # 端のある線は、端へ向けて細く抜く。ほかの線に突き当たる端は抜かない（角が細くなる）
        grow = grow * np.clip(tail / max(3.0, TAPER * scale), 0.0, 1.0)
        grow = ndimage.minimum_filter1d(grow, max(3, int(ease)), mode=mode)   # 混んだ所の細さを、ならした後も守る
        grow = ndimage.gaussian_filter1d(grow, ease * 0.6, mode=mode)
        radius = np.where(grow > 0.05, np.minimum(even + grow, wide + most), 0.0)
        far = int(np.ceil(radius.max())) + 1
        oy, ox = (g.ravel() for g in np.mgrid[-far:far + 1, -far:far + 1])
        keep = radius > 0
        p, rad = pts[keep], radius[keep]
        y = np.rint(p[:, 0]).astype(int)[:, None] + oy
        x = np.rint(p[:, 1]).astype(int)[:, None] + ox
        dark = np.clip(rad[:, None] + 0.5 - np.hypot(y - p[:, :1], x - p[:, 1:]), 0.0, 1.0) * tone[keep][:, None]
        ok = (y >= 0) & (y < area[0]) & (x >= 0) & (x < area[1]) & (dark > 0)
        np.maximum.at(cover, (y[ok], x[ok]), dark[ok].astype(np.float32))
    return cover
