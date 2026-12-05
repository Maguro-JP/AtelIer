"""絵の面の崩れの検品: 透けた脚、頼んでいない崩れた文字（署名のような文字）、左右で違う目の色、画面の端の縦の筋。

どれも人が一目で気づくのに、前の検品には物差しが無く、崩れのある絵が「崩れは見つかりませんでした」で通っていた。
物差しの数字は本物の工程の絵で測って決めた（docs/knowledge/picture-flaws.md）。境の値はどれも私の推測で、
見本が増えたら測り直す。どの関数も読めないときは readable を False にして返し、読めないのに「崩れが無い」とは言わない。
numpy と scipy だけで測る（模型は使わない。部位分けは呼ぶ側が渡す）。
"""
from __future__ import annotations

LEGS = (12, 13)   # 部位分け（tools/gen/edit.py の LABELS）の左脚・右脚。atelier/qc/sanity.py と同じ番号
BACKGROUND = 0

SEE_THROUGH_LINE = 12      # 脚の縁の暗さ（縁の両側の暗い方 - 縁の一番暗い画素）がこれ未満なら、縁に輪郭線が無い
SEE_THROUGH_COLOR = 45     # 背景の模様が脚の中に続いているとき、脚の内側と外側（背景）の色の差がこれ未満なら透けている
SEE_THROUGH_FLAT = 25      # 模様の続きが無いときは、色の差がこれ未満（脚と背景がほぼ同じ色）のときだけ透けと見る。
# 輪郭線の無い塗りの絵で、肌色の脚が近い色の壁の前に立つだけの絵（本物の絵で色の差の 5〜95 百分位が 25〜43、中央 36）を透けと読み、
# 直しが脚の縁に階段の黒い線を描き足して絵を壊した（帳簿 B-147）。線は下絵で、塗りの絵に輪郭線が無いのは崩れではない
SEE_THROUGH_PATTERN = 2.0  # 縁の外側（背景）の細かな模様の強さ（明るさの高い周波の平均）がこれ以上なら、背景に模様がある
SEE_THROUGH_CARRY = 0.2    # 縁の内側（脚）にも、外側の模様の強さのこの割合以上の模様があれば、背景の模様が脚の中に続いている
# （背景が 0.35 しか見えない薄い透けでは、模様の強さは約 0.35 倍になり、ぼけでさらに下がる。0.35 で見ていたときは、
# 直す前の物差しで読めていた薄い透け（横縞・水玉の 0.35、水玉の 0.5）を見逃した。合成の 112 枚で 0.2 にすると読めた数は
# 38 → 41、透けていない脚 56 枚を透けと読む数は 2 のまま、本物の回の絵 6 枚は透けと読まないまま。0.15 でも増えなかった。
# 値は私の推測で、見本が増えたら測り直す）
SEE_THROUGH_FADE = 0.5     # 縁の内側の色が、脚の色（腿の色）から背景の色へこの割合以上寄っていたら、脚が背景に溶けている
SEE_THROUGH_FADE_OFF = 0.3 # 寄り方が「脚の色と背景の色を混ぜた色」から外れる量の上限（脚の色と背景の色の差に対する割合 + 6）
# 合成の 128 枚（背景 4 色 × 8 通り × 背景の見える割合 4 つ）で、透けを読めた数 52 → 62、直す前の物差しより読めなくなった物 9 → 0、
# 透けていない脚 128 枚を透けと読む数 3 のまま、本物の回の影の絵は透けと読まないまま。0.5 と 0.3 は私の推測で、見本が増えたら測り直す
SEE_THROUGH_BAND = 0.035   # 縁を縦にこの高さ（絵の高さの割合）の帯に分けて見る
SEE_THROUGH_SHARE = 0.5    # 帯の縁のうち、輪郭も色の差も無い縁がこの割合以上なら、その帯は透けている
SEE_THROUGH_RUN = 0.05     # 透けた帯が続く高さ（絵の高さの割合）がこれ以上なら崩れ
SEE_THROUGH_EDGE = 0.2     # 背景に接する脚の縁の画素が、絵の高さのこの割合より少なければ読めない（脚がほとんど写っていない）

