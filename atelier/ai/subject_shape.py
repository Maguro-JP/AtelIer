"""主役の形を、背景との色の差から取る。人物・動物・物のどれにも使う（アタリの物の当たり、塊の目印、塗りの範囲）。"""
from __future__ import annotations

import numpy as np


def skin(image) -> np.ndarray:
    """人の肌らしい画素（明るい暖色で、赤 > 緑 > 青）。白・灰（紙、白い服）と、髪の暗い色は入れない"""
    a = np.asarray(image.convert("RGB"), np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return (r >= 140) & (r >= g) & (g >= b - 4) & (r - b >= 14) & (r - b <= 120) & (r - g <= 70)


def apart(image, diff: int = 22) -> np.ndarray:
    """紙（背景）と色の違う画素。行ごとに左右の縁の色の中央値を背景の色とみる（紙のぼかしや影に合わせる）。
    穴は埋めない（腕と胴の間の紙のすき間を残す）。紙との差の形（phase_tools.silhouette）は、白に近い肌を紙とみて線しか残さなかった"""
    from scipy import ndimage
    a = np.asarray(image.convert("RGB"), np.int16)
    h, w = a.shape[:2]
    k = max(2, int(w * 0.06))
    bg = np.median(np.concatenate([a[:, :k], a[:, -k:]], axis=1), axis=1)
    m = (np.abs(a - bg[:, None, :]).max(axis=2) > diff) | skin(image)   # 白に近い肌は色の差が小さいので、肌の色でも拾う
    return ndimage.binary_opening(m, iterations=1)


def solid(image) -> np.ndarray:
    """主役の形を、行ごとの背景の色との差（apart）から取る。囲まれた小さな穴（白い服、白目）は埋め、大きな穴（腕と胴の間、
    脚の間の紙）は残す。四隅の紙の色との差（phase_tools.subject_mask）は、人物の周りの紙のぼかしや後光まで主役に入れ、
    頭の形が枠いっぱいの箱になり、ラフ画の外形が袋になった"""
    from scipy import ndimage
    a = apart(image)
    lab, n = ndimage.label(~a)
    if n:
        sizes = ndimage.sum(~a, lab, range(1, n + 1))
        edge = set(np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]]).tolist())
        small = [k + 1 for k in range(n) if sizes[k] < 0.002 * a.size and (k + 1) not in edge]
        a = a | np.isin(lab, small)
    lab, n = ndimage.label(a)
    if n > 1:   # 紙の汚れや小さな欠片は落とす（主役の 2% 未満の塊）
        sizes = ndimage.sum(a, lab, range(1, n + 1))
        a = np.isin(lab, 1 + np.nonzero(sizes >= 0.02 * sizes.max())[0])
    return a


EDGE_MARGIN = 3         # 足元がこの画素より絵の下の縁に近ければ、足元は絵の外とみる
MASK_MOST = 0.5         # 主役の形が絵のこれより広い、または縁の 3 辺以上に付くなら、紙との差の形は背景ごと拾っているとみる
LOCAL_DIFF = 36         # 行ごとの背景の色からこれより離れた画素を主役とみる（室内の背景の土台で、髪と服が取れた値。私の推測）
MASS_LEAST = 0.05       # 主役の外の塊を「大きな物」とみる、主役の面積に対する割合（私の推測）
def _box(mask):
    import numpy as np
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def mask_reliable(mask) -> bool:
    """紙との差で取った主役の形が、主役だけを取れているか（背景ごと拾っていないか）"""
    import numpy as np
    if mask is None or not mask.any():
        return False
    if float(mask.mean()) > MASK_MOST:
        return False
    edges = sum(bool(e.any()) for e in (mask[0], mask[-1], mask[:, 0], mask[:, -1]))
    return edges < 3 and np.isfinite(mask.mean())


def local_mask(base, x0, x1, y0, y1):
    """紙が無地でない土台（室内など）で、枠の中の主役の形を取る。行ごとに枠の外の画素の中央値を背景の色とみて、
    それから LOCAL_DIFF より離れた画素を主役とする。枠は体の点から決めた人物の範囲。穴を埋め、小さな欠片を落とす"""
    import numpy as np
    a = np.asarray(base.convert("RGB"), dtype=np.int16)
    h, w = a.shape[:2]
    x0, x1 = max(0, int(x0)), min(w, int(x1))
    y0, y1 = max(0, int(y0)), min(h, int(y1))
    m = np.zeros((h, w), bool)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return m
    out_cols = np.r_[0:x0, x1:w]
    for y in range(y0, y1):
        if len(out_cols) >= 8:
            bg = np.median(a[y, out_cols], axis=0)
        else:
            bg = np.median(np.r_[a[y, :2], a[y, -2:]], axis=0)
        m[y, x0:x1] = np.abs(a[y, x0:x1] - bg).max(axis=1) > LOCAL_DIFF
    try:
        from scipy import ndimage
        m = ndimage.binary_opening(m, iterations=2)
        m = ndimage.binary_fill_holes(m)
    except Exception:   # noqa: BLE001  scipy が無ければ、欠片を落とさずに使う
        pass
    return m


def _components(mask, least):
    """真偽の配列の塊を、大きい順に (塊, 面積) で。least より小さい塊は落とす。
    近い塊（絵の高さの 1.2% 以内。スカートの裾と脚の間のすき間など）は 1 つの塊にまとめる（同じ主役を別の物と数えない）"""
    import numpy as np
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001
        return [(mask, int(mask.sum()))] if mask.sum() >= least else []
    near = ndimage.binary_dilation(mask, iterations=max(2, int(mask.shape[0] * 0.012)))
    lab, n = ndimage.label(near)
    if n == 0:
        return []
    lab = np.where(mask, lab, 0)
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
    order = np.argsort(sizes)[::-1]
    return [(lab == (int(k) + 1), int(sizes[k])) for k in order if sizes[k] >= least]


def mass_frame(base, mask=None, unread=None) -> dict:
    """体の点が無いときの目印: 主役と大きな物の塊、主役の枠、足元（絵の中なら）。人物の骨組みは作らない"""
    from atelier.ai import phase_tools as pt
    w, h = base.size
    if mask is None:
        mask = pt.subject_mask(base.convert("RGB"))
    unread = list(unread or []) + ["人物の骨組み（体の点が読めません）"]
    if not mask_reliable(mask):   # 紙が無地でない土台: 絵の真ん中 7 割を、行ごとの左右の縁の背景の色と比べて取り直す
        mask = local_mask(base, w * 0.15, w * 0.85, 0, h)
    if not mask_reliable(mask):
        return {"kind": "mass", "size": (w, h), "subject": None, "subject_box": None, "masses": [], "feet_y": None,
                "elements": {}, "unread": unread + ["主役の形（背景と分けられません）"], "measured": {}}
    comps = _components(mask, 20)
    main = comps[0][0] if comps else mask
    masses = [main] + [c for c, n in comps[1:4] if n >= MASS_LEAST * comps[0][1]]
    sbox = _box(main)
    feet_y = float(sbox[3]) if sbox[3] < h - EDGE_MARGIN else None
    return {"kind": "mass", "size": (w, h), "subject": main, "subject_box": sbox, "masses": masses, "feet_y": feet_y,
            "elements": {"subject": {"box": sbox}}, "unread": unread, "measured": {}}
