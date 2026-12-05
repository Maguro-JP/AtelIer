"""アタリを、色鉛筆のストロークの並び（骨組みの線とパースの線）として作る。

前のアタリは、土台の部位の輪郭を部位ごとの色で塗った絵（atari_guides.derived_atari の絵）で、人物のまわりを色の点々の輪が
囲むだけだった。中心線も 14 画素おきの破線だった。アタリは形と位置の骨組みを測って引く線と、パースの線
（docs/knowledge/tech/rough-and-atari.md）。1 色の水色の色鉛筆で、どれもつながった線として並べる。部位の輪郭も服も描かない。

人物の骨組み（body_frame.measure の kind="figure"。土台の体の 17 点から作った物）があるときは、
頭身の区切り → 頭の丸と十字 → 中心線 → 肩と腰の線 → 腕と脚の軸 → 関節の丸 → 手と足 → パースの線、の順。
腕・脚は点のそろった側だけを描き、そろわない側は引かずに訳を残す。
骨組みが無いとき（kind="mass"。物・動物・風景の頼みも）は、主役の塊を囲む箱・箱の上下の縁の中心の印・パースの線だけを描く。

パースの線（decisions 486 と F97 の取りまとめの決まり）:
- 目の高さと地面は水平に引く。目の高さは地平線（phase_tools.horizon）が読めればその高さ。読めなければ、人物は首の付け根の
  少し下、骨組みが無いときは主役の箱の上寄りに置き、仮に置いた物として assumed に残す（顔の目の行に置くと、頭の十字・横と
  重なり、頭の丸の真ん中を横切った）。地面は足の裏の高さ。測れなければ引かずに訳を残す
- 消失点へ向かう線は、背景の斜めの直線 2 本から消失点を測れたときだけ、測った 2 本を引く。測れないときは引かない。
  前は足元に二点透視の床の菱形を仮に引いたが、正面の部屋（一点透視）の絵でも 45 度に回した床になり、絵と合わなかった
"""
from __future__ import annotations

import math

from atelier.ai import stroke_shapes as sh

TOOL = "color_pencil"
COLOR = (40, 120, 210)   # 水色の色鉛筆（non-photo blue の仲間）。白い紙の上で鉛筆の線と同じくらい読める濃さにした（値は私の推測、
                         # 水色を使う理由は知識の文書の出典）。レイヤーを薄くして見せるのは窓の側の役目なので、線そのものは薄くしない
WIDTH_SHARE = 0.004      # 太さは鉛筆のラフと同じく絵の短い辺の 0.4%（私の推測）
MIN_WIDTH = 3.0          # 小さな絵でも、粒のある色鉛筆の線が紙の白に負けない太さ（鉛筆のラフと同じ。私の推測）
JOINT_HEADS = 0.08       # 関節の丸の半径は頭の高さの 0.08 倍（私の推測）
SHORT_LINE = 0.2         # 肩・腰の線が頭の幅のこの割合より短いときは、線を引かず関節の丸だけ（私の推測）


EYE_BELOW_NECK = 0.3    # 地平線を測れないときの目の高さ: 首の付け根から頭の高さの 0.3 倍下（人の目の高さで見た絵の見当、
                        # CLIP STUDIO TIPS 4451 の「首の付け根より少し下」。0.3 は私の推測。あおりや俯瞰では当たらない）
MASS_EYE_SHARE = 0.2    # 体の点が無いときの目の高さの仮の置き場: 主役の箱の上から高さの 0.2 倍（私の推測。仮に置いた物として残す）
AXIS_TICK = 0.25        # 体の点が無いときの中心の印の長さ（主役の高さの 1/6 を頭の高さの代わりにした倍。私の推測）


def _row_line(w, row):
    return [(0.0, float(row)), (w - 1.0, float(row))]


