"""ラフ画を、鉛筆のストロークの並びとして作る。

前のラフ画は、出来上がった絵（土台）の暗い所を全部線にした絵（phase_tools.rough_from）で、まつ毛やスカートのひだまで入った
なぞり書きだった。ラフは絵の中身を大づかみにした下書きで、大きい形から、軽くゆるく重ねた線で描く
（docs/knowledge/tech/rough-and-atari.md）。

人物の骨組みが読めたとき（body_frame.measure の kind="figure"）は、動きの線 → 頭 → 胸と骨盤 → 腕と脚 → 手と足 →
髪と服の大きなシルエット、の順に線を並べる。顔の中（目・まつ毛・口）、ひだ、指、模様、髪の毛筋は描かない。
読めなかったとき（kind="mass"。物・動物・風景の頼みもここ）は、人物の骨組みを当て推量で描かず、主役と大きな物の塊の
粗く丸めた外形と、構図の線（主役の中心の軸、足元の線）だけを描く。

どの線も主役の枠から頭の高さの 0.3 倍（塊の道では枠の高さの 0.05 倍）より外へ出さない。
乱数は種を固定し、同じ土台からは同じ線になる（試験と測る台の数字を回ごとに変えない）。

phase_tools.rough_from は消さない。模型の入力（アタリの下描きの描き重ね）と検品が測る絵として、内側で今のまま使う。
ここで作るのは、ラフ画のレイヤーに置いて見せる絵と保存する工程の絵だけ。
"""
from __future__ import annotations

import math

from atelier.ai import stroke_shapes as sh

TOOL = "pencil"
COLOR = (90, 90, 90)    # 黒鉛の灰（値は私の推測）
WIDTH_SHARE = 0.004     # 太さは絵の短い辺の 0.4%（私の推測）
MIN_WIDTH = 3.0         # 小さな絵（100 画素前後）でも、粒のある鉛筆の線が紙の白に負けて消えない太さ（私の推測。1.5 では暗い画素が 1% 未満だった）
SEED = 20261206         # 揺れの種（固定）
SILHOUETTE_STEP = 0.3   # 外形の点の間は頭の高さの 0.3 倍以上（細部を拾わない。私の推測）
OUTSIDE_MOST = 0.3      # 線は主役の枠から頭の高さのこの倍より外へ出さない


def _rng(k):
    import numpy as np
    return np.random.default_rng(SEED + k)


def _egg(cx, top, bottom, half_w, narrow_low=0.75, n=40):
    """上が広く下が細い卵形（胸）"""
    cy, ry = (top + bottom) / 2, (bottom - top) / 2
    out = []
    for k in range(n + 1):
        a = -math.pi / 2 + 2 * math.pi * k / n
        y = cy + ry * math.sin(a)
        f = 1.0 if math.sin(a) < 0 else 1.0 - (1.0 - narrow_low) * math.sin(a)
        out.append((cx + half_w * f * math.cos(a), y))
    return out


def _offset(pts, dx, dy):
    return [(x + dx, y + dy) for x, y in pts]


