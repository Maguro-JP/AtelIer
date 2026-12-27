"""線の切れた間に、元の絵の同じ線が続いているかを測る。画面も模型も使わない。

跡の濃さだけで切れ目をつなぐと、木目や毛並み、布のぼんやりした陰のように、どこにでも少しは変化のある所を渡って、元の絵に
無い線ができた。ここでは、線を横切る向きの色の変わり方（どちらの脇が明るいか、筋か段か、どのくらい強いか）を切れた端の
手前で測り、間のどこでも同じ変わり方が続くときだけ、同じ線の続きとみる。
値はどれも私の推測。長さは元の絵の画素。
"""
from __future__ import annotations

import numpy as np

from atelier.dev.pro_flow.line_paths import bow_of, headings, resample

ACROSS = 3.0          # 線を横切って見る、片側の幅
TAIL = 12             # 手前の線の、比べる長さ
LIKE = 0.5            # 続きとみる、手前の線に対する強さと形の揃い方の下限
SHAPE = 0.85          # 弱くなった線を続きとみる、形だけの揃い方の下限（cos）
OWN = 0.7             # 後ろの物が替わった縁とみる、間の中での揃い方の下限
WOBBLE = 0.7          # なめらかに伸びる道とみる、揺れの上限
STRAIGHT = 0.03       # 間がまっすぐとみる、ふくらみ（長さの倍）
CLEAR = 0.7           # 手前の線が、色のほとんど変わらない所にあるとみる、横切る色の変わり方（Lab の二乗平均）
FAINT = 0.3           # 定規で引いたようになめらかに伸びる線で、続きとみる色の変わり方の下限
SLIP = 1.0            # 道が線の芯からずれていてよい幅
JOINT = 3.0           # これより短い間は、画素の抜けとみて測らない
CRISP = 0.65          # 物の境とみる、すぐ脇（2 画素）までの色の変わり方の、離れた所（8 画素）までの変わり方に対する割合


def softened(lab):
    """測る前に、画素のざらつきだけを取った色"""
    from scipy import ndimage as nd
    return [nd.gaussian_filter(lab[..., c], 0.8) for c in range(3)]


def across(q, soft, reach=ACROSS, step=0.5):
    """道の点ごとの、横切る向きの色（点, 位置, 3 色）"""
    from scipy import ndimage as nd
    head = headings(q)
    side = np.stack([-head[:, 1], head[:, 0]], 1)
    r = np.arange(-reach, reach + 0.01, step)
    at = (q[:, None] + r[None, :, None] * side[:, None]).reshape(-1, 2).T
    return np.stack([nd.map_coordinates(c, at, order=1, mode="nearest").reshape(len(q), len(r)) for c in soft], -1)


def likeness(q, start, end, soft, both=True):
    """道 q（元の絵の画素、1 画素おき）の start から end までが、手前の線と同じに見える度合いの、一番弱い所。
    both なら、向こう側の線（end から先）と似ていてもよい。後ろの物が替わって色だけが変わった縁は、間のどこも同じ変わり方で、
    手前の線と同じくらいはっきりしているか、まっすぐ（窓枠や柱）なら続きとみる"""
    if end - start <= JOINT:
        return 1.0
    slip = int(round(SLIP / 0.5))
    seen = across(q, soft, ACROSS + SLIP)
    core = seen[:, slip:-slip]
    best = np.full(end - start, -1.0)
    faint = both or _wobble(q[max(0, start - TAIL):end]) < WOBBLE
    smooth = _wobble(q[max(0, start - TAIL):end + TAIL]) < 0.5 * WOBBLE
    sizes = []
    for part in (core[max(0, start - TAIL):start], core[end:end + TAIL] if both else core[:0]):
        if len(part) >= 4:
            sizes.append(_match(best, seen[start:end], part, slip, faint, FAINT if smooth else CLEAR))
    if sizes and end - start >= TAIL:
        own = np.full(end - start, -1.0)
        size = _match(own, seen[start:end], core[start:end], slip)
        straight = bow_of(q[start:end]) < STRAIGHT * (end - start)
        if size > LIKE * max(sizes) or straight and size > 0:
            best = np.maximum(best, own) if own[1:-1].min() > OWN else best
    meets = 1 if both else int(min(ACROSS + SLIP, len(best) // 3))   # 突き当たる線のきわは、その線の色が混ざる
    inner = best[1:-meets] if len(best) > 4 else best
    return float(inner.min())


def _wobble(q):
    """なめらかな曲線（3 次）からの、道の揺れの最大（画素）。木目や毛並みを渡る道は、濃い所を拾って揺れる"""
    t = np.linspace(-1, 1, len(q))
    return float(max(np.abs(q[:, c] - np.polyval(np.polyfit(t, q[:, c], 3), t)).max() for c in (0, 1)))


def _level(seen):
    """まわりの明るさの傾きを除いた、線そのものの変わり方（点, 位置, 3 色）"""
    r = np.linspace(-1, 1, seen.shape[1])[None, :, None]
    return seen - r * (seen * r).sum(1, keepdims=True) / (r ** 2).sum()


def _match(best, seen, part, slip, faint=False, least=CLEAR):
    """seen の点ごとに、part のふつうの変わり方との揃い方を best へ足し、part の強さを返す。
    faint なら、弱くなっていても、同じ形の変わり方がはっきり残っていれば続きとみる（両側の端が向き合っているときと、手前の線からなめらかに
    伸びる道だけに使う）"""
    from scipy import ndimage as nd
    usual = np.median(part, axis=0)
    usual = usual - usual.mean(axis=0)
    size = float((usual ** 2).sum())
    if size < CLEAR ** 2 * len(usual):
        return 0.0
    for k in range(2 * slip + 1):
        now = seen[:, k:k + len(usual)]
        now = nd.gaussian_filter1d(now - now.mean(axis=1, keepdims=True), 1.5, axis=0, mode="nearest")
        along = (now * usual).sum((1, 2))
        np.maximum(best, along / size, out=best)
        if faint:
            for a, b in ((now, usual), (_level(now), _level(usual[None])[0])):
                power = (a ** 2).sum((1, 2))
                same = (a * b).sum((1, 2)) / np.sqrt(np.maximum(power * (b ** 2).sum(), 1e-9)) > SHAPE
                best[same & (power > least ** 2 * len(usual))] = 1.0
    return size


def goes_on(q, start, end, soft, both=True):
    return likeness(q, start, end, soft, both) > LIKE


def same_line(soft, unit):
    """`line_paths.bridge` と `reach_out` に渡す、つないでよいかの見分け。(手前の線, 間の点, 向こうの線か None) を受け取る。
    unit は道の座標が元の絵の何倍か"""
    def check(before, run, after=None):
        parts = [resample((p + 0.5) / unit - 0.5) for p in (before[-TAIL * unit * 2:], np.concatenate([before[-1:], run]),
                                                            *([after[:TAIL * unit * 2]] if after is not None else []))]
        q = np.concatenate([p if i == 0 else p[1:] for i, p in enumerate(parts)])
        start = len(parts[0])
        return goes_on(q, start, start + len(parts[1]) - 1, soft, after is not None)
    return check


def crisp(q, soft):
    """道の点ごとの、境のはっきりさ。布の丸みのようなぼんやりした陰は、離れた所までだらだらと変わる"""
    seen = across(q, soft, 8.0, 1.0)
    near = np.max([np.linalg.norm(seen[:, 10 + k] - seen[:, 6 + k], axis=1) for k in (-1, 0, 1)], axis=0)
    return near / np.maximum(np.linalg.norm(seen[:, 16] - seen[:, 0], axis=1), 1e-3)
