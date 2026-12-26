"""ラフ画を、鉛筆のストロークの並びとして作る。

Pro のラフ画の工程が使うのは、一番下の pencil_plan（鉛筆のスケッチ。当たり・大きい形・探りの重ね線・細部・背景の物・
主役の上だけの斜線の調子の順。2026-12-13）。大きい形と内側の形の線は、その中で outline_plan（描き終わりの絵の輪郭から少し荒い鉛筆の線を作る）から取る。
次の段落からの plan（人形の部品と目安の線）は前の作りで、工程からは呼ばない（docs/knowledge/tech/rough-outline.md）。

前のラフ画は、出来上がった絵（土台）の暗い所を全部線にした絵（phase_tools.rough_from）で、まつ毛やスカートのひだまで入った
なぞり書きだった。その次の作りは、頭の丸・胸の卵形・手足の筒の「人形」で、アタリの骨組みを鉛筆でもう一度描いただけになり、
土台に何が描いてあるか（どんな服の人物が、どんな所に立っているか）がラフ画から読めなかった。
ラフは絵全体の下書きで、大きい形から、軽くゆるく重ねた線で描く（docs/knowledge/tech/rough-and-atari.md）。

描く順（大きい物から、細部は最後）:
1. 動きの線と、人物全体の外形（一番大きな塊）
2. 大きな部品の塊を、広い順に: 髪・上着（袖も上着の続き）・マフラー・スカート・脚（左右 1 本ずつの筒）・靴・顔の形。
   塊は rough_blocks が部位分けか色の塊から読む。外形は角を落とした長い線にし、土台の縁の点をなぞらない
3. 背景の一番大きな線（床と壁の境、窓の枠）。無地の背景では描かず、訳を残す
4. 小さい物の位置の印だけ（目の高さの短い線、手の指の向きの線）。顔の中・ひだ・指の 1 本ずつ・模様は描かない
服の塊が取れなかった所は、図形で代わりに描かず、描かずに訳を残す（円・楕円・箱・多角形などの図形の組み立てで
描かない決まり。利用者、2026-12-09）。顔の形・頭・手も、読み取った塊自身の外形の線で描く。

体の点が読めないとき（kind="mass"。物・動物・風景の頼みもここ）は、人物の骨組みを当て推量で描かず、塊ごとの外形の線
（部位分けが読めれば部位ごと、読めなければ色の塊ごと）・背景の線と構図の線（中心の軸、足元の線）だけを描く。

人物の線は主役の枠から頭の高さの 0.3 倍より外へ出さない（背景の線は除く）。乱数は種を固定し、同じ土台からは同じ線になる。

phase_tools.rough_from は、ラフ画工程の成果でも検品が測る絵でもない。残るのは scene_strokes などの内部の下敷き用途だけ。
ここで作るストロークの絵が工程の成果そのもので、検品もこの絵を測り、アタリもこの絵に描き重ねる。
"""
from __future__ import annotations

import math

from atelier.figure import part as figure_part
from atelier.ai import rough_forms as rf
from atelier.ai import stroke_shapes as sh

TOOL = "pencil"
COLOR = (90, 90, 90)    # 黒鉛の灰（値は私の推測）
WIDTH_SHARE = 0.004     # 太さは絵の短い辺の 0.4%（私の推測）
MIN_WIDTH = 3.0         # 小さな絵（100 画素前後）でも、粒のある鉛筆の線が紙の白に負けて消えない太さ（私の推測。1.5 では暗い画素が 1% 未満だった）
SEED = 20261206         # 揺れの種（固定）
OUTLINE_EPS = 0.07      # 塊の外形で落とす凹凸の大きさ（頭の高さの倍。指や髪の毛先、ひだ、上着の裾やマフラーの縁の波を拾わない。
                        # 0.04 では塊の縁をそのまま写し、ラフ画の墨の 6〜8 割が土台の細かい縁の上に乗った。私の推測）
SHORT_MOST = 0.15       # これより短い線（頭の高さの倍）は描かない（升目の欠片から出た小さなごみの線。調べ物の決まり）
LONGEST = 1.6           # 外形の 1 本の長さの目安（頭の高さの倍。私の推測）
OUTSIDE_MOST = 0.3      # 線は主役の枠から頭の高さのこの倍より外へ出さない


def _rng(k):
    import numpy as np
    return np.random.default_rng(SEED + k)


LOOSE = 0.05   # 塊の線を、土台の縁から法線の向きにゆるく外す揺れの大きさ（頭の高さの倍。調べ物の 0.02〜0.05H の重ね描きの幅の中。私の推測）


LOOSE_SHORT = 0.04   # 揺れの大きさは、線の長さのこの倍までにする（担当の推測）


def _loosen(pts, amp, rng):
    """線を、縁に沿ってなぞらないよう、法線の向きにゆっくり揺らす（線 1 本で 1〜2 回うねる程度。点ごとの細かい揺れではない）"""
    if len(pts) < 3 or amp <= 0:
        return pts
    pts = [p for i, p in enumerate(pts) if i == 0 or math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) > 1e-6]
    if len(pts) < 3:   # 同じ点が続く所は向きが決まらず、そこだけ揺らさずに線の端が鉤に折れた。続く同じ点は 1 つにする
        return pts
    # 短い線は、長さに見合う小さな揺れにする（頭の高さの 0.4 倍ほどの短い弧を同じ幅で揺らすと、端が鉤の形に折れた）
    amp = min(amp, LOOSE_SHORT * sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])))
    k1, k2 = rng.uniform(0.6, 1.4), rng.uniform(1.6, 2.6)
    p1, p2 = rng.uniform(0, 2 * math.pi), rng.uniform(0, 2 * math.pi)
    n = len(pts)
    out = []
    for i, b in enumerate(pts):
        a, c = pts[max(0, i - 1)], pts[min(n - 1, i + 1)]
        tx, ty = c[0] - a[0], c[1] - a[1]
        tl = math.hypot(tx, ty) or 1.0
        u = i / (n - 1)
        d = amp * (0.65 * math.sin(2 * math.pi * k1 * u + p1) + 0.35 * math.sin(2 * math.pi * k2 * u + p2))
        out.append((b[0] - ty / tl * d, b[1] + tx / tl * d))
    return out


def _offset(pts, dx, dy):
    return [(x + dx, y + dy) for x, y in pts]


def _block_lines(mask, f, eps, longest):
    """塊の外形の線。主線で切れた欠片（袖など）は、欠片ごとに外形を描く。
    小さい塊（手など）は、落とす凹凸の大きさを塊の小さい方の辺の 1/4 で止める（頭の高さ基準のままだと、輪が潰れて線にならなかった）"""
    import numpy as np
    from atelier.ai import rough_blocks as rb
    out = []
    parts = rb.components(mask)
    for m, n in parts:
        if n >= 0.1 * parts[0][1]:
            ys, xs = np.nonzero(m)
            ext = min((int(xs.max()) - int(xs.min()) + 1) * f, (int(ys.max()) - int(ys.min()) + 1) * f)
            out += sh.outline(m, f, min(eps, 0.25 * ext), longest)
    return out


