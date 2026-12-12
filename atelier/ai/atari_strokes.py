"""アタリを、色鉛筆のストロークの並び（ラフ画の上に足す、測って計算した線）として作る。

アタリは、絵の設計図であるラフ画に、計算した詳しく正しい情報を足す工程。描くのは次の 4 つだけで、どれも描き終わりの絵
（土台。模型の絵）と体の点から計算した位置に引く:
- 頭の丸と十字: 丸は描き終わりの絵の頭（主役の形のてっぺん・頭の形の幅・顔の肌の顎）を測った枠に収まる楕円。
  十字の縦は鼻の位置を通る頭の経線（顔の向き）、横は目の高さで、どちらも丸の中だけに引く
- 肩と腰の線（傾き）: 体の点の肩と腰を結ぶ。肩は、描き終わりの絵の肩の上の縁の傾きが読めればその傾きにする
- 関節の位置: 体の点（肩・肘・手首・腰・膝・足首）の上の十字の印
- パースの線: 測れた物だけ。目の高さは地平線（phase_tools.horizon）が読めたとき、地面は足の裏を主役の形で測れたとき、
  消失点への線は背景の斜めの直線 2 本から消失点を測れたとき

前のアタリは、頭身の区切り・中心線・腕と脚の軸・手と足と主役の輪郭・仮に置いた目の高さ・中心の印も描いていた。
当て推量の形やずれた線、意味の無い線が混ざり、見る人に不快なだけだった（利用者の指摘、2026-12-12）。
体の点が模型で読めず見当（figure_guess）だけのときは、見当の位置に肩・腰・関節を描かない（頭の丸と十字は絵から測るので描く）。
腰の点が無い上半身の絵は、読めた頭と肩の点から頭の丸と十字、肩の線、肩・肘・手首の印を描く。
体の点が無く部位分けが読めたときは、部位の塊から測った頭の丸と十字、肩と腰の線だけを描く。
どちらも無いときは人物の線を描かず、測れたパースの線だけにする。

引く線の一覧は決め打ちしない。何が要るかは描く絵によって変わるので、絵の中に見つかった物（読めた体の点のうち主役の形の上に
ある物、測れた地平線・足の裏・斜めの直線）からだけ決める。絵に無い物（上半身の絵の脚、人のいない絵の体、地平線の無い絵の目の高さ、
床の四角）は、引く物にも「引かなかった線」にも入れない。前は決まった一覧と照らして、無い物を「引かなかった線」として毎回並べ、
主役の形の外に置かれた体の点にも関節の印を引いて、絵に無い物の線を繰り返し引いていた（利用者の指摘、2026-12-12）。
内訳の unread には、絵の中に在るのに測れなかった物だけを入れる。

図形の当てはめはしない（利用者の決まり）。頭だけは利用者の設計「頭の円と十字」に従い、測った頭の枠に収まる楕円で描く。
"""
from __future__ import annotations

import math

from atelier.ai import stroke_shapes as sh

TOOL = "color_pencil"
COLOR = (40, 120, 210)   # 水色の色鉛筆（non-photo blue の仲間）。白い紙の上で鉛筆の線と同じくらい読める濃さにした（値は私の推測、
                         # 水色を使う理由は知識の文書の出典）。レイヤーを薄くして見せるのは窓の側の役目なので、線そのものは薄くしない
WIDTH_SHARE = 0.004      # 太さは鉛筆のラフと同じく絵の短い辺の 0.4%（私の推測）
MIN_WIDTH = 3.0          # 小さな絵でも、粒のある色鉛筆の線が紙の白に負けない太さ（鉛筆のラフと同じ。私の推測）
JOINT_TICK = 0.08        # 関節の印（十字）の半分の長さは頭の高さの 0.08 倍（私の推測）
SHORT_LINE = 0.2         # 肩・腰の線が頭の幅のこの割合より短いときは、線を引かず関節の印だけ（私の推測）


