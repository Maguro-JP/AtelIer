"""ラフ画を、鉛筆のストロークの並びとして作る。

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
服の塊が取れなかった所だけ、人形の形（頭の楕円、胸の卵形、手足の筒）で代わりに描き、その訳を残す。

体の点が読めないとき（kind="mass"。物・動物・風景の頼みもここ）は、人物の骨組みを当て推量で描かず、主役の外形・その中の
大きな色の塊・背景の線と構図の線（中心の軸、足元の線）だけを描く。

人物の線は主役の枠から頭の高さの 0.3 倍より外へ出さない（背景の線は除く）。乱数は種を固定し、同じ土台からは同じ線になる。

phase_tools.rough_from は消さない。模型の入力（アタリの下描きの描き重ね）と検品が測る絵として、内側で今のまま使う。
ここで作るのは、ラフ画のレイヤーに置いて見せる絵と保存する工程の絵だけ。
"""
from __future__ import annotations

import math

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
FIGURE_EPS = 0.15       # 人物全体の外形で落とす凹凸（私の推測）
LONGEST = 1.6           # 外形の 1 本の長さの目安（頭の高さの倍。私の推測）
LEG_EPS = 0.08          # 脚の縁の線で落とす凹凸（頭の高さの倍。膝の曲がりは残し、縁の波は落とす。担当の推測）
OUTSIDE_MOST = 0.3      # 線は主役の枠から頭の高さのこの倍より外へ出さない
NEAR_FIGURE = 0.12      # 外形の線は、人物の形から頭の高さのこの倍より離れて背景を渡らない（私の推測）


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


def _limb_tube(add, frame, s, a, b, ra, rb, name):
    if a is None or b is None:
        return
    H = frame["head_h"]
    for ln in _side_lines(a, b, ra * H, rb * H, 0.1):
        add(ln, f"{s}{name}")


def _block_lines(mask, f, eps, longest):
    """塊の外形の線。主線で切れた欠片（袖など）は、欠片ごとに外形を描く"""
    from atelier.ai import rough_blocks as rb
    out = []
    parts = rb.components(mask)
    for m, n in parts:
        if n >= 0.1 * parts[0][1]:
            out += sh.outline(m, f, eps, longest)
    return out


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


HAND_SINK = 0.85   # 手の楕円を手首へ寄せるとき、楕円の縁が手首のこの割合の所に来るよう少し重ねる（離れて浮かない。私の推測）


def hand_on_wrist(box, wrist, elbow=None):
    """手の楕円（中心, 横の半径, 縦の半径）。手の枠の大きさのまま、楕円の縁が手首に掛かる所へ寄せる（前腕の筒の先に付ける）。
    手の枠の真ん中が手首から離れていると、手が袖の先から浮いて見えた（本物の土台で、前腕の先から頭の高さの 0.13〜0.28 倍）。
    向きは手首から手の枠の真ん中へ。重なっていて向きが決まらなければ、肘から手首の向き。手首が無ければ枠のまま"""
    c = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    rx, ry = max(1.0, (box[2] - box[0]) / 2), max(1.0, (box[3] - box[1]) / 2)
    if wrist is None:
        return c, rx, ry
    dx, dy = c[0] - wrist[0], c[1] - wrist[1]
    n = math.hypot(dx, dy)
    if n < 1.0 and elbow is not None:
        dx, dy = wrist[0] - elbow[0], wrist[1] - elbow[1]
        n = math.hypot(dx, dy)
    if n < 1e-6:
        return c, rx, ry
    ux, uy = dx / n, dy / n
    reach = 1.0 / math.sqrt((ux / rx) ** 2 + (uy / ry) ** 2)   # 中心から、その向きの楕円の縁までの距離
    return (wrist[0] + ux * reach * HAND_SINK, wrist[1] + uy * reach * HAND_SINK), rx, ry


