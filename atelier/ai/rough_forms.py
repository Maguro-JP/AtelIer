"""ラフ画の大きな塊を、大づかみの形（凸包の弧、台形、帯、筒）の線にする。

前は塊の縁（部位分けか色の塊）をそのまま角だけ落としてなぞっていた。そのため、マフラーで切り抜かれた上着がフードの付いた
変な服の形になり、髪の下の縁が顔の上にへこんだお椀の形を作り、スカートの上の縁が上着の裾の波を写し、ラフ画の墨の 6〜8 割が
土台の細かい縁の上に乗った（なぞり書きに近い）。人がラフを描くときは、塊を単純な形（髪は頭を包む弧、胴は台形、袖は筒、
スカートは台形、マフラーは首の帯と垂れる帯）に置き換えて描く（docs/knowledge/tech/rough-and-atari.md）。

ここでは、塊の縁は大きさと位置を測るためだけに使い、描く線は体の点と測った大きさから作る。どの関数も模型を呼ばない。
返すのは、線の点の列（画素の座標）の並び。
"""
from __future__ import annotations

import math


def hull(pts):
    """点の凸包（反時計回りではなく、画像の座標で上から時計回りに並ぶ）。Andrew の monotone chain"""
    pts = sorted(set((float(x), float(y)) for x, y in pts))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def cell_points(mask, f):
    """升目の塊の、行ごとと列ごとの端の升目の四隅（画素の座標）。凸包はこれだけで決まる"""
    import numpy as np
    m = np.asarray(mask, bool)
    out = []
    for y in np.nonzero(m.any(axis=1))[0]:
        xs = np.nonzero(m[y])[0]
        for x in (xs[0], xs[-1]):
            out += [(x * f, y * f), ((x + 1) * f, y * f), (x * f, (y + 1) * f), ((x + 1) * f, (y + 1) * f)]
    return out


def solidity(mask, f):
    """塊の広さと凸包の広さの比（1 に近いほど丸い一つの塊。腕の伸びた上着や両脚の肌は小さい）"""
    import numpy as np
    hp = hull(cell_points(mask, f))
    if len(hp) < 3:
        return 0.0
    a = abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(hp, hp[1:] + hp[:1]))) / 2
    return float(np.asarray(mask, bool).sum() * f * f / a) if a else 0.0


def chaikin_open(pts, times=2):
    for _ in range(times):
        if len(pts) < 3:
            return pts
        out = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            out.append((a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25))
            out.append((a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75))
        out.append(pts[-1])
        pts = out
    return pts


def rounded_loop(poly, times=3):
    """多角形の角を丸めた閉じた輪（最初の点で閉じる）"""
    from atelier.ai import stroke_shapes as sh
    if len(poly) < 3:
        return list(poly)
    soft = sh.chaikin(list(poly), closed=True, times=times)
    return soft + [soft[0]]


def hull_loop(mask, f):
    """塊の凸包の角を丸めた閉じた輪"""
    return rounded_loop(hull(cell_points(mask, f)))


def hair_arc(mask, f, frame):
    """髪の塊を、頭を包む 1 本の弧にする。凸包のうち顔の前を横切る辺（髪の先どうしを顎の下で結ぶ辺、前髪の下の縁）は描かない。
    髪の下の縁をなぞると、顔の上にへこんだお椀や仮面の形になった"""
    import numpy as np
    from atelier.ai import rough_blocks as rb
    comps = rb.components(np.asarray(mask, bool))
    if not comps:
        return []
    H, W = frame["head_h"], frame["head_w"]
    x0, top, x1, chin = frame["head_box"]
    hcx = (x0 + x1) / 2
    keep = np.zeros_like(comps[0][0])
    for c, n in comps:
        ys, xs = np.nonzero(c)
        if n >= 0.15 * comps[0][1] and abs(xs.mean() * f - hcx) < W:
            keep |= c
    keep = hair_body(keep, f, H, frame["head_box"])
    hp = hull(cell_points(keep, f))
    if len(hp) < 3:
        return []
    face_top = frame["eye_y"] - 0.3 * H
    fx = frame["nose_x"] * 0.5 + hcx * 0.5
    half = W * 0.42

    def facing(a, b):
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        return my > face_top and abs(mx - fx) < half
    n = len(hp)
    bad = [facing(hp[i], hp[(i + 1) % n]) for i in range(n)]
    if all(bad) or not any(bad):
        return [chaikin_open(hp + [hp[0]], 3)]
    return [chaikin_open(_densify_corners(p), 3) for p in _hair_runs(hp, bad)]


