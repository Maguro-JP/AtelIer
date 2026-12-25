"""色の境の線を、輪郭の線と分けて細く薄くする（Pro と Plus の線画・清書）。

線の元は、元絵の色の境目（各色のエッジ検出）と周りより暗い所を合わせて取る（trace_lines.source、phase_tools.lines_from）。
そのため、同じ物の中の色の境（服の柄、色の切り替え、影の境、髪の明暗）にも、人物の外の輪郭と同じ太さ・同じ墨の線が引かれた。
色の境は物の形の境でも輪郭でもない。人の線画は形の輪郭（人物と背景の境、部位の境、元絵に描かれた線）を引き、色の境は
塗りに任せる。引くとしても細く薄い線にする。

線ごとに、元絵で線の両脇（法線の向きに BORDER_SIDE 画素）の色を読み、次のどれにも当たらない所を「色の境の点」とする。
- 元絵に描かれた線（真ん中が両脇より暗い谷、または明るい筋。細い線は valley_lines.drawn で見る。4 画素離れた両脇だけで見ると、
  片側の暗い細い線を見落とし、手と脚の輪郭が薄い灰色になった）
- 人物と背景の境（trace_lines._figure）
- 部位分けで部位の違う境（phase_tools.parts_known が読めたとき）
- 墨のように暗い所の縁（太い線、目、黒い服の縁）
- 両脇の色がほとんど同じ所（境ではない）
- 両脇の明るさが大きく違う所（別の物どうしの境。人物の形が背景と分けられない絵で、手と脚の輪郭が薄い灰色になった）
色の境の点が BORDER_RUN 画素より長く続く所を、線から切り分けて色の境の線にする（色の境の点が BORDER_SHARE より多い線は
1 本ごと）。1 本の輪郭の線が途中だけ色の境を走ることが多く（手本の剣士で清書の線の 3 割）、線ごとに分けると半端に残った。
色の境の線は、短い物は引かず、長い物は輪郭の線の半分以下の太さ（1 画素より細いと点線に割れるので BORDER_LEAST まで）・薄い墨で引く。
切った残りの輪郭の短い切れ端は、色の境の所に含める。線の位置と、輪郭の線の所は変えない。"""
from __future__ import annotations

import math

BORDER_SIDE = 4.0     # 線の両脇を測る距離（画素、元絵の大きさ）。trace_lines.LIGHT_SIDE と同じ（私の推測）
BORDER_VALLEY = 6.0   # 真ん中が両脇よりこれ（Lab の L）以上暗い（明るい）所は、元絵に描かれた線とみる（trace_lines.LIGHT_VALLEY と同じ）
BORDER_DARK = 35.0    # 真ん中がこれ（Lab の L）より暗い所は、墨の形（太い線、目、黒い服の縁）の上とみる（trace_lines.LIGHT_INK と同じ）
BORDER_INK_SIDE = 22.0  # 両脇のどちらかがこれ（Lab の L）より暗い所も墨の形の縁とみる。影の濃い赤（L 30 前後）の縁は色の境のまま（私の推測）
BORDER_STEP = 8.0     # 両脇の色の差（Lab の距離）がこれより小さい所は境でないとみる（私の推測）
BORDER_LIGHT = 15.0   # 両脇の明るさの差（Lab の L）がこれ以上の所は、別の物どうしの境（肌や赤いマフラーと暗い壁）とみて輪郭のまま引く（私の推測）
BORDER_SHARE = 0.6    # 線の点のこの割合より多くが色の境の点なら、1 本ごと色の境の線（私の推測）
BORDER_RUN = 12.0     # 色の境の点がこの長さ（画素）より長く続く所だけを切り分ける。短い続きは測りのむら（trace_lines.LIGHT_RUN と同じ）
BORDER_DROP = 0.04    # これより短い（割合、短い辺）色の境の線は引かない（私の推測）
BORDER_WIDTH = 0.45   # 色の境の線の太さの上限（輪郭の線の一番太い太さに対する割合。半分以下。私の推測）
BORDER_LEAST = 1.1    # 色の境の線の太さの下限（画素）。1 画素より細い線は、描くと点線に割れた（私の推測）
BORDER_REACH = 0.008  # repaint: 色の境の線の所として紙に戻す距離の下限（割合、短い辺。写した絵の線の太さの半分ほど。私の推測）
BORDER_GRAY = 165     # 色の境の線の墨の明るさ（0〜255）。描いた線が明るさ 160〜200 の薄い灰になる。もっと明るいと 1 画素の線が点線に割れた（私の推測）
BORDER_ENDS = 0.75   # 色の境の線の入りと抜きの筆圧（途中は 1。浅くして細い線を点に割らない。私の推測）