GUIDE_PRESSURE = 0.9   # 長い真っ直ぐな目安の線の一定の筆圧（強めの 0.75〜1.0 の間。担当の推測）
SHOULDER_REACH = 0.5   # 肩の点から上へ主役の形をたどる長さ（頭の高さの倍）。これより上まで形が続く側（髪や上げた腕が重なる）は、肩の上の縁を読めない
SHOULDER_AGREE = 20.0  # 絵の肩の上の縁の傾きが、体の点の肩の傾きとこの度数以内なら、絵の傾きで線を引く（離れすぎは別の物の縁を読んだとみる。私の推測）
HEAD_WIDE_MOST = 1.35  # 頭の形の幅として取る区間は、体の点から出した頭の幅のこの倍まで（広げた髪や肩まで頭にしない。私の推測）
ON_SUBJECT = 0.12      # 体の点がこの距離（頭の高さの倍）の内に主役の形があれば、その点は絵の中に在る物とみる（私の推測）
SECONDS_MOST = 3.0     # アタリの工程（内訳・線を測る・筆で描く）にかける秒の上限。768x1152 の人形の土台で、直す前は 4.8 秒、直したあとは 1.8 秒（試験が見る）


def head_circle(x0, top, x1, chin):
    """頭の円（楕円）: 枠に収まる、閉じた 1 周の輪。アタリの頭は円と十字で取る（利用者の設計）。
    塊そのものの輪郭で描くと、顎の所で平らに切れ、ポニーテールやゴーグルで形が崩れ、頭の円に見えなかった"""
    return sh.ellipse((x0 + x1) / 2, (top + chin) / 2, max(1.0, (x1 - x0) / 2), max(1.0, (chin - top) / 2), n=64)


def _row_line(w, row):
    return [(0.0, float(row)), (w - 1.0, float(row))]


def perspective(base, frame, persp=None):
    """パースの線の測り（atari_guides.measure_perspective）から、測れた線だけを残す。
    目の高さは地平線が読めたときだけ（顔の目の行や首の下に仮に置かない）。地面は、人物なら足の裏を主役の形で測れたときの
    その行、人物でなければ measure_perspective が主役の下の端で測った行。返す辞書の drawn は、ここで決めた線の名前"""
    from atelier.ai import atari_guides as ag
    if persp is None:
        sb = frame.get("subject_box")
        info = {"elements": frame.get("elements") or {}, "subject": None if sb is None else [int(round(v)) for v in sb]}
        try:
            persp = ag.measure_perspective(base, info)
        except Exception as e:   # noqa: BLE001  測れなくても頭・肩・腰・関節は描く。訳は残す
            persp = {"drawn": [], "unread": {"all": f"パースを測れませんでした（{type(e).__name__}: {e}）"}}
    persp = {**persp, "drawn": list(persp.get("drawn") or []), "unread": dict(persp.get("unread") or {})}
    persp["assumed"] = []
    eye = persp.get("eye_level") or {}
    if "eye_level" in persp["drawn"] and eye.get("source") != "horizon":
        persp["drawn"].remove("eye_level")
        persp.pop("eye_level", None)
    if "eye_level" not in persp["drawn"]:
        persp["unread"].pop("eye_level", None)   # 地平線の無い絵には目の高さの線が無い（無い物を「測れなかった」にしない）
    if "vanish" not in persp["drawn"]:
        persp["unread"].pop("vanish", None)      # 斜めの直線の無い絵には消失点への線が無い
    if frame.get("kind") == "figure":
        soles = [v for k, v in (frame.get("measured") or {}).items() if k.endswith("足の裏")]
        if frame.get("feet_y") is not None and "mask" in soles:   # 地面は、主役の形で測った足の裏
            persp["ground"] = {"source": "sole", "row": int(round(frame["feet_y"])), "tilt": 0.0}
            persp["unread"].pop("ground", None)
            if "ground" not in persp["drawn"]:
                persp["drawn"].append("ground")
        else:
            persp.pop("ground", None)
            if "ground" in persp["drawn"]:
                persp["drawn"].remove("ground")
            if frame.get("feet_y") is not None:   # 足は絵の中に在るのに、足の裏を測れなかった
                persp["unread"]["ground"] = "足の裏を主役の形で測れません（見当の高さには引きません）"
            else:   # 足元が絵に無い（上半身の絵など）。無い物の線は要らない
                persp["unread"].pop("ground", None)
    elif "ground" not in persp["drawn"]:
        persp["unread"].pop("ground", None)
    return persp