def _region_mask(fig, f, box_px):
    """画素の枠 box_px の中にある主役の形の、一番大きな欠片を升目の真偽で返す（枠の外は全部偽）。無ければ None。
    頭や手のように、部位の塊が別に無い所の形を、主役の形そのものから読むために使う"""
    import numpy as np
    from atelier.ai import rough_blocks as rb
    gh, gw = fig.shape
    r0 = min(gh, max(0, int(box_px[1] // f)))
    r1 = min(gh, max(r0, int(math.ceil(box_px[3] / f))))
    c0 = min(gw, max(0, int(box_px[0] // f)))
    c1 = min(gw, max(c0, int(math.ceil(box_px[2] / f))))
    if r1 <= r0 or c1 <= c0:
        return None
    sub = np.zeros_like(fig)
    sub[r0:r1, c0:c1] = fig[r0:r1, c0:c1]
    parts = rb.components(sub)
    if not parts or parts[0][1] < 4:
        return None
    return parts[0][0]


TIE_SHARE = 0.9   # 広さの差がこの割合の内の塊どうしは、上にある物から描く（土台の細かい描き足しで順が入れ替わらない。私の推測）


def _by_area(items, f):
    """(広さ, 種類, 中身) の並びを広い順にする。広さがほぼ同じ塊の並びは上から下の順にして、順を揺らさない"""
    import numpy as np

    def top(t):
        if t[1] == "leg":
            return min(t[2][1][0][1], t[2][1][-1][1])
        return float(np.nonzero(t[2]["mask"].any(axis=1))[0][0] * f)
    items = sorted(items, key=lambda t: -t[0])
    out, run = [], []
    for t in items:
        if run and t[0] < TIE_SHARE * run[0][0]:
            out += sorted(run, key=top)
            run = []
        run.append(t)
    return out + sorted(run, key=top)


def _forms(it, f, frame, others=None):
    """塊を、大づかみの形の線 [(what, 点の列)] にする（rough_forms）。形を作れない塊だけ、角を落とした外形で描く"""
    what, m = it["what"], it["mask"]
    out = []
    if what == "髪":
        out = [(what, p) for p in rf.hair_arc(m, f, frame)]
    elif what in ("上着", "ワンピース"):
        out = rf.torso(m, f, frame)
        for s in ("右", "左"):
            out += rf.sleeve(m, f, frame, s)
        out = [(what if wh == "上着" else wh, p) for wh, p in out]
    elif what == "マフラー":
        out = rf.scarf(m, f, frame)
    elif what == "スカート":
        coat = (others or {}).get("上着")
        out = rf.skirt(m, f, frame, hem=None if coat is None else rf.coat_hem(coat, f, frame))
    elif what != "ズボン":
        from atelier.ai import rough_blocks as rb
        comps = rb.components(m)
        out = [(what, rf.hull_loop(c, f)) for c, n in comps if n >= 0.15 * comps[0][1]] if comps else []
    if not out:
        out = [(what, p) for p in _block_lines(m, f, OUTLINE_EPS * frame["head_h"], LONGEST * frame["head_h"])]
    return out


LEG_STRAIGHT = 0.02   # 膝の縁の点が付け根と足首を結ぶ線からこの倍（頭の高さ）より近ければ、横の線は真っ直ぐにする（担当の推測）
KNEE_ROUND = 0.3      # 膝の角を丸める長さ。付け根から膝・膝から足首の長さのこの割合を、膝の側で丸める（私の推測）
KNEE_MOST = 0.08      # 角を丸める長さの上限（頭の高さの倍。私の推測）


def _worst_gap(pts, line):
    """点の列 pts の各点から、折れ線 line までの距離のうち一番遠い距離"""
    import numpy as np
    q = np.asarray(pts, float)[:, None, :]
    L = np.asarray(line, float)
    p, d = L[:-1][None], (L[1:] - L[:-1])[None]
    n = np.maximum((d * d).sum(-1), 1e-9)
    t = np.clip(((q - p) * d).sum(-1) / n, 0.0, 1.0)
    gap = np.hypot(*(q - p - t[..., None] * d).transpose(2, 0, 1))
    return float(gap.min(axis=1).max())


def _round_corners(corners, most):
    """点の列を直線でつなぎ、間の角だけを丸めた線。角の丸めは角の点を制御点にした 2 次の Bezier で、隣の 2 点との三角の内に入る。
    丸める長さは隣の点までの KNEE_ROUND 倍か most の短い方なので、隣り合う角の丸めは重ならない。
    長さを割合だけで決めると、膝の外側の縁がくぼむ脚で丸めが縁の外へ大きく出た"""
    out = [corners[0]]
    for p, v, q in zip(corners, corners[1:], corners[2:]):
        t1 = min(KNEE_ROUND, most / max(1e-6, math.hypot(p[0] - v[0], p[1] - v[1])))
        t2 = min(KNEE_ROUND, most / max(1e-6, math.hypot(q[0] - v[0], q[1] - v[1])))
        p1 = tuple(v[i] + (p[i] - v[i]) * t1 for i in range(2))
        p2 = tuple(v[i] + (q[i] - v[i]) * t2 for i in range(2))
        out += [tuple((1 - u) ** 2 * p1[i] + 2 * u * (1 - u) * v[i] + u * u * p2[i] for i in range(2)) for u in (j / 12 for j in range(13))]
    return out + [corners[-1]]


LEG_MORE = 0.02   # 間の 1 点を足すのは、縁の点から線までの一番遠い距離がこの倍（頭の高さ）より縮むときだけ（私の推測）


def leg_line(pts, knee_y, H):
    """脚の筒の横の線を、付け根・膝・足首（と間の 1 点まで）の縁の点を直線でつなぎ、角だけを丸めた線にする。
    角が 2 つまでなので、曲がる向きの入れ替わりは 1 回まで。膝の角は膝の高さの近く（頭の高さの 0.5 倍の内）の縁の点から、
    間の 1 点はほかの縁の点から、縁の点から線までの一番遠い距離が一番小さくなる組を選ぶ（間の点を足すのは、角 1 つより LEG_MORE 倍の
    頭の高さより縮むときだけ）。
    縁を探した点を全部結ぶと、縁の明るさの段差の揺れで線が波打った（本物の土台で、向きの入れ替わりが 13〜20 回）。
    3 点を Catmull-Rom でつなぐと、端の点を重ねる所で曲がりが逆になった。
    3 点を通る 1 本の放物線にすると、曲げた脚では膝の点で角を作れず、膝の両側で弧が縁の外へ張り出し、両脚の間の背景の上に線が出た
    （本物の土台で主役の塊から 18 画素）。膝の高さの点そのものを角にすると、膝の上で縁がくぼむ脚では直線が縁の外を通った（14 画素）"""
    pts = [tuple(p[:2]) for p in pts]
    if len(pts) < 3:
        return pts
    a, c = pts[0], pts[-1]
    ln = math.hypot(c[0] - a[0], c[1] - a[1])
    if ln < 1e-6:
        return [a, c]
    near = [i for i in range(1, len(pts) - 1) if knee_y is None or abs(pts[i][1] - knee_y) <= 0.5 * H]
    if not near:
        return [a, c]
    most = KNEE_MOST * H
    one = {i: _worst_gap(pts, _round_corners([a, pts[i], c], most)) for i in near}
    k = min(one, key=one.get)
    off = abs((c[0] - a[0]) * (pts[k][1] - a[1]) - (c[1] - a[1]) * (pts[k][0] - a[0])) / ln   # 付け根と足首を結ぶ線からの離れ
    best, line = (_worst_gap(pts, [a, c]), [a, c]) if off < LEG_STRAIGHT * H else (one[k], _round_corners([a, pts[k], c], most))
    two, two_line = best, None
    for i in near:   # 膝の角と間の 1 点の組を全部試す（膝の上と下で縁が逆に曲がる脚は、角 1 つでは縁の外を通った）
        for j in range(1, len(pts) - 1):
            if abs(j - i) < 2:
                continue
            cand = _round_corners([a, pts[j], pts[i], c] if j < i else [a, pts[i], pts[j], c], most)
            got = _worst_gap(pts, cand)
            if got < two:
                two, two_line = got, cand
    return two_line if two_line is not None and two < best - LEG_MORE * H else line


HAIR_NOT = ("マフラー", "上着", "ワンピース")   # 髪の線を沿わせない塊
HAIR_EDGE = 0.06   # 顎より下で、髪でない塊からこの倍（頭の高さ）より近い所は、髪の線を描かない（担当の推測）


def plan(base, frame, labels=None):
    """土台と目印（body_frame.measure）から、ラフ画の鉛筆のストロークを描く順に返す。返すのは (ストローク, 内訳)。
    内訳: {"source": 塊を読んだ道（parts|color）, "drawn": [描いた線の what], "unread": {物: 描かなかった訳}, "count"}"""
    if frame.get("kind") != "figure":
        return _mass_plan(base, frame, labels=labels)
    from atelier.ai import rough_blocks as rb
    w, h = base.size
    H = frame["head_h"]
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    bx0, by0, bx1, by1 = frame["subject_box"]
    pad = OUTSIDE_MOST * H
    box = (bx0 - pad, by0 - pad, bx1 + pad, by1 + pad)
    out = []

    def add(pts, what, smooth=False, low=0.3, high=0.8, keep_in=True):
        pts = sh.spline(pts) if smooth and len(pts) >= 3 else pts
        if keep_in:
            pts = [(min(box[2], max(box[0], x)), min(box[3], max(box[1], y))) for x, y in pts]
        # 絵の縁に沿う所は描かない: 絵の外へ続く人物（胸から上の絵）の塊は、縁で閉じた輪になり、絵の下の縁に横線が残った
        on_edge = [x <= 1.5 or y <= 1.5 or x >= w - 2.5 or y >= h - 2.5 for x, y in pts]
        runs, cur = [], []
        for k, p in enumerate(pts):
            if on_edge[k] and (k == 0 or on_edge[k - 1]) and (k + 1 == len(pts) or on_edge[k + 1]):
                if len(cur) >= 2:
                    runs.append(cur)
                cur = []
            else:
                cur.append(p)
        if len(cur) >= 2:
            runs.append(cur)
        for r in runs:
            out.append(sh.stroke(TOOL, COLOR, lw, r, what, w, h, low=low, high=high))

    blocks, info = rb.figure_blocks(base, frame, labels=labels)
    unread = dict(info["unread"])
    f = info["grid"]
    x0, top, x1, chin = frame["head_box"]
    hcx, hcy = (x0 + x1) / 2, (top + chin) / 2
    neck, cr = frame["neck"], frame["crotch"]
    shs, hps = frame["shoulders"], frame["hips"]
    chest_mid = ((shs["右"][0] + shs["左"][0]) / 2, (shs["右"][1] + shs["左"][1]) / 2)
    hip_mid = ((hps["右"][0] + hps["左"][0]) / 2, (hps["右"][1] + hps["左"][1]) / 2)
    # 1. 動きの線: 頭のてっぺんから首、胴の中心を通り、体重を乗せた脚（低い方の足首）まで。とても軽く
    ank = {s: a for s, a in frame["ankles"].items() if a is not None}
    line = [(hcx, top), neck, ((chest_mid[0] + hip_mid[0]) / 2, (chest_mid[1] + hip_mid[1]) / 2), cr]
    if ank:
        line.append(max(ank.values(), key=lambda a: (a[1], -abs(a[0] - cr[0]))))
    add(line, "動きの線", smooth=True, low=0.15, high=0.4)
    # 脚の筒の描き始め（外形をどこで止めるかにも使うので、外形より先に測る）
    names = {b["what"] for b in blocks}
    items = [(b["area"] * f * f, "block", b) for b in blocks]
    import numpy as np
    taken = info["taken"]
    gh, gw = taken.shape
    start = {}
    for s in ("右", "左"):
        k, a = frame["knees"].get(s), frame["ankles"].get(s)
        if k is None or a is None:
            continue
        # 脚の描き始めは、腰から下へ服の塊の下の端（股の高さより上なら股の高さ）
        y = hps[s][1]
        col = int(min(gw - 1, max(0, ((hps[s][0] + k[0]) / 2) // f)))
        rows_ = np.nonzero(taken[:, col])[0]
        below = [r_ for r_ in rows_ if r_ * f > hps[s][1] - 0.5 * H and r_ * f < k[1]]
        if below:
            y = (max(below) + 1) * f
        start[s] = max(y, cr[1] - 0.1 * H) if not below else y
    legs = rb.leg_sides(base, frame, start, avoid=taken, grid=f)
    # 人物全体の外形は描かない: 体の点がある道では部位の形が人物を表している。外形を描くと、単純にした線が頭の上から上げた手へ
    # 背景の上を斜めに渡り、手の外を回る薄い輪になった
    # 2. 背景の一番大きな線（横と縦）。大きい物から描き、顔・手・目の位置などの細部は最後にする
    bg, why = rb.background_lines(base, rb.full_mask(info["figure"], (w, h), f))
    for what, pts in bg:
        add(pts, what, keep_in=False, low=0.25, high=0.6)
    if why:
        unread["背景"] = why
    # 3. 大きな部品の塊。脚は軸から縁を探した筒にし、広さを見積もって同じ並びに入れる
    for s, (outer, inner) in legs.items():
        ln = math.hypot(outer[-1][0] - outer[0][0], outer[-1][1] - outer[0][1])
        items.append((ln * 0.4 * H, "leg", (s, outer, inner)))
    items = _by_area(items, f)
    loose = {"髪", "上着", "ワンピース"}
    for _area, kind, it in items:
        if kind == "block" and it["what"] == "顔":
            continue   # 顔は色の塊（前髪と目で欠けた小さな形になる）ではなく、下の顔の形の楕円で描く
        if kind == "leg":   # 脚は筒の 2 本の線だけ。幅は付け根・膝・足首で測り、その間はなめらかにつなぐ
            s, outer, inner = it
            ky = (frame["knees"].get(s) or (0, None))[1]
            add(leg_line(outer, ky, H), f"{s}脚")
            add(leg_line(inner, ky, H), f"{s}脚")
            continue
        shaped = _forms(it, f, frame, others={b["what"]: b["mask"] for b in blocks})
        lines = [(wh, _loosen(pts, LOOSE * H, _rng(100 + len(out) + j))) for j, (wh, pts) in enumerate(shaped)]
        if it["what"] == "髪":   # 髪の弧の端の鉤（顔の前で止める所で内側へ曲がり込む）は、揺らした後の線で切り落とす
            lines = [(wh, rf.unhook(pts, H)) for wh, pts in lines]
            # 顎より下で、髪でない塊（マフラー・上着）の縁に沿う所は描かない（髪の塊に混じった上着の暗い色まで弧が伸び、マフラーの縁をなぞった）
            others_ = [b["mask"] for b in blocks if b["what"] in HAIR_NOT]
            lines = [(wh, run) for wh, pts in lines for run in rf.off_edges(pts, others_, f, frame["head_box"][3], HAIR_EDGE * H)
                     if sh.length({"points": run}) >= SHORT_MOST * H]
        for wh, pts in lines:
            add(pts, wh)
        if it["what"] in loose:   # 主な塊は、少しずらしてもう一度ゆるく重ねる
            g_ = _rng(len(out))
            d = H * 0.025
            for wh, pts in lines:
                add(_offset(pts, g_.uniform(-d, d), g_.uniform(-d, d)), wh, low=0.2, high=0.6)
    # 服の塊が取れなかった所は、図形（卵形・楕円・筒）で代わりに描かず、描かずに訳を残す
    if "髪" not in names and "帽子" not in names:
        # 髪の塊が読めないときの頭: 頭の枠の中の主役の形（髪と顔を合わせた頭の塊）の外形の線で描く。楕円では描かない
        head_mask = _region_mask(info["figure"], f, (x0, top, x1, chin))
        head_lines = _block_lines(head_mask, f, OUTLINE_EPS * H, LONGEST * H) if head_mask is not None else []
        if head_lines:
            for pts in head_lines:
                add(_loosen(pts, LOOSE * H, _rng(1)), "頭")
        else:
            unread["頭"] = "髪の塊も頭の形も読めないので、頭の線は描きませんでした"
    if not names & {"上着", "ワンピース"}:
        unread["上着の塊"] = "胴の服の塊が読めないので、胴の形は描きませんでした（卵形や筒などの図形では描きません）"
    coat = [b["mask"] for b in blocks if b["what"] in ("上着", "ワンピース")]
    for s in ("右", "左"):   # 上着の塊が無いときの前腕（上着があれば、袖の形 rough_forms.sleeve が肘から手首までを描く）
        e, wr = frame["elbows"].get(s), frame["wrists"].get(s)
        if e is None or wr is None or coat:
            continue
        unread[f"{s}前腕"] = "袖の塊が無いので、前腕の形は描きませんでした（筒では描きません）"
    for s in ("右", "左"):
        if s not in legs and frame["knees"].get(s) is not None:
            unread[f"{s}脚の縁"] = "脚の縁を探せないので、脚の形は描きませんでした（筒では描きません）"
    # 顔の形: 顔の塊（部位分けの顔、または頭の中の肌の塊）の外形の線で描く。卵形の数式では描かない。顔の中（目・口）は描かない
    face_block = next((b for b in blocks if b["what"] == "顔"), None)
    face_lines = _block_lines(face_block["mask"], f, OUTLINE_EPS * H, LONGEST * H) if face_block is not None else []
    face_drawn = False
    for pts in face_lines:
        add(_loosen(pts, LOOSE * H, _rng(300)), "顔の形")
        face_drawn = True
    if not face_drawn:
        unread["顔の形"] = "顔の塊が読めないので、顔の形の線は描きませんでした"
    # 4. 小さい物: 手の塊（手の枠の中の主役の形の外形）、目の高さの短い線、手の指の向き
    hand_at = {}
    for s in ("右", "左"):
        b = frame["hands"].get(s)
        if b is not None:
            hand_mask = _region_mask(info["figure"], f, b)
            hand_lines = _block_lines(hand_mask, f, OUTLINE_EPS * H, LONGEST * H) if hand_mask is not None else []
            wr = frame["wrists"].get(s)
            if wr is not None:
                # 手の枠が手首から離れているとき（折りたたんだ腕で枠が上にずれた実例）は、手首のまわりの主役の形から手を読む。
                # 枠の中の形が手首に届かなければ、手首を中心にした同じ大きさの枠で読み直す
                def _near(lines):
                    return min((math.hypot(x - wr[0], y - wr[1]) for pts in lines for x, y in pts), default=1e9)
                if not hand_lines or _near(hand_lines) > 0.35 * H:
                    bw, bh = b[2] - b[0], b[3] - b[1]
                    m2 = _region_mask(info["figure"], f, (wr[0] - bw / 2, wr[1] - bh / 2, wr[0] + bw / 2, wr[1] + bh / 2))
                    lines2 = _block_lines(m2, f, OUTLINE_EPS * H, LONGEST * H) if m2 is not None else []
                    if lines2 and _near(lines2) < _near(hand_lines):
                        hand_mask, hand_lines = m2, lines2
            if hand_lines:
                for pts in hand_lines:
                    add(_loosen(pts, LOOSE * H, _rng(7 if s == "右" else 8)), f"{s}手")
                ys_, xs_ = np.nonzero(hand_mask)
                hand_at[s] = ((xs_.min() + xs_.max() + 1) / 2 * f, (ys_.min() + ys_.max() + 1) / 2 * f)
            else:
                unread[f"{s}手"] = "手の形が読めないので、手の形は描きませんでした（楕円では描きません）"
    hw = frame["head_w"]
    add([(frame["nose_x"] - hw * 0.28, frame["eye_y"]), (frame["nose_x"] + hw * 0.28, frame["eye_y"])], "目の位置", low=0.2, high=0.45)
    for s in ("右", "左"):
        b, wr = frame["hands"].get(s), frame["wrists"].get(s)
        if b is None or wr is None:
            continue
        c = hand_at.get(s) or ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        dx, dy = c[0] - wr[0], c[1] - wr[1]
        n = math.hypot(dx, dy) or 1.0
        reach = max(0.35 * H, n * 1.6)
        add([wr, (wr[0] + dx / n * reach, wr[1] + dy / n * reach)], f"{s}手の向き", low=0.25, high=0.55)
    out[:] = [st_ for st_ in out if sh.length(st_) >= SHORT_MOST * H]
    drawn = []
    for st_ in out:
        if st_["what"] not in drawn:
            drawn.append(st_["what"])
    return out, {"source": info["source"], "drawn": drawn, "unread": unread, "count": len(out)}


def strokes(base, frame, labels=None) -> list:
    """土台と目印から、ラフ画の鉛筆のストロークを描く順に返す（内訳は plan）"""
    return plan(base, frame, labels=labels)[0]


SOLID = 0.8   # 凸包で描いてよい塊の詰まり具合（広さ / 凸包の広さ。私の推測）
MASS_SHARE = 0.015   # 体の点が無いとき、主役の広さのこの割合より小さい色の塊は形にしない（靴下と靴の塊まで読む。担当の推測）
MASS_MOST = 16       # 読む色の塊の数の上限（担当の推測）
PIECE_SEAM = 0.14    # 体の点が無い道で、部位の形の間に残った主役の塊は、一番太い所がこの倍（主役の高さの 1/6）より細く、
SEAM_BG = 0.25       # 縁のうち背景に面する所がこの割合より少なければ（部位の形の間に挟まれた隙間）形にしない（どちらも私の推測）
OPEN_LEAST = 0.5     # 体の点が無いとき、閉じていない線はこの倍（主役の高さの 1/6）より短ければ描かない（取りまとめの決まり）
FOOT_SPLIT = 0.3     # 主役の下の 4 割に下の端がある細長い塊の中で、下の端の近くの色からこの倍（REF_DIST）以内の所を足元の塊として分ける（靴と靴下。担当の推測）
FOOT_LEAST = 0.004   # 主役の下の端（主役の高さの 1/6 の半分）に付く欠片は、主役の広さのこの割合から形にする（靴。担当の推測）
FOOT_LONG = 2.0      # 足元を分ける塊は、長さが幅のこの倍以上の細長い塊（脚と靴下と靴。担当の推測）
FOOT_LIFT = 0.1      # 足元の色を取る所は、塊の下の端からこの倍（主役の高さの 1/6）上（下の端の升目は影や主線の色だった。担当の推測）
# 部位分けの番号のうち、ラフ画の塊の名前に無い脚と腕（rough_blocks.LABEL_TO_BLOCK の靴と同じ左右の向き）
LIMB_LABELS = {12: "右脚", 13: "左脚", 14: "右腕", 15: "左腕"}


def _mass_forms(mask, f, U):
    """名前の分からない色の塊を、細い所で切り分けた欠片ごとに、その欠片自身の外形の線にする。返すのは [(閉じているか, 点の列)]。
    前は楕円・台形・筒のうち一番重なる図形を当てはめていたが、図形の組み立てで描かない決まり（利用者、2026-12-09）で、
    塊の縁から起こした線に改めた"""
    from atelier.ai import rough_blocks as rb
    r = max(1, int(round(0.12 * U / f)))
    parts = rb.components(rb.opened(mask, r)) if rf.solidity(mask, f) < SOLID else []
    if not parts:   # 細い所で切り分けると何も残らない小さな塊（靴）は、塊のまま
        parts = [(mask, int(mask.sum()))]
    out = []
    for c, n in parts:
        if n < 0.1 * parts[0][1]:
            continue
        loop = rf.contour_loop(c, f, U)   # 欠片自身の外形を閉じた輪にする（開いた欠片だと、短い弧が長さの決まりで落ち、髪や靴が消えた）
        if loop:
            out.append((True, loop))
        else:
            for pts in _block_lines(c, f, OUTLINE_EPS * U, LONGEST * U):
                out.append((False, pts))
    return out


def _foot_blocks(shapes, fig, g, f, U):
    """主役の下の 4 割に下の端がある塊（脚と靴下と靴が 1 つの色の塊になった物）から、下の端の近くの色に近い所を足元の塊として分ける。
    靴は小さく、靴下と色が近いので、色の塊を読むだけでは靴が描けなかった。shapes は [(名前, 升目の真偽)]、返すのも同じ形"""
    import numpy as np
    from atelier.ai import rough_blocks as rb
    ys = np.nonzero(fig.any(axis=1))[0]
    if len(ys) == 0:
        return shapes
    top, bottom = int(ys.min()), int(ys.max())
    lift = max(1, int(round(FOOT_LIFT * U / f)))
    out = []
    for what, m in shapes:
        yy, xx = np.nonzero(m)
        if len(yy) < 8 or yy.max() < top + 0.6 * (bottom - top) or rf.elongation(m) < FOOT_LONG:
            out.append((what, m))   # 下の 4 割に無いか、細長くない塊（太もも）は分けない（肌の明暗で太ももの下が足元に分かれた）
            continue
        row = max(int(yy.min()), int(yy.max()) - lift)
        cols = xx[yy == row]
        if len(cols) == 0:
            out.append((what, m))
            continue
        seed = (row, int(np.median(cols)))
        foot = rb.grow(g, seed, m, ref_dist=rb.REF_DIST * FOOT_SPLIT)
        if 0.05 * m.sum() <= foot.sum() <= 0.6 * m.sum() and np.nonzero(foot)[0].max() >= yy.max() - lift:
            rest = rb.largest(m & ~foot)
            if rest.any():
                out.append((what, rest))
            out.append(("足元の塊", foot))
        elif yy.min() >= bottom - 2 * lift:   # 主役の下の端だけの小さな欠片（主線で切れた靴）
            out.append(("足元の塊", m))
        else:
            out.append((what, m))
    return [pair for what, m in out for pair in (_split_feet(m) if what == "足元の塊" else [(what, m)])]


def _split_feet(m):
    """横に長い足元の塊（並んで立つ両足の靴が 1 つの塊）は、左右の 2 つに分ける（1 本の筒の線になり、靴が両方描けなかった）"""
    import numpy as np
    ys, xs = np.nonzero(m)
    if len(ys) < 8 or np.ptp(xs) < 1.5 * max(1, np.ptp(ys)):
        return [("足元の塊", m)]
    P = np.stack([xs, ys], axis=1).astype(float)
    halves = rf.two_means(P, P[:, 0] - P[:, 0].mean())
    if halves is None:
        return [("足元の塊", m)]
    out = []
    for sel in halves:
        sub = np.zeros_like(m)
        sub[ys[sel], xs[sel]] = True
        out.append(("足元の塊", sub))
    return out


def _named_blocks(labels, f, gh, gw):
    """部位分けの番号から、名前の付いた塊 [(名前, 升目の真偽)]。番号が無ければ []"""
    import numpy as np
    from PIL import Image
    from atelier.ai import rough_blocks as rb
    lab = np.asarray(Image.fromarray(np.asarray(labels, dtype=np.uint8)).resize((gw, gh), Image.NEAREST))
    out = []
    for num, name in list(rb.LABEL_TO_BLOCK.items()) + list(LIMB_LABELS.items()):
        m = rb.closed(lab == num, 1)
        if m.sum() >= rb.BLOCK_LEAST * gh * gw * 0.25:
            out.append((name, rb.largest(m)))
    out.sort(key=lambda it: -int(it[1].sum()))
    return out


def _thickness(m):
    """真偽の升目 m の一番太い所の升目の数（升目 w 列の帯で w）。外までの距離の一番大きい値を d として 2d - 1。
    scipy は仕上げの追加の部品なので、無ければ上下左右の縮めを何回で消えるかを d にする（斜めの形では太めに出る）"""
    import numpy as np
    e = np.pad(np.asarray(m, bool), 1)
    try:
        from scipy import ndimage
        return max(0.0, 2.0 * float(ndimage.distance_transform_edt(e).max()) - 1.0)
    except ImportError:
        pass
    k = 0
    while e.any():
        e = e & np.roll(e, 1, 0) & np.roll(e, -1, 0) & np.roll(e, 1, 1) & np.roll(e, -1, 1)
        k += 1
    return max(0, 2 * k - 1)


def _mass_plan(base, frame, labels=None):
    """体の点が無いときのラフ画: 中心の軸、部位ごと（部位分けが読めなければ色の塊ごと）の単純な形、背景の線、足元の線。
    主役の外形はなぞらない（主役の塊の外形の線は、土台の輪郭に沿った 900 点ほどのなぞり書きになった）"""
    import numpy as np
    from atelier.ai import rough_blocks as rb
    w, h = base.size
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    out = []
    subject = frame.get("subject")
    if subject is not None:   # 主役の形は、主線で切れた靴などの大きな欠片も合わせる（主役の一番大きな塊だけでは、靴が外れた）
        subject = np.array(subject, bool)
        for m_ in frame.get("masses") or []:
            subject |= np.asarray(m_, bool)
    blocks, info = rb.mass_blocks(base, subject=subject, least_share=MASS_SHARE, most=MASS_MOST)
    unread = dict(info["unread"])
    f = info["grid"]
    fig = info["figure"]
    ys, xs = np.nonzero(fig)
    if len(ys) == 0:
        return out, {"source": info["source"], "drawn": [], "unread": unread, "count": 0}
    sbox = (xs.min() * f, ys.min() * f, (xs.max() + 1) * f, (ys.max() + 1) * f)
    bh = max(1.0, sbox[3] - sbox[1])
    U = bh / 6   # 頭の高さの代わりの目安（主役の高さの 1/6。私の推測）

    def add(pts, what, low=0.3, high=0.8):
        out.append(sh.stroke(TOOL, COLOR, lw, pts, what, w, h, low=low, high=high))

    cx = (sbox[0] + sbox[2]) / 2
    add([(cx, sbox[1]), (cx, sbox[3])], "中心の軸", low=0.15, high=0.4)
    named = _named_blocks(labels, f, *fig.shape) if labels is not None else []
    source = info["source"]
    if named:   # 部位分けが読めた: 部位ごとに単純な形（髪・上着・スカート・脚・靴など）
        source = "parts"
        shapes = [(name, c) for name, m in named for c, n in rb.components(m) if n >= 0.1 * m.sum()]
    pieces = None if named else rf.standing_pieces(fig, info["g"], f, U, rb.REF_DIST)
    piece_names = []
    if pieces is not None:   # 立った人物の形: 主役の形を頭・胴・腰・腕と手・脚・足に分けた、部位ごとの単純な形。
        # 線の名前は色の塊の道と同じ（足は足元の塊）にし、どの部位に当てたかは内訳の pieces に残す（体の点が無いので、部位の名前は当て推量）
        source = "pieces"
        shapes = []
        covered = np.zeros_like(fig)
        for j, (what, closed_, pts) in enumerate(pieces):
            if not closed_ and math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]) < OPEN_LEAST * U:
                continue
            covered |= rf._raster(pts, fig.shape, f)   # 上の辺を描かない腰の台形も、囲む所は覆ったとみる
            piece_names.append(what)
            what = "足元の塊" if what == "足元の塊" else "大きな色の塊"
            loose = _loosen(pts, LOOSE * U, _rng(200 + 10 * j))
            if closed_:
                loose = loose[:-1] + [loose[0]]
            add(loose, what)
        # 部位の形で覆われない主役の塊のうち、頭の形の下の端から胴の形の下の端までの高さにある物（部位に分けられなかった腕、
        # 上腕が無くて胴から浮いた前腕の間）にも単純な形を当てる。当てないと、前の版が描いていた腕が消えた。
        # 頭の横（髪の毛先・マフラー）と胴より下（スカートの縁・脚の間）の欠片は、形にすると細切れの線が散らかったので当てない
        head_low = max((q[1] for wh, _c, pts in pieces if wh == "頭の塊" for q in pts), default=None)
        trunk_low = max((q[1] for wh, _c, pts in pieces if wh == "胴の塊" for q in pts), default=None)
        for c, n in rb.components(rb.opened(fig & ~covered, 1)):
            cy = float(np.nonzero(c)[0].mean() + 0.5) * f
            # 部位の形どうしの間に挟まれた細い隙間（胴の台形と腕の台形の間の上着）は部位を表さないので形にしない。形にすると、
            # 胴の縁と腕の間に細い欠片の四角が出た（本物の土台の無地の画面で、幅 12 画素）。細くても縁の多くが背景に面する物
            # （胴の横に沿う腕）は部位なので残す（太さだけで決めると、室内の土台の画面の左の腕が消えた）
            thick = _thickness(c) * f
            ring = rb.shift_or(c, 1) & ~c
            seam = thick < PIECE_SEAM * U and float((ring & ~fig).sum()) < SEAM_BG * max(1, int(ring.sum()))
            if (n >= rf.PIECE_LEAST * fig.sum() and head_low is not None and trunk_low is not None   # 部位の腕と手の形と同じ大きさから
                    and head_low < cy < trunk_low and not seam):
                shapes.append(("大きな色の塊", c))
                piece_names.append("残りの塊")
    elif not named:   # 色の塊ごとに単純な形。主役の下の端の塊からは足元の塊（靴）を分け、色の塊に入らなかった主役の欠片も形にする
        shapes = [("大きな色の塊", b["mask"]) for b in blocks]
        covered = np.zeros_like(fig)
        for _w, m in shapes:
            covered |= m
        low_row = ys.max() - 0.5 * U / f
        for c, n in rb.components(rb.opened(fig & ~covered, 1)):
            cy = np.nonzero(c)[0]
            if n >= FOOT_LEAST * fig.sum() and cy.max() >= low_row and cy.min() >= ys.max() - U / f:
                shapes.append(("足元の塊", c))   # 主役の下の端の欠片（色の塊に入らなかった靴）
            elif n >= MASS_SHARE * fig.sum():
                shapes.append(("大きな色の塊", c))
        shapes = _foot_blocks(shapes, fig, info["g"], f, U)
    for j, (what, m) in enumerate(shapes):
        for k, (closed_, pts) in enumerate(_mass_forms(m, f, U)):
            if not closed_ and math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]) < OPEN_LEAST * U:
                continue   # 閉じていない短い欠片は描かない
            loose = _loosen(pts, LOOSE * U, _rng(200 + 10 * j + k))
            if closed_:   # 揺らすと始めと終わりの点が別々に動き、閉じた形の輪に切れ目が出た。輪は閉じ直す
                loose = loose[:-1] + [loose[0]]
            add(loose, what)
    bg, why = rb.background_lines(base, rb.full_mask(fig, (w, h), f))
    for what, pts in bg:
        add(pts, what, low=0.25, high=0.6)
    if why:
        unread["背景"] = why
    if sbox[3] < h - 3:
        add([(sbox[0] - 0.05 * bh, sbox[3]), (sbox[2] + 0.05 * bh, sbox[3])], "足元の線")
    out[:] = [st_ for st_ in out if sh.length(st_) >= SHORT_MOST * U]
    drawn = []
    for st_ in out:
        if st_["what"] not in drawn:
            drawn.append(st_["what"])
    res = {"source": source, "drawn": drawn, "unread": unread, "count": len(out)}
    if piece_names:
        res["pieces"] = piece_names
    return out, res




# ラフ画を、描き終わりの絵（模型の絵）の輪郭から作る道（2026-12-12）。
# 上の plan は、塊を台形・筒・弧に置き換えた「人形」になり、中心の線・動きの線のような目安の線も描いた。利用者から見ると
# 絵の設計図として読めないごみの線で、体の点を読む・塊を読むのに数秒、20 本前後の線を窓で描き終えるのに 10〜30 秒かかった。
# ここでは、模型の絵の色の境目（顔・体・服・手・持ち物の輪郭）を読み、長い順に、少し荒い鉛筆の線にする。
# 目安の線は作らない（線の元は全部、絵の境目）。模型は呼ばない。
WORK_LONG = 1100      # 境目を読む作業の大きさ（長い辺の画素）。これより小さい絵は元の大きさで読む（私の推測）
                      # 前は 320 で、模型が描いた実寸の絵（長い辺 2000〜3500 画素）では人物の幅が 30〜60 画素に潰れ、
                      # 顔・髪・腕・服の境目が 1 つの塊の縁になって、ラフ画が何の絵か分からない袋の形になった（B-193）
EDGE_SIGMA = 1.8      # 境目を読む前のぼかし（作業の大きさの画素）。細かい模様と髪の毛の 1 本ずつを拾わない（私の推測）
EDGE_LOW, EDGE_HIGH = 0.8, 0.92  # 境目の強さの分位（Canny の閾値）。弱い境目（陰の濃淡）を線にしない（私の推測）
LINE_LEAST = 0.035    # これより短い線（作業の大きさの長い辺の倍）は描かない（ごみの線）（私の推測）
SIMPLIFY = 0.8        # 線の点を間引く大きさ（作業の大きさの画素）。荒い鉛筆の線にする（私の推測）
WOBBLE = 0.0025       # 線のゆるい揺れ（絵の長い辺の倍）。なぞり書きに見えない程度の手の揺れ（私の推測）
SPECK_SHARE = 0.0005   # 主役の形を閉じる前に外す、離れた小さな塊の大きさ（作業の大きさの画素の数への割合。私の推測）
SPECK_GAP = 3   # この画素の内にほかの塊が無い小さな塊を、離れた印とみる（閉じる 3 回で埋まる隙間の半分。私の推測）
BG_DIFF = 14.0        # 背景の色（絵の縁の色）からこの差（Lab）より離れた所を主役とみる（私の推測）


def _work_image(base):
    from PIL import Image
    w, h = base.size
    k = min(1.0, WORK_LONG / max(w, h))
    small = base.convert("RGB").resize((max(8, round(w * k)), max(8, round(h * k))), Image.BILINEAR) if k < 1 else base.convert("RGB")
    return small, k


def background_off(lab):
    """画素ごとの、背景の色（縁全体の色と、行ごとの左右の縁の色の近い方）からの離れ（Lab）"""
    import numpy as np
    rim = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    bg = np.median(rim, axis=0)
    # 上から下へ色の変わる背景（夜空から雪の床など）では、縁全体の 1 色と比べると背景のほとんどが主役に入った。
    # 行ごとの左右の縁の色とも比べ、どちらかに近ければ背景とみる
    row_bg = np.median(np.concatenate([lab[:, :2], lab[:, -2:]], axis=1), axis=1)
    return np.minimum(np.linalg.norm(lab - bg, axis=2), np.linalg.norm(lab - row_bg[:, None, :], axis=2))


def subject_mask(lab, edges):
    """主役の形（作業の大きさの真偽）。縁の色（背景）から離れた色と境目を合わせて閉じ、穴を埋めた大きな塊。
    色だけでは、背景に近い色の肌や白い服が主役から抜けた（胴の境目を捨てた）。読めなければ None"""
    import numpy as np
    from scipy import ndimage
    fg = (background_off(lab) > BG_DIFF) | edges
    # 閉じる前に、ほかの塊から離れた小さな塊（汗の線、点、ゴミ）を外す。閉じると、主役から数画素の所の小さな印が主役に
    # つながり、外形がその印を回り込んで、ラフ画と線画に印が入った（ラフ画は構図だけを描き、小さな印はディテールの工程で描く）。
    # 小さな塊を全部外すと、細い輪郭が途切れてできた欠片（隣の欠片と 1〜2 画素で並ぶ）まで抜けて頭の外形が消えたので、
    # SPECK_GAP 画素の内にほかの塊が無い小さな塊だけを外す。主役の中の小さな塊（目、ボタン）は、閉じたあとに穴として埋まる
    pieces, m = ndimage.label(fg)
    if m:
        counts = np.bincount(pieces.ravel())
        least = max(16, SPECK_SHARE * fg.size)
        hh, ww = fg.shape
        for t, sl in enumerate(ndimage.find_objects(pieces), 1):
            if sl is None or counts[t] >= least:
                continue
            y0, y1 = max(0, sl[0].start - SPECK_GAP), min(hh, sl[0].stop + SPECK_GAP)
            x0, x1 = max(0, sl[1].start - SPECK_GAP), min(ww, sl[1].stop + SPECK_GAP)
            sub = pieces[y0:y1, x0:x1]
            own = sub == t
            ring = ndimage.binary_dilation(own, iterations=SPECK_GAP)
            if not ((sub != 0) & ~own & ring).any():
                fg[y0:y1, x0:x1] &= ~own
    fg = ndimage.binary_fill_holes(ndimage.binary_closing(fg, iterations=3))
    lab_fg, n = ndimage.label(fg)
    if not n:
        return None
    sizes = ndimage.sum(fg, lab_fg, range(1, n + 1))
    big = np.zeros(n + 1, bool)
    big[1:] = sizes >= 0.25 * sizes.max()
    subject = big[lab_fg]
    return subject if 0.03 <= subject.mean() <= 0.85 else None


_EDGES = {}   # 同じ絵の色の境目。持つのは最後の 1 枚だけ


def outline_edges(base):
    """measure_edges を、同じ絵では 1 回だけ測る。ラフの線を決める間に、輪郭・細部・調子が同じ絵を 4 回測り直していた（B-782）"""
    import hashlib
    rgb = base.convert("RGB")
    key = rgb.size, hashlib.blake2b(rgb.tobytes(), digest_size=16).digest()
    got = _EDGES.get(key)
    if got is None:
        got = measure_edges(base)
        _EDGES.clear()
        _EDGES[key] = got
    return got[0].copy(), got[1]


def measure_edges(base):
    """模型の絵の色の境目（真偽の升目、作業の大きさ）と、作業の大きさへの倍率。主役が読めれば、主役の周りの境目だけを残す
    （背景の模様・星・雪を線にしない）。主役の外形の輪を別に足すと、同じ所の境目と 2 重の線になった"""
    import numpy as np
    from scipy import ndimage
    from skimage import color, feature
    small, k = _work_image(base)
    lab = color.rgb2lab(np.asarray(small, np.float32) / 255.0)
    edges = np.zeros(lab.shape[:2], bool)
    for c, wgt in ((0, 1.0), (1, 1.6), (2, 1.6)):   # 明るさと、色の差（明るさの差の小さい境目も拾う）
        edges |= feature.canny(lab[..., c] * wgt, sigma=EDGE_SIGMA, low_threshold=EDGE_LOW, high_threshold=EDGE_HIGH,
                               use_quantiles=True)
    subject = subject_mask(lab, edges)
    if subject is not None:
        near = ndimage.binary_dilation(subject, iterations=2)
        edges &= near
    return edges, k


# 形の境目と明るさの境目を分ける（2026-12-13）。ラフ画の線は物の形の境目（輪郭・部位の境・大きいしわ）にだけ引く。
# 色の境目をそのまま線にすると、ハイライトや影の境目（同じ物の、光の当たり方だけが違う所）にも線を引き、
# 物の線が光の所で途切れて、絵として繋がらなかった。境目の両側の色を比べ、色味（Lab の a・b）が同じで
# 明るさだけが違う所は明暗の境とみて線にしない。ただし描線（暗い細い筋）の上は、明るさだけの差でも形の線として残す。
SIDE_STEP = 2.5        # 境目の両側の色を取る所までの距離（作業の大きさの画素。私の推測）
SAME_HUE_AB = 7.0      # 両側の a・b の差がこれより小さい境目は、同じ色の物の明暗の境とみる（Lab。私の推測）
SAME_HUE_SHARE = 0.4   # a・b の差が明るさの差のこの倍より小さい境目も、明暗の境とみる（ハイライトで色が少し薄れる分。私の推測）
FAINT_EDGE = 14.0      # 両側の色の差（Lab の距離）がこれより小さい境目は、物の境とみない（私の推測）
LIGHT_DL_MOST = 30.0   # 明るさの差（Lab の L）がこれより大きい境目は、明暗でなく物の境とみる（3 枚の影と光の差を見た。私の推測）
LINE_RIDGE_NEAR = 1    # 描線（暗い筋）からこの画素（作業の大きさ）の内の境目は、形の線として残す（私の推測）
LINE_RIDGE_FLOOR = 0.06   # 描線とみる筋の強さの下限。段の境目（明暗の境）の暗い側も弱い筋に読めるので、それより強い物だけ（3 枚で測った。私の推測）
LINE_RIDGE_SHARE = 0.75   # 境目の上の筋の強さのこの分位より強い所を描線とみる（私の推測）


def form_edges(base):
    """outline_edges の境目のうち、物の形の境目だけ（作業の大きさの真偽）と倍率。明るさだけの境目（ハイライト・影の境）を除く"""
    edges, k = outline_edges(base)
    small, _ = _work_image(base)
    return shape_only(edges, small, EDGE_SIGMA), k


def shape_only(edges, small, sigma):
    """edges（small の大きさの真偽）から、明るさだけが変わる境目（色味が同じ両側）を除いた物。描線（暗い筋）の上は残す"""
    import numpy as np
    from scipy import ndimage
    from skimage import color, filters
    if not edges.any():
        return edges
    lab = color.rgb2lab(np.asarray(small, np.float32) / 255.0)
    sm = np.stack([ndimage.gaussian_filter(lab[..., c], 1.0) for c in range(3)], axis=-1)
    gy, gx = np.gradient(ndimage.gaussian_filter(lab[..., 0], sigma))
    ys, xs = np.nonzero(edges)
    mag = np.hypot(gx[ys, xs], gy[ys, xs])
    # 明るさの向きが読めない境目（色だけの境目）は、色の向きで両側を取る
    ga_y, ga_x = np.gradient(ndimage.gaussian_filter(lab[..., 1], sigma))
    gb_y, gb_x = np.gradient(ndimage.gaussian_filter(lab[..., 2], sigma))
    cx_, cy_ = ga_x[ys, xs] + gb_x[ys, xs], ga_y[ys, xs] + gb_y[ys, xs]
    weak = mag < 1e-3
    nx = np.where(weak, cx_, gx[ys, xs])
    ny = np.where(weak, cy_, gy[ys, xs])
    nn = np.hypot(nx, ny) + 1e-6
    nx, ny = nx / nn, ny / nn
    h, w = edges.shape

    def side(sign):
        px = np.clip(np.round(xs + sign * SIDE_STEP * nx).astype(int), 0, w - 1)
        py = np.clip(np.round(ys + sign * SIDE_STEP * ny).astype(int), 0, h - 1)
        return sm[py, px]
    a_, b_ = side(1), side(-1)
    dL = np.abs(a_[:, 0] - b_[:, 0])
    dab = np.hypot(a_[:, 1] - b_[:, 1], a_[:, 2] - b_[:, 2])
    # 明るさの差が大きすぎる境目（白目と瞳、白い肌と黒い髪）は、同じ色味でも別の物の境とみる（影や光でここまでは変わらない）
    light = ((dab < SAME_HUE_AB) | (dab < SAME_HUE_SHARE * dL)) & (dL < LIGHT_DL_MOST)
    # 両側の色の差そのものが小さい境目（白い髪の上の淡い光の帯など）も、物の境でなく明暗とみる（雪女の頭の上に横の線が出た）
    light |= np.hypot(dL, dab) < FAINT_EDGE
    gray01 = np.asarray(small.convert("L"), np.float32) / 255.0
    ridge = filters.sato(gray01, sigmas=(1.0, 1.5), black_ridges=True)
    lines = ridge > max(LINE_RIDGE_FLOOR, float(np.quantile(ridge[edges], LINE_RIDGE_SHARE)))
    lines = ndimage.binary_dilation(lines, iterations=LINE_RIDGE_NEAR)
    light &= ~lines[ys, xs]
    out = edges.copy()
    out[ys[light], xs[light]] = False
    return out


_NB = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))


def trace_lines(edges):
    """細くした境目を、つながった点の列（作業の大きさの (x, y)）にたどる。端の点から始め、曲がりの少ない向きへ進む"""
    import numpy as np
    from skimage.morphology import skeletonize
    sk = skeletonize(np.asarray(edges, bool))
    h, w = sk.shape
    on = set(zip(*np.nonzero(sk)))
    if not on:
        return []

    def nbrs(p):
        y, x = p
        return [(y + dy, x + dx) for dy, dx in _NB if (y + dy, x + dx) in on]
    deg = {p: len(nbrs(p)) for p in on}
    seen = set()
    paths = []
    starts = sorted(on, key=lambda p: (deg[p] != 1, p))
    for s in starts:
        if s in seen:
            continue
        path, cur, prev = [s], s, None
        seen.add(s)
        while True:
            cand = [q for q in nbrs(cur) if q not in seen]
            if not cand:
                break
            if prev is not None:
                vy, vx = cur[0] - prev[0], cur[1] - prev[1]
                cand.sort(key=lambda q: -((q[0] - cur[0]) * vy + (q[1] - cur[1]) * vx))
            prev, cur = cur, cand[0]
            seen.add(cur)
            path.append(cur)
        paths.append([(float(x), float(y)) for y, x in path])
    return paths


JOIN = 2.5   # 端どうしがこの距離（作業の大きさの画素）の内の線は 1 本につなぐ（枝分かれで切れた輪郭を 1 筆にする。私の推測）


def join_lines(paths, gap=JOIN):
    """端の近い線をつないで、1 本の長い線にする（向きは必要なら逆にする）。境目の枝分かれで輪郭が細かく切れ、
    本数が増えた（1 本ごとに筆を上げて移る時間がかかる）。
    長い線から順に、その両端の近くにある別の線の端を探してつなぐ。前の作りは 1 回つなぐたびに全部の組を最初から
    比べ直し、実寸の絵（長い辺 3500 画素）を細かい作業の大きさで読むと、ここだけで 40 秒を超えた"""
    import numpy as np
    from scipy.spatial import cKDTree
    paths = [list(p) for p in paths if len(p) >= 2]
    if len(paths) < 2:
        return paths
    paths.sort(key=len, reverse=True)
    ends = np.array([pt[:2] for p in paths for pt in (p[0], p[-1])], float)
    tree = cKDTree(ends)
    alive = [True] * len(paths)
    out = []
    for i in range(len(paths)):
        if not alive[i]:
            continue
        alive[i] = False
        cur = paths[i]
        grown = True
        while grown:
            grown = False
            for tail in (True, False):
                q = cur[-1] if tail else cur[0]
                for e in sorted(tree.query_ball_point(q[:2], gap)):
                    j, at_end = divmod(e, 2)
                    if not alive[j]:
                        continue
                    b = paths[j] if at_end == 0 else paths[j][::-1]   # b は q の側の端から始まる向き
                    cur = cur + b if tail else b[::-1] + cur
                    alive[j] = False
                    grown = True
                    break
        out.append(cur)
    return out


# 絵師のラフの描き方（2026-12-12 の直し）: 一番大きな形（主役の外形）から描き、形を外さないように主な輪郭を覆う。
# 線は軽く、1 つの形を短めの線を少し重ねて 2 回探るように描く。細部（目・指・ひだ・模様の短い境目）は描かない。
# 前の版は境目を 1 本ずつ同じ濃さでなぞった線で、主役の外形（白い髪の外側など、境目が切れる所）を落とし、
# 顔の中の短い境目まで描き込んでいた（前と後の数字は docs/knowledge/tech/rough-outline.md）。
SILHOUETTE_TOL = 2.5   # 外形の点を間引く大きさ（作業の大きさの画素）。外形は大きな形として、凹凸をさらに落とす（私の推測）
SILHOUETTE_LEAST = 0.08  # 外形の輪のうち、長さが作業の大きさの長い辺のこの倍より短い物（小さな飛び地）は描かない（私の推測）
INNER_LEAST = 0.05    # 外形の内の境目は、作業の大きさの長い辺のこの倍より短ければ描かない（目・指・ひだの細部。私の推測）
SILHOUETTE_NEAR = 2   # 外形の近く（作業の大きさの画素）とみる幅（私の推測）
SILHOUETTE_SAME = 0.9  # 点のこの割合より多くが外形の近くにある境目は、外形と 2 重の線になるので内の線にしない（私の推測）
PIECE = 0.3          # 1 本の線の長さの目安（絵の長い辺の倍）。長い輪郭は、この長さの線に分けて少し重ねて描く（私の推測）
PIECE_OVERLAP = 0.02  # 分けた線どうしの重なり（絵の長い辺の倍。私の推測）
SECOND_SHIFT = 0.003  # 探る 2 本目の線のずれ（絵の長い辺の倍）。手本の輪郭の近くに収まる幅（私の推測）
SECOND_TRIM = 0.2    # 探る 2 本目の線は、両端からこの割合を短くする（同じ線を 2 回なぞった形にしない。私の推測）
SECOND_MOST = 0.1    # 探る 2 本目を重ねるのは、大きい方から何割の形まで（細めの形は 1 本で描く。窓で描く時間を抑える。私の推測）
OFF_EDGE = 0.012      # 手本の境目からこの倍（絵の長い辺）より離れた線の部分は描かない（手本に無い物の線を引かない。私の推測）
# 線の本数と長さの合計の上限は置かない（前は 72 本・長い辺の 14 倍で打ち切り、大きい方の形だけを描いて、顔・腕・服の中の
# 線が残らなかった）。窓の筆は 1 コマに進む道のりを延ばして描き終えるので、中身を削らない
ON_EDGE_NEAR = 0.012  # 1 本の線が手本の境目の上にあるとみる近さ（絵の長い辺の倍。私の推測）
STRONG_EDGE_SHARE = 0.95   # はっきりした境目とみる強さの分位（私の推測）
STRONG_NEAR = 0.012       # はっきりした境目の近くとみる幅（絵の長い辺の倍。私の推測）
STRONG_ON_SHARE = 0.4     # 中の線の点のうち、はっきりした境目の近くにある割合の下限（私の推測）
ON_EDGE_SHARE = 0.5   # 1 本の線の点のうち、手本の境目の近くにある割合の下限（私の推測）
PRESSURE = (0.3, 0.75)   # 軽い線の筆圧（始めと終わりは弱く、中ほどで強い。前の版は 0.35〜0.85。私の推測）
SECOND_PRESSURE = (0.2, 0.45)


def silhouette_lines(subject, tol=SILHOUETTE_TOL):
    """主役の外形（作業の大きさの点の列の輪）。大きい輪から。読めなければ []"""
    import numpy as np
    from scipy import ndimage
    from skimage import measure
    if subject is None:
        return []
    m = ndimage.binary_opening(subject, iterations=1)
    long_side = max(m.shape)
    rings = []
    for c in measure.find_contours(np.pad(m, 1).astype(float), 0.5):
        q = measure.approximate_polygon(c, tolerance=tol)
        pts = [(float(x) - 1, float(y) - 1) for y, x in q]
        L = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
        if L >= SILHOUETTE_LEAST * long_side:
            rings.append((L, pts))
    rings.sort(key=lambda t: -t[0])
    return [pts for _L, pts in rings]


def _split(pts, piece, overlap):
    """点の列を、長さ piece 前後の線に分ける（となりと overlap だけ重ねる）。短ければそのまま。
    分け目は辺の途中に点を足して置く。前は分け目の内にある頂点だけを拾い、長い辺（まっすぐな外形）の途中で分けると、
    分け目をまたぐ辺がどの線にも入らず、外形が途切れた（途切れた外形の欠片が、検品で「体から離れている物」と数えられた）"""
    import numpy as np
    seg = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
    total = sum(seg)
    if total <= piece * 1.3 or len(pts) < 3:
        return [pts]
    n = max(2, round(total / piece))
    cum = np.concatenate([[0.0], np.cumsum(seg)])

    def at(c):
        i = min(len(seg) - 1, max(0, int(np.searchsorted(cum, c, side="right")) - 1))
        t = 0.0 if seg[i] <= 0 else min(1.0, max(0.0, (c - cum[i]) / seg[i]))
        (x0, y0), (x1, y1) = pts[i][:2], pts[i + 1][:2]
        return (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    out = []
    for k in range(n):
        a, b = max(0.0, k * total / n - overlap / 2), min(total, (k + 1) * total / n + overlap / 2)
        part = [at(a)] + [tuple(pts[i][:2]) for i, c in enumerate(cum) if a < c < b] + [at(b)]
        if b > a:
            out.append(part)
    return out or [pts]


def _keep_on_edges(pts, near, k):
    """near（作業の大きさの真偽、手本の境目の近く）の外にある部分を切り、内の部分だけの線の並びにする（元の大きさの点）"""
    h, w = near.shape
    runs, cur = [], []
    for x, y in pts:
        on = near[min(h - 1, max(0, int(y * k))), min(w - 1, max(0, int(x * k)))]
        if on:
            cur.append((x, y))
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return [r for r in runs if len(r) >= 2]


def _shift(pts, d):
    """線を法線の向きに d だけずらす（線ごとに一定）"""
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    L = math.hypot(x1 - x0, y1 - y0) or 1.0
    nx, ny = -(y1 - y0) / L, (x1 - x0) / L
    return [(x + nx * d, y + ny * d) for x, y in pts]


def _trim(pts, share):
    n = len(pts)
    a, b = int(n * share), n - int(n * share)
    return pts[a:b] if b - a >= 2 else pts


def outline_plan(base):
    """模型の絵から、ラフ画の鉛筆のストロークを大きい形から返す。返すのは (ストローク, 内訳)。plan と同じ形。
    1. 主役の外形（一番大きな形）を、長めの軽い線に分けて描く。2. 外形の内の長い境目を、大きい順に描く。
    どちらも大きい方の形には、少しずらした 2 本目の探る線を重ねる。手本の境目から離れた部分は描かない"""
    import numpy as np
    from scipy import ndimage
    from skimage import color
    from skimage.measure import approximate_polygon
    w, h = base.size
    L0 = max(w, h)
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    all_edges, k = outline_edges(base)
    small, _ = _work_image(base)
    lab = color.rgb2lab(np.asarray(small, np.float32) / 255.0)
    subject = subject_mask(lab, all_edges)
    edges, _k = form_edges(base)   # 中の線は形の境目だけから（明暗の境目に線を引かない）
    long_side = max(edges.shape)
    near = ndimage.binary_dilation(edges, iterations=max(1, round(OFF_EDGE * long_side)))
    tight = ndimage.binary_dilation(edges, iterations=max(1, round(ON_EDGE_NEAR * long_side)))
    # 外形は、明暗の境目も含めた手本の境目の近くでだけ描く（主役の塊を閉じて埋めた所、背景のむらを主役とみた所の
    # 作り物の外形を引かない）。外形の上は物の縁なので、明るさだけの境目でも外形として描いてよい
    near_all = ndimage.binary_dilation(all_edges, iterations=max(1, round(OFF_EDGE * long_side)))
    tight_all = ndimage.binary_dilation(all_edges, iterations=max(1, round(ON_EDGE_NEAR * long_side)))
    # 中の線は、はっきりした境目（強い方の境目）の近くも通ること。淡い境目だけをたどった線は、手本に輪郭の無い所の線に見えた
    # 元の大きさで読む（作業の大きさでは、淡い境目もはっきりした境目に読めた）
    from skimage import feature
    arr = np.asarray(base.convert("RGB"), np.float32)
    strong = np.zeros(arr.shape[:2], bool)
    for c in range(3):
        strong |= feature.canny(arr[..., c], sigma=2.0, low_threshold=0.8, high_threshold=STRONG_EDGE_SHARE, use_quantiles=True)
    strong = ndimage.binary_dilation(strong, iterations=max(2, round(STRONG_NEAR * L0)))
    sh_, sw_ = strong.shape
    eh, ew = tight.shape

    shapes = []   # (大きさ, 種類, 作業の大きさの点の列)
    rings = silhouette_lines(subject)
    for pts in rings:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        shapes.append((math.hypot(max(xs) - min(xs), max(ys) - min(ys)), "silhouette", pts))
    rim = None
    if rings:   # 外形の線を引く所（手本の境目の上に残る部分だけ）。内の境目がこの上をなぞるなら 2 重の線になる
        from skimage.draw import line as draw_line
        rim = np.zeros(edges.shape, bool)
        hh, ww = rim.shape
        for pts in rings:
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                rr, cc = draw_line(int(round(y0)), int(round(x0)), int(round(y1)), int(round(x1)))
                ok = (rr >= 0) & (rr < hh) & (cc >= 0) & (cc < ww)
                rim[rr[ok], cc[ok]] = True
        # 外形は切らずに描くので、外形の線の所は輪全体（手本の境目の有る無しによらない）
        rim = ndimage.binary_dilation(rim, iterations=SILHOUETTE_NEAR)
    least = INNER_LEAST * long_side
    for p in join_lines(trace_lines(edges)):
        Ln = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(p, p[1:]))
        if Ln < least:
            continue
        if rim is not None and sum(bool(rim[int(y), int(x)]) for x, y in p) > SILHOUETTE_SAME * len(p):
            continue   # 外形の線とほとんど同じ所を通る境目は、外形と 2 重の線になるので描かない
        q = approximate_polygon(np.asarray(p), tolerance=SIMPLIFY)
        pts = [(float(x), float(y)) for x, y in q]
        xs, ys = [t[0] for t in pts], [t[1] for t in pts]
        shapes.append((math.hypot(max(xs) - min(xs), max(ys) - min(ys)), "inner", pts))
    # 大きい形から（主役の外形がふつう一番大きい。同じ大きさなら外形を先に）
    shapes.sort(key=lambda t: (-t[0], t[1] != "silhouette"))
    total = sum(sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(p, p[1:])) for _s, _t, p in shapes)

    rng = _rng(7)
    amp = WOBBLE * L0
    piece, overlap = PIECE * L0, PIECE_OVERLAP * L0
    second_n = max(1, math.ceil(SECOND_MOST * len(shapes))) if shapes else 0

    def make(pts, lo, hi, whole=False):
        if amp > 0 and len(pts) >= 3:
            ph = rng.uniform(0, 2 * math.pi)
            n = len(pts)
            pts = [(x + amp * math.sin(ph + 2.0 * math.pi * j / n), y + amp * math.cos(ph * 1.3 + 2.0 * math.pi * j / n))
                   for j, (x, y) in enumerate(pts)]
        on_ = tight_all if whole else tight   # 外形は明暗の境目も含めた手本の境目の上にあればよい
        on = sum(bool(on_[min(eh - 1, max(0, int(y * k))), min(ew - 1, max(0, int(x * k)))]) for x, y in pts)
        if on < ON_EDGE_SHARE * len(pts):
            return None
        if not whole and sum(bool(strong[min(sh_ - 1, max(0, int(y))), min(sw_ - 1, max(0, int(x)))]) for x, y in pts) < STRONG_ON_SHARE * len(pts):   # 揺れとずれの後に、半分より多くが手本の境目から外れた線は描かない
            return None
        one = sh.stroke(TOOL, COLOR, lw, pts, "輪郭", w, h, low=lo, high=hi)
        if sh.length(one) < least / k:   # 端を詰めた 2 本目や、絵の縁で切れた線が短い切れ端になったら描かない
            return None
        return one

    # 1 回目: 大きい形から、1 本目の線で形を取る
    plan_ = []   # (形の番号, 形の大きさ, 線の点の列, 1 本目のストローク)
    got = 0.0
    for si, (_size, kind, p) in enumerate(shapes):
        sil = kind == "silhouette"
        got += sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(p, p[1:]))
        # 間引いた多角形の角を Chaikin で丸めるのは、測った境目の上へ線を戻すため（形の取り方の一部で、線を整える反復ではない）。
        # 外すと線が角張って道のりが延び、窓で描き進めてもラフ画に近づきにくくなった（tests/test_blank_start で、最後のコマと序盤のコマの差の比が上限 0.85 倍を超えて 0.87 倍）
        full = rf.chaikin_open([(x / k, y / k) for x, y in p], 2)
        for part in _split(full, piece, overlap):
            for run in _keep_on_edges(part, near_all if sil else near, k):
                one = make(run, *PRESSURE, whole=sil)
                if one is not None:
                    plan_.append((si, round(_size / k, 1), run, one))
    # 2 回目: 大きい方の形に、少しずらした軽い 2 本目を重ねる（探る線）
    seconds = {}
    for j, (si, _sz, run, _one) in enumerate(plan_):
        if si >= second_n:
            continue
        d = rng.choice((-1, 1)) * SECOND_SHIFT * L0
        two = make(_trim(_shift(run, d), SECOND_TRIM), *SECOND_PRESSURE)
        if two is not None:
            seconds[j] = two
    out, form_size = [], []
    for j, (si, sz, _run, one) in enumerate(plan_):   # 描く順は形ごと（1 本目のすぐ後に 2 本目）
        for s_ in (one, seconds.get(j)):
            if s_ is not None:
                out.append(s_)
                form_size.append(sz)
    total = total or 1.0
    info = {"source": "outline", "drawn": list(dict.fromkeys(s["what"] for s in out)), "unread": {}, "count": len(out),
            "covered": round(min(1.0, got / total), 3), "silhouette": len(rings), "second_passes": len(seconds),
            "form_size": form_size}
    return out, info


# 鉛筆のスケッチとしてのラフ画（2026-12-13 の直し）: ラフ画は鉛筆で描いた 1 枚のスケッチ。線は物の形の境目（輪郭・部位の境・
# 大きいしわ）だけを、軽い線を重ねて探るように描き、目・まつ毛・指のような細かい描き込みはしない。影と明暗は、影の面に薄い斜線と
# ぼかしで軽く色を付ける程度にし、ハイライトは描かずに紙の白を残す（消しゴムは使わない）。外形は光の当たる所でも途切れさせない。
# 2026-12-12 の版は調子の段を背景にも引き、背景の暗い絵（雪女）で余白の 67% が斜線で埋まり、筆圧 1.0 の重ねた斜線が
# ペンで塗りつぶしたように見えた。0.1.292 で斜線と細部を全部外すと、外形だけのスカスカな線（78 本）になった。
# 線の本数は目標にしない（窓の筆は道のりで速さを合わせる）。
ATARI_TOL = 7.0        # 当たりの線の点を間引く大きさ（作業の大きさの画素）。形を大きく取る（私の推測）
ATARI_PRESSURE = (0.12, 0.3)   # 当たりの線は一番薄く（私の推測）


def _atari_lines(subject, k, w, h, lw, tidy=True):
    """薄い当たりの線。主役の外形を大きく落とした輪を、軽い線で描く。tidy でないときは角を丸めない（荒い当たりの線のまま）"""
    out = []
    for pts in silhouette_lines(subject, tol=ATARI_TOL)[:3]:
        full = [(x / k, y / k) for x, y in pts]
        if tidy:
            full = rf.chaikin_open(full, 2)
        for part in _split(full, PIECE * max(w, h) * 1.5, PIECE_OVERLAP * max(w, h)):
            one = sh.stroke(TOOL, COLOR, lw, part, "当たり", w, h, low=ATARI_PRESSURE[0], high=ATARI_PRESSURE[1])
            if len(one["points"]) >= 2:
                out.append(one)
    return out


PRO_SMOOTH_SHARE = 0.005   # Pro のラフ画の形の線から、画素の段だけを落とす幅（絵の長い辺の倍。700 画素で 3.5 画素。私の推測）
SMOOTH_SHARE = 0.012   # 形の線をならす幅（絵の長い辺の倍）。境目の細かい凹凸（袖の縁・髪の毛先のギザギザ）を拾わない（私の推測）
SKETCH_SHIFT = 0.0045  # 探りの線のずれ（絵の長い辺の倍）。重ね描きの幅（私の推測）
SKETCH_PRESSURE = (0.15, 0.4)   # 探りの線の筆圧（形の線より軽い。私の推測）
DETAIL_LONG = 1800     # 細部の境目を読む大きさ（長い辺の画素）。WORK_LONG より細かく、目・指・ひだを拾う（前の 560 では実寸の絵の顔が潰れた。私の推測）
DETAIL_SIGMA = 1.4     # 細部の境目を読む前のぼかし（私の推測）
DETAIL_LEAST = 0.02    # 主役の内の線の長さの下限（絵の長い辺の倍）。髪の 1 本ずつ・質感の短い筋は描かない（私の推測）
FACE_LEAST = 0.006     # 顔の高さ（主役の上の 1/5）の線は、この短さまで描く（目・鼻・口は短い。私の推測）
EDGE_DETAIL_PRESSURE = (0.2, 0.45)   # 筋でない形の境目の線は、筋の線より軽く（私の推測）
DETAIL_PRESSURE = (0.25, 0.55)  # 細部の線の筆圧（鉛筆の軽さ。前の鉛筆画の版は 0.4〜0.8。私の推測）
DETAIL_APART = 0.006   # 形の線からこの近さ（絵の長い辺の倍）の内を通る細部の境目は、同じ線の 2 重になるので描かない（私の推測）
RIDGE_SIGMAS = (1.0, 1.5, 2.5)   # 暗い筋を読む太さ（細部を読む大きさの画素。私の推測）
RIDGE_SHARE = 0.9      # 主役の内の筋の強さのこの分位より強い所を描線とみる（私の推測）
RIDGE_FLOOR = 0.03     # 筋の強さの下限（無地の所の弱い揺れを線にしない。私の推測）
TONE_SIGMA = 1.2       # 調子の段を分ける前のぼかし（作業の大きさの画素）（私の推測）
# 調子の段: (主役の画素の灰色のこの分位より暗い所, 周りよりこの灰色の差だけ暗い所, 斜線の向きのずらし（度）, 間隔（線の太さの倍）,
# 筆圧, 間隔のずらし（間隔の倍）)。どちらかに当たる所を影の面とみる。
# ラフ画の明暗は、鉛筆で軽く色を付ける程度にする（2026-12-13）。影の面にだけ薄い斜線を乗せ、段は 2 つだけ、
# 濃く塗り込まない。ハイライトは描かずに紙の白を残す（消しゴムで作らない）。前の 6 段の版は、暗い所を何重にも重ねて塗り込み、
# 描き込みすぎたラフ画になった。分位だけで決めると、明るい肌の影は拾えず黒い髪だけに乗った
# ラフ画の明暗は鉛筆で軽く色づけする程度（2026-12-13、利用者の指摘）。前は一番暗い所に向きを変えた 2 段目の斜線を重ね（網目）、
# 帯や袖が濃い四角に見えた。1 段だけを軽く置く
TONE_STEPS = ((0.15, 10.0, 0, 2.6, 0.32, 0.0),)   # 筆圧は当たり（0.3）より少しだけ強く、当たりが一番薄いまま
SHADE_REACH = 0.06      # 「周り」の広さ（作業の大きさの長い辺の倍。私の推測）
TONE_UNDER_MOST = 215   # 段の境の灰色の上限。明るい絵で、明るい面まで影とみない（私の推測）
HATCH_WIDTH = 0.75     # 斜線の太さ（形の線の太さの倍）。細い線を詰めて重ねると、網目でなく黒鉛の面の調子に見える（3 画素の線では網目に見えた。私の推測）
SOFT_UNDER = ((0.15, 10.0),)   # 影の面（1 段目と同じ）には、太く軽い線を重ねたぼかしの調子（擦った柔らかい調子）を下に敷く（私の推測）
SOFT_WIDTH = 3.0       # ぼかしの調子の線の太さ（線の太さの倍。私の推測）
SOFT_GAP = 2.0         # ぼかしの調子の線の間隔（線の太さの倍。太さより狭く、面として続く。私の推測）
SOFT_PRESSURE = (0.08, 0.15)   # ぼかしの調子の筆圧（一番軽い。私の推測）
TONE_ANGLE = 60.0      # 斜線の向き（度。右利きの人が引きやすい右上がり）。絵全体でそろえ、線ごとに少しだけ揺らす
TONE_AREA_LEAST = 0.0015   # これより小さい（作業の大きさの面積の倍）調子の塊は描かない（粒の調子を引かない。私の推測）
TONE_INSET = 1         # 斜線を引くのは主役の塊をこの画素（作業の大きさ）だけ削った内（外形の線から斜線をはみ出させない）
HATCH_LEAST = 2.0       # 斜線の 1 本の長さの下限（線の太さの倍）
HATCH_RUNG_MOST = 4     # 1 筆でつなぐ斜線の本数（鉛筆を離さずに往復させる。長くつなぐと段の縁が鋸の歯に見えた。私の推測）
HATCH_RAGGED = 0.6      # 斜線の端を出し入れする幅（間隔の倍。私の推測）
HATCH_JOIN = 2.5        # 隣の斜線の端がこの距離（間隔の倍）の内なら、鉛筆を離さずにつなぐ（私の推測）
BACK_PRESSURE = (0.12, 0.3)   # 背景の物の線の筆圧（主役より軽く、形だけ。私の推測）
BACK_LEAST = 0.06       # 背景の物の線の長さの下限（絵の長い辺の倍）。星・雪の粒・ぼかしの縁を線にしない（私の推測）


def _smooth(pts, win):
    """点の列を、道のりの幅 win の移動平均でならす（端の点は残す）。境目のギザギザを鉛筆の流れる線にする"""
    import numpy as np
    if len(pts) < 4 or win <= 0:
        return [tuple(p[:2]) for p in pts]   # 筆圧の付いた点（x, y, 筆圧）でも、返すのは (x, y)（短い線で落ちた）
    P = np.asarray(sh.densify([tuple(p[:2]) for p in pts], max(1.0, win / 6)), float)
    n = max(1, int(round(6 / 2)))
    if len(P) <= 2 * n + 1:
        return [tuple(p) for p in P]
    ker = np.ones(2 * n + 1) / (2 * n + 1)
    out = P.copy()
    for _ in range(2):
        pad = np.vstack([np.repeat(out[:1], n, 0), out, np.repeat(out[-1:], n, 0)])
        out = np.stack([np.convolve(pad[:, c], ker, mode="valid") for c in (0, 1)], axis=1)
        out[0], out[-1] = P[0], P[-1]
    return [(float(x), float(y)) for x, y in out]


def _restroke(st, pts, what=None, lo=None, hi=None):
    """ストロークの点を pts に置き換えた物（筆圧の山は元の最小と最大で付け直す）"""
    ps = [p[2] for p in st["points"]] or [0.3]
    w_, h_ = 10 ** 6, 10 ** 6
    one = sh.stroke(st["tool"], st["color"], st["width"], pts, what or st["what"], w_, h_,
                    low=min(ps) if lo is None else lo, high=max(ps) if hi is None else hi)
    return one


def _sketch_passes(forms, w, h, rng, tidy=True):
    """形の線をならし、少しずらした軽い探りの線を重ねる（輪郭を 1 本の固い線にしない）。
    tidy でないとき（Pro）は、画素の段だけを落とす狭い幅（PRO_SMOOTH_SHARE）でならし、形は整えない。Pro のラフ画は窓で見せる鉛筆の線で、
    線画は元絵をなぞるので、ラフ画の形を整えるのは時間の無駄になる（線を整えるのは清書の役目）。Pro でない描き方は、ラフ画の絵を模型の描き重ねに
    渡すので前のままならす（ならさないと、線画の模型の絵に線の途切れが出て直しの呼び出しが増えた）"""
    L0 = max(w, h)
    win = SMOOTH_SHARE * L0
    smooth, extra = [], []
    for st in forms:
        # Pro（tidy でない）も、画素の境目をなぞった 1 画素の段だけは落とす（幅 PRO_SMOOTH_SHARE。形は変えない）。ならさずに渡すと、
        # 1.6 画素おきの点が 1 点ごとに平均 10 度、95% で 28 度向きを変え、窓の鉛筆の線がガタガタに見えた（B-400）
        pts = sh.clip_to(_smooth(st["points"], win if tidy else PRO_SMOOTH_SHARE * L0), w, h)
        one = _restroke(st, pts)
        one["points"] = [(x, y, p) for x, y, p in one["points"]]
        smooth.append(one)
        if len(pts) < 3:
            continue
        d = rng.choice((-1, 1)) * SKETCH_SHIFT * L0 * rng.uniform(0.6, 1.2)
        two = _trim(_shift(pts, d), rng.uniform(0.05, 0.2))
        two = sh.clip_to(_loosen_line(two, 0.5 * SKETCH_SHIFT * L0, rng), w, h)
        s2 = sh.stroke(TOOL, COLOR, st["width"], two, "探り", w, h, low=SKETCH_PRESSURE[0], high=SKETCH_PRESSURE[1])
        if len(s2["points"]) >= 2:
            extra.append(s2)
    return smooth, extra


def _loosen_line(pts, amp, rng):
    """線を法線の向きにゆっくり 1 回うねらせる（なぞった線に見えないように）"""
    n = len(pts)
    if n < 3 or amp <= 0:
        return pts
    ph = rng.uniform(0, 2 * math.pi)
    out = []
    for j, (x, y) in enumerate(pts):
        a, b = pts[max(0, j - 1)], pts[min(n - 1, j + 1)]
        L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
        nx, ny = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
        f = amp * math.sin(ph + math.pi * j / (n - 1))
        out.append((x + nx * f, y + ny * f))
    return out


def _detail_reads(base, drawn, subject_full):
    """細部の線と背景の線を起こす元の読み。形の線（drawn）の近くと主役の内外を分けておく。
    返すのは (読む大きさの絵, その倍率, 境目, 主役の内, 顔の高さ, 形の線の近く)"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from skimage import color, feature
    from skimage.draw import line as draw_line
    w, h = base.size
    L0 = max(w, h)
    kd = min(1.0, DETAIL_LONG / L0)
    small = base.convert("RGB").resize((max(8, round(w * kd)), max(8, round(h * kd))), Image.BILINEAR) if kd < 1 else base.convert("RGB")
    lab = color.rgb2lab(np.asarray(small, np.float32) / 255.0)
    edges = np.zeros(lab.shape[:2], bool)
    for c, wgt in ((0, 1.0), (1, 1.6), (2, 1.6)):
        edges |= feature.canny(lab[..., c] * wgt, sigma=DETAIL_SIGMA, low_threshold=EDGE_LOW, high_threshold=EDGE_HIGH,
                               use_quantiles=True)
    eh, ew = edges.shape
    inside = np.ones((eh, ew), bool)
    face = np.zeros((eh, ew), bool)
    if subject_full is not None:
        sub = np.asarray(Image.fromarray(subject_full.astype(np.uint8) * 255).resize((ew, eh), Image.NEAREST)) > 0
        inside = ndimage.binary_dilation(sub, iterations=2)
        ys = np.nonzero(sub.any(axis=1))[0]
        if len(ys):   # 顔の高さ（主役の上の 1/5）。顔の向きと目鼻口の位置の短い線を落とさない
            face[ys[0]:ys[0] + max(1, (ys[-1] - ys[0]) // 5)] = True
    taken = np.zeros((eh, ew), bool)
    for s in drawn:
        pts = s["points"]
        for (x0, y0, _a), (x1, y1, _b) in zip(pts, pts[1:]):
            rr, cc = draw_line(int(round(y0 * kd)), int(round(x0 * kd)), int(round(y1 * kd)), int(round(x1 * kd)))
            ok = (rr >= 0) & (rr < eh) & (cc >= 0) & (cc < ew)
            taken[rr[ok], cc[ok]] = True
    taken = ndimage.binary_dilation(taken, iterations=max(1, round(DETAIL_APART * max(eh, ew))))
    taken &= ~face   # 顔の中は、形の線のすぐ近くの目・口の線も描く（顔の輪郭と前髪の線の近くにあり、描かずに顔が空になった）
    return small, kd, edges, inside, face, taken


def _back_lines(base, reads, lw, tidy=True):
    """背景の物の軽い形の線。主役の外の長い境目を軽く描く。形の線の近くを通る線は描かない"""
    _small, _kd, edges, inside, _face, taken = reads
    return _pencil_lines(base, reads, [(p, BACK_LEAST, BACK_PRESSURE, "背景") for p in join_lines(trace_lines(edges & ~inside & ~taken))], lw, tidy)


def _detail_lines(base, reads, lw, tidy=True):
    """主役の内の線（顔の向き・目鼻口の位置、髪の形、服の形としわ、手と持ち物）。
    何を描いた絵か一目で分かる所まで描き、ハイライト・細かい質感・髪の 1 本ずつ（短い筋）は描かない。形の線の近くを通る線は描かない"""
    import numpy as np
    from scipy import ndimage
    from skimage import filters, morphology
    small, _kd, edges, inside, _face, taken = reads
    eh, ew = edges.shape
    # 絵の中の描線（まつ毛・目・口・髪の流れ・しわ）は細い暗い筋。境目（Canny）で読むと筋の両側の 2 本の線になり、
    # 目や口が輪の塊に見えた。暗い筋の真ん中（Sato の尾根）を 1 本の線として読む
    gray01 = np.asarray(small.convert("L"), np.float32) / 255.0
    ridge = filters.sato(gray01, sigmas=RIDGE_SIGMAS, black_ridges=True)
    sub_r = ridge[inside]
    ridges = np.zeros((eh, ew), bool)
    if sub_r.size:
        ridges = (ridge > max(RIDGE_FLOOR, float(np.quantile(sub_r, RIDGE_SHARE)))) & inside
        ridges = morphology.skeletonize(morphology.remove_small_objects(ridges, max_size=8))
    lines_ = []   # 筋（尾根）を先に描き、そのすぐ近くを通る境目は同じ線の 2 重になるので描かない
    # 主役の内は、描線（顔の目鼻口・髪の形・服のしわ・手）と、形の境目（色の変わる所）。明暗だけの境目（ハイライト・影の境）は
    # 線にしない（物の線が光の所で途切れ、影の形の線が物の線に見えた）。明暗は調子で付ける
    form = shape_only(edges, small, DETAIL_SIGMA)
    for p in join_lines(trace_lines(ridges & ~taken)):
        lines_.append((p, DETAIL_LEAST, DETAIL_PRESSURE, "細部"))
    ridge_near = ndimage.binary_dilation(ridges, iterations=max(1, round(DETAIL_APART * max(eh, ew))))
    for p in join_lines(trace_lines(form & inside & ~taken & ~ridge_near)):
        lines_.append((p, DETAIL_LEAST, EDGE_DETAIL_PRESSURE, "細部"))
    return _pencil_lines(base, reads, lines_, lw, tidy)


def _pencil_lines(base, reads, found, lw, tidy):
    """読んだ線（点の列, 長さの下限, 筆圧, 何の線か）を鉛筆のストロークにする。長い線から並べる"""
    import numpy as np
    from skimage.measure import approximate_polygon
    _small, kd, edges, _inside, face, _taken = reads
    w, h = base.size
    L0 = max(w, h)
    eh, ew = edges.shape
    win = 0.5 * SMOOTH_SHARE * L0
    out = []
    for p, least, press, what in found:
        q = approximate_polygon(np.asarray(p), tolerance=SIMPLIFY)
        pts = [(float(x) / kd, float(y) / kd) for x, y in q]
        Ln = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
        in_face = face[min(eh - 1, int(q[0][1])), min(ew - 1, int(q[0][0]))] if what == "細部" else False
        if Ln < (FACE_LEAST if in_face else least) * L0:
            continue
        if tidy:
            pts = _smooth(rf.chaikin_open(pts, 1), win)
        else:   # Pro は折れ線の角だけを狭い幅で丸める（形は整えない。_sketch_passes の注）
            pts = _smooth(pts, PRO_SMOOTH_SHARE * L0)
        one = sh.stroke(TOOL, COLOR, lw, pts, what, w, h, low=press[0], high=press[1])
        if len(one["points"]) >= 2:
            out.append((Ln, one))
    out.sort(key=lambda t: -t[0])
    return [s for _L, s in out]


def _hatch_runs(mask, k, angle, gap, least, rng=None, phase=0.0):
    """mask（作業の大きさの真偽）の内を通る、angle（度）の向きの平行な線の内の部分（元の大きさの点の 2 点）の並び。
    線は gap（元の大きさの画素）おきに、phase（間隔の倍）だけずらして引く。返すのは線ごとの区間の並び（線の順）"""
    import numpy as np
    mh, mw = mask.shape
    H, W = mh / k, mw / k
    a = math.radians(angle)
    dx, dy = math.cos(a), math.sin(a)
    nx, ny = -dy, dx
    corners = [(0, 0), (W, 0), (0, H), (W, H)]
    cs = [x * nx + y * ny for x, y in corners]
    ts = [x * dx + y * dy for x, y in corners]
    t = np.arange(min(ts), max(ts), max(1.0, 0.7 / k))
    lines = []
    c = min(cs) + gap * (0.5 + phase)
    while c < max(cs):
        xs, ys = c * nx + t * dx, c * ny + t * dy
        ix, iy = (xs * k).astype(int), (ys * k).astype(int)
        ok = (ix >= 0) & (ix < mw) & (iy >= 0) & (iy < mh)
        on = np.zeros(len(t), bool)
        on[ok] = mask[iy[ok], ix[ok]]
        runs = []
        if on.any():
            d = np.diff(np.concatenate([[0], on.astype(np.int8), [0]]))
            for s0, e0 in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]):
                t0, t1 = float(t[s0]), float(t[e0 - 1])
                if rng is not None:   # 端を少し出し入れする（段の境目が定規で切ったような直線に見えないように）
                    t0 += rng.uniform(0, HATCH_RAGGED) * gap
                    t1 -= rng.uniform(0, HATCH_RAGGED) * gap
                if t1 - t0 >= least:
                    runs.append(((c * nx + t0 * dx, c * ny + t0 * dy), (c * nx + t1 * dx, c * ny + t1 * dy)))
        lines.append(runs)
        c += gap
    return lines


def _zigzag(lines, join, most):
    """隣り合う斜線の区間を、鉛筆を離さずに往復する 1 筆（点の列）につなぐ。人が斜線を入れるときと同じ動き"""
    chains, open_ = [], []   # open_: (点の列, 本数, 最後の区間の終わりの点)
    for runs in lines:
        nxt = []
        used = set()
        for pts, n, end in open_:
            best, bd = None, join
            for j, (a, b) in enumerate(runs):
                if j in used:
                    continue
                for s, e in ((a, b), (b, a)):
                    d = math.hypot(s[0] - end[0], s[1] - end[1])
                    if d < bd:
                        best, bd = (j, s, e), d
            if best is None or n >= most:
                chains.append(pts)
                continue
            j, s, e = best
            used.add(j)
            nxt.append((pts + [s, e], n + 1, e))
        for j, (a, b) in enumerate(runs):
            if j not in used:
                nxt.append(([a, b], 1, b))
        open_ = nxt
    chains += [pts for pts, _n, _e in open_]
    return chains


def _tone_lines(base, subject, k, lw, rng):
    """調子（鉛筆の軽い色付け）を、主役の人物と物の影の面にだけ付ける。影の面に形に沿った向きの薄い斜線を乗せ、
    一番暗い所だけ向きを変えてもう 1 回重ねる。影の面には、太く軽い線のぼかしの調子を下に敷く。
    余白（主役の外、腕と胴の間・脚の間の背景）には引かない。主役が読めなければ描かない"""
    import numpy as np
    from scipy import ndimage
    if subject is None:
        return []
    from skimage import color
    small, _ = _work_image(base)
    gray = ndimage.gaussian_filter(np.asarray(small.convert("L"), np.float32), TONE_SIGMA)
    inner = ndimage.binary_erosion(subject, iterations=TONE_INSET) if TONE_INSET else subject
    # 主役の塊は穴を埋めて閉じた形で、腕と胴の間・脚の間の背景も含む。調子は背景の色から離れた画素（人物と物そのもの）にだけ付ける
    figure = background_off(color.rgb2lab(np.asarray(small, np.float32) / 255.0)) > BG_DIFF
    inner &= ndimage.binary_opening(figure, iterations=1)
    if not inner.any():
        return []
    w, h = base.size
    area_least = TONE_AREA_LEAST * gray.size

    figure_gray = gray[inner]
    # 影の面: 周り（同じ物の広い範囲）より暗い所。明るい肌の影も、暗い髪の中の影も拾う。絵全体で暗い物（黒い髪・服）は
    # 一番暗い分位で拾う（周りと同じ暗さでも、軽く色を付ける）
    wsum = ndimage.gaussian_filter(inner.astype(np.float32), SHADE_REACH * max(gray.shape))
    local = ndimage.gaussian_filter(np.where(inner, gray, 0.0), SHADE_REACH * max(gray.shape)) / np.maximum(wsum, 1e-3)

    def level(share, depth):
        dark = min(TONE_UNDER_MOST, float(np.quantile(figure_gray, share)))
        return (gray < dark) | ((gray < local - depth) & (gray < TONE_UNDER_MOST))

    def blobs(shade):
        mask = ndimage.binary_opening(shade & inner, iterations=1)
        lab_, n = ndimage.label(mask)
        if not n:
            return
        sizes = ndimage.sum(mask, lab_, range(1, n + 1))
        for i in np.argsort(-sizes):
            if sizes[i] < area_least:
                break
            part = lab_ == (i + 1)
            ys, xs = np.nonzero(part)
            axis = 0.0
            if len(xs) >= 3:   # 塊の長い向き（画素の散らばりの主軸）
                _ev, evec = np.linalg.eigh(np.cov(np.vstack([xs, ys])))
                axis = math.degrees(math.atan2(evec[1, 1], evec[0, 1]))
            yield part, axis

    out = []
    # 1. ぼかしの調子（太く軽い線を、間を詰めて重ねる。擦った柔らかい面に見せる）
    for soft, depth in SOFT_UNDER:
        for part, axis in blobs(level(soft, depth)):
            angle = TONE_ANGLE + 0.3 * ((axis % 180) - 90) + rng.uniform(-5, 5)
            gap = SOFT_GAP * lw
            for pts in _zigzag(_hatch_runs(part, k, angle, gap, HATCH_LEAST * lw, rng), HATCH_JOIN * gap, HATCH_RUNG_MOST):
                one = sh.stroke(TOOL, COLOR, lw * SOFT_WIDTH, pts, "調子", w, h, low=SOFT_PRESSURE[0], high=SOFT_PRESSURE[1])
                if len(one["points"]) >= 2:
                    out.append(one)
    # 2. 斜線の段（明るい段から。暗い段ほど重ねる）
    for share, depth, turn, spacing, press, phase in TONE_STEPS:
        for part, axis in blobs(level(share, depth)):
            # 形に沿った向き: 塊の長い向きから少し回す。段ごとの向きのずらし（クロスハッチ）はその上に足す
            angle = TONE_ANGLE + 0.3 * ((axis % 180) - 90) + turn + rng.uniform(-5, 5)
            hw = max(1.5, HATCH_WIDTH * lw)
            gap = spacing * hw
            for pts in _zigzag(_hatch_runs(part, k, angle, gap, HATCH_LEAST * lw, rng, phase), HATCH_JOIN * gap, HATCH_RUNG_MOST):
                pts = [(x + rng.uniform(-0.3, 0.3) * hw, y + rng.uniform(-0.3, 0.3) * hw) for x, y in pts]
                one = sh.stroke(TOOL, COLOR, hw, pts, "調子", w, h, low=press * 0.6, high=press)
                if len(one["points"]) >= 2:
                    out.append(one)
    return out


FACE_PROTECT = 0.05    # 顔の線を引かない、ほかの段の長い線の長さの下限（割合、短い辺。私の推測）
FACE_MARK_PRESSURE = (0.35, 0.65)   # 目・眉・鼻・口の鉛筆の線の筆圧（0.25〜0.55 では紙の目に消えて見えなかった。私の推測）
BROW_LIFT = 0.9        # 眉は目の上の端から目の高さのこの倍だけ上（私の推測）
NOSE_DOWN = 0.32       # 鼻は両目の中ほどから、両目の間の距離のこの倍だけ下（アニメ調の手本の 1 枚で 0.31。私の推測）
MOUTH_DOWN = 0.68      # 口は両目の中ほどから、両目の間の距離のこの倍だけ下（手本の 1 枚で 0.69、顎の線は 0.97。1.0 では顎の線に寄って口が顎に乗った。私の推測）
MOUTH_SNAP = 0.15      # 口を寄せる暗い所を探す半径（両目の間の距離の倍。顎の線まで届かない広さ）
MOUTH_WIDE = 0.4       # 口の幅（両目の間の距離の倍。私の推測）


@figure_part("rough_strokes.face_marks")
def face_marks(base, lw):
    """顔の中の目・眉・鼻・口の位置に置く、鉛筆の軽い線。目の位置と形は eye_strokes.find（顔の肌の中の対になる目）で測り、
    眉・鼻・口は両目の位置と間の距離から置く（口は、置く所の近くの一番暗い所へ寄せる）。目が読めない絵では何も置かない。
    顔は全身の絵の中では小さく、境目や筋から線を取ると前髪と顔の輪郭の線に飲まれて、目鼻口が描かれず顔の向きが読めなかった"""
    import numpy as np
    from atelier.person import eye_strokes
    try:
        eyes = eye_strokes.find(base)
    except Exception:   # noqa: BLE001  目が測れなくても、ほかの線は描く
        eyes = None
    if not eyes or len(eyes) != 2:
        return []
    w, h = base.size
    fw = max(1.0, 0.8 * lw)
    out = []

    def put(pts, lo=FACE_MARK_PRESSURE[0], hi=FACE_MARK_PRESSURE[1]):
        one = sh.stroke(TOOL, COLOR, fw, pts, "細部", w, h, low=lo, high=hi)
        if len(one["points"]) >= 2:
            out.append(one)
    for e in eyes:
        put(e["upper"])                                  # 上まぶた
        lower = e["lower"]
        if len(lower) >= 2:
            put(lower[:max(2, int(round(0.6 * len(lower))))], hi=0.4)   # 下まぶたは目尻の側だけ軽く
        ring = eye_strokes.iris_path(e)
        if ring:
            put(ring, hi=0.45)                           # 瞳
        x0, y0, x1, y1 = e["box"]
        by = y0 - BROW_LIFT * e["height"]
        put([(x0 - 0.1 * e["width"], by + 0.25 * e["height"]), ((x0 + x1) / 2, by), (x1 + 0.1 * e["width"], by + 0.15 * e["height"])], hi=0.45)
    (lx, ly), (rx, ry) = [(e["iris"][0], e["iris"][1]) for e in eyes]
    d = max(4.0, math.hypot(rx - lx, ry - ly))
    mx, my = (lx + rx) / 2, (ly + ry) / 2
    ux, uy = -(ry - ly) / d, (rx - lx) / d   # 顔の下向き（両目を結ぶ線に直角）
    nx, ny = mx + ux * NOSE_DOWN * d, my + uy * NOSE_DOWN * d
    put([(nx, ny - 0.08 * d), (nx + 0.04 * d, ny + 0.06 * d)], hi=0.4)
    cx, cy = mx + ux * MOUTH_DOWN * d, my + uy * MOUTH_DOWN * d
    gray = np.asarray(base.convert("L"), np.float32)
    r = max(2, int(MOUTH_SNAP * d))
    X0, X1 = max(0, int(cx - r)), min(w, int(cx + r) + 1)
    Y0, Y1 = max(0, int(cy - r)), min(h, int(cy + r) + 1)
    if X1 > X0 and Y1 > Y0:
        win = gray[Y0:Y1, X0:X1]
        yy, xx = np.unravel_index(int(np.argmin(win)), win.shape)
        if win.min() < np.median(win) - 25:
            cx, cy = X0 + xx, Y0 + yy
    half = MOUTH_WIDE * d / 2
    put([(cx - half * (rx - lx) / d, cy - half * (ry - ly) / d), (cx + ux * 0.05 * d, cy + uy * 0.05 * d),
         (cx + half * (rx - lx) / d, cy + half * (ry - ly) / d)], hi=0.45)
    return out


def _face_lines(base, drawn, lw, *, skip_eyes=False):
    """目と眉の鉛筆の線。清書と同じ顔の線（trace_lines.face_lines）を、元の大きさのまま軽い鉛筆で引く。
    drawn（当たりと大きい形のストローク）の長い線の近くは、その線が受け持つので引かない。
    前は目が読めないと顔に何も置かず、横顔の目と正面の眉が線にならなかった。skip_eyes のときは、目の印（face_marks）が
    受け持つ目の囲みの中を切って、眉と目の外の線だけを引く（白い肌の剣士で目が読めるようになると、目の印だけになって
    本物の眉の形が消え、顔の線の一致が 0.637 から 0.447 に下がった）"""
    from atelier.ai import trace_lines
    from atelier.person import eye_strokes
    w, h = base.size
    try:
        found = trace_lines.face_lines(base, [s["points"] for s in drawn], protect_least=FACE_PROTECT * min(w, h))
        if skip_eyes:
            found, _n = eye_strokes.cut_paths(found, 0, eye_strokes.find(base), base.size)
    except Exception:   # noqa: BLE001  顔の線が測れなくても、ほかの線は描く
        return []
    fw = max(1.0, 0.8 * lw)
    out = []
    for pts in found:
        one = sh.stroke(TOOL, COLOR, fw, [tuple(p[:2]) for p in pts], "細部", w, h, low=FACE_MARK_PRESSURE[0], high=FACE_MARK_PRESSURE[1])
        if len(one["points"]) >= 2:
            out.append(one)
    return out


def pencil_parts(base, figure=True, tidy=True):
    """鉛筆のスケッチを 2 つに分けて作る。1 つ目は構図の線（当たり・大きい形・探り・背景の物）、2 つ目は細部と調子。
    Plus の構図ラフは 1 つ目だけで引けるので、細部を待たずに筆を動かし始められる（B-782）。
    渡すのは ({段: ストロークの並び}, 内訳) を 2 回。線は pencil_plan で一度に作る物と同じ"""
    import numpy as np
    from PIL import Image
    from skimage import color
    w, h = base.size
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    edges, k = outline_edges(base)
    small, _ = _work_image(base)
    lab = color.rgb2lab(np.asarray(small, np.float32) / 255.0)
    subject = subject_mask(lab, edges)
    rng = _rng(11)
    atari = _atari_lines(subject, k, w, h, lw, tidy) if subject is not None else []
    forms, info = outline_plan(base)
    forms, sketch = _sketch_passes(forms, w, h, rng, tidy)
    subject_full = None
    if subject is not None:
        subject_full = np.asarray(Image.fromarray(subject.astype(np.uint8) * 255).resize((w, h), Image.NEAREST)) > 0
    reads = _detail_reads(base, atari + forms, subject_full)
    yield {"当たり": atari, "形": forms, "探り": sketch, "背景": _back_lines(base, reads, lw, tidy)}, info
    details = _detail_lines(base, reads, lw, tidy)
    # 目・眉・鼻・口の印は人物の部品。人物の写らない絵（figure が偽）では探さない（主役の上の方の暗い形を人の目にしない）
    marks = face_marks(base, lw) if figure else []
    details = marks + (_face_lines(base, atari + forms, lw, skip_eyes=bool(marks)) if figure else []) + details
    yield {"細部": details, "調子": _tone_lines(base, subject, k, lw, rng)}, info


def pencil_plan(base, figure=True, tidy=True):
    """模型の絵から、鉛筆のスケッチのストロークを、人の描く順（当たり・大きい形・探りの重ね線・細部・背景の物・調子）で返す。
    tidy でないとき（Pro）は、当たり・形・細部の線をならさない（_sketch_passes の注）。
    返すのは (ストローク, 内訳)。内訳は outline_plan の内訳に、段ごとの本数（stages）を足した物"""
    lines, info = {}, {}
    for part, info in pencil_parts(base, figure, tidy):
        lines.update(part)
    order = ("当たり", "形", "探り", "細部", "背景", "調子")
    out = [s for name in order for s in lines[name]]
    info = dict(info)
    info.update({"source": "pencil", "count": len(out), "drawn": list(dict.fromkeys(s["what"] for s in out)),
                 "stages": {name: len(lines[name]) for name in order}})
    return out, info
