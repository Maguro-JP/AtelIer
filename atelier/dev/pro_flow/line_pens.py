"""線の道を、入り抜きと太さの差のある清書のストロークにする。

値はどれも私の推測。
"""
from __future__ import annotations

import numpy as np

from atelier.dev.pro_flow.line_paths import bow_of, headings, length_of

CROWD = 0.42          # 並んで走る隣の線との間の、この割合より太くしない（目・前髪・ひだが黒い塊にならない）
THIN = 1.25           # 線の途中を、これより細くしない（紙の画素）。ペンの太さは段になっていて、これより細い所は消えかけて点々に見えた
RULED = 45.0          # まっすぐなら定規で引いた線とみる長さ（元の絵の画素）
WIDTHS = (1.3, 4.2)   # ストロークの太さの範囲（2 倍の紙の画素）
RIM = 5.0             # 人物の外の輪郭とみる、人物の縁までの距離（元の絵の画素）
INK = (24, 22, 26)


def weights(paths, picture, scale, body=None):
    """道の点ごとの太さ（0〜1）。両脇の色の差が大きい長い線（物の外の輪郭）は太く、同じ物の中の線と短い線は細い。
    picture は元の絵、scale は図が元の絵の何倍か。body は人物の画素（あれば、その縁の線を一番太く、後ろの物の線を細くする）"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    lab = rgb2lab(np.asarray(picture.convert("RGB"))).astype(np.float32)
    soft = [nd.gaussian_filter(lab[..., c], 1.5) for c in range(3)]
    outside = inside = None
    if body is not None:
        outside, inside = nd.distance_transform_edt(~body), nd.distance_transform_edt(body)
    out = []
    for p, band in paths:
        q = (p + 0.5) / scale - 0.5
        t = np.gradient(nd.gaussian_filter1d(q, 2 * scale, axis=0, mode="nearest"), axis=0)
        n = np.stack([-t[:, 1], t[:, 0]], 1) / np.maximum(np.hypot(*t.T), 1e-6)[:, None]
        a, b = (np.stack([nd.map_coordinates(c, (q + r * n).T, order=1, mode="nearest") for c in soft], 1) for r in (6.0, -6.0))
        step = np.linalg.norm(a - b, axis=1)
        long = 6 * scale
        calm = nd.gaussian_filter1d(np.clip(step / 45, 0, 1), long, mode="nearest")
        ink = nd.gaussian_filter1d(np.clip(band[:, 0], 0, 1), long, mode="nearest")
        whole = min(1.0, length_of(p) / (90 * scale))
        w = np.clip(0.1 + 0.55 * calm * (0.4 + 0.6 * whole) + 0.35 * ink * whole, 0, 1)
        if body is not None:
            out_by, in_by = (nd.map_coordinates(d, q.T, order=1, mode="nearest") for d in (outside, inside))
            rim = nd.gaussian_filter1d(((out_by < RIM) & (in_by < RIM) & (step > 5)).astype(np.float32), long, mode="nearest")
            back = nd.gaussian_filter1d((out_by >= RIM).astype(np.float32), long, mode="nearest")
            w = np.clip(w * (1 - 0.45 * back) + rim * whole * (1 - w) * 0.9, 0, 1)
        out.append(w)
    return out


def _room(whole, every, owner, tree, reach):
    """道の点ごとの、並んで走る隣の線までの距離（reach より遠ければ reach）。交わる線と突き当たる線は数えない"""
    from scipy import ndimage as nd
    way = np.concatenate([headings(p) for p in whole])
    along = np.concatenate([np.arange(len(p)) for p in whole])
    far, near = tree.query(every, k=48, distance_upper_bound=reach)
    here = np.minimum(near, len(every) - 1)
    apart = every[here] - every[:, None]
    side = np.abs(apart[..., 0] * way[:, None, 1] - apart[..., 1] * way[:, None, 0])   # 線を横切る向きの離れ
    same = np.abs((way[here] * way[:, None]).sum(-1)) > 0.8
    other = (owner[here] != owner[:, None]) | (np.abs(along[here] - along[:, None]) > 3 * reach)
    ok = np.isfinite(far) & same & other & (side > 0.75 * far) & (far > 0.12 * reach)   # 触れている線は、込み合いではなく交わり
    gap = np.where(ok, far, reach).min(1)
    out, k = [], 0
    for p in whole:
        out.append(nd.gaussian_filter1d(nd.minimum_filter1d(gap[k:k + len(p)], 9, mode="nearest"), 5, mode="nearest"))
        k += len(p)
    return out


def strokes(paths, picture, scale, paper=2.0, widths=WIDTHS, color=INK, body=None):
    """道を、元の絵の paper 倍の紙に引くストロークにする。入りと抜きは線の端で細くし、ほかの線に突き当たる端はあまり細くしない"""
    from scipy.spatial import cKDTree
    k = paper / scale
    heavy = weights(paths, picture, scale, body)
    whole = [p for p, _s in paths]
    if not whole:
        return []
    owner = np.concatenate([np.full(len(p), i) for i, p in enumerate(whole)])
    every = np.concatenate(whole)
    tree = cKDTree(every)
    room = _room(whole, every, owner, tree, 14.0 * scale)
    out = []
    for i, ((p, band), w) in enumerate(zip(paths, heavy)):
        size = length_of(p)
        wide = band[:, 1] * k * (0.34 + 0.9 * w)   # 元の絵で太い線は太く。外の輪郭は少し太く、中の線は少し細く
        wide = np.maximum(wide, 0.95 * widths[1] * np.clip((w - 0.55) / 0.4, 0, 1) * min(1.0, min(picture.size) / 700))   # 元の絵の線が細くても、外の輪郭は太く
        wide = np.clip(wide, *widths) * np.clip(band[:, 0] / 0.45, 0.45, 1)   # 薄れる所は細く抜く
        wide *= min(1.0, 0.7 + 0.3 * size / (30 * scale))   # 短い線は細く
        wide = np.minimum(wide, np.maximum(0.55 * wide, CROWD * k * room[i]))
        wide = np.maximum(wide, THIN)
        ruled = size > RULED * scale and bow_of(p) < 0.012 * size
        if ruled:   # 柱や窓枠のように長くまっすぐな線は、途中で細らせず、同じ太さで引く
            wide = np.full(len(p), float(np.clip(np.median(wide), 1.15 * widths[0], widths[1])))
        u = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
        for end in (0, 1):
            tip = p[-1] if end else p[0]
            near = [owner[j] for j in tree.query_ball_point(tip, 2.5 * scale)]
            free = all(o == i for o in near)
            away = u[-1] - u if end else u
            reach = min((34 if end else 16) * scale, (0.5 if end else 0.3) * size) if free else min(5 * scale, 0.2 * size)
            if ruled:
                reach = min(reach, 6 * scale)
            elif free:   # 抜きの長さは太さに見合わせる。細い線を長く抜くと、先が消えかけて点々になる
                reach *= float(np.clip(np.median(wide) / 2.6, 0.35, 1))
            low = 0.16 if free else 0.85
            wide = wide * (low + (1 - low) * np.clip(away / max(reach, 1e-6), 0, 1) ** 0.8)
        most = float(wide.max())
        at = (p + 0.5) * k - 0.5
        points = [(round(float(x), 2), round(float(y), 2), round(float(np.clip(v / most, 0.05, 1)), 3)) for (y, x), v in zip(at, wide)]
        out.append({"tool": "gpen", "color": tuple(color), "width": round(most, 2), "points": points, "what": "輪郭" if w.mean() > 0.5 else "中の線"})
    return out