def _lab(reference):
    import numpy as np
    from scipy.ndimage import gaussian_filter
    from skimage.color import rgb2lab

    lab = rgb2lab(np.asarray(reference.convert("RGB"), np.float32) / 255.0)
    return np.stack([gaussian_filter(lab[..., c], 1.0) for c in range(3)], -1)


def _border_points(xy, lab, body, labels, drawn):
    """線の点（元絵の大きさの (x, y)）ごとに、色の境の点かどうか"""
    import numpy as np
    from scipy.ndimage import map_coordinates

    r = np.asarray(xy, np.float64)
    if len(r) < 3:
        return np.zeros(len(r), bool)
    t = np.gradient(r, axis=0)
    t /= np.maximum(np.hypot(*t.T), 1e-9)[:, None]
    n = np.stack([-t[:, 1], t[:, 0]], 1)
    h, w = body.shape

    def at(q):
        return np.stack([map_coordinates(lab[..., c], [q[:, 1], q[:, 0]], order=1, mode="nearest") for c in range(3)], -1)

    def cell(q):
        return np.rint(q[:, 1]).astype(int).clip(0, h - 1), np.rint(q[:, 0]).astype(int).clip(0, w - 1)
    qa, qb = r + BORDER_SIDE * n, r - BORDER_SIDE * n
    c, a, b = at(r), at(qa), at(qb)
    valley = np.minimum(a[:, 0], b[:, 0]) - c[:, 0]
    ridge = c[:, 0] - np.maximum(a[:, 0], b[:, 0])
    step = np.linalg.norm(a - b, axis=1)
    ya, xa = cell(qa)
    yb, xb = cell(qb)
    border = (valley < BORDER_VALLEY) & (ridge < BORDER_VALLEY) & (step >= BORDER_STEP)
    border &= (c[:, 0] >= BORDER_DARK) & (np.minimum(a[:, 0], b[:, 0]) >= BORDER_INK_SIDE)
    border &= np.abs(a[:, 0] - b[:, 0]) < BORDER_LIGHT
    level = body[ya, xa] == body[yb, xb]
    if labels is not None:   # 両脇とも人と分かっている所は、色から分けた形で決めない（trace_lines._light_points と同じ）
        level |= (labels[ya, xa] > 0) & (labels[yb, xb] > 0)
    border &= level
    ym, xm = cell(r)
    border &= ~drawn[ym, xm]
    if labels is not None:
        border &= labels[ya, xa] == labels[yb, xb]
    return border


def _context(reference):
    import numpy as np

    from atelier.ai import phase_tools as pt
    from atelier.ai import trace_lines, valley_lines

    lab = _lab(reference)
    body = trace_lines._figure(lab)
    try:
        labels = pt.parts_known(reference)
    except Exception:   # noqa: BLE001  部位分けが読めなければ、色と人物の形だけで分ける
        labels = None
    if labels is not None and np.asarray(labels).shape != body.shape:
        labels = None
    rgb = reference.convert("RGB")
    return lab, body, labels, valley_lines.drawn(rgb, trace_lines.drawn_and_edges(rgb)[2])


def _flags(st, ctx, scale, *, split=True, keep=None, keep_from=0.0):
    """ストロークの点ごとに、色の境の点か（短い続きをならした物）。顔の線（目・眉）と点の少ない線は全部 False。
    split が偽なら、線を切り分けず 1 本ごとに決める（全部 True か全部 False）。keep（描く絵の大きさの真偽の配列）の上の点は輪郭のまま。
    keep_from（画素）より短い線は、keep の上でも色の境の線のまま（soften が除く）"""
    import numpy as np
    from scipy.ndimage import median_filter

    pts = st.get("points") or []
    if st.get("what") == "顔" or len(pts) < 3:
        return np.zeros(len(pts), bool)
    sx, sy = scale
    xy = [(p[0] * sx, p[1] * sy) for p in pts]
    flag = _border_points(xy, *ctx)
    if keep is not None and _length(pts) >= keep_from:
        h, w = keep.shape
        flag &= ~keep[np.clip(np.rint([p[1] for p in pts]).astype(int), 0, h - 1),
                      np.clip(np.rint([p[0] for p in pts]).astype(int), 0, w - 1)]
    flag = median_filter(flag.astype(np.uint8), 5, mode="nearest") > 0
    if flag.mean() > BORDER_SHARE:
        return np.ones(len(pts), bool)
    if not split:
        return np.zeros(len(pts), bool)
    step = np.concatenate([[0.0], np.hypot(*np.diff(np.asarray([p[:2] for p in pts], float), axis=0).T)])
    for r in np.split(np.arange(len(pts)), np.flatnonzero(np.diff(flag.astype(int)) != 0) + 1):
        if flag[r[0]] and step[r[1:]].sum() < BORDER_RUN:
            flag[r] = False
    return flag