def _side_lines(a, b, ra, rb, bow):
    """関節 a から b までの塊の両側の線（a での半分の太さ ra、b での rb。bow で外へ少しふくらませる）"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / n, dx / n
    out = []
    for side in (1, -1):
        pts = []
        for k in range(7):
            t = k / 6
            r = (ra + (rb - ra) * t) * (1 + bow * math.sin(math.pi * t))
            pts.append((a[0] + dx * t + side * nx * r, a[1] + dy * t + side * ny * r))
        out.append(pts)
    return out


def silhouette(mask, step):
    """塊の大きな外形。重心から放射に一番遠い所を取り、半径をならして丸める（細かい凹凸を拾わない）。点が取れなければ None"""
    import numpy as np
    if mask is None or mask.sum() < 20:
        return None
    ys, xs = np.nonzero(mask)
    cx, cy = float(xs.mean()), float(ys.mean())
    ang = np.arctan2(ys - cy, xs - cx)
    dist = np.hypot(xs - cx, ys - cy)
    span = float(dist.max())
    count = int(max(8, min(32, (2 * math.pi * span * 0.8) / max(step, 1.0))))
    bins = ((ang + math.pi) / (2 * math.pi) * count).astype(int) % count
    r = np.zeros(count)
    for b in range(count):
        sel = bins == b
        r[b] = float(np.percentile(dist[sel], 95)) if sel.any() else 0.0
    if (r == 0).any():
        good = np.nonzero(r)[0]
        if len(good) == 0:
            return None
        r = np.interp(np.arange(count), good, r[good], period=count)
    r = (np.roll(r, 1) + 2 * r + np.roll(r, -1)) / 4   # 角を丸める
    return [(cx + r[b] * math.cos(-math.pi + (b + 0.5) * 2 * math.pi / count),
             cy + r[b] * math.sin(-math.pi + (b + 0.5) * 2 * math.pi / count)) for b in range(count)]


def _hair_arch(mask, frame):
    """髪の大きなシルエット: 頭の真ん中から放射に、主役の形の続く所の端（髪の外の端）を測った弧。左下（頬の横）から頭の上を通って
    右下まで。端は頭の楕円の半径の 0.9〜1.3 倍に収め、隣と中央値でならす（背景の欠片や持ち物の端を拾わない）。
    主役の形が無ければ頭の楕円を少し大きくした弧。点の間は頭の高さの 0.3 倍以上（細部を拾わない）"""
    import numpy as np
    x0, top, x1, chin = frame["head_box"]
    H = frame["head_h"]
    cx, cy = (x0 + x1) / 2, (top + chin) / 2
    rx, ry = (x1 - x0) / 2, (chin - top) / 2
    angles = np.radians(np.arange(135.0, 405.1, 15.0))
    ks = []
    for a in angles:
        k = 1.08
        if mask is not None:
            h, w = mask.shape
            k = 0.9
            gap = 0
            for t in np.arange(0.6, 1.3, 0.02):
                x, y = cx + rx * t * math.cos(a), cy + ry * t * math.sin(a)
                xi, yi = int(round(x)), int(round(y))
                if not (0 <= xi < w and 0 <= yi < h):
                    break
                if mask[yi, xi]:
                    k, gap = t, 0
                else:
                    gap += 1
                    if gap > 2:
                        break
            k = min(1.3, max(0.9, k))
        ks.append(k)
    ks = np.array(ks)
    if len(ks) >= 3:
        pad = np.r_[ks[0], ks, ks[-1]]
        ks = np.array([float(np.median(pad[i:i + 3])) for i in range(len(ks))])
    pts = [(cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)) for a, k in zip(angles, ks)]
    keep = [pts[0]]
    for q in pts[1:-1]:
        if math.hypot(q[0] - keep[-1][0], q[1] - keep[-1][1]) >= H * SILHOUETTE_STEP:
            keep.append(q)
    keep.append(pts[-1])
    return keep


def _run(row, x, reach):
    """真偽の行で、x を含む（無ければ近い）一続きの左右の端。x ± reach の外は見ない"""
    from atelier.ai.body_frame import _run_around
    got = _run_around(row, int(x), int(x - reach), int(x + reach))
    return None if got is None else (float(got[0]), float(got[1]))


def _wear_sides(mask, frame):
    """服の大きなシルエット: 肩から裾までの胴の左右の外形と、裾の線。主役の形の行ごとの胴の幅（肩・腰の幅に収めた）から取る"""
    import numpy as np
    if mask is None:
        return []
    H = frame["head_h"]
    h, w = mask.shape
    shs, hps = frame["shoulders"], frame["hips"]
    y0 = (shs["右"][1] + shs["左"][1]) / 2 + H * 0.1
    hip_y = (hps["右"][1] + hps["左"][1]) / 2
    cx = frame["crotch"][0]
    # 裾: 腰から下へ、脚の間（股の真下）が紙になる所。腰から頭の 0.6 倍より下へは探さない
    hem = hip_y + 0.6 * H
    for y in range(int(hip_y), int(min(h - 1, hip_y + 0.6 * H))):
        if not mask[y, int(min(w - 1, max(0, cx)))]:
            hem = float(y)
            break
    lo_sh, hi_sh = min(shs["右"][0], shs["左"][0]), max(shs["右"][0], shs["左"][0])
    lo_hp, hi_hp = min(hps["右"][0], hps["左"][0]), max(hps["右"][0], hps["左"][0])
    left, right = [], []
    for y in np.arange(y0, hem + 0.1, max(2.0, H * SILHOUETTE_STEP)):
        t = min(1.0, max(0.0, (y - y0) / max(1.0, hip_y - y0)))
        allow = H * (0.15 + 0.35 * max(0.0, (y - hip_y) / max(1.0, hem - hip_y)))
        lo = lo_sh + (lo_hp - lo_sh) * t - allow
        hi = hi_sh + (hi_hp - hi_sh) * t + allow
        row = mask[int(min(h - 1, max(0, y)))]
        run = _run(row, (lo + hi) / 2, (hi - lo) / 2)
        if run is None:
            continue
        left.append((max(lo, run[0]), float(y)))
        right.append((min(hi, run[1]), float(y)))
    if len(left) < 3:
        return []
    return [("服", left), ("服", right), ("服", [left[-1], ((left[-1][0] + right[-1][0]) / 2, left[-1][1] + H * 0.05), right[-1]])]


def strokes(base, frame) -> list:
    """土台と目印（body_frame.measure）から、ラフ画の鉛筆のストロークを描く順に返す"""
    if frame.get("kind") != "figure":
        return mass_strokes(base, frame)
    w, h = base.size
    H = frame["head_h"]
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    bx0, by0, bx1, by1 = frame["subject_box"]
    pad = OUTSIDE_MOST * H
    box = (bx0 - pad, by0 - pad, bx1 + pad, by1 + pad)
    out = []

    def add(pts, what, closed=False, smooth=True):
        pts = sh.spline(pts, closed=closed) if smooth and len(pts) >= 3 else pts
        pts = [(min(box[2], max(box[0], x)), min(box[3], max(box[1], y))) for x, y in pts]
        out.append(sh.stroke(TOOL, COLOR, lw, pts, what, w, h))

    x0, top, x1, chin = frame["head_box"]
    hcx, hcy = (x0 + x1) / 2, (top + chin) / 2
    neck, cr = frame["neck"], frame["crotch"]
    shs, hps = frame["shoulders"], frame["hips"]
    chest_mid = ((shs["右"][0] + shs["左"][0]) / 2, (shs["右"][1] + shs["左"][1]) / 2)
    hip_mid = ((hps["右"][0] + hps["左"][0]) / 2, (hps["右"][1] + hps["左"][1]) / 2)
    # 1. 動きの線: 頭のてっぺんから首、胴の中心を通り、体重を乗せた脚（低い方の足首）まで
    ank = {s: a for s, a in frame["ankles"].items() if a is not None}
    line = [(hcx, top), neck, ((chest_mid[0] + hip_mid[0]) / 2, (chest_mid[1] + hip_mid[1]) / 2), cr]
    if ank:
        line.append(max(ank.values(), key=lambda a: (a[1], -abs(a[0] - cr[0]))))
    add(line, "動きの線")
    # 2. 頭: 楕円を 2 回、少しずらして重ねる
    rx, ry = (x1 - x0) / 2, (chin - top) / 2
    for k in range(2):
        g = _rng(k)
        d = H * (0.02 + 0.02 * k)
        pts = sh.ellipse(hcx + g.uniform(-d, d), hcy + g.uniform(-d, d), rx * (1 + 0.03 * k), ry * (1 - 0.02 * k),
                         turns=1.08, start=-math.pi / 2 + 0.6 * k, wobble=0.03, rng=g)
        add(pts, "頭", smooth=False)
    # 3. 胸（卵形）を 2 回、骨盤を 1 回。どちらも肩の点と腰の点の間に収める
    sh_half = math.hypot(shs["左"][0] - shs["右"][0], shs["左"][1] - shs["右"][1]) / 2
    torso = max(H * 0.5, hip_mid[1] - chest_mid[1])
    chest_top = neck[1]
    chest_bottom = chest_mid[1] + torso * 0.62
    for k in range(2):
        g = _rng(10 + k)
        d = H * (0.02 + 0.02 * k)
        pts = _egg(chest_mid[0] + g.uniform(-d, d), chest_top + g.uniform(-d, d), chest_bottom + g.uniform(-d, d), sh_half * 0.9)
        add(pts, "胸", smooth=False)
    hp_half = math.hypot(hps["左"][0] - hps["右"][0], hps["左"][1] - hps["右"][1]) / 2
    pel_cy = hip_mid[1] - torso * 0.08
    pts = sh.ellipse(hip_mid[0], pel_cy, max(hp_half * 1.25, H * 0.35), max(torso * 0.22, H * 0.25), turns=1.05, wobble=0.03, rng=_rng(20))
    add(pts, "骨盤", smooth=False)
    # 4. 腕と脚: 関節から関節までの塊の両側を、長い線で（点のそろった所だけ）
    limbs = (("上腕", shs, frame["elbows"], 0.15, 0.12), ("前腕", frame["elbows"], frame["wrists"], 0.12, 0.09),
             ("太もも", hps, frame["knees"], 0.24, 0.16), ("すね", frame["knees"], frame["ankles"], 0.15, 0.09))
    for name, a_, b_, ra, rb in limbs:
        for s in ("右", "左"):
            if a_.get(s) is None or b_.get(s) is None:
                continue
            for ln in _side_lines(a_[s], b_[s], ra * H, rb * H, 0.1):
                add(ln, f"{s}{name}")
    # 5. 手は楕円、足は台形（指は描かない）
    for s in ("右", "左"):
        b = frame["hands"].get(s)
        if b is None:
            continue
        add(sh.ellipse((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, max(H * 0.1, (b[2] - b[0]) / 2), max(H * 0.12, (b[3] - b[1]) / 2),
                       turns=1.05, wobble=0.04, rng=_rng(30 + (s == "左"))), f"{s}手", smooth=False)
    for s in ("右", "左"):
        b = frame["feet"].get(s)
        if b is None:
            continue
        fw = b[2] - b[0]
        cx = (b[0] + b[2]) / 2
        quad = [(cx - fw * 0.3, b[1]), (cx + fw * 0.3, b[1]), (cx + fw * 0.5, b[3]), (cx - fw * 0.5, b[3])]
        add(quad + [quad[0]], f"{s}足", smooth=False)
    # 6. 髪と服の大きなシルエット（体の塊より後）
    mask = frame.get("mask")
    hair = _hair_arch(mask, frame)
    for k in range(2):
        d = H * (0.02 + 0.015 * k)
        add(_offset(hair, (-1) ** k * d, d * 0.5), "髪")
    for what, pts in _wear_sides(mask, frame):
        add(pts, what)
    return out


def mass_strokes(base, frame) -> list:
    """体の点が無いときのラフ画: 主役と大きな物の塊の粗く丸めた外形（2 回ずらして重ねる）と、構図の線（中心の軸、足元の線）"""
    w, h = base.size
    sbox = frame.get("subject_box")
    if sbox is None:
        return []
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    bh = max(1.0, sbox[3] - sbox[1])
    pad = 0.05 * bh
    box = (sbox[0] - pad, sbox[1] - pad, sbox[2] + pad, sbox[3] + pad)
    out = []

    def add(pts, what, closed=False):
        pts = sh.spline(pts, closed=closed) if len(pts) >= 3 else pts
        pts = [(min(box[2], max(box[0], x)), min(box[3], max(box[1], y))) for x, y in pts]
        out.append(sh.stroke(TOOL, COLOR, lw, pts, what, w, h))

    cx = (sbox[0] + sbox[2]) / 2
    add([(cx, sbox[1]), (cx, sbox[3])], "中心の軸")
    step = bh * 0.08
    for k, m in enumerate(frame.get("masses") or []):
        ring = silhouette(m, step)
        if ring is None:
            continue
        what = "主役の塊" if k == 0 else "大きな物の塊"
        for j in range(2 if k == 0 else 1):
            d = bh * 0.01 * (j + 1)
            add(_offset(ring, (-1) ** j * d, d * 0.5), what, closed=True)
    if frame.get("feet_y") is not None:
        fy = frame["feet_y"]
        add([(sbox[0] - pad, fy), (sbox[2] + pad, fy)], "足元の線")
    return out