def strokes(base, frame, persp=None, labels=None):
    """描き終わりの絵（土台）と体の点から、アタリの色鉛筆のストロークを描く順に返す。返すのは (ストローク, 内訳)。
    内訳: {"drawn": [描いた線の what], "unread": {線: 絵の中に在るのに測れなかった訳}, "assumed": [], "count", "perspective",
    "measured", "present": [絵の中に見つかった物]}。引く線は present からだけ決める（決め打ちの一覧と照らさない）。
    assumed は仮に置いた物の一覧で、仮に置く線を描かなくなったので空のまま返す（記録の形を変えない）"""
    w, h = base.size
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    out, unread, measured = [], {}, {}

    def add(pts, what, flat=None):
        # 色鉛筆の線は、測って引く線なので強めに（私の推測）。長い真っ直ぐな目安の線（地面・目の高さ）は筆圧を一定にする:
        # 筆圧で太さが変わる筆では、長い線の途中で太さが段になって変わり、縮めて見ると線が切れて見えた
        out.append(sh.stroke(TOOL, COLOR, lw, pts, what, w, h, low=0.75, high=1.0, flat=flat))

    persp = perspective(base, frame, persp)
    skeleton = None
    present = []
    if frame.get("kind") == "figure":
        _figure(base, frame, add, unread, measured, lw, present)
    else:
        upper = _upper_frame(base, frame)
        if upper is not None:   # 腰の点が無い上半身の絵: 読めた頭と肩の点から測る（脚・腰は絵に無いので要らない）
            _figure(base, upper, add, unread, measured, lw, present)
            skeleton = {"source": "points-upper", "measured": list(present)}
        elif labels is not None:
            skeleton = _parts_figure(labels, add, unread, w, h)
            if skeleton is not None:
                present += skeleton["measured"]
        # 体の点も部位の塊も無い絵（人のいない絵）は、人物の線を要らない物として引かず、訳も残さない。
        # ただし体の点の模型が例外で止まった（絵に人がいるかを読めなかった）ときは、道具の訳として残す（黙って捨てない）
        failed = [u for u in (frame.get("unread") or []) if u.startswith(("体の点を読めなかった訳", "体の点の見当"))]
        if skeleton is None and failed:
            unread["人物の骨組み"] = failed[0]
    # パースの線（測れた物だけ。測れない絵には、その線が要らない）
    drawn_p = []
    eye = persp.get("eye_level") if "eye_level" in persp["drawn"] else None
    ground = persp.get("ground") if "ground" in persp["drawn"] else None
    if ground is not None:
        add(_row_line(w, ground["row"]), "地面", flat=GUIDE_PRESSURE)
        drawn_p.append("ground")
        present.append("地面")
    elif "ground" in persp["unread"]:   # 足は絵に在るのに測れなかったときだけ残す
        unread["地面"] = persp["unread"]["ground"]
    if eye is not None:
        # 地平線は測った傾きのまま、画面の端から端まで 1 本の線で引く
        dy = math.tan(math.radians(eye.get("tilt") or 0.0)) * (w / 2)
        add([(0.0, eye["row"] - dy), (w - 1.0, eye["row"] + dy)], "目の高さ", flat=GUIDE_PRESSURE)
        drawn_p.append("eye_level")
        present.append("地平線")
    segs = (persp.get("vanish") or {}).get("segments") or [] if "vanish" in persp["drawn"] else []
    if segs:
        for sg in segs:   # 背景の斜めの直線から測った消失点へ向かう線（decisions 486）
            add([(sg[0], sg[1]), (sg[2], sg[3])], "消失点への線")
        drawn_p.append("vanish")
        present.append("消失点")
    if "all" in persp["unread"]:   # パースを測る所が例外で止まった（絵の物ではなく道具の訳）
        unread["パース"] = persp["unread"]["all"]
    persp["drawn"] = drawn_p
    drawn = []
    for s in out:
        if s["what"] not in drawn:
            drawn.append(s["what"])
    return out, {"drawn": drawn, "unread": unread, "assumed": [], "count": len(out), "perspective": persp,
                 "measured": measured, "present": list(dict.fromkeys(present)),
                 **({"skeleton": skeleton} if skeleton is not None else {})}