def borders(reference, strokes, size):
    """ストロークごとに、色の境の点の割合（0〜1。soften が切り分ける所の割合）。strokes は size の大きさの絵に引くストローク"""
    if not strokes:
        return []
    ctx = _context(reference)
    scale = (reference.width / max(1, size[0]), reference.height / max(1, size[1]))
    return [float(_flags(st, ctx, scale).mean()) if st.get("points") else 0.0 for st in strokes]


def _length(points):
    return sum(math.dist(a[:2], b[:2]) for a, b in zip(points, points[1:]))


def _absorb_scraps(flag, pts, least):
    """色の境の所に挟まれた（または線の端に残った）、least より短い輪郭の所を色の境の所に含める。
    切り分けたあとに輪郭の短い切れ端が濃いまま浮かないようにする"""
    import numpy as np

    flag = flag.copy()
    runs = np.split(np.arange(len(pts)), np.flatnonzero(np.diff(flag.astype(int)) != 0) + 1)
    for r in runs:
        if not flag[r[0]] and _length(pts[r[0]:r[-1] + 2]) < least:
            flag[r] = True
    return flag


def soften(reference, strokes, size, numbers=None, parts=None, *, split=True, keep=None, keep_from=0.0, finish=False):
    """色の境の線の所を切り分け、短い物は除き、長い物は輪郭の線の BORDER_WIDTH 倍以下の太さと薄い墨にしたストロークの list。
    色の境を走らない線はそのまま（同じ物）返す。numbers（dict）を渡すと、細く薄くした線の数と除いた数を書く。
    parts（dict）を渡すと、"border"（切り分けた色の境の所。元の太さ）・"outline"（輪郭の線と、切った残り）・"thin"（細く薄くした線）を書く。
    split が偽なら線を切り分けない（色の境の点が BORDER_SHARE より多い線だけを 1 本ごと細く薄くする）。
    keep（size の大きさの真偽の配列）の上は輪郭のまま残す（Pro の清書は、線画で濃く引いた所を薄くしない）。
    keep_from（画素）より短い線には keep を使わない（Plus の線画は、色の境に掛かる短い切れ端を足さない）。
    finish が真（Pro の線画）なら、薄い灰色で残す前に 2 つを決める。人物の外の線（窓の枠、巾木、カーテン）は物の縁なので、短くても
    輪郭のまま引く。人物の中の影と光の境は、塗りと影の斜線が受け持つので引かない"""
    if not strokes or reference is None:
        return strokes
    import numpy as np

    ctx = _context(reference)
    scale = (reference.width / max(1, size[0]), reference.height / max(1, size[1]))
    flags = [_flags(st, ctx, scale, split=split, keep=keep, keep_from=keep_from) for st in strokes]
    shade = set()
    if finish:
        from atelier.ai import trace_lines
        # 人の外と言えるのは、部位分けで分かるときだけ。色から分けた形（_figure）は、背景と近い色の脚や顔を背景に数えるので、
        # 太ももに落ちたスカートの影の境が、部屋の縁として濃く引かれた
        person = np.ones(ctx[1].shape, bool) if ctx[2] is None else np.asarray(ctx[2]) > 0
        inside = []
        for k, (st, flag) in enumerate(zip(strokes, flags)):
            if not flag.any():
                continue
            at = [(p[0] * scale[0], p[1] * scale[1]) for p in st["points"]]
            x, y = np.rint(np.asarray(at)).astype(int).T
            if person[y.clip(0, person.shape[0] - 1), x.clip(0, person.shape[1] - 1)].mean() < 0.5:
                flags[k] = np.zeros(len(flag), bool)
            else:
                inside.append((k, trace_lines._dense(at)))
        inside = [(k, at) for k, at in inside if len(at) >= 3]
        shade = {k for (k, _), dark in zip(inside, trace_lines._shade_of(reference, [at for _, at in inside])) if dark.mean() > 0.5}
    widths = [float(st.get("width", 0.0)) for st, f in zip(strokes, flags) if not f.all()]
    outline = max(widths or [float(st.get("width", 0.0)) for st in strokes])
    least = BORDER_DROP * min(size)
    out, border, kept, thin, dropped = [], [], [], [], 0
    for k, (st, flag) in enumerate(zip(strokes, flags)):
        if k in shade:
            border.append(st)
            dropped += 1
            continue
        if not flag.any():
            out.append(st)
            kept.append(st)
            continue
        pts = st["points"]
        flag = _absorb_scraps(flag, pts, least)
        for r in np.split(np.arange(len(pts)), np.flatnonzero(np.diff(flag.astype(int)) != 0) + 1):
            piece = pts[r[0]:r[-1] + 2]   # 隣の所と 1 点重ねて、切った所に隙間を作らない
            if len(piece) < 2:
                continue
            if not flag[r[0]]:
                piece = dict(st, points=list(piece))
                out.append(piece)
                kept.append(piece)
                continue
            border.append(dict(st, points=list(piece)))
            if _length(piece) < least:
                dropped += 1
                continue
            # 途中の筆圧は一定にし、入りと抜きだけを浅く付ける（深く細ると、細い線が点に割れた）
            from atelier.paint import stroke_pressure
            u, total = stroke_pressure.along(piece)
            prs = stroke_pressure.ends(u, 1.0, low_share=BORDER_ENDS, length=total, size=float(st.get("width", outline)))
            piece = dict(st, points=[(p[0], p[1], round(float(q), 3)) for p, q in zip(piece, prs)])
            piece["width"] = round(min(float(st.get("width", outline)), max(BORDER_LEAST, BORDER_WIDTH * outline)), 2)
            piece["color"] = tuple(max(int(v), BORDER_GRAY + 3 * (k == 2)) for k, v in enumerate(st.get("color", (22, 22, 25))))
            out.append(piece)
            thin.append(piece)
    if numbers is not None:
        numbers["border_lines"] = len(thin)
        numbers["border_dropped"] = dropped
    if parts is not None:
        parts.update(border=border, outline=kept, thin=thin)
    return out


