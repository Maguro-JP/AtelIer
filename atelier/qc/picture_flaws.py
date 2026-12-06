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
SEE_THROUGH_COLOR = 45     # 脚の内側と外側（背景）の色の差がこれ未満なら、脚の色が背景に溶けている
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
# 割合が境を超えた区画でも、縦の縁が帯の外へ構造として続く物（手すり、窓の枠）は筋と読まない（帳簿 B-180）。
# 描画の筋は端の帯の中だけで上下に続いて切れるが、手すりの棒は床の縁のような、帯の外まで横に通る縁で止まり、上の端も窓の桟に接する。
# 下の値はどれも私の推測で、手すりのある本物の絵と、本物の絵の端に足した筋で測って決めた（数は docs/knowledge/picture-flaws.md）
STREAK_ROWS = 12           # 区画の縦の縁を、この高さの段ごとに上下へたどる
STREAK_FOLLOW = 0.6        # 段の列ごとの縁の濃さが、区画の縁の濃さのこの割合以上を覆っていれば、同じ縁が続いている
STREAK_FOLLOW_GAP = 1      # 続かない段がこの数までなら、たどり続ける
STREAK_REACH_DENSITY = 0.3  # 帯の外の列で、区画の高さの縦の縁（横に 9 画素広げる）がこの割合以上あれば、物が続いている
STREAK_REACH_GAP = 3       # 物の続く列の途切れがこの数までなら、まだ同じ物
STREAK_CROSS_COLS = 12     # 物の外側のこの数の列で、横の縁を探す
STREAK_CROSS_SHARE = 0.6   # 縦の縁が消える行の前後で、その列のこの割合以上に横の縁がある行があれば、帯の外まで通る縁
STREAK_CROSS_ROWS = 3      # 縦の縁が消える行から、上下この行数の中で横の縁を探す（縁が横の縁の上で止まるか）
STREAK_END_SHARE = 0.18    # 反対の端: 帯のすぐ外から物の外側までの列のこの割合以上に横の縁があれば、その端も横の縁に接している
# 反対の端の横の縁は、手すりの上の端（窓の上の桟）で 0.22〜0.37、何も無い壁の中で始まる筋で 0.0〜0.12（地の粒）だった（私の推測の境 0.18。間は狭い）
STREAK_PAST = 8            # 横の縁の先のこの数の段を見て、同じ縦の縁がまた出るかを確かめる
STREAK_PAST_FOLLOW = 0.3   # 横の縁の先の段が区画の縁の濃さのこの割合以上を覆い、
STREAK_PAST_BLOCKS = 2     # そういう段がこの数以上あれば、縁で止まったのではなく横切った（その向きでは物と読まない）
# 横の縁の先の覆いは、手すりの絵で 2 番目に高い段が 0.27 まで、床の縁を越える筋で 0.33 から（私の推測の境 0.3。間は狭い）
STREAK_BEYOND_FOLLOW = 0.55  # 反対の端でも、横の縁の先の段がこの割合以上を覆う段が 2 つ以上あれば、横切った筋（窓の手すりを越える筋）
# 反対の端の先の覆いは、手すりの絵（窓の上の桟の上の窓）で 0.50 まで、手すりの横棒を越える筋で 0.6 から（私の推測の境 0.55。間は狭い）

EYE_IRIS_SHARE = 0.15      # 目の囲みのうち、瞳らしい画素（暗く色の付いた画素）がこの割合未満なら、点が目に乗っていない
EYE_COLOR_MOST = 40        # 左右の瞳の色（中央値）の差がこれを超えたら崩れ。陰で暗くなっただけの差（本物の絵で 16〜24）は言わない


