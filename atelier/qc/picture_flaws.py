"""絵の面の崩れの検品: 透けた脚、頼んでいない崩れた文字（署名のような文字）、左右で違う目の色、画面の端の縦の筋。

どれも人が一目で気づくのに、前の検品には物差しが無く、崩れのある絵が「崩れは見つかりませんでした」で通っていた。
物差しの数字は本物の工程の絵で測って決めた（docs/knowledge/picture-flaws.md）。境の値はどれも私の推測で、
見本が増えたら測り直す。どの関数も読めないときは readable を False にして返し、読めないのに「崩れが無い」とは言わない。
読めない訳のうち、測る物が絵に無い（脚が写っていない、瞳の見える目が無い）ときは absent、部位分けの部品が無いときは
missing_part を添える。絵から読めなかったのとは扱いが違う（呼ぶ側が、読めなかった物だけを残った崩れにする）ため。
numpy と scipy だけで測る（模型は使わない。部位分けは呼ぶ側が渡す）。
"""
from __future__ import annotations

LEGS = (12, 13)   # 部位分け（tools/gen/edit.py の LABELS）の左脚・右脚。atelier/person/sanity.py と同じ番号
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
STREAK_SAME = 0.6          # 元の絵の同じ所と、縦の並びの出方がこの相関以上なら、描かれた物（柱、窓枠、手すり）とみる（私の推測）
STREAK_SHARE = 0.4         # 区画の画素のうち、横には変わるのに縦にはほとんど変わらない画素がこの割合以上なら縦の筋
# 本物の絵では、筋の区画が 0.44〜0.73、窓枠の区画が 0.31 まで、筋の無い絵が 0.26 までだった

EYE_IRIS_SHARE = 0.15      # 目の囲みのうち、瞳らしい画素（暗く色の付いた画素）がこの割合未満なら、点が目に乗っていない
EYE_COLOR_MOST = 40        # 瞳の明るさをそろえて比べたときの、左右の色の距離


def see_through(image, parts) -> dict:
    """脚が透けて背景が見える所。脚と背景の境の縁で、輪郭線も無く、脚の色が背景の色に近い縁が、縦に続く所を探す。
    返すのは {"readable", "run", "box", "share"}。run は透けた帯が続く高さ（画素）、box はその所の枠。
    脚が背景に接して写っていない絵（胸から上・顔の寄り）と色の無い絵は、測る物が無いので absent を添える"""
    import numpy as np
    from scipy import ndimage
    if parts is None:
        return {"readable": False, "missing_part": True, "reason": "部位分けが無く、脚の所が分かりません"}
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    p = np.asarray(parts)
    if p.shape != a.shape[:2]:
        return {"readable": False, "reason": "部位分けの大きさが絵と合いません"}
    sat = a.max(2) - a.min(2)
    if float(sat.mean()) < 10:
        return {"readable": False, "absent": True, "reason": "色の無い線の絵では、透けを測れません"}
    leg = np.isin(p, LEGS)
    bg = p == BACKGROUND
    edge = leg & ~ndimage.binary_erosion(leg) & ndimage.binary_dilation(bg)
    if edge.sum() < a.shape[0] * SEE_THROUGH_EDGE:
        return {"readable": False, "absent": True, "reason": "背景に接する脚の縁が短く、透けを測れません"}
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