TEXT_ROW_MOST = 0.03       # 文字 1 つの高さの上限（絵の高さの割合）
TEXT_CHARS = 7             # 横に並ぶ小さな塊がこの数以上で、文字の行と見る
TEXT_ASPECT = 4            # 行の幅が高さのこの倍以上
TEXT_INK = 0.12            # 行のまわりで、地の色から 50 以上離れた画素の割合がこれ以上（靴の艶の点の並びは 0.08 だった）
TEXT_WORDS = ("text", "logo", "sign", "letter", "word", "title", "caption", "signature", "watermark", "number",
              "文字", "ロゴ", "看板", "サイン", "署名", "題字", "数字", "タイトル")   # 頼みに文字があるときは崩れにしない

STREAK_BAND = 0.12         # 左右の端の帯の幅（絵の幅の割合）
STREAK_TILES = 8           # 端の帯を縦にこの数の区画に分けて見る
STREAK_SHARE = 0.4         # 区画の画素のうち、横には変わるのに縦にはほとんど変わらない画素がこの割合以上なら縦の筋
# 本物の絵では、筋の区画が 0.44〜0.73、窓枠の区画が 0.31 まで、筋の無い絵が 0.26 までだった

EYE_IRIS_SHARE = 0.15      # 目の囲みのうち、瞳らしい画素（暗く色の付いた画素）がこの割合未満なら、点が目に乗っていない
EYE_COLOR_MOST = 40        # 左右の瞳の色（中央値）の差がこれを超えたら崩れ。陰で暗くなっただけの差（本物の絵で 16〜24）は言わない


