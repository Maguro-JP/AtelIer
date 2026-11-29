"""指を 1 本ずつ数える。思考の模型（画像を読む形）と、画素で数える方法（輪郭の先の数）の 2 つで数えて比べる。

小さい模型に「指は何本か」と一度に聞くと、崩れていない手も「6 本」「4 本」と言い切った（vision-probe 46249811446）。
人は 1 本ずつ指でさして数える。ここでも、輪郭の先の候補に番号を振った絵を見せ、1 本ずつ「これは指の先か」を確かめさせて足し上げる。
画素の数えと思考の模型の数えが食い違ったら、判らないとして拡大して数え直し、それでも食い違えば判らない（unknown）を返す。
数を推測で埋めない。
"""
from __future__ import annotations

import json
import re

REZOOM = 2.0        # 食い違ったときに拡大し直す倍率


def _np(img):
    import numpy as np
    return np.asarray(img.convert("RGB"), dtype=np.int16)


def hand_mask(img):
    """手の形の真偽の配列。切り出しの真ん中の色に近い、真ん中につながった塊（切り出しは手の囲みの拡大なので、真ん中は手の上）"""
    import numpy as np
    from scipy import ndimage
    a = _np(img)
    h, w, _ = a.shape
    c = a[h * 2 // 5: h * 3 // 5, w * 2 // 5: w * 3 // 5].reshape(-1, 3)
    ref = np.median(c, axis=0)
    corners = np.concatenate([a[:4, :4].reshape(-1, 3), a[:4, -4:].reshape(-1, 3), a[-4:, :4].reshape(-1, 3), a[-4:, -4:].reshape(-1, 3)])
    bg = np.median(corners, axis=0)
    gap = max(24.0, float(np.abs(ref - bg).max()) * 0.5)
    m = np.abs(a - ref).max(axis=2) <= gap
    m = ndimage.binary_opening(m, iterations=1)
    lab, n = ndimage.label(m)
    if not n:
        return m
    keep = lab[h // 2, w // 2]
    if keep == 0:
        sizes = ndimage.sum(m, lab, range(1, n + 1))
        keep = int(np.argmax(sizes)) + 1
    return ndimage.binary_fill_holes(lab == keep)


RINGS = (1.5, 1.75, 2.0, 2.3)   # 掌の半径の何倍の輪で指を横切るか（私の推測）


def _arcs(m, cy, cx, rad):
    """中心 (cx, cy)・半径 rad の輪が手の形を横切る弧。[(始まりの角, 終わりの角, 真ん中の点)]"""
    import numpy as np
    k = max(90, int(2 * np.pi * rad / 2))
    t = np.linspace(-np.pi, np.pi, k, endpoint=False)
    x = np.round(cx + rad * np.cos(t)).astype(int)
    y = np.round(cy + rad * np.sin(t)).astype(int)
    ok = (x >= 0) & (y >= 0) & (x < m.shape[1]) & (y < m.shape[0])
    on = np.zeros(k, bool)
    on[ok] = m[y[ok], x[ok]]
    if on.all() or not on.any():
        return []
    s0 = int(np.argmin(on))   # 外れた所から回り始める（始まりと終わりでつながる弧を割らない）
    on, t, x, y = (np.roll(v, -s0) for v in (on, t, x, y))
    arcs, cur = [], []
    for i in range(k):
        if on[i]:
            cur.append(i)
        elif cur:
            arcs.append(cur)
            cur = []
    if cur:
        arcs.append(cur)
    return [(len(c), (int(x[c[len(c) // 2]]), int(y[c[len(c) // 2]]))) for c in arcs if len(c) >= 2]


def tips(img, mask=None) -> list[tuple[int, int]]:
    """指の候補の点。掌の中心（距離変換の最大）の周りに輪を描き、輪が手の形を横切る弧を指とみなす。
    いちばん幅の広い弧が他の弧の中ほどの幅より十分広ければ、手首・袖として外す。輪ごとの数の最頻値の輪の点を返す"""
    import numpy as np
    from collections import Counter
    from scipy import ndimage
    m = hand_mask(img) if mask is None else mask
    if m.sum() < 30:
        return []
    dist = ndimage.distance_transform_edt(m)
    cy, cx = np.unravel_index(int(np.argmax(dist)), dist.shape)
    r = float(dist.max())
    found = []
    for q in RINGS:
        arcs = _arcs(m, cy, cx, r * q)
        if len(arcs) >= 2:
            widths = sorted(w for w, _p in arcs)
            wide = max(arcs, key=lambda a: a[0])
            if wide[0] > 1.8 * widths[len(widths) // 2]:
                arcs = [a for a in arcs if a is not wide]
        found.append([p for _w, p in arcs])
    if not found:
        return []
    best = Counter(len(f) for f in found).most_common(1)[0][0]
    return next(f for f in found if len(f) == best)


def pixel_count(img) -> int:
    """画素で数えた指の先の数"""
    return len(tips(img))


def blob_count(img) -> int:
    """白い紙の上の点・線・棒の数（つながった塊の数）"""
    from scipy import ndimage
    a = _np(img)
    m = a.max(axis=2) - a.min(axis=2) > 40   # 色のある所
    m |= a.mean(axis=2) < 128                # 暗い所
    _lab, n = ndimage.label(ndimage.binary_opening(m))
    return int(n)


def numbered(img, pts):
    """候補の点に番号を振った絵（1 本ずつ確かめるときに見せる）"""
    from PIL import ImageDraw
    out = img.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    rr = max(6, min(out.size) // 40)
    for k, (x, y) in enumerate(pts, 1):
        d.ellipse([x - rr, y - rr, x + rr, y + rr], outline=(255, 0, 0), width=2)
        d.text((x + rr + 2, y - rr), str(k), fill=(255, 0, 0))
    return out


def _json(reply):
    m = re.search(r"\{.*\}", str(reply), re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


DIRECT = ("How many {what} are in this image? Count carefully. Reply with one JSON object only: "
          '{{"count": number}} or {{"count": "unknown"}} if you cannot tell. /no_think')
ONE = ("The red circle numbered {k} marks one candidate point on the outline of the hand. "
       "Is point {k} the tip of one separate finger or thumb (not a knuckle, not the wrist, not the sleeve, not a gap)? "
       'Reply with one JSON object only: {{"answer": "yes"}}, {{"answer": "no"}} or {{"answer": "unknown"}}. /no_think')


def direct_count(vision, img, what: str = "fingers"):
    """一度に数えさせる（比べのための今までの聞き方）。数か None（判らない・形に合わない）"""
    d = _json(vision.ask([img], DIRECT.format(what=what), max_tokens=60))
    c = d.get("count") if d else None
    return c if isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 20 else None


def stepwise_count(vision, img, pts=None):
    """1 本ずつ確かめて足し上げる。1 つでも判らない・形に合わない答えがあれば None（推測で埋めない）"""
    pts = tips(img) if pts is None else pts
    shown = numbered(img, pts)
    n = 0
    for k in range(1, len(pts) + 1):
        d = _json(vision.ask([shown], ONE.format(k=k), max_tokens=40))
        a = d.get("answer") if d else None
        if a not in ("yes", "no"):
            return None
        n += a == "yes"
    return n


def count_fingers(vision, img) -> dict:
    """2 つの方法で数えて比べる。そろえば数、食い違えば拡大して数え直し、それでも食い違えば unknown。
    返す欄: count（数か "unknown"）、pixel、thinker、zoomed（拡大し直したか）"""
    from PIL import Image
    got = {"pixel": pixel_count(img), "thinker": None, "zoomed": False}
    if vision is not None and vision.ready():
        got["thinker"] = stepwise_count(vision, img)
    if got["thinker"] is not None and got["thinker"] == got["pixel"]:
        return dict(got, count=got["pixel"])
    big = img.resize((round(img.width * REZOOM), round(img.height * REZOOM)), Image.LANCZOS)
    got.update(zoomed=True, pixel2=pixel_count(big))
    if vision is not None and vision.ready():
        got["thinker2"] = stepwise_count(vision, big)
    if got.get("thinker2") is not None and got["thinker2"] == got["pixel2"]:
        return dict(got, count=got["pixel2"])
    return dict(got, count="unknown")