def _upper_frame(base, frame):
    """腰の点が無い（上半身の絵の）塊の目印に、読めた体の点（body_frame が残す frame["points"]）から、頭と肩と腕だけの
    人物の目印を作る。肩 2 つと目か鼻が読めなければ None。腰・膝・足首は入れない（絵に無い物の線を引かない）"""
    from atelier.ai import body_frame as bf
    p = bf.clean_points(frame.get("points"))
    sh = {s: p.get(f"{bf._POINT_NAME[s]}_shoulder") for s in bf.SIDES}
    eyes = [q for q in (p.get("left_eye"), p.get("right_eye")) if q is not None]
    nose = p.get("nose")
    if not (all(sh.values()) and (eyes or nose)):
        return None
    sh_y = (sh["右"][1] + sh["左"][1]) / 2
    eye_y = sum(q[1] for q in eyes) / len(eyes) if eyes else nose[1] - 0.1 * (sh_y - nose[1])
    if sh_y - eye_y < 3.0:
        return None
    H = max(4.0, bf.HEAD_FROM_EYES * (sh_y - eye_y))
    nose_x = nose[0] if nose is not None else sum(q[0] for q in eyes) / len(eyes)
    cx = (eyes[0][0] + eyes[1][0]) / 2 if len(eyes) == 2 else nose_x
    hw = H * 0.9
    top = eye_y - bf.TOP_ABOVE_EYES * H
    side = {s: bf._POINT_NAME[s] for s in bf.SIDES}
    elbows = {s: p.get(f"{side[s]}_elbow") for s in bf.SIDES}
    wrists = {s: (p.get(f"{side[s]}_wrist") if elbows[s] is not None else None) for s in bf.SIDES}
    none = {s: None for s in bf.SIDES}
    mask = frame.get("subject")
    return {"kind": "figure", "size": base.size, "head_box": (cx - hw / 2, top, cx + hw / 2, top + H), "head_h": H,
            "head_w": hw, "eye_y": eye_y, "nose_x": nose_x, "shoulders": sh, "hips": dict(none), "elbows": elbows,
            "wrists": wrists, "knees": dict(none), "ankles": dict(none), "mask": mask, "feet_y": None,
            "measured": {"points": "upper"}}


def present_point(c, frame, H):
    """体の点 c が絵の中に在る物か: 絵の中にあり、主役の形が読めるときは、その点の近く（頭の高さの ON_SUBJECT 倍の内）に主役の形がある。
    姿勢の模型は絵に無い関節（上半身の絵の腰・膝、服に隠れた手首）にも点を置くことがあり、そのまま印を引くと、絵に無い物の線になった"""
    if c is None:
        return False
    w, h = frame["size"]
    if not (0 <= c[0] < w and 0 <= c[1] < h):
        return False
    mask = frame.get("mask")
    if mask is None:
        return True
    import numpy as np
    m = np.asarray(mask, bool)
    r = max(2, int(round(ON_SUBJECT * H)))
    x, y = int(round(c[0])), int(round(c[1]))
    win = m[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1]
    return bool(win.any())


PART_LEAST = 0.0005   # 部位分けの塊とみる、絵の面積に対するこの割合（これより小さい番号の欠片は読めなかったことにする。担当の推測）
# 部位分けの番号（tools/gen/edit.py の LABELS）
PART_HEAD, PART_FACE, PART_HAT = 2, 11, 1
PART_TORSO = (4, 7)            # 上着、ワンピース
PART_LOWER = (5, 6, 7)         # スカート、ズボン、ワンピース
EDGE_SHARE = 0.2               # 肩・腰の上の縁の傾きを読む列は、塊の幅の両端からこの割合の内側（端の丸みを読まない。私の推測）


