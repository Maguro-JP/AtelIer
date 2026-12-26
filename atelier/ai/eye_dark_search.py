"""人物の絵の両目の瞳を、明るさだけで探す（暗い塊の探し方）。円と色で探す eye_finder とは別の探し方で、答えを照らし合わせるのに使う。

この探し方だけで目を決めると、本物の絵 219 枚で、前髪の先・眉・まつ毛を瞳とした物が 56 個あった（B-717）。答えはそのまま使わず、
eye_judge が、ほかの探し方も同じ所を指す目だけを採る。"""
from __future__ import annotations

from atelier.ai.phase_tools import (EYE_DARK, EYE_HAIR, EYE_OPEN, EYE_PUPIL_LEAST, EYE_PUPIL_MOST, EYE_SEEK_DOWN, EYE_SEEK_SIDE,
                                    EYE_SEEK_UP, _brow_like, _eye_blobs, _pupil, luminance)

EYE_PAIR_PAD = 0.8     # 両目を一緒に探す窓: 両目の点の外へ、目の距離のこの倍まで見る（体の点の目の幅は本物の絵で実際の 0.7〜1.4 倍。私の推測）
EYE_PAIR_TILT = 0.4    # 両目を一緒に探す: 2 つの瞳の縦のずれが横の離れのこの倍を超える組は目ではない（私の推測）
EYE_PAIR_SIZE = 2.5    # 両目を一緒に探す: 2 つの瞳の面積の比がこれを超える組は目ではない（私の推測）


def search(image, left, right) -> list:
    """両目（体の点 left, right の順）の、瞳の真ん中に置いた囲み。見つからない目は None。
    体の点の目は当たりとして使い、その上下で、肌より暗く、まつ毛や髪の筋より太く、窓の縁に触れない塊（瞳）を探す"""
    import numpy as np
    (lx, ly), (rx, ry) = left, right
    d = float(np.hypot(lx - rx, ly - ry))
    L = luminance(image)
    h, w = L.shape
    # 肌の明るさ: 両目の間から下（鼻の所）。体の点が眉の高さでも目の高さでも、ここは肌
    mx, my = (lx + rx) / 2.0, (ly + ry) / 2.0
    skin = float(np.median(L[int(max(0, my + 0.45 * d)):int(min(h, my + 0.9 * d)), int(max(0, mx - 0.2 * d)):int(min(w, mx + 0.2 * d))]))
    r = max(3, int(abs(lx - rx) * 0.3))
    out = [_seek_eye(L, px, py, d, r, skin, w, h) for px, py in (left, right)]
    if None in out:
        # 体の点の目の幅が実際の目より狭い・広い絵では、片目ずつの窓と大きさで瞳を見つけられない。両目を一緒に広い窓で探し直す
        out = _seek_pair(L, left, right, d, skin, w, h) or out
    return out