def perspective(base, frame, persp=None):
    """パースの線の測り。atari_guides.measure_perspective の結果（地平線、背景の斜めの直線から測った消失点）に、
    目印の目の高さと足の裏を足す。返す辞書の drawn は、ここで決めた線（目の高さ・地面・消失点）の名前"""
    from atelier.ai import atari_guides as ag
    if persp is None:
        sb = frame.get("subject_box")
        info = {"elements": frame.get("elements") or {}, "subject": None if sb is None else [int(round(v)) for v in sb]}
        try:
            persp = ag.measure_perspective(base, info)
        except Exception as e:   # noqa: BLE001  測れなくてもアタリの骨組みは描く。訳は残す
            persp = {"drawn": [], "unread": {"all": f"パースを測れませんでした（{type(e).__name__}: {e}）"}}
    persp = {**persp, "drawn": list(persp.get("drawn") or []), "unread": dict(persp.get("unread") or {})}
    persp.setdefault("assumed", [])
    horizon = persp.get("eye_level", {}).get("source") == "horizon" and "eye_level" in persp["drawn"]
    if frame.get("kind") == "figure":
        if not horizon:
            # 目の高さは顔の目の行ではない（顔の十字・横と重ね、頭の丸の真ん中を横切った）。首の付け根の少し下に置く
            row = frame["neck"][1] + EYE_BELOW_NECK * frame["head_h"]
            persp["eye_level"] = {"source": "neck", "row": int(round(row)), "tilt": 0.0}
            persp["assumed"].append("目の高さ（背景に地平線が無いので、人の目の高さで見た絵とみて首の付け根の少し下に置きました）")
            persp["unread"].pop("eye_level", None)
            if "eye_level" not in persp["drawn"]:
                persp["drawn"].append("eye_level")
        if frame.get("feet_y") is not None:   # 地面は足の裏（目印が主役の形で測った行）
            persp["ground"] = {"source": "sole", "row": int(round(frame["feet_y"])), "tilt": 0.0}
            persp["unread"].pop("ground", None)
            if "ground" not in persp["drawn"]:
                persp["drawn"].append("ground")
    elif not horizon and frame.get("subject_box") is not None:
        bx0, by0, bx1, by1 = frame["subject_box"]
        persp["eye_level"] = {"source": "subject", "row": int(round(by0 + MASS_EYE_SHARE * (by1 - by0))), "tilt": 0.0}
        persp["assumed"].append("目の高さ（体の点も地平線も無いので、主役の箱の上寄りに仮に置きました）")
        persp["unread"].pop("eye_level", None)
        if "eye_level" not in persp["drawn"]:
            persp["drawn"].append("eye_level")
    return persp


def strokes(base, frame, persp=None):
    """土台と目印から、アタリの色鉛筆のストロークを描く順に返す。返すのは (ストローク, 内訳)。
    内訳: {"drawn": [描いた線の what], "unread": {線: 引かなかった訳}, "assumed": [仮に置いた物], "count", "perspective"}。
    perspective の drawn は実際に引いたパースの線だけにする（記録と絵を食い違わせない）"""
    w, h = base.size
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    out, unread = [], {}

    def add(pts, what):
        out.append(sh.stroke(TOOL, COLOR, lw, pts, what, w, h, low=0.75, high=1.0))   # 色鉛筆の線は、測って引く線なので強めに（私の推測）

    persp = perspective(base, frame, persp)
    assumed = list(persp.get("assumed") or [])
    if frame.get("kind") == "figure":
        _figure(frame, add, unread, w, h, lw)
    else:
        missing = [u for u in (frame.get("unread") or []) if u.startswith("体の点")]
        unread["人物の骨組み"] = (missing[0] if missing else "体の点が読めません") + "。骨組みを描かず、主役の箱と中心の印だけにしました"
        sbox = frame.get("subject_box")
        if sbox is not None:
            bx0, by0, bx1, by1 = sbox
            for a, b in (((bx0, by0), (bx1, by0)), ((bx1, by0), (bx1, by1)), ((bx1, by1), (bx0, by1)), ((bx0, by1), (bx0, by0))):
                add([a, b], "主役の箱")
            cx, t = (bx0 + bx1) / 2, AXIS_TICK * (by1 - by0) / 6
            # 中心は箱の上と下の縁に短い印だけ（主役を頭から足まで縦に割る線にしない）
            add([(cx, by0 - t), (cx, by0 + t)], "中心の印")
            add([(cx, by1 - t), (cx, min(h - 1.0, by1 + t))], "中心の印")
        else:
            unread["主役の箱"] = "主役の形を背景と分けられません"
    # パースの線
    drawn_p = []
    eye = persp.get("eye_level") if "eye_level" in persp["drawn"] else None
    ground = persp.get("ground") if "ground" in persp["drawn"] else None
    if ground is not None:
        add(_row_line(w, ground["row"]), "地面")
        drawn_p.append("ground")
    else:
        unread["地面"] = persp["unread"].get("ground", "足元を測れません")
    if eye is not None:
        add(_row_line(w, eye["row"]), "目の高さ")
        drawn_p.append("eye_level")
    else:
        unread["目の高さ"] = persp["unread"].get("eye_level", "目の高さを測れません")
    segs = (persp.get("vanish") or {}).get("segments") or [] if "vanish" in persp["drawn"] else []
    if segs:
        for sg in segs:   # 背景の斜めの直線から測った消失点へ向かう線だけ。測れないときは想像で引かない（decisions 486）
            add([(sg[0], sg[1]), (sg[2], sg[3])], "消失点への線")
        drawn_p.append("vanish")
    else:
        unread["消失点への線"] = persp["unread"].get("vanish", "背景に測れる斜めの直線が無いので、消失点を置けません")
        persp["unread"].setdefault("vanish", unread["消失点への線"])
    persp["drawn"] = drawn_p
    persp["assumed"] = assumed
    drawn = []
    for s in out:
        if s["what"] not in drawn:
            drawn.append(s["what"])
    return out, {"drawn": drawn, "unread": unread, "assumed": assumed, "count": len(out), "perspective": persp}