def repaint(frame, parts, size):
    """線を写した絵（frame。ストロークを描いた絵とは限らない）の、色の境の線の所を描き直した絵。parts は soften が書いた物。
    切り分けた色の境の所の近く（その線の太さの内で、輪郭の線より近い所）の画素を紙に戻し、細く薄くした線を描き重ねる。
    輪郭の線の画素は変えない"""
    import numpy as np
    from PIL import Image, ImageChops, ImageDraw
    from scipy.ndimage import distance_transform_edt

    from atelier.paint.stroke_render import render

    if not parts or not parts.get("border"):
        return frame
    w, h = map(int, size)

    def mask(strokes, grow, least=0.0):
        sheet = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(sheet)
        for st in strokes:
            pts = [(float(p[0]), float(p[1])) for p in st["points"]]
            r = max(1.0, least, float(st.get("width", 1.0)) * grow)
            if len(pts) > 1:
                d.line(pts, fill=255, width=max(1, int(round(2 * r))), joint="curve")
            for x, y in pts[:: max(1, len(pts) - 1)]:
                d.ellipse((x - r, y - r, x + r, y + r), fill=255)
        return np.asarray(sheet) > 0

    # 写した絵の線は、ストロークより太いことがある（Plus の清書は元絵から抜いた線の絵）。その太さの分（BORDER_REACH）も戻す
    near = mask(parts["border"], 1.2, BORDER_REACH * min(w, h))
    if parts.get("outline"):
        to_border = distance_transform_edt(~mask(parts["border"], 0.0))
        to_outline = distance_transform_edt(~mask(parts["outline"], 0.0))
        near &= to_border < to_outline
    a = np.asarray(frame.convert("RGB")).copy()
    a[near] = 255
    out = Image.fromarray(a)
    if parts.get("thin"):
        out = ImageChops.darker(out, render(parts["thin"], (w, h)))
    return out