def _seek_pair(L, left, right, d, skin, w, h):
    """両目を 1 つの広い窓（両目の点の外へ目の距離の EYE_PAIR_PAD 倍）で一緒に探す。瞳らしい塊の中から、横に並んだ
    （縦のずれが横の離れの EYE_PAIR_TILT 倍以下）、大きさの近い（EYE_PAIR_SIZE 倍以内）2 つを、目の距離に一番近い離れで選ぶ。
    返すのは体の点の順（left, right）に合わせた 2 つの囲み。無ければ None"""
    import numpy as np
    (lx, ly), (rx, ry) = left, right
    pad = EYE_PAIR_PAD * d
    x0, x1 = int(max(0, min(lx, rx) - pad)), int(min(w, max(lx, rx) + pad))
    y0, y1 = int(max(0, min(ly, ry) - pad)), int(min(h, max(ly, ry) + pad * 1.5))
    if x1 - x0 < 12 or y1 - y0 < 12:
        return None
    blobs = []
    for size in (d * 0.7, d, d * 1.4):
        r = max(3, int(size * 0.3))
        for area, m in _eye_blobs(L, (x0, y0, x1, y1), skin * EYE_DARK, 6, max(2, int(round(2 * r * EYE_HAIR))),
                                  max(1, int(round(2 * r * EYE_OPEN))), sizes=(EYE_PUPIL_LEAST * size, EYE_PUPIL_MOST * size)):
            ys, xs = np.nonzero(m)
            blobs.append((area, (xs.min() + xs.max() + 1) / 2.0 + x0, (ys.min() + ys.max() + 1) / 2.0 + y0, r))
    best = None
    for i, a in enumerate(blobs):
        for b in blobs[i + 1:]:
            dx, dy = abs(a[1] - b[1]), abs(a[2] - b[2])
            if dx < 2 * max(a[3], b[3]) or dy > dx * EYE_PAIR_TILT:
                continue
            if max(a[0], b[0]) > EYE_PAIR_SIZE * min(a[0], b[0]):
                continue
            score = abs(dx - d) / d - 0.1 * min(a[0], b[0]) / max(1.0, d * d * 0.05)
            if best is None or score < best[0]:
                best = (score, a, b)
    if best is None:
        return None
    _s, a, b = best
    r = max(3, int(abs(a[1] - b[1]) * 0.3))
    boxes = []
    for _area, cx, cy, _r in (a, b):
        box = (int(round(cx - r)), int(round(cy - r)), int(round(cx + r)), int(round(cy + r)))
        box = (max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3]))
        if _pupil(L, box, sure=True, person=True) is None:
            return None
        boxes.append(box)
    # 体の点の順にそろえる（left の点に近い方を先に）
    if (lx < rx) != (a[1] < b[1]):
        boxes.reverse()
    return boxes


def _seek_eye(L, px, py, d, r, skin, w, h):
    """体の点の目（px, py）の周りの窓で瞳を探し、瞳の真ん中に置いた半径 r の囲みを返す。無ければ None。
    d は窓と瞳の大きさを決める目の距離"""
    import numpy as np
    x0, x1 = int(max(0, px - EYE_SEEK_SIDE * d)), int(min(w, px + EYE_SEEK_SIDE * d))
    y0, y1 = int(max(0, py - EYE_SEEK_UP * d)), int(min(h, py + EYE_SEEK_DOWN * d + r))
    found = None
    if x1 - x0 >= 6 and y1 - y0 >= 6:
        cands = _eye_blobs(L, (x0, y0, x1, y1), skin * EYE_DARK, 6, max(2, int(round(2 * r * EYE_HAIR))),
                           max(1, int(round(2 * r * EYE_OPEN))), sizes=(EYE_PUPIL_LEAST * d, EYE_PUPIL_MOST * d), tall=True)
        # 大きい塊のうち、一番下にある物を目にする（前髪の切れ端は目より上にある）
        # 眉（すぐ下に目の暗い所がある塊）は外す。目の暗い所が瞳として採れない絵（瞳が太いまつげと一つながり）で、
        # 上の眉の塊だけが残り、そこを瞳とみて光の点を眉に置いた（剣士 832×1216。B-439）
        dark = L[y0:y1, x0:x1] < skin * EYE_DARK
        cands = [(a, m) for a, m in cands if not _brow_like(dark, m)]
        most = max((a for a, _m in cands), default=0)
        rows = []
        for area, m in cands:
            if area * 2 < most:
                continue
            ys, xs = np.nonzero(m)
            rows.append((int(ys.max()), (xs.min() + xs.max() + 1) / 2.0 + x0, (ys.min() + ys.max() + 1) / 2.0 + y0))
        for _bottom, cx, cy in sorted(rows, reverse=True):
            box = (int(round(cx - r)), int(round(cy - r)), int(round(cx + r)), int(round(cy + r)))
            box = (max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3]))
            # 置き直した囲みで、検品と直しが使う瞳の探し方（_pupil）が瞳を見つけることを確かめる
            if _pupil(L, box, sure=True, person=True) is not None:
                found = box
                break
    return found