def head_cross(add, box, nose_x, eye_y):
    """頭の丸（box に収まる楕円）と十字を引く。縦は鼻の位置を通る頭の経線（顔の向きの分だけ丸の中で曲がる）、
    横は目の高さで丸の端から端まで（丸の外へ出さない）"""
    x0, top, x1, chin = box
    cx, cy, rx, ry = (x0 + x1) / 2, (top + chin) / 2, max(1.0, (x1 - x0) / 2), max(1.0, (chin - top) / 2)
    add(head_circle(x0, top, x1, chin), "頭の形")
    d = max(-rx, min(rx, nose_x - cx))
    meridian = []
    for k in range(25):
        t = -math.pi / 2 + math.pi * k / 24
        meridian.append((cx + d * math.cos(t), cy + ry * math.sin(t)))
    add(meridian, "十字・縦")
    v = (eye_y - cy) / ry
    if abs(v) < 1:
        half = rx * math.sqrt(1 - v * v)
        add([(cx - half, eye_y), (cx + half, eye_y)], "十字・横")


def _top_edge(mask, x0, x1):
    """塊の上の縁の傾き（度）と、両端の列の上の縁 ((xa, ya), (xb, yb))。読めなければ None"""
    import numpy as np
    span = x1 - x0
    xa, xb = int(round(x0 + EDGE_SHARE * span)), int(round(x1 - EDGE_SHARE * span))
    if xb - xa < 3:
        return None
    ra, rb = np.nonzero(mask[:, xa])[0], np.nonzero(mask[:, xb])[0]
    if not len(ra) or not len(rb):
        return None
    return (float(xa), float(ra[0])), (float(xb), float(rb[0]))


def _parts_figure(labels, add, unread, w, h):
    """体の点が無いときに、部位分けの塊から測って引く: 頭の丸と十字（頭の塊の枠と顔の塊の真ん中）、肩の線（胴の塊の上の縁の傾き）、
    腰の線（下の服の塊の上の縁の傾き）。関節の位置は部位の塊からは測れないので描かない。
    頭と胴の塊が両方読めなければ None。返すのは測った物の名前と出どころ"""
    import numpy as np
    lab = np.asarray(labels)
    if lab.shape[:2] != (h, w):
        from PIL import Image
        lab = np.asarray(Image.fromarray(lab.astype(np.uint8)).resize((w, h), Image.NEAREST))
    least = PART_LEAST * w * h

    def part(nums):
        m = np.isin(lab, nums)
        return m if m.sum() >= least else None
    head, torso = part([PART_HEAD, PART_FACE, PART_HAT]), part(list(PART_TORSO))
    if head is None or torso is None:
        return None
    measured = []
    ys, xs = np.nonzero(head)
    x0, top, x1, chin = float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1)
    face = part([PART_FACE])
    if face is not None:
        fy, fx = np.nonzero(face)
        nose_x, eye_y = float(fx.mean()), float(fy.min() + 0.45 * (fy.max() + 1 - fy.min()))
        head_cross(add, (x0, top, x1, chin), nose_x, eye_y)
    else:   # 顔の見えない頭（後ろ姿など）。顔が無いので十字は要らない
        add(head_circle(x0, top, x1, chin), "頭の形")
    measured.append("頭")
    lower = part(list(PART_LOWER))
    for name, mask in (("肩の線", torso), ("腰の線", lower)):
        if mask is None:   # その部位が絵に無い（上半身の絵の腰など）。無い物の線は要らない
            continue
        cols = np.nonzero(mask.any(axis=0))[0]
        got = _top_edge(mask, float(cols.min()), float(cols.max() + 1))
        if got is None:
            unread[name] = "部位分けの塊の上の縁を測れません"
            continue
        (xa, ya), (xb, yb) = got
        slope = (yb - ya) / (xb - xa)
        L, R = float(cols.min()), float(cols.max() + 1)
        y_at = (lambda x, xa=xa, ya=ya, slope=slope: ya + (x - xa) * slope)
        add([(L, y_at(L)), (R, y_at(R))], name)
        measured.append(name)
    return {"source": "parts", "measured": measured}