def edge_streaks(image, base=None) -> dict:
    """画面の左右の端の、縦に引き伸ばしたような筋。端の帯の中で、横には色が変わるのに縦にはほとんど変わらない画素が
    多い区画を探す（本物の柱や窓枠は縁の数列だけが当たり、区画の割合は小さい）。返すのは {"readable", "boxes", "share", "objects"}。
    base は工程に入る前の元の絵。区画の縦の並びが元の絵の同じ所にもある物は、描かれた物なので boxes に入れず objects に数える。
    前は窓枠と手すりを筋と読み、直しが横にならして消した（B-547）"""
    import numpy as np
    from scipy import ndimage
    g = np.asarray(image.convert("L"), dtype=np.float32)
    h, w = g.shape
    if min(h, w) < 64:
        return {"readable": False, "reason": "絵が小さすぎて筋を測れません"}
    g = ndimage.uniform_filter(g, 3)
    ref = None if base is None else np.diff(ndimage.uniform_filter(np.asarray(base.convert("L").resize((w, h)), np.float32), 3), axis=1)[:-1, :]
    slope = np.diff(g, axis=1)[:-1, :]
    dx = np.abs(slope)
    dy = np.abs(np.diff(g, axis=0))[:, :-1]
    bw = max(4, int(w * STREAK_BAND))
    tile = max(4, (h - 1) // STREAK_TILES)
    boxes, worst, objects = [], 0.0, 0
    for x0 in (0, w - 1 - bw):
        sx, sy = dx[:, x0:x0 + bw], dy[:, x0:x0 + bw]
        hit = (sx > 1.5) & (sy < 0.4 * sx) & (sy < 1.5)
        for t in range(STREAK_TILES):
            share = float(hit[t * tile:(t + 1) * tile].mean()) if hit[t * tile:(t + 1) * tile].size else 0.0
            if share >= STREAK_SHARE and ref is not None:
                at = (slice(t * tile, (t + 1) * tile), slice(x0, x0 + bw))
                a, b = slope[at].mean(axis=0), ref[at].mean(axis=0)
                if a.std() and b.std() and float(np.corrcoef(a, b)[0, 1]) >= STREAK_SAME:
                    objects += 1
                    continue
            worst = max(worst, share)
            if share >= STREAK_SHARE:
                boxes.append((int(x0), int(t * tile), int(x0 + bw), int(min(h, (t + 1) * tile))))
    return {"readable": True, "boxes": boxes, "share": round(worst, 3), "objects": objects}


def eye_colors(image, points: dict, person: bool = False) -> dict:
    """左右の瞳の色と、その差。体の点の目のまわりの暗く色の付いた画素から中央値を取り、明るさをそろえて比べる。
    点が目に乗っていない（目の囲みに瞳らしい画素が少ない、左右で瞳らしい画素の割合が大きく違う）ときは読めない。
    前は点が肌に乗った絵（差 95〜223）を、目の色の違いと読み違えた。返すのは {"readable", "left", "right", "diff", "bad"}。
    目の点が無い・絵の外の絵（後ろ姿・目の切れた絵）と、両目とも瞳が見えない絵（閉じた目）は、比べる瞳が無いので absent を添える。
    目の光の検品（phases の m_shine）が両目とも瞳の無い絵を崩れにしないのと同じ分け方で、片目だけ見つかった絵は読めなかった物のまま。
    人物の絵（person）は、両目の瞳が見つかったときだけ、瞳の中（iris_gap）で比べる。見つからない絵を体の点の
    当たりのまま比べると、前髪や肌の色を瞳の色と読む（B-717）"""
    import numpy as np
    if not points or "left_eye" not in points or "right_eye" not in points:
        return {"readable": False, "absent": True, "reason": "目の点がありません"}
    a = np.asarray(image.convert("RGB")).astype(float)
    h, w = a.shape[:2]
    (lx, ly), (rx, ry) = points["left_eye"][:2], points["right_eye"][:2]
    # アニメの顔では体の点の目が眉の高さにずれ、囲みが肌に乗って読めなかった（本物の絵で「目の点が瞳に乗っていません」）。
    # 絵の中の瞳が両目とも見つかれば、その真ん中で見る（目の光の検品と同じ探し方。atelier/ai/phase_tools.eyes_on）
    eyes = []
    seen = None   # 瞳が見つかった目の数。探せなかったときは None（瞳が無いとは言えないので absent にしない）
    try:
        from atelier.ai import phase_tools as pt
        eyes = pt.eyes_on(image, points, person=person)
        seen = sum(1 for _b, f in eyes if f)
        if len(eyes) == 2 and all(f for _b, f in eyes):
            (lx, ly), (rx, ry) = [((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0) for b, _f in eyes]
    except Exception:   # noqa: BLE001  探せなければ体の点のまま見る（下で乗っていなければ読めないと返す）
        pass
    if person and seen == 2:
        return iris_gap(image, [b for b, _f in eyes])
    if person and eyes and seen == 1:
        return {"readable": False, "reason": "片方の瞳を見つけられません"}
    if person and seen == 0:
        # 両目とも瞳と確かめられない。一番見込みのある所の色が左右で明らかに違えば、比べる瞳が無い（absent）とは言わず、
        # 読めなかったとして残す（前は、片目の色を塗り替えた絵も「測る物が無い」で通した。B-717）
        guess = pt.guess_circles(image, points)
        if guess and iris_gap(image, guess).get("bad"):
            return {"readable": False, "reason": "瞳の場所を確かめられませんが、左右の目の色が違って見えます"}
    r = max(3, int(np.hypot(lx - rx, ly - ry) * 0.22))
    cols, shares, boxes = [], [], []
    for x, y in ((lx, ly), (rx, ry)):
        x0, x1, y0, y1 = max(0, int(x) - r), min(w, int(x) + r + 1), max(0, int(y) - r), min(h, int(y) + r + 1)
        boxes.append((x0, y0, x1, y1))
        p = a[y0:y1, x0:x1].reshape(-1, 3)
        if not len(p):
            return {"readable": False, "absent": True, "reason": "目の点が絵の外です"}
        lum = p.mean(1)
        sat = p.max(1) - p.min(1)
        iris = p[(lum < np.percentile(lum, 60)) & (sat > 12) & (lum > 15) & (lum < 150)]
        shares.append(len(iris) / len(p))
        if len(iris) < 6:
            return {"readable": False, "reason": "目の囲みに瞳が見えません", **({"absent": True} if seen == 0 else {})}
        cols.append(np.median(iris, 0))
    if min(shares) < EYE_IRIS_SHARE or min(shares) < max(shares) * 0.4:
        return {"readable": False, "reason": "目の点が瞳に乗っていません", "shares": [round(s, 2) for s in shares],
                **({"absent": True} if seen == 0 else {})}
    if person and eyes:
        # 両目とも瞳が見つからないのに、体の点の周りに瞳らしい色がある（髪か、小さすぎる目）。当たりの場所では比べない。
        return {"readable": False, "absent": True, "reason": "瞳の場所を確かめられません", "shares": [round(s, 2) for s in shares]}
    return _color_gap(cols, shares, boxes)


def iris_gap(image, boxes) -> dict:
    """人物の両目（boxes は瞳を見つけた囲み）の色の差。瞳の真ん中の円の中で、明るさをそろえた色（iris_tints）を比べる。
    検品は絵が変わるたびに走るので、瞳の縁を総当たりで当てはめる測り方（phase_tools.irises。縁の読めない絵で 1 回 10 秒）は使わない。
    直し（phase_tools.match_eye_color）が同じ絵の瞳をもう測っていれば、その楕円の中で比べる（直しの前と後を同じ形で比べる）"""
    import numpy as np
    from atelier.ai import phase_tools as pt
    a = np.asarray(image.convert("RGB")).astype(np.float32)
    rings = pt.known_irises(image, boxes)
    ways = [[pt._iris_weight(a.shape, e, pt.IRIS_CORE) for e in rings or pt.iris_disks(boxes)]]
    if rings is None:
        # 円は瞳から 1〜2 画素ずれ、片目だけ肌や下の明るい所を多く含むことがある。瞳の型（暗い塊）でも測り、差の小さい方を採る
        # （同じ色の目はどちらかで同じに読め、違う色の目はどちらでも違う）
        lum, inside = pt.luminance(image), []
        for x0, y0, x1, y1 in ((max(0, b[0]), max(0, b[1]), min(a.shape[1], b[2]), min(a.shape[0], b[3])) for b in boxes):
            m = np.zeros(a.shape[:2])
            blob = pt._iris_blob(lum, (x0, y0, x1, y1), True)
            if blob is not None:
                m[y0:y1, x0:x1] = pt._pupil_area(blob)
            inside.append(m)
        ways.append(inside)
    got = [(pt.tint_gap(t), k) for k, t in enumerate(pt.iris_tints(a, w) for w in ways) if t is not None]
    if not got:
        return {"readable": False, "reason": "瞳の色を測れる画素が足りません"}
    diff, k = min(got)
    cols = [[round(float(v)) for v in np.median(a[m > 0.5], 0)] for m in ways[k]]
    return {"readable": True, "left": cols[0], "right": cols[1], "diff": round(diff, 1), "bad": diff > EYE_COLOR_MOST,
            "fitted": rings is not None, "boxes": boxes}


def _color_gap(cols, shares, boxes) -> dict:
    """左右の瞳の色（cols）の差を、明るさをそろえて測った結果の形"""
    import numpy as np
    # Compare pigment at equal brightness. RGB distance on the original
    # samples also counts the lighting across the face as a color change.
    chroma = [col * (100.0 / col.mean()) for col in cols]
    diff = float(np.linalg.norm(chroma[0] - chroma[1]))
    return {"readable": True, "left": [round(float(v)) for v in cols[0]], "right": [round(float(v)) for v in cols[1]],
            "diff": round(diff, 1), "bad": diff > EYE_COLOR_MOST, "shares": [round(s, 2) for s in shares], "boxes": boxes}
