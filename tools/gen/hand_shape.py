"""手の形（輪郭と骨組み）から指先を数える読み方。手の 21 点の位置で指を切る読み方（hands.count_fingers）とは別の読み手。

21 点の読み方は、点が指からずれると「2 本にしか見えない」「切った線ごとに数が揺れる」と言い、崩れていない手を崩れと読んだ
（固定の見本の崩れていない手 83 本のうち 55 本）。ここでは点を指を切る所に使わず、手の形そのものから数える。
点を使うのは、手の形の塊を選ぶ種（手のひらの真ん中）と、手首の向き（手首の側の外形を指先と数えない）の 2 つだけ。

手の形の作り方（色の絵だけ）: 手のひらの真ん中を手の種、はっきり肌でない画素と、切り出しの縁の帯で手のひらと明るさの違う
画素を背景の種にして、色の段差と墨の線（明るさの閉じとの差）を高さにした watershed で分ける。手首より腕の側は切り落とす。
アニメの絵では、付いた指の間と、手と肌に近い背景の間に線が引かれているので、線を壁にすると背景にもにじみにくい。
数え方（3 つ）:
- tips: 外形を 1 周たどり、手のひらの真ん中からの距離の山を数える（距離変換で求めた手のひらの半径に対する際立ち）。
- rings: 手のひらの真ん中を中心に、手のひらの半径の何倍かの円を引き、手の形を横切る弧の数を数える。
- ends: 骨組み（細線化）の短い枝を刈り込み、手のひらの円の外の端点を数える。
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

HUE_MOST = 0.035    # 肌の色とみる色合いの差（r/和、g/和）。hands.HUE_MOST より少し広い（私の推測）
SHADE_LEAST = 0.45  # 肌の色とみる明るさの下限（手のひらの明るさの倍）
LIGHT_MOST = 1.25   # 肌の色とみる明るさの上限
WRIST_SECTOR = 50   # 手首の向きから左右この角度の中の外形は指先と数えない（度）
PROM = 0.35         # 指先の山の際立ち（手のひらの半径の倍）
FAR = 1.5           # 指先は手のひらの真ん中から手のひらの半径のこの倍より遠い
RING_KS = (1.6, 1.9, 2.2)   # 弧を数える円の半径（手のひらの半径の倍）
PRUNE = 0.6         # 骨組みの枝のうち、手のひらの半径のこの倍より短い物を刈り込む


def _palm_center(lm):
    return np.mean([lm[k] for k in (0, 5, 9, 13, 17)], axis=0)


BAND = 0.08        # 切り出しの縁の帯（一辺のこの割合）のうち、手のひらの色からはっきり外れた画素を背景の種にする
STRICT_LUM = (0.88, 1.14)   # 縁の帯で「手のひらと同じ色」とみる明るさの幅（指先が縁に掛かった手で、指を背景の種にしない）
STRICT_HUE = 0.02
FAR_LUM = (0.3, 1.45)   # 手のひらの色から、明るさがこの幅の外か、色合いが FAR_HUE より離れた画素は、はっきり手でない（背景の種）。
FAR_HUE = 0.08          # 影の掛かった指は赤みが強く（色合いの差 0.04〜0.06）、HUE_MOST の外でも手として残す（私の推測）


def skin_shape(a, lm):
    """色の絵の手の形（真偽の配列）と、手のひらの色。作れなければ (None, 色)。
    肌に近い背景（ベージュ・灰色）は、色合いが手のひらと同じで明るさだけが違い、影を許す肌の色の決まりでは背景も手と読んだ。
    そこで、手のひらの真ん中を手の種、肌の色でない所と、縁の帯の手のひらと明るさの違う所を背景の種にして、色の段差（輪郭）で
    分ける（watershed）。手と背景の境は、肌に近い背景でも段差（と墨の線）がいちばん強い所になる"""
    from skimage.segmentation import watershed
    a = np.asarray(a, float)
    h, w, _ = a.shape
    c = _palm_center(lm)
    palm = float(np.linalg.norm(np.asarray(lm[9]) - np.asarray(lm[0]))) or 1.0
    yy, xx = np.mgrid[0:h, 0:w]
    core = (xx - c[0]) ** 2 + (yy - c[1]) ** 2 <= (palm * 0.3) ** 2
    if core.sum() < 10:
        return None, None
    col = np.median(a[core], axis=0)
    tot = a.sum(2) + 1e-6
    ct = col.sum() + 1e-6
    lum = tot / ct
    hue = np.maximum(np.abs(a[..., 0] / tot - col[0] / ct), np.abs(a[..., 1] / tot - col[1] / ct))
    skin = (lum >= SHADE_LEAST) & (lum <= LIGHT_MOST) & (hue <= HUE_MOST)
    strict = (lum >= STRICT_LUM[0]) & (lum <= STRICT_LUM[1]) & (hue <= STRICT_HUE)
    b = max(4, int(min(h, w) * BAND))
    band = np.zeros((h, w), bool)
    band[:b] = band[-b:] = True
    band[:, :b] = band[:, -b:] = True
    sm = ndimage.gaussian_filter(a, sigma=(1, 1, 0))
    grad = sum(np.hypot(ndimage.sobel(sm[..., k], 0), ndimage.sobel(sm[..., k], 1)) for k in range(3))
    gray = a.mean(2)
    ridge = ndimage.grey_closing(gray, size=(7, 7)) - gray
    elev = grad / (grad.max() or 1.0) + np.clip(ridge / 60.0, 0, 1)
    markers = np.zeros((h, w), np.int32)
    far = (lum < FAR_LUM[0]) | (lum > FAR_LUM[1]) | (hue > FAR_HUE)
    markers[far | (band & ~strict)] = 1
    markers[_cut_wrist(np.ones((h, w), bool), lm) == 0] = 1
    markers[core & skin] = 2
    lab = watershed(elev, markers)
    m = lab == 2
    m = ndimage.binary_opening(m, iterations=1)
    return _pick(m, c), col


def _cut_wrist(m, lm):
    """手首の点を通り、手首から中指の付け根への向きに直角な線より腕の側を外す（手の形が腕や体へ広がらないように）"""
    h, w = m.shape
    w0 = np.asarray(lm[0], float)
    up = np.asarray(lm[9], float) - w0
    up = up / (np.linalg.norm(up) or 1.0)
    yy, xx = np.mgrid[0:h, 0:w]
    side = (xx - w0[0]) * up[0] + (yy - w0[1]) * up[1]
    return m & (side >= 0)


def _pick(m, c):
    lab, n = ndimage.label(m)
    if n == 0:
        return None
    h, w = m.shape
    cx, cy = int(np.clip(c[0], 0, w - 1)), int(np.clip(c[1], 0, h - 1))
    k = lab[cy, cx]
    if k == 0:   # 真ん中が線か影の上: 真ん中に一番近い塊
        ys, xs = np.nonzero(lab)
        j = int(np.argmin((xs - cx) ** 2 + (ys - cy) ** 2))
        if (xs[j] - cx) ** 2 + (ys[j] - cy) ** 2 > 30 ** 2:
            return None
        k = lab[ys[j], xs[j]]
    return ndimage.binary_fill_holes(lab == k)


def _angle_ok(xs, ys, c, wrist_dir):
    ang = np.arctan2(ys - c[1], xs - c[0])
    d = np.abs((ang - wrist_dir + np.pi) % (2 * np.pi) - np.pi)
    return d > np.radians(WRIST_SECTOR)


def count_shape(mask, lm):
    """手の形から指先を数える。{"tips", "rings", "ends", "r", "area", "edge"} を返す（数えられない値は None）"""
    from scipy.signal import find_peaks
    from skimage import measure, morphology
    h, w = mask.shape
    out = {"tips": None, "rings": [], "ends": None, "r": 0.0, "area": float(mask.mean()), "edge": 0.0}
    border = np.concatenate([mask[0], mask[-1], mask[:, 0], mask[:, -1]])
    out["edge"] = round(float(border.mean()), 3)
    if mask.sum() < 200:
        return out
    dt = ndimage.distance_transform_edt(mask)
    # 手のひらの真ん中: 点の手のひらの真ん中に近い所の距離変換の山（指の付け根の塊や腕の太い所を選ばない）
    c0 = _palm_center(lm)
    palm = float(np.linalg.norm(np.asarray(lm[9]) - np.asarray(lm[0]))) or 1.0
    yy, xx = np.mgrid[0:h, 0:w]
    near = (xx - c0[0]) ** 2 + (yy - c0[1]) ** 2 <= (palm * 0.6) ** 2
    dd = np.where(near, dt, 0)
    if dd.max() <= 0:
        dd = dt
    cy, cx = np.unravel_index(int(np.argmax(dd)), dd.shape)
    r = float(dd[cy, cx])
    out["r"] = round(r, 1)
    if r < 6:
        return out
    c = np.array([cx, cy], float)
    wv = np.asarray(lm[0], float) - c
    wrist_dir = float(np.arctan2(wv[1], wv[0]))
    # tips: 外形の距離の山
    cs = measure.find_contours(np.pad(mask, 1).astype(float), 0.5)
    if cs:
        ct = max(cs, key=len) - 1
        ys, xs = ct[:, 0], ct[:, 1]
        d = np.hypot(xs - c[0], ys - c[1]) / r
        okang = _angle_ok(xs, ys, c, wrist_dir)
        onedge = (xs <= 1) | (ys <= 1) | (xs >= w - 2) | (ys >= h - 2)
        prof = np.where(okang & ~onedge, d, 0.0)
        # 輪なので、一番低い所から始めて端の山を切らない
        s = int(np.argmin(prof))
        prof = np.roll(prof, -s)
        pk, _ = find_peaks(np.concatenate([[0], prof, [0]]), prominence=PROM, height=FAR,
                           distance=max(3, len(prof) // 60))
        out["tips"] = int(len(pk))
    # rings: 円を横切る弧の数
    for k in RING_KS:
        th = np.linspace(-np.pi, np.pi, 720, endpoint=False)
        px, py = c[0] + np.cos(th) * r * k, c[1] + np.sin(th) * r * k
        inside = (px >= 0) & (py >= 0) & (px < w) & (py < h)
        v = np.zeros(len(th), bool)
        v[inside] = mask[py[inside].astype(int), px[inside].astype(int)]
        d = np.abs((th - wrist_dir + np.pi) % (2 * np.pi) - np.pi)
        v &= d > np.radians(WRIST_SECTOR)
        # 輪の上の True の続きの数（輪の始まりと終わりはつながる）
        if v.all():
            runs = 1
        else:
            s = int(np.argmin(v))
            vv = np.roll(v, -s)
            runs = int(np.sum(vv[1:] & ~vv[:-1]))
        out["rings"].append(runs)
    # ends: 骨組みの端点
    sk = morphology.skeletonize(mask)
    sk = _prune(sk, PRUNE * r)
    ey, ex = _endpoints(sk)
    far = np.hypot(ex - c[0], ey - c[1]) > 1.3 * r
    okang = _angle_ok(ex, ey, c, wrist_dir)
    out["ends"] = int(np.sum(far & okang))
    return out


_NB = np.array([[1, 1, 1], [1, 0, 1], [1, 1, 1]])


def _endpoints(sk):
    n = ndimage.convolve(sk.astype(int), _NB, mode="constant")
    return np.nonzero(sk & (n == 1))


def _prune(sk, length, rounds=3):
    """端点から分かれ目までの枝のうち length より短い物を消す。何回か繰り返す"""
    sk = sk.copy()
    h, w = sk.shape
    for _ in range(rounds):
        n = ndimage.convolve(sk.astype(int), _NB, mode="constant")
        ends = list(zip(*np.nonzero(sk & (n == 1))))
        removed = False
        for y, x in ends:
            path = [(y, x)]
            seen = {(y, x)}
            cy, cx = y, x
            while True:
                nb = [(cy + dy, cx + dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                      if (dy or dx) and 0 <= cy + dy < h and 0 <= cx + dx < w and sk[cy + dy, cx + dx] and (cy + dy, cx + dx) not in seen]
                if len(nb) != 1:
                    break
                cy, cx = nb[0]
                seen.add((cy, cx))
                nn = n[cy, cx]
                if nn >= 3:   # 分かれ目に着いた
                    break
                path.append((cy, cx))
                if len(path) > length:
                    break
            if len(path) <= length and len(nb) == 1:
                for p in path:
                    sk[p] = False
                removed = True
        if not removed:
            break
    return sk


def shape_read(a, lm):
    """448 の正方形の切り出し a（色の絵）と点 lm から、手の形を作って数える。{作り方: 数え} を返す。
    線の絵は読まない（線の絵では試していない。hands.read は線の絵の切り出しをここへ渡さない）"""
    out = {}
    for how, mask in (("ws", skin_shape(a, lm)[0]),):
        out[how] = {"tips": None, "rings": [], "ends": None} if mask is None else count_shape(mask, lm)
    return out


def _ring_mid(v):
    rings = sorted(v.get("rings") or [])
    return rings[len(rings) // 2] if rings else 0


def five(f) -> bool:
    """3 つの数え方がそろって 5: 外形の距離の山、刈り込んだ骨組みの端点、円を横切る弧の数の真ん中の値。
    山と端点の 2 つだけで 5 とみると、指をくっつけた手・指を写した手を 5 本と読むことがあった"""
    v = f.get("ws") or {}
    return v.get("tips") == 5 and v.get("ends") == 5 and _ring_mid(v) == 5


def many(f) -> bool:
    """6 本以上と読んだか（外形の山か、骨組みの端点か、円を横切る弧の数の真ん中の値が 6 以上）。6 本指の手を見逃さないための拒否"""
    v = f.get("ws") or {}
    return (v.get("tips") or 0) >= 6 or (v.get("ends") or 0) >= 6 or _ring_mid(v) >= 6