def measured_head(base, frame):
    """頭の丸の枠を描き終わりの絵から測る。てっぺんは目の位置から上へ主役の形をたどった端、顎は顔の肌の塊の下の端
    （figure_guess.face）、左右は頭の形の幅（てっぺんから目の少し下までの行で、頭の真ん中を含む一番広い区間）。
    体の点から出した頭の枠（frame["head_box"]）は、目と肩の間の長さの比から出した見当で、目の点が少しずれると頭の大きさが
    大きく変わる（目の点が 6 画素上にずれた人形で、頭のてっぺんが絵の外へ出た）。測れなかった所だけ見当のまま使う。
    返すのは (枠, {"top"・"chin"・"width": 出どころ})"""
    import numpy as np
    x0, top, x1, chin = frame["head_box"]
    H, W = frame["head_h"], x1 - x0
    src = {"top": "points", "chin": "points", "width": "points"}
    mask = frame.get("mask")
    w, h = base.size
    if mask is not None:
        m = np.asarray(mask, bool)
        c, r = int(round(frame["nose_x"])), int(round(frame["eye_y"]))
        if 0 <= c < w and 0 <= r < h and m[r, c]:
            while r > 0 and m[r - 1, c]:
                r -= 1
            if frame["eye_y"] - r >= 0.15 * H:   # 目より上に頭（髪）がある
                top = float(r)
                src["top"] = "mask"
    try:
        from atelier.ai import figure_guess
        cx0, cy0 = int(max(0, x0 - 0.5 * H)), int(max(0, top - 0.3 * H))
        cx1, cy1 = int(min(w, x1 + 0.5 * H)), int(min(h, chin + 0.6 * H))
        crop = base.crop((cx0, cy0, cx1, cy1))
        cm = None if mask is None else np.asarray(mask, bool)[cy0:cy1, cx0:cx1]
        got = figure_guess.face(crop, cm)
    except Exception:   # noqa: BLE001  肌が測れなければ、体の点の顎のまま（出どころに残る）
        got = None
    if got is not None:
        fx0, fy0, fx1, fchin = got[0]
        fx0, fx1, fy0, fchin = fx0 + cx0, fx1 + cx0, fy0 + cy0, fchin + cy0
        if (x0 - 0.2 * H <= (fx0 + fx1) / 2 <= x1 + 0.2 * H and fy0 < frame["eye_y"] < fchin
                and fchin - top >= 0.6 * H):
            chin = float(fchin)
            src["chin"] = "skin"
    if mask is not None:
        m = np.asarray(mask, bool)
        hc = int(round((x0 + x1) / 2))
        best = None
        for y in range(int(max(0, top + 0.1 * (chin - top))), int(min(h, frame["eye_y"] + 0.15 * H))):
            row = m[y]
            if not (0 <= hc < w) or not row[hc]:
                continue
            a = hc
            while a > 0 and row[a - 1]:
                a -= 1
            b = hc
            while b < w - 1 and row[b + 1]:
                b += 1
            wd = b + 1 - a
            if wd <= HEAD_WIDE_MOST * W and (best is None or wd > best[1] - best[0]):
                best = (a, b + 1)
        if best is not None and best[1] - best[0] >= 0.7 * W:
            x0, x1 = float(best[0]), float(best[1])
            src["width"] = "mask"
    return (float(x0), float(top), float(x1), float(chin)), src