def see_through(image, parts) -> dict:
    """脚が透けて背景が見える所。脚と背景の境の縁で、輪郭線も無く、脚の色が背景の色に近い縁が、縦に続く所を探す。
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
    ys, xs = np.nonzero(edge)
    ok = (ln[ys, xs] > 0.03) & (bn[ys, xs] > 0.03)
    ys, xs = ys[ok], xs[ok]
    if len(ys) < a.shape[0] * SEE_THROUGH_EDGE:
        return {"readable": False, "reason": "脚の縁の両側を測れません"}
    inside = ls[ys, xs] / ln[ys, xs, None]
    outside = bs[ys, xs] / bn[ys, xs, None]
    color = np.sqrt(((inside - outside) ** 2).sum(1))
    line = np.minimum(inside.mean(1), outside.mean(1)) - darkest[ys, xs]
    weak = (line < SEE_THROUGH_LINE) & (color < SEE_THROUGH_COLOR)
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
    多い区画を探す（本物の柱や窓枠は縁の数列だけが当たり、区画の割合は小さい）。割合が境を超えても、縦の縁が帯の外まで
    通る横の縁で止まる区画は背景の物として外す（_streak_tile_is_object）。返すのは {"readable", "boxes", "share", "objects"}"""
    import numpy as np
    from scipy import ndimage
    g = np.asarray(image.convert("L"), dtype=np.float32)
    h, w = g.shape
    if min(h, w) < 64:
        return {"readable": False, "reason": "絵が小さすぎて筋を測れません"}
    g = ndimage.uniform_filter(g, 3)
    dx = np.abs(np.diff(g, axis=1))[:-1, :]
    dy = np.abs(np.diff(g, axis=0))[:, :-1]
    vert = (dx > 1.5) & (dy < 0.4 * dx) & (dy < 1.5)
    across = (dy > 1.5) & (dx < 0.4 * dy) & (dx < 1.5)
    bw = max(4, int(w * STREAK_BAND))
    tile = max(4, (h - 1) // STREAK_TILES)
    boxes, worst, objects = [], 0.0, 0
    for x0 in (0, w - 1 - bw):
        hit = vert[:, x0:x0 + bw]
        for t in range(STREAK_TILES):
            share = float(hit[t * tile:(t + 1) * tile].mean()) if hit[t * tile:(t + 1) * tile].size else 0.0
            worst = max(worst, share)
            if share >= STREAK_SHARE:
                if _streak_tile_is_object(vert, across, x0, bw, t * tile, (t + 1) * tile):
                    objects += 1
                    continue
                boxes.append((int(x0), int(t * tile), int(x0 + bw), int(min(h, (t + 1) * tile))))
    return {"readable": True, "boxes": boxes, "share": round(worst, 3), "objects": objects}


def _streak_tile_is_object(vert, across, x0, bw, r0, r1) -> bool:
    """筋と読んだ区画（x0〜x0+bw、r0〜r1）が、帯の外へ続く背景の物かどうか。

    区画の列ごとの縦の縁の濃さを段ごとに上下へたどり、両方の向きで縦の縁が消える行を探す。片方の端で、物の外側（帯の外で
    縦の縁が途切れた所の先）の列に横の縁が通り、もう片方の端でも帯のすぐ外に横の縁があれば物と読む。手すりの棒は床の縁で
    止まり（床の縁は棒の外の壁まで通る）、上は窓の桟に接する。描画の筋の切れ目にも横の縁は出るが、筋の幅の中だけで筋の外には
    通らず、床の縁で切れた筋も反対の端は何も無い壁の中で始まる。横の縁を越えて同じ縦の縁が続く物（床の縁を越える筋）は、
    縁で止まったとは読まない。分けられない区画は筋のまま（物と読むのは、両方の端が横の縁に接すると読めたときだけ）"""
    import numpy as np
    from scipy import ndimage
    H, W = vert.shape
    left = x0 == 0
    inner = x0 + bw if left else x0          # 帯の、絵の内側の境
    n = H // STREAK_ROWS
    if n < 2:
        return False
    near = ndimage.maximum_filter1d(vert[:, x0:x0 + bw].astype(np.float32), 3, axis=1)
    prof = near[:n * STREAK_ROWS].reshape(n, STREAK_ROWS, bw).mean(1)
    b0, b1 = -(-r0 // STREAK_ROWS), min(n, r1 // STREAK_ROWS) - 1
    if b1 < b0:
        return False
    tile_prof = prof[b0:b1 + 1].mean(0)
    if tile_prof.sum() <= 0:
        return False
    # 帯の外へ、縦の縁のある物がどこまで続くか（物の外側の列を決める）
    dens = ndimage.maximum_filter1d(vert[r0:r1].astype(np.uint8), 9, axis=1).mean(0)
    reach, miss, d = 0, 0, 0
    while d <= bw:
        c = inner + d if left else inner - 1 - d
        if c < 0 or c >= W:
            break
        if dens[c] >= STREAK_REACH_DENSITY:
            reach, miss = d + 1, 0
        else:
            miss += 1
            if miss > STREAK_REACH_GAP:
                break
        d += 1
    c0, c1 = (inner + reach, min(W, inner + reach + STREAK_CROSS_COLS)) if left else \
        (max(0, inner - reach - STREAK_CROSS_COLS), max(0, inner - reach))
    if c1 <= c0:
        return False
    cross = across[:, c0:c1].mean(1)        # 行ごとの、物の外側の列の横の縁の割合
    main = tile_prof >= 0.5                  # 区画の主な縦の縁の列
    if not main.any():
        return False
    line = near[:, main].mean(1)             # 行ごとの、主な縦の縁の濃さ
    half = line[r0:r1].mean() / 2

    def cover(b):
        return float(np.minimum(tile_prof, prof[b]).sum() / tile_prof.sum())

    def same(b):
        return cover(b) >= STREAK_FOLLOW

    def end_row(last, step):
        """縦の縁が消える行を、段 last から先へ探す（見つからなければ None）"""
        rows = range(last * STREAK_ROWS, min(H, (last + 4) * STREAK_ROWS)) if step > 0 else \
            range((last + 1) * STREAK_ROWS - 1, max(-1, (last - 3) * STREAK_ROWS - 1), -1)
        return next((r for r in rows if line[r] < half), None)

    def has_line(b):
        return cross[b * STREAK_ROWS:(b + 1) * STREAK_ROWS].max() >= STREAK_CROSS_SHARE

    # 帯のすぐ外から物の外側までの列の、行ごとの横の縁の割合（反対の端が横の縁に接しているかを見る）
    w0, w1 = (inner, min(W, inner + reach + STREAK_CROSS_COLS)) if left else \
        (max(0, inner - reach - STREAK_CROSS_COLS), inner)
    beside = across[:, w0:w1].mean(1)
    ends = {}
    for step, start in ((1, b1), (-1, b0)):
        b, last, miss, crossed, gap_line = start, start, 0, False, False
        while 0 <= b + step < n:
            b += step
            if same(b):
                crossed = crossed or gap_line   # 横の縁のある段を飛び越えて、同じ縦の縁がまた続いた
                last, miss, gap_line = b, 0, False
            else:
                miss += 1
                gap_line = gap_line or has_line(b)
                if miss > STREAK_FOLLOW_GAP:
                    break
        r = end_row(last, step)
        if r is None:
            ends[step] = (False, False)
            continue
        near_rows = slice(max(0, r - STREAK_CROSS_ROWS), r + STREAK_CROSS_ROWS + 1)
        # 横の縁の先で同じ縦の縁がまた始まるなら、縁で止まったのではなく横切っただけ（床の縁や手すりの横棒を越えて続く筋）
        past = [cover(last + step * k) for k in range(2, STREAK_PAST + 2) if 0 <= last + step * k < n]
        strong = not crossed and cross[near_rows].max() >= STREAK_CROSS_SHARE and \
            sum(c >= STREAK_PAST_FOLLOW for c in past) < STREAK_PAST_BLOCKS
        weak = beside[near_rows].max() >= STREAK_END_SHARE and \
            sum(c >= STREAK_BEYOND_FOLLOW for c in past) < STREAK_PAST_BLOCKS
        ends[step] = (bool(strong), bool(weak))
    # 片方の端が帯の外まで通る横の縁で止まり、もう片方の端も横の縁に接していれば物。描画の筋は、床の縁で切れても、
    # 反対の端は何も無い壁の中で始まる
    return (ends[1][0] and ends[-1][1]) or (ends[-1][0] and ends[1][1])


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
