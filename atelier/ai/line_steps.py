"""線の絵の段差（1 本の線が、途中で横へずれて食い違った所）を、直した所の囲みを知らずに見つけて、つなぐ。

囲みの分かる直しは、atelier/ai/mend_joins.py が測り、edge_joins.py がつなぐ。ここは、線画と清書の工程が、できあがった線の絵を 1 枚だけ
見て確かめる所で使う（前の工程や前の直しが残した段差は、どの囲みで出来たか分からない）。
見つけるのは、向きのそろった 2 本の線の終わりが向かい合い、横へずれている所。次の物は段差に数えない。
- 手前の物の線が間を横切る所（後ろの線は、その両側で食い違って見えてよい）
- 短い線（斜線の束では、上の段の線の終わりと下の段の線の始まりが並ぶ）
- なめらかに曲がった線（向きが違うので、向かい合う終わりにならない）"""
from __future__ import annotations

LINE = 140.0          # これより暗い画素を線とみる（黒地の絵は明暗を入れ替えて見る）
BACK = 9              # 線の向きを取る長さの半分（画素）
AHEAD = 20            # 線の上の点から、まっすぐ先を見る長さ（画素）
SHIFT = (2.0, 5.0)    # 段差に数える横のずれ（画素）。これより大きいずれは、別の線の終わりが並んだだけの所と見分けられない
TURN = 0.14           # 1 本の線とみる 2 つの向きの差の上限（rad）
JOINT = 14            # 段差からこの近さで 3 本以上の線が出会う所は、寄せてつながない（画素）
SHORT = 25            # これより短い線の終わりは見ない（画素）


def _ink(gray):
    import numpy as np
    return gray if float(np.median(gray)) >= 128 else 255 - gray


