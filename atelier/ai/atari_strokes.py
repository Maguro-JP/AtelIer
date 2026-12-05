"""アタリを、色鉛筆のストロークの並び（骨組みの線とパースの線）として作る。

前のアタリは、土台の部位の輪郭を部位ごとの色で塗った絵（atari_guides.derived_atari の絵）で、人物のまわりを色の点々の輪が
囲むだけだった。中心線も 14 画素おきの破線だった。アタリは形と位置の骨組みを測って引く線と、パースの線
（docs/knowledge/tech/rough-and-atari.md）。1 色の水色の色鉛筆で、どれもつながった線として並べる。部位の輪郭も服も描かない。

人物の骨組み（body_frame.measure の kind="figure"。土台の体の 17 点から作った物）があるときは、
頭身の区切り → 頭の丸と十字 → 中心線 → 肩と腰の線 → 腕と脚の軸 → 関節の丸 → 手と足 → パースの線、の順。
腕・脚は点のそろった側だけを描き、そろわない側は引かずに訳を残す。
骨組みが無いとき（kind="mass"。物・動物・風景の頼みも）は、主役の塊を囲む箱・中心の軸・パースの線だけを描く。

パースの線（decisions 486 と F97 の取りまとめの決まり）:
- 目の高さと地面は水平に引く。目の高さは地平線（phase_tools.horizon）が読めればその高さ、読めなければ体の点の目の高さ。
  地面は足の裏の高さ。測れなければ引かずに訳を残す
- 消失点へ向かう線は、背景の斜めの直線 2 本から消失点を測れたときは、測った 2 本を引く。測れないときは人物の上を横切る
  大きな線を引かず、地面の範囲（足元の周り）だけに短く、足元を囲む床の箱の辺として引き、仮に置いた物として assumed に残す
"""
from __future__ import annotations

import math

from atelier.ai import stroke_shapes as sh

TOOL = "color_pencil"
COLOR = (90, 170, 230)   # 水色（non-photo blue）。値は私の推測、水色を使う理由は知識の文書の出典
WIDTH_SHARE = 0.003      # 太さは絵の短い辺の 0.3%（私の推測）
JOINT_HEADS = 0.08       # 関節の丸の半径は頭の高さの 0.08 倍（私の推測）
SHORT_LINE = 0.2         # 肩・腰の線が頭の幅のこの割合より短いときは、線を引かず関節の丸だけ（私の推測）
VANISH_SPREAD = 1.2      # 消失点を測れないとき、足元の真ん中から画面の幅の何倍外の左右に仮に置くか（間は画面の幅より広い。私の推測）
FLOOR_REACH = 0.5        # 仮の消失点へ向かう床の線の長さ（足元の幅に対する割合。私の推測）


def _row_line(w, row):
    return [(0.0, float(row)), (w - 1.0, float(row))]


def _toward(p, q, length):
    """p から q へ向かって length だけ伸ばした線"""
    dx, dy = q[0] - p[0], q[1] - p[1]
    n = math.hypot(dx, dy) or 1.0
    return [p, (p[0] + dx / n * length, p[1] + dy / n * length)]


def perspective(base, frame, persp=None):
    """パースの線の測り。atari_guides.measure_perspective の結果に、体の点の目の高さを足す（地平線も顔の部位も無いとき）"""
    from atelier.ai import atari_guides as ag
    if persp is None:
        sb = frame.get("subject_box")
        info = {"elements": frame.get("elements") or {}, "subject": None if sb is None else [int(round(v)) for v in sb]}
        try:
            persp = ag.measure_perspective(base, info)
        except Exception as e:   # noqa: BLE001  測れなくてもアタリの骨組みは描く。訳は残す
            persp = {"drawn": [], "unread": {"all": f"パースを測れませんでした（{type(e).__name__}: {e}）"}}
    persp = {**persp, "drawn": list(persp.get("drawn") or []), "unread": dict(persp.get("unread") or {})}
    if frame.get("kind") == "figure" and persp.get("eye_level", {}).get("source") != "horizon":
        persp["eye_level"] = {"source": "points", "row": int(round(frame["eye_y"])), "tilt": 0.0}
        if "eye_level" not in persp["drawn"]:
            persp["drawn"].append("eye_level")
        persp["unread"].pop("eye_level", None)
    return persp