def _figure(frame, add, unread, w, h, lw):
    """人物の骨組みの線（体の 17 点から作った目印だけを使う）"""
    H, W = frame["head_h"], frame["head_w"]
    x0, top, x1, chin = frame["head_box"]
    hcx = (x0 + x1) / 2
    bottom = frame["bottom"]
    sx0 = frame["subject_box"][0]
    # 1. 頭身の区切り: 人物の左の外に縦の目安線と、頭の高さおきの横の区切り
    rx = max(lw * 3, sx0 - W * 0.35)
    add([(rx, top), (rx, min(h - 1.0, bottom))], "頭身の区切り")
    end = min(h - 1.0, bottom)
    k = 0
    while top + k * H <= end + 0.05 * H:   # 区切りは足の裏（地面）より下へ出さない
        y = min(top + k * H, end)
        add([(rx - W * 0.15, y), (rx + W * 0.15, y)], "頭身の区切り")
        k += 1
    # 2. 頭の丸と十字
    add(sh.ellipse(hcx, (top + chin) / 2, (x1 - x0) / 2, (chin - top) / 2, turns=1.0, n=56), "頭の丸")
    nx = frame["nose_x"]
    add([(nx, top), (nx, chin)], "十字・縦")
    add([(x0, frame["eye_y"]), (x1, frame["eye_y"])], "十字・横")
    # 3. 中心線: 首の付け根から股まで、背骨に沿って
    shs, hps = frame["shoulders"], frame["hips"]
    chest = ((shs["右"][0] + shs["左"][0]) / 2, (shs["右"][1] + shs["左"][1]) / 2)
    hip = ((hps["右"][0] + hps["左"][0]) / 2, (hps["右"][1] + hps["左"][1]) / 2)
    add(sh.spline([frame["neck"], ((chest[0] + hip[0]) / 2, (chest[1] + hip[1]) / 2), hip, frame["crotch"]]), "中心線")
    # 4. 肩の線と腰の線（短いときは関節の丸だけ）
    for name, pair in (("肩の線", shs), ("腰の線", hps)):
        a, b = pair["右"], pair["左"]
        if math.hypot(b[0] - a[0], b[1] - a[1]) >= SHORT_LINE * W:
            add([a, b], name)
        else:
            unread[name] = "横向きで線が短いので、関節の丸だけにしました"
    # 5. 腕と脚の軸（関節で折れた 1 本ずつ。点のそろった所まで）
    E, WR, K, A = frame["elbows"], frame["wrists"], frame["knees"], frame["ankles"]
    for s in ("右", "左"):
        if E.get(s) is None:
            unread[f"{s}腕の軸"] = "肘の点が読めません"
            continue
        add([shs[s], E[s]] + ([WR[s]] if WR.get(s) is not None else []), f"{s}腕の軸")
        if WR.get(s) is None:
            unread[f"{s}前腕の軸"] = "手首の点が読めません"
    for s in ("右", "左"):
        if K.get(s) is None:
            unread[f"{s}脚の軸"] = "膝の点が読めません"
            continue
        add([hps[s], K[s]] + ([A[s]] if A.get(s) is not None else []), f"{s}脚の軸")
        if A.get(s) is None:
            unread[f"{s}すねの軸"] = "足首の点が読めません"
    # 6. 関節の丸
    r = max(lw * 2, H * JOINT_HEADS)
    for joint, store in (("肩", shs), ("肘", E), ("手首", WR), ("腰", hps), ("膝", K), ("足首", A)):
        for s in ("右", "左"):
            c = store.get(s)
            if c is not None:
                add(sh.ellipse(c[0], c[1], r, r, turns=1.0, n=24), f"{s}{joint}の丸")
    # 7. 手は楕円、足は台形
    for s in ("右", "左"):
        b = frame["hands"].get(s)
        if b is not None:
            add(sh.ellipse((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, (b[2] - b[0]) / 2, (b[3] - b[1]) / 2, turns=1.0, n=32), f"{s}手")
    for s in ("右", "左"):
        b = frame["feet"].get(s)
        if b is not None:
            fw = b[2] - b[0]
            cx = (b[0] + b[2]) / 2
            quad = [(cx - fw * 0.3, b[1]), (cx + fw * 0.3, b[1]), (cx + fw * 0.5, b[3]), (cx - fw * 0.5, b[3])]
            add(quad + [quad[0]], f"{s}足")