def find(image) -> list[tuple]:
    """線の段差を (まん中の点, 線の向き, 横のずれ) の組で返す。部品（scipy、scikit-image）が無ければ空"""
    try:
        import numpy as np
        from scipy import ndimage
        from scipy.spatial import cKDTree
        from skimage.morphology import skeletonize
    except ImportError:   # AI の部品をまだ入れていない環境（描く工程は動かない）
        return []
    gray = _ink(np.asarray(image.convert("L"), np.float32))
    h, w = gray.shape
    ink = gray < LINE
    bone = skeletonize(ink)
    ys, xs = np.nonzero(bone)
    if len(ys) < SHORT:
        return []
    part = ndimage.label(bone, np.ones((3, 3)))[0]
    length = np.bincount(part.ravel())[part[ys, xs]]
    p = np.stack([xs, ys], 1).astype(float)
    near = cKDTree(p).query_ball_point(p, BACK)
    count = np.array([len(n) for n in near])
    flat, own = np.concatenate([np.asarray(n) for n in near]), np.repeat(np.arange(len(p)), count)
    d = p[flat] - p[own]
    sxx, syy, sxy = (np.bincount(own, weights=v, minlength=len(p)) for v in (d[:, 0] ** 2, d[:, 1] ** 2, d[:, 0] * d[:, 1]))
    angle = .5 * np.arctan2(2 * sxy, sxx - syy)
    straight = np.sqrt((sxx - syy) ** 2 + 4 * sxy ** 2) / np.maximum(sxx + syy, 1e-6)
    ok = (straight > .985) & (count >= BACK * 3 // 2) & (length >= SHORT)
    if not ok.any():
        return []
    u = np.stack([np.cos(angle), np.sin(angle)], 1)[ok]
    n = np.stack([-u[:, 1], u[:, 0]], 1)
    mean = np.stack([np.bincount(own, weights=p[flat][:, i], minlength=len(p)) / count for i in (0, 1)], 1)[ok]
    c = p[ok] + n * ((mean - p[ok]) * n).sum(1, keepdims=True)
    at, way = [], []
    for s in (1, -1):   # 線の上の点から、線の向きにまっすぐ進み、線が無くなる所を探す
        q = c[:, None] + s * u[:, None] * np.arange(AHEAD + 6)[None, :, None]
        xi, yi = np.rint(q[..., 0]).astype(int), np.rint(q[..., 1]).astype(int)
        inside = (xi >= 0) & (yi >= 0) & (xi < w) & (yi < h)
        off = inside & ~ink[np.clip(yi, 0, h - 1), np.clip(xi, 0, w - 1)]
        four = np.lib.stride_tricks.sliding_window_view(off, 4, axis=1).all(2)
        first = np.where(off.any(1), off.argmax(1), 99)
        good = (first >= BACK - 2) & (first <= AHEAD)
        good &= four[np.arange(len(four)), np.minimum(first, four.shape[1] - 1)]
        at.append(c[good] + s * u[good] * (first[good, None] - .5))
        way.append(s * u[good])
    at, way = np.concatenate(at), np.concatenate(way)
    found = []
    for i, j in cKDTree(at).query_pairs(2 * SHIFT[1]) if len(at) > 1 else ():
        if (way[i] * way[j]).sum() > -np.cos(TURN):
            continue
        t = (way[i] - way[j]) / np.hypot(*(way[i] - way[j]))
        v = np.array([-t[1], t[0]])
        gap = at[j] - at[i]
        side = float(gap @ v)
        if abs(gap @ t) > 3 + .6 * abs(side) or not SHIFT[0] <= abs(side) <= SHIFT[1]:
            continue
        beyond = [(at[i] + at[j]) / 2 + z * v * (abs(side) / 2 + k) for z in (-1, 1) for k in (6, 9)]   # 手前の物の線が横切っているか
        if all(ink[int(np.clip(round(b[1]), 0, h - 1)), int(np.clip(round(b[0]), 0, w - 1))] for b in beyond):
            continue
        found.append(((at[i] + at[j]) / 2, t, side))
    out = []
    for m, t, side in sorted(found, key=lambda f: abs(f[2])):
        if not any(np.hypot(*(m - o[0])) < 12 for o in out):
            out.append((m, t, side))
    return out


def boxes(found, size) -> list[tuple]:
    """見つけた段差の囲み（画素）"""
    return [(max(0, int(m[0]) - 12), max(0, int(m[1]) - 12), min(size[0], int(m[0]) + 13), min(size[1], int(m[1]) + 13)) for m, _t, _s in found]


def _ease(x):
    import numpy as np
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _joint(bone, forks, m) -> bool:
    """m の近くに、3 本以上の線が出会う所があるか。段差そのものの小さい角と、線の太さの出っ張りは数えない（どの枝も長い所だけ）"""
    import numpy as np
    from scipy import ndimage
    near = forks[np.hypot(forks[:, 1] - m[0], forks[:, 0] - m[1]) < JOINT]
    for y, x in near:
        y0, x0 = max(0, y - 12), max(0, x - 12)
        part = bone[y0:y + 13, x0:x + 13].copy()
        cy, cx = y - y0, x - x0
        part[max(0, cy - 2):cy + 3, max(0, cx - 2):cx + 3] = False
        lab, n = ndimage.label(part, np.ones((3, 3)))
        touch = np.unique(lab[max(0, cy - 3):cy + 4, max(0, cx - 3):cx + 4])
        if sum((lab == k).sum() >= 6 for k in touch if k) >= 3:
            return True
    return False


def _layers(rgb):
    """紙と下描きの色の絵、線の墨の色、墨の濃さ（0〜1）に分ける。線画の下には青い下描きや淡い影の色が残っていて、線と一緒に動かすと、
    下描きの線が切れて水色ににじんだ。動かすのは墨だけにする"""
    import numpy as np
    from scipy import ndimage
    dark = float(np.median(rgb)) < 128
    lum = 255 - rgb.mean(2) if dark else rgb.mean(2)
    ink = lum < LINE
    # 線のにじみの幅の外の、一番近い色を、線の下の色とみる
    clear = ~ndimage.binary_dilation(ink, iterations=2)
    if not ink.any() or not clear.any():
        return None
    j, i = ndimage.distance_transform_edt(~clear, return_distances=False, return_indices=True)
    under, pen = rgb[j, i], np.median(rgb[lum <= np.percentile(lum[ink], 40)], axis=0)
    base = lum[j, i]
    much = np.clip((base - lum) / np.maximum(base - float(255 - pen.mean() if dark else pen.mean()), 1.0), 0, 1)
    return under, pen, np.where(clear, 0, much).astype(np.float32)


def mend(image):
    """段差の両側の線を真ん中へ寄せて、1 本の線につなぐ。返すのは (絵, つないだ数)。線の太さと濃さは変えず、下描きの色は動かさない。
    別の線が出会う所は寄せない。つないだあとにまわりを測り直し、段差が減った所だけを採る。紙と線の 2 つの明るさしか無い絵（線画・清書）だけに使う"""
    found = find(image)
    if not found:
        return image, 0
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from skimage.morphology import skeletonize
    out, done = np.asarray(image.convert("RGB"), np.float32), 0
    h, w = out.shape[:2]
    split = _layers(out)
    if split is None:
        return image, 0
    under, pen, ink = split

    def around(a, y0, y1, x0, x1):
        """まわりの (段差の数, 離れた線と切れ端の数)"""
        part = Image.fromarray(a[max(0, y0 - 40):y1 + 40, max(0, x0 - 40):x1 + 40].round().astype(np.uint8))
        bone = skeletonize(_ink(np.asarray(part.convert("L"), np.float32)) < LINE)
        ends = bone & (ndimage.convolve(bone.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") == 2)
        return len(find(part)), int(ends.sum()) + ndimage.label(bone, np.ones((3, 3)))[1]
    whole = skeletonize(_ink(out.mean(2)) < LINE)
    forks = np.argwhere(whole & (ndimage.convolve(whole.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") >= 4))
    for m, t, side in found:
        # 別の線が集まる所（髪と襟、輪郭に付くしわ）は、1 本の線の食い違いではない。まとめて寄せると、黒い塊になるか、付いていた線が離れる
        if len(forks) and _joint(whole, forks, m):
            continue
        v, half, reach = np.array([-t[1], t[0]]), side / 2, int(max(24, 9 * abs(side)))
        x0, x1 = max(0, int(m[0]) - reach - 4), min(w, int(m[0]) + reach + 5)
        y0, y1 = max(0, int(m[1]) - reach - 4), min(h, int(m[1]) + reach + 5)
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(float)
        a = (xx - m[0]) * t[0] + (yy - m[1]) * t[1]     # 線に沿った位置
        b = (xx - m[0]) * v[0] + (yy - m[1]) * v[1]     # 線から横の位置
        move = np.where(a < 0, -half, half) * _ease(1 - np.abs(a) / reach) * _ease((abs(half) + 8 - np.abs(b)) / 3)
        old = ink[y0:y1, x0:x1]
        new = ndimage.map_coordinates(old, [yy - y0 + move * v[1], xx - x0 + move * v[0]], order=1, mode="nearest")
        # 2 つの終わりの間を、両側の線の断面で埋める
        gap = 8 + .6 * abs(side)
        cuts = []
        for s in (-1, 1):
            strip = (np.abs(a - s * gap) < 1.5) & (np.abs(b) < 8)
            k = np.rint(b[strip]).astype(int) + 8
            cuts.append(np.array([new[strip][k == i].mean() if (k == i).any() else 0.0 for i in range(17)]))
        near = (np.abs(a) <= gap) & (np.abs(b) < 7)
        along = (a[near] / gap + 1) / 2
        pos = b[near] + 8
        low = pos.astype(int)
        part = pos - low
        fill = sum(q * (g[low] * (1 - part) + g[low + 1] * part) for q, g in ((1 - along, cuts[0]), (along, cuts[1])))
        # 横から線へ届く別の線（柱の足元）は残す
        ring = (np.abs(b) >= 7) & (np.abs(b) < 9) & (np.abs(a) <= gap) & (new > .5)
        keep = np.zeros(len(fill), bool)
        for s in (-1, 1):   # 線の同じ側から届く所だけ。反対側に残した線の端は、紙の上の点になる
            feet = np.unique(np.rint(a[ring & (b * s > 0)]).astype(int))
            if len(feet):
                keep |= (b[near] * s > 0) & np.isin(np.rint(a[near]).astype(int), np.concatenate([feet + k for k in (-1, 0, 1)]))
        new[near] = np.where(keep, np.maximum(fill, new[near]), fill)
        # 動かした所は、画素の間を読んだ分だけ薄くにじむ。線と紙の境をはっきりさせる
        soft = (np.abs(move) > .05) | near
        new[soft] = np.clip((new[soft] - .5) * 1.8 + .5, 0, 1)
        new = np.where(soft, new, old)
        moved = np.abs(new - old) > .02     # 墨の変わらない所は、元の画素のまま
        trial = out.copy()
        shown = under[y0:y1, x0:x1] * (1 - new[..., None]) + pen * new[..., None]
        trial[y0:y1, x0:x1] = np.where(moved[..., None], shown, trial[y0:y1, x0:x1])
        (steps, loose), (had, was) = around(trial, y0, y1, x0, x1), around(out, y0, y1, x0, x1)
        if steps < had and loose <= was:   # 横から付いていた線（膝の裏のしわ、指）を離したり、切れ端を残したりしない
            ink[y0:y1, x0:x1] = new
            out, done = trial, done + 1
    if not done:
        return image, 0
    return Image.fromarray(out.round().astype(np.uint8)).convert(image.mode), done