def plan(base, frame, labels=None):
    """土台と目印（body_frame.measure）から、ラフ画の鉛筆のストロークを描く順に返す。返すのは (ストローク, 内訳)。
    内訳: {"source": 塊を読んだ道（parts|color）, "drawn": [描いた線の what], "unread": {物: 描かなかった訳}, "count"}"""
    if frame.get("kind") != "figure":
        return _mass_plan(base, frame)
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
        out.append(sh.stroke(TOOL, COLOR, lw, pts, what, w, h, low=low, high=high))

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
    # 1. 人物全体の外形（一番大きな塊）を、軽い長い線で。脚の筒を描く所より下は描かない（脚は筒だけにする。外形を脚に沿わせると、
    # 脚の筒に波打つ細い線が重なった）。単純にした線が人物から離れて背景を渡る所（頭と上げた手の間のくぼみ）は、人物に沿わせる
    rings, outline_vertices = rf.coarse_outline(info["figure"], f, FIGURE_EPS * H, NEAR_FIGURE * H, H)
    cut = min((start[s] for s in legs), default=None)
    k_ = 0
    for pts in rings:
        for run in (rf.above(pts, cut) if cut is not None else [pts]):
            add(_loosen(run, LOOSE * H, _rng(50 + k_)), "外形", low=0.2, high=0.5)
            k_ += 1
    # 2. 大きな部品の塊。脚は軸から縁を探した筒にし、広さを見積もって同じ並びに入れる
    for s, (outer, inner) in legs.items():
        ln = math.hypot(outer[-1][0] - outer[0][0], outer[-1][1] - outer[0][1])
        items.append((ln * 0.4 * H, "leg", (s, outer, inner)))
    items = _by_area(items, f)
    loose = {"髪", "上着", "ワンピース"}
    for _area, kind, it in items:
        if kind == "block" and it["what"] == "顔":
            continue   # 顔は色の塊（前髪と目で欠けた小さな形になる）ではなく、下の顔の形の楕円で描く
        if kind == "leg":   # 脚は筒の 2 本の線だけ。縁の細かい波は落とす（土台の縁を探した点をそのまま結ぶと、波打つ細い線になった）
            s, outer, inner = it
            add(sh.rdp(outer, LEG_EPS * H), f"{s}脚", smooth=True)
            add(sh.rdp(inner, LEG_EPS * H), f"{s}脚", smooth=True)
            continue
        shaped = _forms(it, f, frame, others={b["what"]: b["mask"] for b in blocks})
        lines = [(wh, _loosen(pts, LOOSE * H, _rng(100 + len(out) + j))) for j, (wh, pts) in enumerate(shaped)]
        if it["what"] == "髪":   # 髪の弧の端の鉤（顔の前で止める所で内側へ曲がり込む）は、揺らした後の線で切り落とす
            lines = [(wh, rf.unhook(pts, H)) for wh, pts in lines]
        for wh, pts in lines:
            add(pts, wh)
        if it["what"] in loose:   # 主な塊は、少しずらしてもう一度ゆるく重ねる
            g_ = _rng(len(out))
            d = H * 0.025
            for wh, pts in lines:
                add(_offset(pts, g_.uniform(-d, d), g_.uniform(-d, d)), wh, low=0.2, high=0.6)
    # 服の塊が取れなかった所だけ、人形の形で代わりに描く
    if "髪" not in names and "帽子" not in names:
        rx, ry = (x1 - x0) / 2, (chin - top) / 2
        add(sh.ellipse(hcx, hcy, rx, ry, turns=1.08, wobble=0.03, rng=_rng(1)), "頭")
    if not names & {"上着", "ワンピース"}:
        sh_half = math.hypot(shs["左"][0] - shs["右"][0], shs["左"][1] - shs["右"][1]) / 2
        torso = max(H * 0.5, hip_mid[1] - chest_mid[1])
        add(_egg(chest_mid[0], neck[1], chest_mid[1] + torso * 0.62, sh_half * 0.9), "胸")
        for s in ("右", "左"):
            _limb_tube(add, frame, s, shs[s], frame["elbows"].get(s), 0.15, 0.12, "上腕")
        unread["上着の塊"] = "胴の服の塊が読めないので、胸の卵形と上腕の筒で代わりに描きました"
    coat = [b["mask"] for b in blocks if b["what"] in ("上着", "ワンピース")]
    for s in ("右", "左"):   # 上着の塊が無いときの前腕（上着があれば、袖の形 rough_forms.sleeve が肘から手首までの前腕の筒を描く）
        e, wr = frame["elbows"].get(s), frame["wrists"].get(s)
        if e is None or wr is None or coat:
            continue
        _limb_tube(add, frame, s, e, wr, 0.12, 0.09, "前腕")
    for s in ("右", "左"):
        if s not in legs:
            _limb_tube(add, frame, s, hps[s], frame["knees"].get(s), 0.24, 0.16, "太もも")
            _limb_tube(add, frame, s, frame["knees"].get(s), frame["ankles"].get(s), 0.15, 0.09, "すね")
            if frame["knees"].get(s) is not None:
                unread[f"{s}脚の縁"] = "脚の縁を探せないので、筒で代わりに描きました"
    # 顔の形（頬から顎の卵形）。顔の中（目・口）は描かない
    hw_ = frame["head_w"]
    face_top, face_bot = frame["eye_y"] - 0.3 * H, chin
    add(_egg(frame["nose_x"] * 0.5 + hcx * 0.5, face_top, face_bot, hw_ * 0.36, narrow_low=0.55), "顔の形")
    # 3. 背景の一番大きな線
    bg, why = rb.background_lines(base, rb.full_mask(info["figure"], (w, h), f))
    for what, pts in bg:
        add(pts, what, keep_in=False, low=0.25, high=0.6)
    if why:
        unread["背景"] = why
    # 4. 小さい物: 手の塊（指を分けない楕円）、目の高さの短い線、手の指の向き
    hand_at = {}
    for s in ("右", "左"):
        b = frame["hands"].get(s)
        if b is not None:
            c, rx, ry = hand_on_wrist(b, frame["wrists"].get(s), frame["elbows"].get(s))
            hand_at[s] = c
            add(sh.ellipse(c[0], c[1], rx, ry, turns=1.05, wobble=0.04, rng=_rng(7 if s == "右" else 8)), f"{s}手")
    hw = frame["head_w"]
    add([(frame["nose_x"] - hw * 0.28, frame["eye_y"]), (frame["nose_x"] + hw * 0.28, frame["eye_y"])], "目の位置", low=0.2, high=0.45)
    for s in ("右", "左"):
        b, wr = frame["hands"].get(s), frame["wrists"].get(s)
        if b is None or wr is None:
            continue
        c = hand_at[s]
        dx, dy = c[0] - wr[0], c[1] - wr[1]
        n = math.hypot(dx, dy) or 1.0
        reach = max(0.35 * H, n * 1.6)
        add([wr, (wr[0] + dx / n * reach, wr[1] + dy / n * reach)], f"{s}手の向き", low=0.25, high=0.55)
    out[:] = [st_ for st_ in out if sh.length(st_) >= SHORT_MOST * H]
    drawn = []
    for st_ in out:
        if st_["what"] not in drawn:
            drawn.append(st_["what"])
    return out, {"source": info["source"], "drawn": drawn, "unread": unread, "count": len(out), "outline_vertices": outline_vertices}