def strokes(base, frame, persp=None):
    """土台と目印から、アタリの色鉛筆のストロークを描く順に返す。返すのは (ストローク, 内訳)。
    内訳: {"drawn": [描いた線の what], "unread": {線: 引かなかった訳}, "assumed": [仮に置いた物], "count", "perspective"}"""
    w, h = base.size
    lw = max(1.5, min(w, h) * WIDTH_SHARE)
    out, unread, assumed = [], {}, []

    def add(pts, what):
        out.append(sh.stroke(TOOL, COLOR, lw, pts, what, w, h, low=0.6, high=0.9))   # 色鉛筆の線は鉛筆のラフより見分けやすく濃く（私の推測）

    persp = perspective(base, frame, persp)
    if frame.get("kind") == "figure":
        _figure(frame, add, unread, w, h, lw)
        H = frame["head_h"]
    else:
        unread["人物の骨組み"] = "体の点が読めないので、骨組みを描かず、主役の箱と軸だけにしました"
        sbox = frame.get("subject_box")
        if sbox is not None:
            bx0, by0, bx1, by1 = sbox
            for a, b in (((bx0, by0), (bx1, by0)), ((bx1, by0), (bx1, by1)), ((bx1, by1), (bx0, by1)), ((bx0, by1), (bx0, by0))):
                add([a, b], "主役の箱")
            cx = (bx0 + bx1) / 2
            add([(cx, by0), (cx, by1)], "中心の軸")
        else:
            unread["主役の箱"] = "主役の形を背景と分けられません"
        H = (sbox[3] - sbox[1]) / 6 if sbox is not None else min(w, h) / 8
    # パースの線
    eye = persp.get("eye_level") if "eye_level" in persp["drawn"] else None
    ground = persp.get("ground") if "ground" in persp["drawn"] else None
    if ground is not None:
        add(_row_line(w, ground["row"]), "地面")
    else:
        unread["地面"] = persp["unread"].get("ground", "足元を測れません")
    if eye is not None:
        add(_row_line(w, eye["row"]), "目の高さ")
    else:
        unread["目の高さ"] = persp["unread"].get("eye_level", "目の高さを測れません")
    sbox = frame.get("subject_box")
    if "vanish" in persp["drawn"]:
        for sg in persp["vanish"].get("segments") or []:
            add([(sg[0], sg[1]), (sg[2], sg[3])], "消失点への線")
    elif eye is not None and ground is not None and sbox is not None and ground["row"] > eye["row"]:
        # 背景から消失点を測れない: 目の高さの線の上の画面の外に 2 つ仮に置き、足元を囲む床の箱の辺だけを短く引く
        fy = float(ground["row"])
        feet = [b for b in (frame.get("feet") or {}).values() if b is not None]
        if feet:   # 足元を囲む床の箱は、手を広げた幅ではなく足の幅に取る
            bx0, bx1 = min(b[0] for b in feet) - 0.3 * H, max(b[2] for b in feet) + 0.3 * H
        else:
            bx0, bx1 = float(sbox[0]), float(sbox[2])
        mid = (bx0 + bx1) / 2
        vl, vr = (mid - VANISH_SPREAD * w, float(eye["row"])), (mid + VANISH_SPREAD * w, float(eye["row"]))
        reach = min(max(FLOOR_REACH * (bx1 - bx0), 0.4 * H), 0.5 * H)   # 床の箱が足元の周りに収まる長さ（頭の高さの 0.4〜0.5 倍。私の推測）
        # 足元を囲む床の箱: 手前の角を足元の真ん中に置き、左右の消失点へ向かう 2 辺と、その先の角から反対の消失点へ向かう 2 辺
        front = (mid, fy)
        left_c = _toward(front, vl, reach)[1]
        right_c = _toward(front, vr, reach)[1]
        add([front, left_c], "消失点への線")
        add([front, right_c], "消失点への線")
        add(_toward(left_c, vr, reach), "消失点への線")
        add(_toward(right_c, vl, reach), "消失点への線")
        for c in (left_c, right_c):
            add([c, (c[0], c[1] - 0.4 * H)], "箱の縦")
        assumed.append("消失点（背景に測れる直線が無いので、目の高さの線の上の画面の外の左右に仮に置き、床の箱の辺だけを引きました）")
    else:
        unread["消失点への線"] = persp["unread"].get("vanish", "目の高さか地面を測れないので、消失点を置けません")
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
    n = int(math.floor((bottom - top) / H + 0.5))
    for k in range(n + 1):
        y = top + k * H
        if y > h - 1:
            break
        add([(rx - W * 0.15, y), (rx + W * 0.15, y)], "頭身の区切り")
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