def see_through(image, parts) -> dict:
    """脚が透けて背景が見える所。脚と背景の境の縁で、輪郭線も無く、脚の色が背景とほぼ同じか、背景の模様（線・柄）が
    脚の中に続いていて色も近い縁が、縦に続く所を探す。輪郭線が無いだけ・色が近いだけの縁は透けにしない（塗りの絵の普通の脚）。
    返すのは {"readable", "run", "box", "share"}。run は透けた帯が続く高さ（画素）、box はその所の枠"""
    import numpy as np
    from scipy import ndimage
    if parts is None:
        return {"readable": False, "reason": "部位分けが無く、脚の所が分かりません"}
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    p = np.asarray(parts)
    if p.shape != a.shape[:2]:
        return {"readable": False, "reason": "部位分けの大きさが絵と合いません"}
    sat = a.max(2) - a.min(2)
    if float(sat.mean()) < 10:
        return {"readable": False, "reason": "色の無い線の絵では、透けを測れません"}
    leg = np.isin(p, LEGS)
    bg = p == BACKGROUND
    edge = leg & ~ndimage.binary_erosion(leg) & ndimage.binary_dilation(bg)
    if edge.sum() < a.shape[0] * SEE_THROUGH_EDGE:
        return {"readable": False, "reason": "背景に接する脚の縁が短く、透けを測れません"}
    d = 4
    inner = ndimage.binary_erosion(leg, iterations=d)
    outer = bg & ~ndimage.binary_dilation(leg, iterations=d)
    k = 2 * d + 5

    def local_mean(mask):
        s = ndimage.uniform_filter(np.where(mask[..., None], a, 0), size=(k, k, 1))
        n = ndimage.uniform_filter(mask.astype(np.float32), size=k)
        return s, n
    ls, ln = local_mean(inner)
    bs, bn = local_mean(outer)
    darkest = ndimage.minimum_filter(a.mean(2), size=5)
    lum = a.mean(2)
    fine = np.abs(lum - ndimage.gaussian_filter(lum, 1.5))   # 細かな模様（線・柄）の強さ

    def local_avg(mask, value):
        s_ = ndimage.uniform_filter(np.where(mask, value, 0), size=k)
        n_ = ndimage.uniform_filter(mask.astype(np.float32), size=k)
        return s_ / np.maximum(n_, 1e-6)
    tin, tout = local_avg(inner, fine), local_avg(outer, fine)
    # 背景の模様そのものの暗い点。模様のある背景では、縁の近くの一番暗い画素が模様の線になり、輪郭線が有ると読み違える。
    # 模様が脚の中に続いているかを見るときは、背景の模様の分を差し引いて縁の暗さを見る
    dip = ndimage.uniform_filter(lum, 5) - ndimage.minimum_filter(lum, size=5)
    dip_out = local_avg(outer, dip)
    ys, xs = np.nonzero(edge)
    ok = (ln[ys, xs] > 0.03) & (bn[ys, xs] > 0.03)
    ys, xs = ys[ok], xs[ok]
    if len(ys) < a.shape[0] * SEE_THROUGH_EDGE:
        return {"readable": False, "reason": "脚の縁の両側を測れません"}
    inside = ls[ys, xs] / ln[ys, xs, None]
    outside = bs[ys, xs] / bn[ys, xs, None]
    color = np.sqrt(((inside - outside) ** 2).sum(1))
    line = np.minimum(inside.mean(1), outside.mean(1)) - darkest[ys, xs]
    carried = (tout[ys, xs] >= SEE_THROUGH_PATTERN) & (tin[ys, xs] >= tout[ys, xs] * SEE_THROUGH_CARRY)
    flat_weak = (line < SEE_THROUGH_LINE) & (color < SEE_THROUGH_FLAT)
    carried_weak = carried & (line - dip_out[ys, xs] < SEE_THROUGH_LINE) & (color < SEE_THROUGH_COLOR)
    # 脚の色が背景の色へ寄っている縁（脚の色と背景の色を混ぜた色）。脚ごとに、上の 4 分の 1（腿。透けにくい所）の内側の色を
    # 脚の色とし、縁の内側の色が「脚の色から背景の色へ t の割合だけ寄った色」に近いかを見る。透けた脚は t が背景の見える
    # 割合になり、塗りの絵の普通の脚は近い色の壁の前でも t がほぼ 0（脚の色のまま）なので、色の差の大きさだけで見る物差しと
    # 違って両者を分けられる。模様の無い背景で色の差が 25〜45 の透け（背景の見える割合 0.7）と、細い目地のまばらな模様
    # （レンガ・幅の広い横縞）で模様の強さが SEE_THROUGH_PATTERN に届かない透けを、前の版の物差しが見逃していた
    ref = np.zeros((len(ys), 3), np.float32)
    on = p[ys, xs]
    for lab in LEGS:
        m = p == lab
        rows = np.nonzero(m.any(1))[0]
        if not len(rows):
            continue
        thigh = inner & m
        thigh[rows[0] + max(1, (rows[-1] - rows[0]) // 4):] = False
        if thigh.sum() < 20:
            thigh = inner & m
        if thigh.any():
            ref[on == lab] = np.median(a[thigh], axis=0)
    toward = outside - ref
    reach2 = np.maximum((toward ** 2).sum(1), 1e-6)
    t = ((inside - ref) * toward).sum(1) / reach2
    off = np.sqrt((((inside - ref) - t[:, None] * toward) ** 2).sum(1))
    reach = np.sqrt(reach2)
    fade_weak = ((reach >= SEE_THROUGH_FLAT) & (t >= SEE_THROUGH_FADE) & (off < SEE_THROUGH_FADE_OFF * reach + 6)
                 & (line - np.maximum(dip_out[ys, xs], 0) < SEE_THROUGH_LINE) & (color < SEE_THROUGH_COLOR))
    weak = flat_weak | carried_weak | fade_weak
    h = a.shape[0]
    band = max(4, int(h * SEE_THROUGH_BAND))
    bad_bands = []
    for y0 in range(int(ys.min()), int(ys.max()) + 1, band):
        sel = (ys >= y0) & (ys < y0 + band)
        if sel.sum() >= 6 and weak[sel].mean() >= SEE_THROUGH_SHARE:
            bad_bands.append(y0)
    run, best = 0, None
    start = None
    for k_, y0 in enumerate(bad_bands):
        if start is None or y0 != bad_bands[k_ - 1] + band:
            start = y0
        length = y0 + band - start
        if length > run:
            run, best = length, (start, y0 + band)
    box = None
    if best is not None:
        sel = weak & (ys >= best[0]) & (ys < best[1])
        if sel.any():
            box = (int(xs[sel].min()), int(best[0]), int(xs[sel].max()) + 1, int(best[1]))
    return {"readable": True, "run": int(run), "box": box, "share": round(float(weak.mean()), 3),
            "bad": run >= h * SEE_THROUGH_RUN}


def wants_text(prompt) -> bool:
    """頼みに文字・ロゴ・看板などがあるか（あれば、描かれた文字を崩れにしない）"""
    low = str(prompt or "").lower()
    return any(w in low for w in TEXT_WORDS)


def stray_text(image) -> dict:
    """署名や透かしのような、小さな文字の行。地の色から際立つ小さな塊が、同じ高さで横に詰めて並ぶ所を探す。
    返すのは {"readable", "boxes"}。boxes は文字の行の枠（直すときは、この中を周りの背景で埋める）"""
    import numpy as np
    from scipy import ndimage
    g = np.asarray(image.convert("L"), dtype=np.float32)
    h, w = g.shape
    if min(h, w) < 64:
        return {"readable": False, "reason": "絵が小さすぎて文字を測れません"}
    # 地の色: 4 分の 1 に縮めた絵の中央値（字の塊に引きずられない）を元の大きさに戻した物。全体の中央値の濾しは遅い
    small = g[::4, ::4]
    ground = ndimage.zoom(ndimage.median_filter(small, size=7), (h / small.shape[0], w / small.shape[1]), order=1)[:h, :w]
    ink = np.abs(g - ground) > 35
    lab, count = ndimage.label(ink)
    if not count:
        return {"readable": True, "boxes": []}
    sizes = ndimage.sum(ink, lab, range(1, count + 1))
    tall = h * TEXT_ROW_MOST
    chars = []
    for k, sl in enumerate(ndimage.find_objects(lab)):
        ch, cw = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if 3 <= ch <= tall and cw <= tall * 1.5 and 4 <= sizes[k] <= ch * cw * 0.9:
            chars.append(((sl[0].start + sl[0].stop) / 2, sl[1].start, sl[1].stop, ch, sl[0].start, sl[0].stop))
    chars.sort(key=lambda c: c[1])
    used = [False] * len(chars)
    boxes = []
    for i, c in enumerate(chars):
        if used[i]:
            continue
        row = [c]
        used[i] = True
        for j in range(i + 1, len(chars)):
            if used[j]:
                continue
            nxt, last = chars[j], row[-1]
            mh = float(np.median([r[3] for r in row]))
            if nxt[1] - last[2] > mh * 1.5:
                if nxt[1] > last[2] + tall * 2:
                    break
                continue
            if abs(nxt[0] - np.mean([r[0] for r in row])) <= mh * 0.6 and 0.4 * mh <= nxt[3] <= 2.2 * mh:
                row.append(nxt)
                used[j] = True
        if len(row) < TEXT_CHARS:
            continue
        x0, x1 = min(r[1] for r in row), max(r[2] for r in row)
        y0, y1 = min(r[4] for r in row), max(r[5] for r in row)
        if x1 - x0 < TEXT_ASPECT * (y1 - y0):
            continue
        pad = max(4, (y1 - y0) // 2)
        patch = g[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad]
        if (np.abs(patch - np.median(patch)) > 50).mean() < TEXT_INK:
            continue   # 暗い物の上の艶の点の並び（靴など）。文字は地の上に際立つ
        boxes.append((int(x0), int(y0), int(x1), int(y1)))
    return {"readable": True, "boxes": boxes}


def edge_streaks(image) -> dict:
    """画面の左右の端の、縦に引き伸ばしたような筋。端の帯の中で、横には色が変わるのに縦にはほとんど変わらない画素が
    多い区画を探す（本物の柱や窓枠は縁の数列だけが当たり、区画の割合は小さい）。返すのは {"readable", "boxes", "share"}"""
    import numpy as np
    from scipy import ndimage
    g = np.asarray(image.convert("L"), dtype=np.float32)
    h, w = g.shape
    if min(h, w) < 64:
        return {"readable": False, "reason": "絵が小さすぎて筋を測れません"}
    g = ndimage.uniform_filter(g, 3)
    dx = np.abs(np.diff(g, axis=1))[:-1, :]
    dy = np.abs(np.diff(g, axis=0))[:, :-1]
    bw = max(4, int(w * STREAK_BAND))
    tile = max(4, (h - 1) // STREAK_TILES)
    boxes, worst = [], 0.0
    for x0 in (0, w - 1 - bw):
        sx, sy = dx[:, x0:x0 + bw], dy[:, x0:x0 + bw]
        hit = (sx > 1.5) & (sy < 0.4 * sx) & (sy < 1.5)
        for t in range(STREAK_TILES):
            share = float(hit[t * tile:(t + 1) * tile].mean()) if hit[t * tile:(t + 1) * tile].size else 0.0
            worst = max(worst, share)
            if share >= STREAK_SHARE:
                boxes.append((int(x0), int(t * tile), int(x0 + bw), int(min(h, (t + 1) * tile))))
    return {"readable": True, "boxes": boxes, "share": round(worst, 3)}


def eye_colors(image, points: dict) -> dict:
    """左右の瞳の色と、その差。体の点の目のまわりの、暗く色の付いた画素の中央値で比べる。
    点が目に乗っていない（目の囲みに瞳らしい画素が少ない、左右で瞳らしい画素の割合が大きく違う）ときは読めない。
    前は点が肌に乗った絵（差 95〜223）を、目の色の違いと読み違えた。返すのは {"readable", "left", "right", "diff", "bad"}"""
    import numpy as np
    if not points or "left_eye" not in points or "right_eye" not in points:
        return {"readable": False, "reason": "目の点がありません"}
    a = np.asarray(image.convert("RGB")).astype(float)
    h, w = a.shape[:2]
    (lx, ly), (rx, ry) = points["left_eye"][:2], points["right_eye"][:2]
    # アニメの顔では体の点の目が眉の高さにずれ、囲みが肌に乗って読めなかった（本物の絵で「目の点が瞳に乗っていません」）。
    # 絵の中の瞳が両目とも見つかれば、その真ん中で見る（目の光の検品と同じ探し方。atelier/ai/phase_tools.eyes_on）
    try:
        from atelier.ai import phase_tools as pt
        eyes = pt.eyes_on(image, points)
        if len(eyes) == 2 and all(f for _b, f in eyes):
            (lx, ly), (rx, ry) = [((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0) for b, _f in eyes]
    except Exception:   # noqa: BLE001  探せなければ体の点のまま見る（下で乗っていなければ読めないと返す）
        pass
    r = max(3, int(np.hypot(lx - rx, ly - ry) * 0.22))
    cols, shares, boxes = [], [], []
    for x, y in ((lx, ly), (rx, ry)):
        x0, x1, y0, y1 = max(0, int(x) - r), min(w, int(x) + r + 1), max(0, int(y) - r), min(h, int(y) + r + 1)
        boxes.append((x0, y0, x1, y1))
        p = a[y0:y1, x0:x1].reshape(-1, 3)
        if not len(p):
            return {"readable": False, "reason": "目の点が絵の外です"}
        lum = p.mean(1)
        sat = p.max(1) - p.min(1)
        iris = p[(lum < np.percentile(lum, 60)) & (sat > 12) & (lum > 15) & (lum < 150)]
        shares.append(len(iris) / len(p))
        if len(iris) < 6:
            return {"readable": False, "reason": "目の囲みに瞳が見えません"}
        cols.append(np.median(iris, 0))
    if min(shares) < EYE_IRIS_SHARE or min(shares) < max(shares) * 0.4:
        return {"readable": False, "reason": "目の点が瞳に乗っていません", "shares": [round(s, 2) for s in shares]}
    diff = float(np.linalg.norm(cols[0] - cols[1]))
    return {"readable": True, "left": [round(float(v)) for v in cols[0]], "right": [round(float(v)) for v in cols[1]],
            "diff": round(diff, 1), "bad": diff > EYE_COLOR_MOST, "shares": [round(s, 2) for s in shares], "boxes": boxes}