def off_edges(p, masks, f, below_y, near):
    """線 p のうち、below_y より下で、塊 masks（升目の真偽）のどれかから near（画素）より近い点を落とし、残った続きの点の列を返す。
    髪の弧を、髪に混じった上着の暗い色の所まで伸ばすと、マフラーの縁をなぞる線になった"""
    import numpy as np
    from atelier.ai import rough_blocks as rb
    if not masks:
        return [list(p)]
    grown = np.zeros_like(np.asarray(masks[0], bool))
    r = max(1, int(round(near / f)))
    for m in masks:
        grown |= rb.shift_or(np.asarray(m, bool), r)
    gh, gw = grown.shape
    out, cur = [], []
    for q in p:
        x, y = q[0], q[1]
        bad = y > below_y and grown[int(min(gh - 1, max(0, y // f))), int(min(gw - 1, max(0, x // f)))]
        if bad:
            if len(cur) >= 2:
                out.append(cur)
            cur = []
        else:
            cur.append(q)
    if len(cur) >= 2:
        out.append(cur)
    return out


HOOK_SPAN = 0.3    # 線の端からこの倍（頭の高さ）の間で、
HOOK_TURN = 60.0   # 向きがこの角度（度）より大きく折り返す所は、鉤の形として切り落とす（取りまとめの決まり）
HAIR_THIN = 0.1    # 髪の塊から、この倍（頭の高さ）より細い出っ張り（毛先、上げた手の指へ漏れた色）を落とす（取りまとめの決まりの 0.1H。
                   # 落とさないと、凸包が出っ張りの先まで伸び、髪の線が頭の外の手の上まで届いた）


def hair_body(mask, f, H, head_box=None):
    """髪の塊から、頭の枠の左右の外にある HAIR_THIN*H より細い出っ張りを落とした本体。頭の枠の内の細い髪（顔の脇に垂れる髪）は
    落とさない。頭の枠が無いか、落とすと大半が消えるなら元のまま"""
    import numpy as np
    from atelier.ai import rough_blocks as rb
    m = np.asarray(mask, bool)
    if head_box is None:
        return m
    r = max(1, int(round(HAIR_THIN * H / f)))
    cols = np.arange(m.shape[1]) * f + f / 2
    inside = (cols >= head_box[0]) & (cols <= head_box[2])
    out = (m & inside[None, :]) | (rb.opened(m, r) & ~inside[None, :])
    parts = rb.components(out)
    if not parts:
        return m
    keep = np.zeros_like(m)
    for c, n in parts:
        if n >= 0.15 * parts[0][1]:
            keep |= c
    return keep if keep.sum() >= 0.5 * m.sum() else m


def _resample(p, step):
    """点の列を、step ごとの点に置き直す（最後の step に満たない残りは落とす）"""
    out = [tuple(p[0])]
    for b in p[1:]:
        a = out[-1]
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        while d >= step:
            t = step / d
            a = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            out.append(a)
            d = math.hypot(b[0] - a[0], b[1] - a[1])
    return out


def unhook(p, H):
    """線の両端の HOOK_SPAN*H の間で、端の向きから HOOK_TURN 度より大きく折り返す所があれば、その所から先の端を切り落とす。
    凸包の弧の端は、顔の前で止める所で内側へ曲がり込み、鉤の形になった"""
    step = 0.05 * H
    if step <= 0 or len(p) < 3:
        return p
    n = int(round(HOOK_SPAN / 0.05))
    for _ in range(2):   # 始めの端、終わりの端
        for _k in range(6):
            r = _resample(p, step)
            if len(r) < 4:
                break
            d0 = math.atan2(r[1][1] - r[0][1], r[1][0] - r[0][0])
            cut = None
            for i in range(1, min(n, len(r) - 1)):
                d = math.atan2(r[i + 1][1] - r[i][1], r[i + 1][0] - r[i][0])
                if abs((d - d0 + math.pi) % (2 * math.pi) - math.pi) > math.radians(HOOK_TURN):
                    cut = i
                    break
            if cut is None:
                break
            p = r[cut:]
        p = p[::-1]
    return p


def _hair_runs(hp, bad):
    """凸包の辺のうち、顔の前の辺（bad）で区切った続きの点の列（弧は 1 本か、左右の 2 本）"""
    n = len(hp)
    out, cur = [], []
    start = next(i for i in range(n) if bad[i])
    for k in range(1, n + 1):
        i = (start + k) % n
        if bad[i]:
            if cur:
                cur.append(hp[i])
                out.append(cur)
            cur = []
        else:
            if not cur:
                cur = [hp[i]]
            cur.append(hp[(i + 1) % n])
    if cur:
        out.append(cur)
    return [p for p in out if len(p) >= 2]


def _densify_corners(p):
    """角丸めで辺がつぶれないよう、長い辺の真ん中に点を足す"""
    out = [p[0]]
    for a, b in zip(p, p[1:]):
        out.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
        out.append(b)
    return out


def _row_run(mask, f, y, x_mid, reach):
    """行 y（画素）で、x_mid から ±reach の内にある塊の左端と右端（画素）。無ければ None"""
    import numpy as np
    m = np.asarray(mask, bool)
    r = int(min(m.shape[0] - 1, max(0, y // f)))
    xs = np.nonzero(m[r])[0]
    if len(xs) == 0:
        return None
    px = xs * f + f / 2
    px = px[np.abs(px - x_mid) < reach]
    if len(px) == 0:
        return None
    return float(px.min() - f / 2), float(px.max() + f / 2)


def offset_sides(axis, halves):
    """折れ線 axis の両側に、点ごとの半分の太さ halves で沿う 2 本の線"""
    n = len(axis)
    left, right = [], []
    for i, p in enumerate(axis):
        a, b = axis[max(0, i - 1)], axis[min(n - 1, i + 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        tl = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / tl, tx / tl
        left.append((p[0] + nx * halves[i], p[1] + ny * halves[i]))
        right.append((p[0] - nx * halves[i], p[1] - ny * halves[i]))
    return left, right


def coat_hem(mask, f, frame):
    """上着の裾の高さ（画素）。胴の真ん中の列での上着の一番下を、腰の少し上から股の下までに収める"""
    import numpy as np
    H = frame["head_h"]
    shs, hps = frame["shoulders"], frame["hips"]
    sw = math.hypot(shs["左"][0] - shs["右"][0], shs["左"][1] - shs["右"][1]) or H
    cx = (shs["右"][0] + shs["左"][0] + hps["右"][0] + hps["左"][0]) / 4
    m = np.asarray(mask, bool)
    cols = np.arange(m.shape[1]) * f + f / 2
    mid = np.abs(cols - cx) < 0.35 * sw
    rows = np.nonzero(m[:, mid].any(axis=1))[0]
    hip_y = (hps["右"][1] + hps["左"][1]) / 2
    hem = float((rows.max() + 1) * f) if len(rows) else hip_y
    return min(max(hem, hip_y - 0.3 * H), frame["crotch"][1] + 1.2 * H)


def torso(mask, f, frame):
    """上着の胴を台形にする。肩の外から裾の角への脇の線（左右）と、首から肩への線、裾の線。
    返すのは [(what, 点の列)]。裾は胴の真ん中の列での上着の一番下、裾の幅は裾の少し上の行の上着の幅（肩幅の 0.45〜0.85 倍に収める）"""
    import numpy as np
    H = frame["head_h"]
    shs = frame["shoulders"]
    R, L = shs["右"], shs["左"]
    sw = math.hypot(L[0] - R[0], L[1] - R[1]) or H
    neck = frame["neck"]
    cx = (R[0] + L[0] + frame["hips"]["右"][0] + frame["hips"]["左"][0]) / 4
    m = np.asarray(mask, bool)
    hem = coat_hem(m, f, frame)
    run = _row_run(m, f, hem - 0.15 * H, cx, 0.9 * sw)
    half = (run[1] - run[0]) / 2 if run else 0.6 * sw
    half = min(0.85 * sw, max(0.45 * sw, half))
    hx = (run[0] + run[1]) / 2 if run else cx
    hx = cx + max(-0.15 * sw, min(0.15 * sw, hx - cx))
    out = []
    for s, sgn in (("右", -1 if R[0] < L[0] else 1), ("左", 1 if R[0] < L[0] else -1)):
        p = shs[s]
        outer = (p[0] + sgn * 0.1 * H, p[1])
        neck_side = (neck[0] + sgn * 0.22 * H, max(neck[1] - 0.05 * H, (R[1] + L[1]) / 2 - 0.12 * H))   # 肩の線より大きく上へ出さない
        corner = (hx + sgn * half, hem)
        bulge = ((outer[0] + corner[0]) / 2 + sgn * 0.04 * H, (outer[1] + corner[1]) / 2)
        out.append(("上着", chaikin_open([neck_side, outer, bulge, corner], 2)))
    lft, rgt = hx - half, hx + half
    out.append(("上着", [(lft, hem), ((lft + hx) / 2, hem + 0.04 * H), (hx, hem + 0.06 * H), ((rgt + hx) / 2, hem + 0.04 * H), (rgt, hem)]))
    return out


def _side_widths(mask, f, p, normal, lo, hi):
    """点 p から法線の +側と -側へ、塊の外に出るまでの距離（画素）を側ごとに。片側だけが hi まで塊の外に出ない（上着の胴に続く袖の
    内側）ときは、その側も縁の見つかった側の距離にする。両側の平均を両側に使うと、胴に続く側の hi が混ざり、袖の外の線が
    腕の縁より外を通った（本物の土台の折りたたんだ腕で、腕の縁から 10〜20 画素外）"""
    import numpy as np
    m = np.asarray(mask, bool)
    gh, gw = m.shape
    ds = []
    for side in (1, -1):
        d = 0.0
        step = f * 0.75
        while d < hi:
            x, y = p[0] + side * normal[0] * (d + step), p[1] + side * normal[1] * (d + step)
            r, c = int(y // f), int(x // f)
            if not (0 <= r < gh and 0 <= c < gw) or not m[r, c]:
                break
            d += step
        ds.append(d)
    if ds[0] >= hi > ds[1]:
        ds[0] = ds[1]
    elif ds[1] >= hi > ds[0]:
        ds[1] = ds[0]
    return tuple(min(hi, max(lo, v)) for v in ds)


def _tube(mask, f, a, b, lo, hi, end_cap):
    """a から b までの筒の両側の線（と、end_cap なら b の口の線）。太さは a と b の近くで側ごとに測り、間はなめらかにつなぐ"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy) or 1.0
    nrm = (-dy / d, dx / d)
    ha = _side_widths(mask, f, (a[0] + dx * 0.2, a[1] + dy * 0.2), nrm, lo, hi)
    hb = _side_widths(mask, f, (a[0] + dx * 0.8, a[1] + dy * 0.8), nrm, lo, hi)
    hb = tuple(min(u, v) for u, v in zip(hb, ha))
    pts = [(a[0] + dx * k / 6, a[1] + dy * k / 6) for k in range(7)]
    one = offset_sides(pts, [ha[0] + (hb[0] - ha[0]) * k / 6 for k in range(7)])[0]
    two = offset_sides(pts, [ha[1] + (hb[1] - ha[1]) * k / 6 for k in range(7)])[1]
    out = [one, two]
    if end_cap:
        out.append([one[-1], two[-1]])
    return out


ELBOW_CORNER = 0.25   # 肘の角の点が肘からこれ（頭の高さの倍）より遠いときは弧で回る（尖った角が肘の外へ突き出た。私の推測）


def _meet(a1, a2, b1, b2):
    """直線 a1-a2 と直線 b1-b2 の交わる点。平行なら None"""
    d = (a2[0] - a1[0]) * (b2[1] - b1[1]) - (a2[1] - a1[1]) * (b2[0] - b1[0])
    if abs(d) < 1e-6:
        return None
    t = ((b1[0] - a1[0]) * (b2[1] - b1[1]) - (b1[1] - a1[1]) * (b2[0] - b1[0])) / d
    return (a1[0] + (a2[0] - a1[0]) * t, a1[1] + (a2[1] - a1[1]) * t)


def _elbow_arc(e, p, q, a, b):
    """肘 e のまわりを、p から q へ、曲げの外側（a と b の向きと反対の側）を通って回る弧の点"""
    ux, uy = a[0] - e[0], a[1] - e[1]
    vx, vy = b[0] - e[0], b[1] - e[1]
    lu, lv = math.hypot(ux, uy) or 1.0, math.hypot(vx, vy) or 1.0
    away = math.atan2(-(uy / lu + vy / lv), -(ux / lu + vx / lv))
    a1, a2 = math.atan2(p[1] - e[1], p[0] - e[0]), math.atan2(q[1] - e[1], q[0] - e[0])
    r1, r2 = math.hypot(p[0] - e[0], p[1] - e[1]), math.hypot(q[0] - e[0], q[1] - e[1])
    span = (a2 - a1) % (2 * math.pi)
    if (away - a1) % (2 * math.pi) > span:   # 反時計回りでは外側を通らない: 時計回りに回る
        span -= 2 * math.pi
    out = []
    for k in range(9):
        t = k / 8
        ang, r = a1 + span * t, r1 + (r2 - r1) * t
        out.append((e[0] + r * math.cos(ang), e[1] + r * math.sin(ang)))
    return out


FOLD_ANGLE = 45     # 肘で上腕と前腕の間の角がこれ（度）より狭ければ、折りたたんだ腕とする（私の推測）
FOLD_MARGIN = 0.04   # 折りたたんだ腕で、上腕の線のうち前腕の筒からこれ（頭の高さの倍）の内に入る所は描かない（私の推測）
FOLD_LEAST = 0.08    # 前腕の筒の外に残った上腕の線の切れ端は、これ（頭の高さの倍）より短ければ描かない（私の推測）


def _inside(poly, q):
    """点 q が閉じた点の列 poly の内か（偶奇の規則）"""
    x, y = q
    got = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            got = not got
    return got


def _to_ring(poly, q):
    """点 q から閉じた点の列 poly の辺までの一番近い距離"""
    best = math.inf
    for p, r in zip(poly, poly[1:] + poly[:1]):
        dx, dy = r[0] - p[0], r[1] - p[1]
        n = dx * dx + dy * dy
        t = 0.0 if n < 1e-9 else max(0.0, min(1.0, ((q[0] - p[0]) * dx + (q[1] - p[1]) * dy) / n))
        best = min(best, math.hypot(q[0] - p[0] - t * dx, q[1] - p[1] - t * dy))
    return best


def _outside_runs(line, poly, margin, least):
    """折れ線 line のうち、閉じた形 poly の内と、辺から margin の内を除いた続き（least より短い切れ端は捨てる）"""
    dense = [line[0]]
    for a, b in zip(line, line[1:]):
        n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 2.0))
        dense += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1)]
    runs, run = [], []
    for q in dense:
        if _inside(poly, q) or _to_ring(poly, q) <= margin:
            if run:
                runs.append(run)
            run = []
        else:
            run.append(q)
    if run:
        runs.append(run)
    return [r for r in runs if len(r) >= 2 and sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(r, r[1:])) >= least]


def sleeve(mask, f, frame, s):
    """袖を、肩から肘の筒（「袖」）と、肘から手首までの前腕の筒（「前腕」。手首に袖口の短い線）にする。肘では同じ側の線どうしを
    交わる所で止めてつなぎ、曲がった 1 本に見えるようにする（2 本の筒を重ねただけでは、肘で線が X に交差した）。曲げが深くて
    交わる所が遠いときは、上腕の線に肘のまわりの弧を付け、前腕の筒は肘から描く（折りたたんだ腕では上腕の筒に重なってよい）。
    前は前腕を手首の手前で止め、手の楕円が袖の先から離れて浮き、折りたたんだ腕では前腕が描かれないことがあった。
    肘の点が無ければ []"""
    H = frame["head_h"]
    a, e, w = frame["shoulders"][s], frame["elbows"].get(s), frame["wrists"].get(s)
    if e is None:
        return []
    up = _tube(mask, f, a, e, 0.1 * H, 0.26 * H, w is None)
    if w is None:
        return [(f"{s}袖", p) for p in up]
    fo = _tube(mask, f, e, w, 0.09 * H, 0.22 * H, True)
    out = []
    starts = []
    for k in (0, 1):
        u, v = up[k], fo[k]
        m = _meet(u[0], u[-1], v[0], v[-1])
        if m is not None and math.hypot(m[0] - e[0], m[1] - e[1]) < ELBOW_CORNER * H:
            out.append((f"{s}袖", [u[0], m]))
            starts.append(m)
        else:   # 深く曲げた肘の外側: 肘のまわりを回る弧（筒を重ねると X に交差した）
            out.append((f"{s}袖", u[:-1] + _elbow_arc(e, u[-1], v[0], a, w)))
            starts.append(v[0])
    ua, uw = (a[0] - e[0], a[1] - e[1]), (w[0] - e[0], w[1] - e[1])
    cos = (ua[0] * uw[0] + ua[1] * uw[1]) / ((math.hypot(*ua) * math.hypot(*uw)) or 1.0)
    if cos > math.cos(math.radians(FOLD_ANGLE)):
        # 深く折りたたんだ腕は、前腕が上腕の前に重なる。上腕の線を前腕の筒の内と縁の近くまで描くと、腕の縁に上腕と前腕の線が
        # 平行に 2 本並び、二重に見えた（本物の土台の顔の横に上げた腕）。前腕の筒の外に出る所だけを描く
        ring = list(fo[0]) + list(reversed(fo[1]))
        out = [(nm, r) for nm, line in out for r in _outside_runs(line, ring, FOLD_MARGIN * H, FOLD_LEAST * H)]
    for k in (0, 1):
        v = fo[k]
        out.append((f"{s}前腕", [starts[k]] + list(v[1:])))
    out.append((f"{s}前腕", fo[2]))
    return out


def scarf(mask, f, frame):
    """マフラーを、首に巻いた帯（角を丸めた輪）と、胸に垂れる帯（細長い四角を丸めた輪、大きい順に 2 本まで）にする"""
    import numpy as np
    from atelier.ai import rough_blocks as rb
    m = np.asarray(mask, bool)
    widths = m.sum(axis=1)
    ys = np.nonzero(widths)[0]
    if len(ys) == 0:
        return []
    # 首に巻いた帯は、首の付け根から頭の高さの 0.25 倍下まで（幅の一番広い行で切ると、巻いた所が細い板になった。私の推測）
    band_end = int(min(ys.max(), max(ys.min() + 1, (frame["neck"][1] + 0.25 * frame["head_h"]) // f)))
    band = m.copy()
    band[band_end + 1:] = False
    tail = m.copy()
    tail[:band_end + 1] = False
    out = [("マフラー", hull_loop(band, f))]
    for c, n in rb.components(tail)[:2]:
        if n < 0.08 * m.sum():
            continue
        yy, xx = np.nonzero(c)
        pts = np.stack([xx * f + f / 2, yy * f + f / 2], axis=1).astype(float)
        mu = pts.mean(axis=0)
        cov = np.cov((pts - mu).T) if len(pts) > 2 else np.eye(2)
        val, vec = np.linalg.eigh(cov)
        major, minor = vec[:, 1], vec[:, 0]
        pm = (pts - mu) @ major
        pn = (pts - mu) @ minor
        a0, a1 = pm.min() - f / 2, pm.max() + f / 2
        b = max(f, float(np.percentile(np.abs(pn), 90)) + f / 2)
        quad = [tuple(mu + major * a0 + minor * b), tuple(mu + major * a1 + minor * b),
                tuple(mu + major * a1 - minor * b), tuple(mu + major * a0 - minor * b)]
        out.append(("マフラー", rounded_loop(quad, 2)))
    return out


HEM_SHARE = 0.25   # スカートの上の辺が上着の裾の線からこの倍（頭の高さ）の内なら、上の辺を描かない（裾の線が兼ねる。取りまとめの決まり）


def skirt(mask, f, frame, hem=None):
    """スカートを台形にする（腰の線、左右の脇、裾の線）。上の縁は上着の裾に隠れて波打つので写さず、真っ直ぐな腰の線にする。
    hem（上着の裾の高さ、画素）が上の辺から HEM_SHARE*H の内なら、上の辺は描かず、脇の線は裾の線から始める
    （上着の裾の線とスカートの上の辺が、少しずれた二重の横の線になった）。幅は塊の上のほう（見えている所）と下のほうで測り、
    下が広がる形ならそのまま台形にする"""
    import numpy as np
    H = frame["head_h"]
    m = np.asarray(mask, bool)
    ys, xs = np.nonzero(m)
    if len(ys) == 0:
        return []
    cx = float(np.median(xs) * f + f / 2)
    cols = np.unique(xs)
    tops = [ys[xs == c].min() for c in cols]
    bots = [ys[xs == c].max() for c in cols]
    top = float(np.percentile(tops, 30) * f)
    bot = float((np.percentile(bots, 70) + 1) * f)
    if bot - top < 0.3 * H:
        return []
    shared = hem is not None and abs(hem - top) <= HEM_SHARE * H and hem < bot - 0.3 * H
    seen = max(top, hem) if shared else top   # 見えている所の上の端
    r1 = _row_run(m, f, seen + 0.12 * (bot - seen), cx, 2 * H)
    r2 = _row_run(m, f, bot - 0.12 * (bot - seen), cx, 2.5 * H)
    if r1 is None or r2 is None:
        return []
    tl, tr = r1
    bl, br = min(r2[0], tl), max(r2[1], tr)
    out = []
    if not shared:
        out.append(("スカート", [(tl, top), ((tl + tr) / 2, top + 0.03 * H), (tr, top)]))
    out += [("スカート", [(tl, seen), (bl, bot)]),
            ("スカート", [(tr, seen), (br, bot)]),
            ("スカート", [(bl, bot), ((bl + br) / 2, bot + 0.05 * H), (br, bot)])]
    return out


SHAPE_MOST = 12    # 体の点が無いときに塊へ当てはめる 1 つの形の頂点の数の上限（間引く前。取りまとめの決まり）
TUBE_LONG = 2.5    # 長さが幅のこの倍より長い塊は筒（両端を閉じた細長い輪）にする（私の推測）


def elongation(mask):
    """塊の長さ / 幅（主な軸の向きの広がりの比）"""
    import numpy as np
    ys, xs = np.nonzero(np.asarray(mask, bool))
    if len(ys) < 3:
        return 1.0
    vals = np.linalg.eigvalsh(np.cov(np.stack([xs, ys]).astype(float)) + np.eye(2) * 1e-6)
    return float(math.sqrt(max(vals) / max(1e-6, min(vals))))


def _raster(poly, shape, f):
    """画素の多角形を、升目の真偽に塗る（当てはめの重なりを数えるため）"""
    import numpy as np
    from PIL import Image, ImageDraw
    gh, gw = shape
    im = Image.new("1", (gw, gh), 0)
    if len(poly) >= 3:
        ImageDraw.Draw(im).polygon([(x / f - 0.5, y / f - 0.5) for x, y in poly], fill=1)
    return np.asarray(im, bool)


def simple_shape(mask, f, U, depth=0):
    """名前の分からない塊（体の点が無いとき）を、楕円・台形・筒のうち塊に一番重なる 1 つの単純な形にする。
    返すのは [(閉じているか, 点の列)]。楕円は頂点 SHAPE_MOST 個の多角形の角を丸めた輪、台形は 4 つの角の輪、筒は両端を閉じた細長い 4 つの角の輪。
    塊の縁をなぞると、土台の輪郭に沿った線（なぞり書き）になった。形は塊の重心と主な軸の向きから作り、縁の点は使わない"""
    import numpy as np
    m = np.asarray(mask, bool)
    ys, xs = np.nonzero(m)
    if len(ys) < 3:
        return []
    P = np.stack([(xs + 0.5) * f, (ys + 0.5) * f], axis=1).astype(float)
    c = P.mean(axis=0)
    vals, vecs = np.linalg.eigh(np.cov((P - c).T) + np.eye(2) * 1e-6)
    u, v = vecs[:, 1], vecs[:, 0]   # 主な軸（長い向き）と、それに直角の向き
    if u[1] < 0:
        u = -u
    a, b = (P - c) @ u, (P - c) @ v
    lo, hi = float(np.percentile(a, 2)), float(np.percentile(a, 98))
    length = max(f, hi - lo)

    def band(sel):
        bb = b[sel] if sel.any() else b
        return float(np.percentile(bb, 5)), float(np.percentile(bb, 95))
    t0, t1 = band(a < lo + 0.25 * length), band(a > hi - 0.25 * length)
    wl, wh = float(np.percentile(b, 5)), float(np.percentile(b, 95))
    width = max(f, wh - wl)

    def at(s, t):
        return (float(c[0] + u[0] * s + v[0] * t), float(c[1] + u[1] * s + v[1] * t))
    if length >= TUBE_LONG * width and length >= 0.5 * U:   # 筒は両端を閉じた輪にする（2 本の側の線だけでは、靴や腕が閉じていない平行な線になった）
        tube = [at(lo, t0[0]), at(hi, t1[0]), at(hi, t1[1]), at(lo, t0[1])]
        return [(True, tube + [tube[0]])]
    quad = [at(lo, t0[0]), at(lo, t0[1]), at(hi, t1[1]), at(hi, t1[0])]
    mid, ra, rb = (lo + hi) / 2, length / 2, width / 2
    oval = [at(mid + ra * math.cos(2 * math.pi * k / SHAPE_MOST), (wl + wh) / 2 + rb * math.sin(2 * math.pi * k / SHAPE_MOST))
            for k in range(SHAPE_MOST)]

    def overlap(poly):
        r = _raster(poly, m.shape, f)
        return (r & m).sum() / max(1, (r | m).sum())
    oq, oo = overlap(quad), overlap(oval)
    if max(oq, oo) < FIT_LEAST and depth < SPLIT_DEPTH and len(ys) * f * f >= (SPLIT_LEAST * U) ** 2:
        # 1 つの形に重ならない塊（胴と上げた腕が 1 つの色の塊）は、2 つに分けてそれぞれに当てはめる。1 つの台形にすると、
        # 胴と腕を斜めに渡る形になった
        halves = two_means(P, a)
        if halves is not None:
            out = []
            for sel in halves:
                sub = np.zeros_like(m)
                sub[ys[sel], xs[sel]] = True
                out += simple_shape(sub, f, U, depth + 1)
            return out
    if oq > oo:
        return [(True, quad + [quad[0]])]
    return [(True, rounded_loop(oval, times=2))]


FIT_LEAST = 0.7    # 当てはめた形と塊の重なり（共通 / 和）がこれより小さければ、塊を 2 つに分ける（担当の推測）
SPLIT_LEAST = 0.4  # 分けるのは、広さが（主役の高さの 1/6 のこの倍）の 2 乗より広い塊だけ（靴のような小さな塊を細切れにしない。担当の推測）
SPLIT_DEPTH = 2    # 分けるのは 2 段まで（1 つの塊から形は 4 つまで。担当の推測）


def two_means(P, a):
    """点の 2 つの組（k 平均。始めは主な軸の両端）。どちらかが 1 割に満たなければ None"""
    import numpy as np
    c0, c1 = P[int(np.argmin(a))].copy(), P[int(np.argmax(a))].copy()
    sel = None
    for _ in range(12):
        sel = np.linalg.norm(P - c0, axis=1) <= np.linalg.norm(P - c1, axis=1)
        if sel.all() or not sel.any():
            return None
        c0, c1 = P[sel].mean(axis=0), P[~sel].mean(axis=0)
    if min(sel.sum(), (~sel).sum()) < 0.1 * len(P):
        return None
    return sel, ~sel


# 体の点も部位分けも無いときの、立った人物の塊の分け方。色の塊ごとに形を当てると、塊が部位と合わず（胴を囲む形が無く、
# マフラーだけを囲む箱、両脚を 1 つにした箱、頭からずれた傾いた四角、太ももとすねと靴下の切れ切れの形）、人物として読めなかった。
# 主役の形（画素の真偽）を、行ごとの幅と細い所で、頭・胴・腰・腕と手・脚・足に分け、部位ごとに、その部位の塊自身の外形の線にする。
# 分けられない形（物・動物、脚の分かれ目が読めない形）は None を返し、色の塊の道に任せる（人物の形を当て推量しない）
PIECE_TALL = 1.3     # 立った人物として分けるのは、主役の高さが幅のこの倍以上の形だけ（担当の推測）
PIECE_GAP_SHARE = 0.15   # 脚の高さのうちこの割合以上の行で、2 本の脚の間のすき間が読めること（担当の推測）
PIECE_LEG_DROP = 0.85    # 主役の下の半分で一番広い行（スカートの裾、腰）から下へ、幅がこの割合より細くなった行を脚の始まりにする（担当の推測）
PIECE_HEAD = 0.95    # 頭は主役の上の端から、主役の高さの 1/6 のこの倍まで（担当の推測）
PIECE_CORE = 0.3     # 胴は、半径が主役の高さの 1/6 のこの倍の開きで残る太い所（腕と手を胴から分ける。担当の推測）
PIECE_FOOT = 0.4     # 脚の塊の下の端から、主役の高さの 1/6 のこの倍までを足（靴）にする（担当の推測）
PIECE_HAND = 0.45    # 腕の塊の、胴から一番遠い端からこの倍（主役の高さの 1/6）までを手にする（担当の推測）
PIECE_KNEE = 0.12    # 脚の芯が上と下の端を結ぶ直線からこの倍（主役の高さの 1/6）より離れた所で、脚の筒を膝で折る（担当の推測）
PIECE_SPLIT = 0.5    # 胴の中で、上と下の行の色の差が（色の塊の差の上限の）この倍を越える所で、胴と腰に分ける（担当の推測）
PIECE_STUB = 0.35    # 胴からこの倍（主役の高さの 1/6）より外へ出ず、胴の上の端より上へも出ない塊は、腕ではなく胴と腰の縁の欠け（担当の推測）
PIECE_LEAST = 0.003  # 腕と手の塊は、主役の広さのこの割合から形にする（主役の形から一部が欠けた手も描く。担当の推測）


def _runs(row):
    """真偽の 1 行の、続いた真の区間 [(始め, 終わりの次)]"""
    import numpy as np
    xs = np.nonzero(row)[0]
    if len(xs) == 0:
        return []
    cut = np.nonzero(np.diff(xs) > 1)[0]
    starts = np.r_[xs[0], xs[cut + 1]]
    ends = np.r_[xs[cut] + 1, xs[-1] + 1]
    return list(zip(starts.tolist(), ends.tolist()))


def _px(x, y, f):
    return ((x + 0.5) * f, (y + 0.5) * f)


def _ellipse(cx, cy, rx, ry, ang=0.0):
    """頂点 SHAPE_MOST 個の楕円の角を丸めた閉じた輪（画素の座標）"""
    ca, sa = math.cos(ang), math.sin(ang)
    poly = []
    for k in range(SHAPE_MOST):
        t = 2 * math.pi * k / SHAPE_MOST
        x, y = rx * math.cos(t), ry * math.sin(t)
        poly.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return rounded_loop(poly, times=2)


def oval_of(mask, f):
    """塊を包む楕円（主な軸の向きに傾ける）。広がりは 5〜95 パーセンタイル（縁の欠けや毛先に引かれない）"""
    import numpy as np
    ys, xs = np.nonzero(np.asarray(mask, bool))
    if len(ys) < 3:
        return None
    P = np.stack([(xs + 0.5) * f, (ys + 0.5) * f], axis=1).astype(float)
    c = P.mean(axis=0)
    vals, vecs = np.linalg.eigh(np.cov((P - c).T) + np.eye(2) * 1e-6)
    u, v = vecs[:, 1], vecs[:, 0]
    a, b = (P - c) @ u, (P - c) @ v
    a0, a1 = np.percentile(a, 5), np.percentile(a, 95)
    b0, b1 = np.percentile(b, 5), np.percentile(b, 95)
    mid = c + u * (a0 + a1) / 2 + v * (b0 + b1) / 2
    rx, ry = max(f, (a1 - a0) / 2 + f / 2), max(f, (b1 - b0) / 2 + f / 2)
    return _ellipse(float(mid[0]), float(mid[1]), float(rx), float(ry), math.atan2(u[1], u[0]))


def trapezoid_of(mask, f, open_top=False):
    """塊を、上の 1/4 の行の幅と下の 1/4 の行の幅で測った台形にする（広がる形はそのまま台形）。
    open_top なら上の辺を描かない（上の塊の下の辺が兼ねる）。返すのは (閉じているか, 点の列)"""
    import numpy as np
    m = np.asarray(mask, bool)
    rows = np.nonzero(m.any(axis=1))[0]
    if len(rows) < 2:
        return None
    y0, y1 = int(rows.min()), int(rows.max())
    q = max(1, (y1 - y0 + 1) // 4)

    def span(r0, r1):
        xs = np.nonzero(m[r0:r1])[1]
        return float(np.percentile(xs, 3)) * f, (float(np.percentile(xs, 97)) + 1) * f
    tl, tr = span(y0, y0 + q)
    bl, br = span(y1 + 1 - q, y1 + 1)
    top, bot = y0 * f, (y1 + 1) * f
    if open_top:
        return False, [(tl, top), (bl, bot), (br, bot), (tr, top)]
    quad = [(tl, top), (tr, top), (br, bot), (bl, bot)]
    return True, quad + [quad[0]]


def leg_tube(mask, f, U):
    """脚の塊を、膝で 1 回まで折れる筒の閉じた輪にする（頂点 6 個の角を丸めた輪）。芯は行ごとの真ん中、太さは付け根・膝・足首のまわりの行の幅の中ほど。
    太ももとすねと靴下を色ごとに別の形にすると、脚が切れ切れになった"""
    import numpy as np
    m = np.asarray(mask, bool)
    rows = np.nonzero(m.any(axis=1))[0]
    if len(rows) < 3:
        return None
    cs = np.array([np.nonzero(m[y])[0].mean() for y in rows])
    ws = np.array([m[y].sum() for y in rows], float)
    top, bot = np.array([cs[0], rows[0]], float), np.array([cs[-1], rows[-1]], float)
    d = bot - top
    n = np.hypot(*d) or 1.0
    dist = np.abs((cs - top[0]) * d[1] - (rows - top[1]) * d[0]) / n
    k = int(np.argmax(dist))
    axis = [top, bot]
    if dist[k] * f >= PIECE_KNEE * U and 0 < k < len(rows) - 1:
        axis = [top, np.array([cs[k], rows[k]], float), bot]
    normals, coss = [], []
    for a, b in zip(axis, axis[1:]):
        dd = b - a
        ln = np.hypot(*dd) or 1.0
        coss.append(abs(dd[1]) / ln)   # 行ごとの幅は、斜めの筒では太く出る。筒の向きに直角の太さに直す
        normals.append(np.array([-dd[1], dd[0]]) / ln)

    def half_at(i, cos_):   # 行 i のまわり（脚の高さの 1/8）の幅の中ほどの半分
        r = max(1, len(rows) // 8)
        return max(0.5, float(np.median(ws[max(0, i - r):i + r + 1])) * cos_ / 2)
    # 幅は付け根・膝・足首で測る（脚全体の幅の中ほど 1 つでは、太ももの外側が筒の外に残った）
    if len(axis) == 3:
        nk = normals[0] + normals[1]
        nk = nk / (np.hypot(*nk) or 1.0)
        offs = [(normals[0], half_at(0, coss[0])), (nk, half_at(k, (coss[0] + coss[1]) / 2)),
                (normals[1], half_at(len(rows) - 1, coss[1]))]
    else:   # 真っ直ぐな脚も、真ん中の行（膝のあたり）の幅を測る（付け根と足首だけでは、ふくらはぎが筒の外に残った）
        km = len(rows) // 2
        axis = [top, top + (bot - top) * (rows[km] - rows[0]) / max(1, rows[-1] - rows[0]), bot]
        offs = [(normals[0], half_at(0, coss[0])), (normals[0], half_at(km, coss[0])), (normals[0], half_at(len(rows) - 1, coss[0]))]
    side_a = [_px(*(p + nv * h), f) for p, (nv, h) in zip(axis, offs)]
    side_b = [_px(*(p - nv * h), f) for p, (nv, h) in zip(axis, offs)]
    return rounded_loop(side_a + side_b[::-1], times=2)


def contour_runs(mask, f, U):
    """塊自身の外形の線（開いた線の並び）。図形（楕円・台形・筒）を当てはめず、塊の縁から線を起こす"""
    from atelier.ai import stroke_shapes as sh
    return sh.outline(mask, f, 0.07 * U, 1.6 * U)


def contour_loop(mask, f, U):
    """塊自身の外形を、角を落とした閉じた輪の点の列にする。図形は当てはめない。読めなければ []。
    小さい塊（手・足）は、落とす凹凸の大きさを塊の小さい方の辺の 1/4 で止める（基準のままだと輪が潰れた）"""
    import numpy as np
    from atelier.ai import stroke_shapes as sh
    ring = sh.trace(mask)
    if len(ring) < 4:
        return []
    ys, xs = np.nonzero(np.asarray(mask, bool))
    ext = min((int(xs.max()) - int(xs.min()) + 1) * f, (int(ys.max()) - int(ys.min()) + 1) * f)
    ring = [(x * f, y * f) for x, y in ring]
    simple = sh.rdp(ring + [ring[0]], min(0.07 * U, 0.25 * ext))[:-1]
    if len(simple) < 3:
        return []
    # 角を丸める前に辺を 2 分割して点の間隔を詰める。頂点の少ない輪（台形に近い腰など）は、角の切り落としで幅が 2 割縮んだ
    dense = []
    for a, b in zip(simple, simple[1:] + simple[:1]):
        dense.append(a)
        dense.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    soft = sh.chaikin(dense, closed=True, times=3)
    return soft + [soft[0]]


def standing_pieces(fig, g, f, U, ref_dist):
    """立った人物の主役の形を部位に分け、部位ごとに、その部位の塊自身の外形の線にする。返すのは [(名前, 閉じているか, 点の列)] か None（分けられない形）。
    fig は主役の升目の真偽、g は升目の色、U は主役の高さの 1/6（画素）"""
    import numpy as np
    from atelier.ai import rough_blocks as rb
    fig = np.asarray(fig, bool)
    ys, xs = np.nonzero(fig)
    if len(ys) < 50:
        return None
    gh, gw = fig.shape
    top, bottom = int(ys.min()), int(ys.max())
    hh = bottom - top + 1
    if hh < PIECE_TALL * (int(xs.max()) - int(xs.min()) + 1):
        return None
    Ug = U / f
    cx = (xs.min() + xs.max()) / 2

    def body_width(y):   # 真ん中の列に一番近い続きの幅（横に下ろした腕と手の区間は数えない。数えると、手の高さを腰の裾と取り違えた）
        runs = _runs(fig[y])
        if not runs:
            return 0.0
        r = min(runs, key=lambda r: 0 if r[0] <= cx < r[1] else min(abs(r[0] - cx), abs(r[1] - cx)))
        return float(r[1] - r[0])
    width = np.array([body_width(y) for y in range(gh)])
    a0, a1 = top + int(0.45 * hh), top + int(0.8 * hh)
    ym = a0 + int(np.argmax(width[a0:a1 + 1]))
    lt = next((y for y in range(ym + 1, bottom) if width[y] < PIECE_LEG_DROP * width[ym]), None)
    if lt is None or bottom - lt < 0.5 * Ug:
        return None
    # 脚の分かれ目: 行ごとの、2 本の脚の間のすき間の真ん中。すき間の無い行（太ももが触れている所）は、近い行のすき間の位置を使う
    gaps, prev = {}, cx
    for y in range(lt, bottom + 1):
        runs = [r for r in _runs(fig[y]) if r[1] - r[0] >= 2]
        cands = [(r0[1] + r1[0]) / 2 for r0, r1 in zip(runs, runs[1:])]
        if cands:
            gaps[y] = min(cands, key=lambda c: abs(c - prev))
            prev = gaps[y]
    if len(gaps) < PIECE_GAP_SHARE * (bottom - lt + 1):
        return None
    gy = np.array(sorted(gaps))
    gx = np.array([gaps[y] for y in gy])
    gx = np.array([np.median(gx[max(0, i - 2):i + 3]) for i in range(len(gx))])   # 1 行だけ外れたすき間（影の切れ目）をならす
    split = np.full(gh, cx)
    for y in range(lt, bottom + 1):
        split[y] = gx[int(np.argmin(np.abs(gy - y)))]
    cols = np.arange(gw)[None, :]
    rows_ = np.arange(gh)[:, None]
    low = fig & (rows_ >= lt)
    out = []
    least = PIECE_LEAST * fig.sum()
    legs = []
    for side in (low & (cols < split[:, None]), low & (cols >= split[:, None])):
        leg = np.zeros_like(side)   # 白い靴下で主役の形が切れても、靴まで 1 本の脚にする（一番大きな欠片だけでは、靴の楕円がすねに付いた）
        for c, n in rb.components(side):
            if n >= least:
                leg |= c
        if leg.sum() >= 4 * least:
            legs.append(leg)
    if len(legs) < 2:
        return None
    # 頭: 上の端から PIECE_HEAD*U の行の、上の端の升目を含む塊を包む、傾けない楕円
    hb = min(lt - 1, top + int(round(PIECE_HEAD * Ug)))
    band = fig & (rows_ >= top) & (rows_ <= hb)
    head = next((c for c, n in rb.components(band) if c[top].any()), None)
    if head is None:
        return None
    # 頭の形は、髪の弧の内側（顔）まで含めた頭の領域の外形にする。弧の成分だけだと、顔が頭の形に入らない。
    # 帯の下の辺で弧の両端を閉じて内側を埋めた領域を、頭の領域とする
    from scipy import ndimage
    hcols = np.nonzero(head.any(axis=0))[0]
    bar = np.zeros_like(head)
    bar[int(np.nonzero(head.any(axis=1))[0].max()), int(hcols.min()):int(hcols.max()) + 1] = True   # 弧の成分の一番下の行で両端を閉じる（帯の下の辺では、弧が届かず閉じなかった）
    head = ndimage.binary_fill_holes(ndimage.binary_closing(head | bar, structure=np.ones((3, 3)))) & (rows_ <= hb)
    head_loop = contour_loop(head, f, U)
    if not head_loop:
        return None
    out.append(("頭の塊", True, head_loop))
    # 胴: 頭の下から脚の始まりまでの、太い所（細い腕と手は開きで落ちる）。胴の中で色が大きく変わる行（上着の裾）で、胴と腰に分ける
    trunk = fig & (rows_ > hb) & (rows_ < lt)
    core = rb.largest(rb.opened(trunk, max(1, int(round(PIECE_CORE * Ug)))))
    if core.sum() < 4 * least:
        return None
    crow = np.nonzero(core.any(axis=1))[0]
    c0, c1 = int(crow.min()), int(crow.max())
    means = np.array([g[y][core[y]].mean(axis=0) for y in range(c0, c1 + 1)], float)
    best, cut = 0.0, None
    for i in range(int(0.35 * len(means)), int(0.95 * len(means))):
        if i < 3 or i > len(means) - 3:
            continue
        dd = float(np.linalg.norm(means[i - 3:i].mean(axis=0) - means[i:i + 3].mean(axis=0)))
        if dd > best:
            best, cut = dd, i
    waist_top = None   # 腰の台形の上の行（この行より下の欠けは、行の幅で測った腰の台形が包む）
    if cut is not None and best > PIECE_SPLIT * ref_dist:
        upper, lower = core & (rows_ < c0 + cut), core & (rows_ >= c0 + cut)
        waist_top = c0 + cut
        # 腰は、開きで縁の落ちた芯ではなく、行ごとの真ん中の続き（腕と手の区間は入れない）を脚の始まりまで測る。
        # 芯で測ると、広がったスカートの両脇が台形の外に残った
        skirt_rows = np.zeros_like(fig)
        for y in range(c0 + cut, lt):
            runs = _runs(fig[y])
            if runs:
                r = min(runs, key=lambda r: 0 if r[0] <= cx < r[1] else min(abs(r[0] - cx), abs(r[1] - cx)))
                skirt_rows[y, r[0]:r[1]] = True
        upper_loop = contour_loop(upper, f, U)
        if upper_loop:
            out.append(("胴の塊", True, upper_loop))
        waist_loop = contour_loop(skirt_rows if skirt_rows.any() else lower, f, U)
        if waist_loop:
            out.append(("腰の塊", True, waist_loop))
    else:
        core_loop = contour_loop(core, f, U)
        if core_loop:
            out.append(("胴の塊", True, core_loop))
    # 腕と手: 頭・胴・脚に入らなかった主役の塊。胴から一番遠い端を手の楕円に、残りを腕の台形にする
    taken = rb.shift_or(core, 1) | rb.shift_or(head, 1) | low
    ccy, ccx = [float(v.mean()) for v in np.nonzero(core)]
    reach = max(1, int(round(PIECE_STUB * Ug)))
    near_core = rb.shift_or(core, reach)
    for c, n in rb.components(fig & ~taken):
        if n < least:
            continue
        cy_, cx_ = np.nonzero(c)
        if not (c & ~near_core).any() and cy_.min() >= c0:
            if cy_.max() - cy_.min() + 1 < PIECE_STUB * Ug or (waist_top is not None and cy_.min() >= waist_top):
                continue   # 胴の縁から少しだけはみ出た所（開きで丸く落ちた肩の角）と腰の台形の高さの欠け（広がったスカートの角）は、胴と腰の台形が包む。
                # 手の楕円にしない。胴の上の端より上へ出る塊（顔の横に上げた手）は残す
            # 胴の縁に沿う縦に長い欠け（胴の横に上げた腕の、胴の台形からはみ出た所）は、腕の形だけにする。
            # 飛ばすと、上げた腕に形が無く、手の楕円だけが肩の横に浮いた。手の楕円にすると、肘に 2 つ目の手が付く
            arm_loop = contour_loop(c, f, U)
            if arm_loop:
                out.append(("腕の塊", True, arm_loop))
            continue
        dist = np.hypot(cy_ - ccy, cx_ - ccx)
        far = int(np.argmax(dist))
        near_end = np.hypot(cy_ - cy_[far], cx_ - cx_[far]) <= PIECE_HAND * Ug
        hand = np.zeros_like(c)
        hand[cy_[near_end], cx_[near_end]] = True
        arm = c & ~hand
        if arm.sum() >= least:
            arm_loop = contour_loop(arm, f, U)
            if arm_loop:
                out.append(("腕の塊", True, arm_loop))
        hand_loop = contour_loop(hand, f, U)
        if hand_loop:
            out.append(("手の塊", True, hand_loop))
    # 脚と足: 脚の塊の下の端から PIECE_FOOT*U を足の楕円に、残りを膝で折れる筒に
    for leg in legs:
        lr = np.nonzero(leg.any(axis=1))[0]
        cut_row = int(lr.max()) - int(round(PIECE_FOOT * Ug))
        foot, shin = leg & (rows_ > cut_row), leg & (rows_ <= cut_row)
        shin_loop = contour_loop(shin, f, U)
        if shin_loop:
            out.append(("脚の塊", True, shin_loop))
        foot_loop = contour_loop(foot, f, U)
        if foot_loop:
            out.append(("足元の塊", True, foot_loop))
    return out
