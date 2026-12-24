"""アタリの線を先に画面へ渡したあと、裏で直した元の絵に合わせて、変わった所の線だけを新しくする。

前は、元の絵の手・足・顔の描き直しが全部済むまでアタリの線を 1 本も引かず、画面の筆が 2 時間近く止まって見えた（B-563）。
線を先に引くと、元の絵を直した所の線だけが古くなる。全部を測り直した線に替えると、直していない所の線まで 1〜2 画素ずれて
引き直しになるので、直した所に掛かり、かつ形が変わった線だけを替える。
"""
from __future__ import annotations

import math

GROW_SHARE = 0.01    # 直した所を広げる幅（絵の短い辺に対する割合。線の太さと縁のにじみ。私の推測）
SAME_WIDTHS = 0.5    # 組になる線の離れが、線の太さのこの倍より小さければ同じ線とみる（測り直しの揺れ。私の推測）
SAMPLES = 24         # 線の離れを比べる点の数


def changed(old, new):
    """2 枚の元の絵で画素が違う所（少し広げた bool の配列）。大きさが違えば全部"""
    import numpy as np
    from PIL import Image, ImageFilter
    if old.size != new.size:
        return np.ones((new.height, new.width), bool)
    diff = np.asarray(old.convert("RGB")) != np.asarray(new.convert("RGB"))
    mask = Image.fromarray(diff.any(axis=2).astype(np.uint8) * 255)
    grow = max(1, round(min(new.size) * GROW_SHARE))
    return np.asarray(mask.filter(ImageFilter.MaxFilter(2 * grow + 1))) > 0


def _path(line, count=None):
    """線の点を等しい間で取り直す（count が無ければ 1 画素ほどの間）。2 点だけの長い線も、途中の画素まで見る"""
    pts = [(float(p[0]), float(p[1])) for p in line["points"]]
    lengths = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
    total = sum(lengths)
    if total <= 0:
        return [pts[0]] * (count or 1)
    count = count or max(2, int(total) + 1)
    out, k, done = [], 0, 0.0
    for j in range(count):
        at = total * j / (count - 1)
        while k < len(lengths) - 1 and done + lengths[k] < at:
            done += lengths[k]
            k += 1
        t = min(1.0, max(0.0, (at - done) / lengths[k])) if lengths[k] else 0.0
        a, b = pts[k], pts[k + 1]
        out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def touches(line, area) -> bool:
    """線が area（bool の配列）の中を通るか"""
    h, w = area.shape
    return any(0 <= int(x) < w and 0 <= int(y) < h and area[int(y), int(x)] for x, y in _path(line))


def _apart(a, b):
    """2 本の線の、離れの平均と最大（向きが逆でも同じ線とみる）"""
    best = None
    for q in (b, b[::-1]):
        d = [math.dist(m, n) for m, n in zip(a, q)]
        got = (sum(d) / len(d), max(d))
        best = got if best is None or got < best else best
    return best


def same(a, b) -> bool:
    """測り直しの揺れのほかは同じ線か（同じ物の線で、いちばん離れた所でも線の太さの SAME_WIDTHS 倍まで）"""
    return a["what"] == b["what"] and \
        _apart(_path(a, SAMPLES), _path(b, SAMPLES))[1] <= SAME_WIDTHS * float(a.get("width") or 1.0)


def merge(old, new, area):
    """前に引いた線 old と、直した元の絵から測り直した線 new から、これからの線を作る。返すのは (線, 消えた線, 新しく引く線)。
    同じ物の線（what）どうしを近い順に組にし、直した所 area に掛かって形も変わった組だけを新しい線にする。
    相手の無い線は、area に掛かる物だけを消す・足す"""
    pairs, used_old, used_new = {}, set(), set()
    old_at, new_at = [_path(line, SAMPLES) for line in old], [_path(line, SAMPLES) for line in new]
    near = sorted((_apart(old_at[i], new_at[j]), i, j) for i, a in enumerate(old) for j, b in enumerate(new)
                  if a["what"] == b["what"])
    for gap, i, j in near:
        if i not in used_old and j not in used_new:
            used_old.add(i)
            used_new.add(j)
            pairs[i] = (j, gap[1])
    out, gone, fresh = [], [], []
    for i, line in enumerate(old):
        if i not in pairs:
            (gone if touches(line, area) else out).append(line)
            continue
        j, gap = pairs[i]
        if gap > SAME_WIDTHS * float(line.get("width") or 1.0) and (touches(line, area) or touches(new[j], area)):
            out.append(new[j])
            gone.append(line)
            fresh.append(new[j])
        else:
            out.append(line)
    for j, line in enumerate(new):
        if j not in used_new and touches(line, area):
            out.append(line)
            fresh.append(line)
    return out, gone, fresh