def strokes(base, frame, labels=None) -> list:
    """土台と目印から、ラフ画の鉛筆のストロークを描く順に返す（内訳は plan）"""
    return plan(base, frame, labels=labels)[0]


SOLID = 0.8   # 凸包で描いてよい塊の詰まり具合（広さ / 凸包の広さ。私の推測）


def _mass_forms(mask, f, U):
    """名前の分からない色の塊を、大づかみの形にする。細い所で切り分けた欠片ごとに、凸包のうち塊に沿う辺だけを弧で描く
    （外形をなぞると、うねった輪やこぶになった。凸包をそのまま輪にすると、顔の前や両脚の間を渡る直線が出た）"""
    from atelier.ai import rough_blocks as rb
    r = max(1, int(round(0.12 * U / f)))
    parts = rb.components(rb.opened(mask, r)) if rf.solidity(mask, f) < SOLID else [(mask, int(mask.sum()))]
    out = []
    for c, n in parts:
        if n < 0.1 * parts[0][1]:
            continue
        out += rf.hull_arcs(c, f, NEAR_FIGURE * U * 0.5)
    return out


def _mass_plan(base, frame):
    """体の点が無いときのラフ画: 主役の外形（1 回）、その中の大きな色の塊、背景の線、構図の線（中心の軸、足元の線）"""
    import numpy as np
    from atelier.ai import rough_blocks as rb
    w, h = base.size
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    out = []
    subject = frame.get("subject")
    if subject is not None:   # 主役の形は、主線で切れた靴などの大きな欠片も合わせる（主役の一番大きな塊だけでは、靴が外形の外に出た）
        subject = np.array(subject, bool)
        for m_ in frame.get("masses") or []:
            subject |= np.asarray(m_, bool)
    blocks, info = rb.mass_blocks(base, subject=subject)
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
    for j, (comp, _n) in enumerate(rb.components(fig)):   # 主役の塊（主線で切れた靴や手の欠片も、欠片ごとに）
        lines = rf.inside_outline(comp, f, (FIGURE_EPS if j == 0 else OUTLINE_EPS) * U, NEAR_FIGURE * U) if j == 0 \
            else [rf.hull_loop(comp, f)]
        for k, pts in enumerate(lines):
            add(_loosen(pts, LOOSE * U, _rng(50 + 10 * j + k)), "主役の塊")
    for j, b in enumerate(blocks):
        for k, pts in enumerate(_mass_forms(b["mask"], f, U)):
            add(_loosen(pts, LOOSE * U, _rng(200 + 10 * j + k)), "大きな色の塊")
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
    return out, {"source": info["source"], "drawn": drawn, "unread": unread, "count": len(out)}


def mass_strokes(base, frame) -> list:
    return _mass_plan(base, frame)[0]