def shoulder_line(frame):
    """肩の線の両端。体の点の肩を結び、描き終わりの絵の肩の上の縁（肩の点の列で、点を含むか点のすぐ下から始まる主役の形の
    上の端）の傾きが読めて、体の点の傾きと SHOULDER_AGREE 度以内なら、その傾きで、2 点の真ん中を通るように引き直す。
    腕が上がっている側があると、肩の点の上の縁は腕の縁になる（腕を上げた人形で 7.7 度傾いて読んだ）ので、両腕とも肘が
    肩より頭の高さの半分以上下にあるときだけ絵の縁を読む。返すのは (右の端, 左の端, 出どころ)"""
    import numpy as np
    shs, H = frame["shoulders"], frame["head_h"]
    a, b = shs["右"], shs["左"]
    mask = frame.get("mask")
    E = frame.get("elbows") or {}
    if mask is None or abs(b[0] - a[0]) < 2:
        return a, b, "points"
    if any(E.get(s) is None or E[s][1] - shs[s][1] < 0.5 * H for s in ("右", "左")):
        return a, b, "points"
    m = np.asarray(mask, bool)
    hh, ww = m.shape
    reach = max(2, int(SHOULDER_REACH * H))
    tops = []
    for x, y in (a, b):
        got = []
        for dx in (-0.06 * H, 0.0, 0.06 * H):
            c, r = int(round(x + dx)), int(round(y))
            if not (0 <= c < ww and 0 <= r < hh):
                continue
            below = 0
            while not m[r, c] and r < hh - 1 and below < reach // 2:   # 点が肩の縁の少し上にあれば、すぐ下の形から読む
                r += 1
                below += 1
            if not m[r, c]:
                continue
            r0 = r
            while r > 0 and m[r - 1, c] and r0 - r < reach:
                r -= 1
            if r0 - r < reach:
                got.append(r)
        if not got:
            return a, b, "points"
        tops.append(float(np.median(got)))
    t_img = math.degrees(math.atan2(tops[1] - tops[0], b[0] - a[0]))
    t_pts = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    if abs(t_img - t_pts) > SHOULDER_AGREE:
        return a, b, "points"
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    k = math.tan(math.radians(t_img))
    return (a[0], my + (a[0] - mx) * k), (b[0], my + (b[0] - mx) * k), "picture"


def _figure(base, frame, add, unread, measured, lw, present=None):
    """人物の線: 頭の丸と十字、肩と腰の線、関節の印。体の点が見当（figure_guess）だけのときは、頭の丸と十字だけ。
    引くのは絵の中に在る物（present_point）だけで、無い関節・無い腰の線は引かず、引かなかった線にも数えない"""
    present = [] if present is None else present
    box, src = measured_head(base, frame)
    measured["頭"] = src
    head_cross(add, box, frame["nose_x"], frame["eye_y"])
    present.append("頭")
    if (frame.get("measured") or {}).get("points") == "guess":
        unread["肩と腰の線・関節の位置"] = "体の点を模型で読めず見当しか無いので、見当の位置には描きません"
        return
    H, W = frame["head_h"], frame["head_w"]
    shs, hps = frame["shoulders"], frame["hips"]
    here = {joint: {s: (store.get(s) if present_point(store.get(s), frame, H) else None) for s in ("右", "左")}
            for joint, store in (("肩", shs), ("肘", frame["elbows"]), ("手首", frame["wrists"]), ("腰", hps),
                                 ("膝", frame["knees"]), ("足首", frame["ankles"]))}
    lines = []
    if all(here["肩"].values()):
        ra, la, how = shoulder_line(frame)
        measured["肩の傾き"] = how
        lines.append(("肩の線", (ra, la)))
    if all(here["腰"].values()):
        lines.append(("腰の線", (hps["右"], hps["左"])))
    for name, (a, b) in lines:
        present.append(name)
        if math.hypot(b[0] - a[0], b[1] - a[1]) >= SHORT_LINE * W:
            add([a, b], name)
        else:   # 横向きで線が短い。線は引かず、関節の印で示す（無い物ではないので測った訳に残す）
            measured[name] = "short"
    r = max(lw * 2, H * JOINT_TICK)
    for joint, store in here.items():
        for s in ("右", "左"):
            c = store[s]
            if c is None:   # 絵に無い関節（絵の外・主役の形の外・模型が読まなかった）。要らない物なので訳も残さない
                continue
            add([(c[0] - r, c[1]), (c[0] + r, c[1])], f"{s}{joint}の印")
            add([(c[0], c[1] - r), (c[0], c[1] + r)], f"{s}{joint}の印")
            present.append(f"{s}{joint}")
