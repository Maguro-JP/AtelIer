"""アタリを、色鉛筆のストロークの並び（ラフ画の上に足す、測って計算した線）として作る。

アタリは、絵の設計図であるラフ画に、計算した詳しく正しい情報を足す工程。顔を描くための物ではなく、絵の中の物を見つけて、
物ごとに付ける。人物には骨組み（下の頭・中心線・肩と腰・手足）を、人物のほかの物（動物・乗り物・建物・小物・背景の大きな形）には
物の当たり（objects: 形をならした外形・向きの軸・幅の軸）を付ける。頭の十字や頭身の見方は人物にだけ使う。
人物の骨組みは、描き終わりの絵（土台。模型の絵）と体の点から計算した位置に引く:
- 頭の丸と十字: 丸は描き終わりの絵の頭（主役の形のてっぺん・頭の形の幅・顔の肌の顎）を測った枠に収まる楕円。
  十字の縦は鼻の位置を通る頭の経線（顔の向き）、横は目の高さで、どちらも丸の中だけに引く
- 体の中心線: 顎から肩の真ん中・腰の真ん中を通す線（主役の形から測った目印では、行ごとの胴の区間の真ん中を通す折れ線）
- 肩と腰の線（傾き）: 体の点の肩と腰を結ぶ。肩は、描き終わりの絵の肩の上の縁の傾きが読めればその傾きにする
- 手足の関節と棒: 関節（肩・肘・手首・腰・膝・足首）の上の十字の印と、肩→肘→手首・腰→膝→足首を結ぶ棒（「の軸」。目安の線）
- 物の当たり: 色の塊から見つけた物ごとに、外形・主軸（向き）・主軸に直角な幅（大きさ）。紙・空・背景の地には付けない
- パースの線: 測れた物だけ。目の高さは地平線（phase_tools.horizon）が読めたとき、地面は足の裏を主役の形で測れたとき、
  消失点への線は背景の斜めの直線 2 本から消失点を測れたとき

頭身の区切り・手と足と主役の輪郭・仮に置いた目の高さ・中心の印は描かない。当て推量の形やずれた線が混ざり、見る人に不快なだけだった
（利用者の指摘、2026-12-12）。中心線と手足の棒は、同じ日の利用者の指示で、測った関節と胴の真ん中を結ぶ物だけを引く。
体の点が模型で読めず見当（figure_guess の、立った人の比で置いた点）だけのときと、人物の頼みで体の点も部位分けも読めない
塊の目印のとき（姿勢の模型の無い回、顔の肌の見えない鎧の人）は、mask_frame が主役の形（マスク）から頭・肩・股・脚を測り直して引く。
測れない物（股の分かれ目が服に隠れた腰の高さ）は立った人の比で置き、出どころを ratio と残す。腕は主役の形から腕をたどれた側だけ。
腰の点が無い上半身の絵は、読めた頭と肩の点から頭の丸と十字、肩の線、肩・肘・手首の印を描く。
体の点が無く部位分けが読めたときは、部位の塊から測った頭の丸と十字、肩と腰の線だけを描く。
どれも無いとき（人のいない絵、物の頼み）は人物の線を描かず、測れたパースの線だけにする。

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
from atelier.person import atari_body

TOOL = "color_pencil"
COLOR = (40, 120, 210)   # 水色の色鉛筆（non-photo blue の仲間）。白い紙の上で鉛筆の線と同じくらい読める濃さにした（値は私の推測、
                         # 水色を使う理由は知識の文書の出典）。レイヤーを薄くして見せるのは窓の側の役目なので、線そのものは薄くしない
WIDTH_SHARE = 0.004      # 太さは鉛筆のラフと同じく絵の短い辺の 0.4%（私の推測）
MIN_WIDTH = 3.0          # 小さな絵でも、粒のある色鉛筆の線が紙の白に負けない太さ（鉛筆のラフと同じ。私の推測）
GUIDE_PRESSURE = 0.9   # 長い真っ直ぐな目安の線の一定の筆圧（強めの 0.75〜1.0 の間。担当の推測）
SEAM_BELOW = 0.85      # 人物の絵で、主役の枠の上からこの割合より下（足元の近く）を渡る地平線は、壁と床の継ぎ目とみる（私の推測）。
                       # 手本の室内の人物 3 枚の継ぎ目は 0.87〜0.88。腰の点が読めた立つ人物は、この割合ではなく腰の高さで見る
SECONDS_MOST = 3.0     # アタリの工程（内訳・線を測る・筆で描く）にかける秒の上限。768x1152 の人形の土台で、直す前は 4.8 秒、直したあとは 1.8 秒（試験が見る）


def _row_line(w, row):
    return [(0.0, float(row)), (w - 1.0, float(row))]


def perspective(base, frame, persp=None, person=False):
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
    sb = frame.get("subject_box")
    hips = [q[1] for q in (frame.get("hips") or {}).values() if q is not None] if isinstance(frame.get("hips"), dict) else []
    # 足で立つ人物の腰より下を渡る長い横の線は、床か地面の上の線（壁と床の境、段差、縁石）。目の高さの線はそこには来ない:
    # 目の高さをそこへ置くと、見る人の目が膝の高さにある絵になり、描いてある床や道の広がり（遠近）と食い違う
    floor_from = min(hips) if hips and frame.get("feet_y") is not None else None
    if sb is not None and floor_from is None:
        floor_from = sb[1] + SEAM_BELOW * (sb[3] - sb[1])
    if ("eye_level" in persp["drawn"] and (person or frame.get("kind") == "figure") and floor_from is not None
            and eye.get("row") is not None and eye["row"] > floor_from):
        # 立った人物の足元の近くを横に渡る長い線は、壁と床の継ぎ目（床の奥の端）で、目の高さではない。前は継ぎ目を地平線と読んで
        # 足元に目の高さの線を引いた（手本の室内の人物 3 枚）。絵に無い線なので、測れなかった線にも数えない
        persp["drawn"].remove("eye_level")
        persp.pop("eye_level", None)
        eye = {}
    joints = frame.get("joints")   # 体の点が読めた人物では、腕や服の縁を奥へ向かう線と数えない
    try:
        from atelier.ai import vanish_point
        found = vanish_point.measure(base, joints, frame["head_h"] if joints else None)
    except Exception as e:   # noqa: BLE001  測れなくても、地平線と 2 本の線の測りで続ける。訳は残す
        found = None
        persp["unread"]["vanish_point"] = f"{type(e).__name__}: {e}"
    if found is not None:
        # 奥へ向かう線の過半が集まる点は、横の線 1 本より確かな目の高さ。低い所から見上げた絵では腰より下に来ることもある
        eye = persp["eye_level"] = {"source": "vanish", "row": int(round(found["point"][1])), "tilt": 0.0}
        persp["vanish"] = {"point": list(found["point"]), "count": found["count"], "share": found["share"],
                           "segments": [[*a, *b] for a, b in found["segments"]]}
        for name in ("eye_level", "vanish"):
            persp["unread"].pop(name, None)
            if name not in persp["drawn"]:
                persp["drawn"].append(name)
    if "eye_level" in persp["drawn"] and eye.get("source") not in ("horizon", "vanish"):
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


def strokes(base, frame, persp=None, labels=None, person=False, hands=None):
    """描き終わりの絵（土台）と体の点から、アタリの色鉛筆のストロークを描く順に返す。返すのは (ストローク, 内訳)。
    内訳: {"drawn": [描いた線の what], "unread": {線: 絵の中に在るのに測れなかった訳}, "assumed": [], "count", "perspective",
    "measured", "present": [絵の中に見つかった物]}。引く線は present からだけ決める（決め打ちの一覧と照らさない）。
    person は頼みが人物の絵か（体の点が読めない塊の目印でも、主役の形から人物の骨組みを測って引く。物・風景では引かない）。
    assumed は仮に置いた物の一覧で、仮に置く線を描かなくなったので空のまま返す（記録の形を変えない）"""
    w, h = base.size
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    out, unread, measured = [], {}, {}

    def add(pts, what, flat=None):
        # 色鉛筆の線は、測って引く線なので強めに（私の推測）。長い真っ直ぐな目安の線（地面・目の高さ）は筆圧を一定にする:
        # 筆圧で太さが変わる筆では、長い線の途中で太さが段になって変わり、縮めて見ると線が切れて見えた
        out.append(sh.stroke(TOOL, COLOR, lw, pts, what, w, h, low=0.75, high=1.0, flat=flat))

    persp = perspective(base, frame, persp, person=person)
    # 人物の骨組み（頭・背骨・肩と腰・腕と脚・指）は CharacterDesigner の部品が測って引く。部品が無ければ、人物も物の 1 つとして当たりを取る
    body = atari_body.draw(base, frame, add, lw, labels=labels, person=person, hands=hands)
    present, skeleton, person_mask = body["present"], body["skeleton"], body["mask"]
    unread.update(body["unread"])
    measured.update(body["measured"])
    things = objects(base, person_mask)
    for i, ob in enumerate(things, 1):
        _object_lines(ob, add)
        present.append(f"物{i}")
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
                 "objects": [{k: v for k, v in ob.items() if k != "outline"} for ob in things],
                 **({"skeleton": skeleton} if skeleton is not None else {})}


OBJECT_LEAST = 0.004   # 物とみる塊の、絵に対する最小の広さ（これより小さい色の欠片は物にしない。私の推測）
OBJECT_BIG = 0.08      # この広さ以上の色の塊は、それだけで 1 つの物（山・草地・建物の壁のような背景の大きな形。私の推測）
BACKDROP_NEAR = 28     # 地の色とこの値（RGB の各成分）より近い塊は地（なだらかな背景が左右 2 つの塊に割れた絵。私の推測）
THIN = 0.05           # 平均の太さ（広さ ÷ 長さ）が絵の短い辺のこの割合より細く、2 つの大きな塊に挟まれた塊は境の色の筋（私の推測）
BACKDROP_DRAWN = 0.5    # 人物のいる絵で、行ごとの背景と色の違う画素がこの割合より少ない塊は地（私の推測）
OBJECT_FIND = 256     # 物があるかを見る色の塊の大きさ（長い辺）。人物 1 人の絵（物が無い）は、この大きさで読んで終わる
OBJECT_GRID = 768     # 物が見つかった絵だけ、物の形を測り直す大きさ（長い辺）。256 では 1 升が元の絵の 10〜14 画素になり、外形が物の縁から外れた。
                      # 設定画（3508×2480、人物 3 人）で、物の外形が絵の縁の近くを通る割合は 256 で 0.837、768 で 0.98（1024 でも 0.976 で、
                      # 時間だけが延びた）
OBJECTS_MOST = 12      # 当たりを付ける物の数の上限（大きい順。描く手の負担と見やすさのため。私の推測）


def objects(base, person=None):
    """絵の中の物（人物のほか）。OBJECT_FIND の大きさで物があるかを見て、あれば OBJECT_GRID の大きさで測り直す（中身は _objects）"""
    found = _objects(base, person, OBJECT_FIND)
    if not found:
        return found
    return _objects(base, person, OBJECT_GRID) or found


def _objects(base, person, grid):
    """絵の中の物（人物のほか）を、色の塊から見つける。返すのは大きい順の
    [{"box": (x0, y0, x1, y1), "center": (x, y), "angle": 向きの度, "length": 長さ, "width": 幅, "area": 割合, "outline": [(x, y)]}]。
    - 色の近い画素の塊（felzenszwalb）に分け、地（絵の縁を一番長く占める塊。紙・空・背景の壁）と、四辺すべてに触れる塊、
      二辺以上に触れて地の色に近い塊（なだらかな背景が割れた物）、白い紙の色の塊は物にしない
    - 広さが OBJECT_BIG 以上の塊は、それだけで 1 つの物（背景の大きな形）
    - それより小さい塊は、隣り合う物どうしをまとめて 1 つの物にする（車の窓と車体を別の物と数えない）
    - 人物（person。主役の形を少し太らせた形）に 3 割以上重なる塊は、人物の骨組みで当たりを付けるので物にしない
    向きと大きさは、塊の画素の主軸（2 次のモーメント）と、その軸に沿った端から端までの長さで測る。
    部品（scipy・scikit-image）が無ければ空"""
    import numpy as np
    from PIL import Image
    try:
        from scipy import ndimage
        from skimage.measure import find_contours
        from skimage.segmentation import felzenszwalb
    except Exception:   # noqa: BLE001  部品が無ければ物の当たりは引かない
        return []
    w, h = base.size
    scale = min(1.0, grid / max(w, h))
    gw, gh = max(8, round(w * scale)), max(8, round(h * scale))
    small = np.asarray(base.convert("RGB").resize((gw, gh), Image.Resampling.BOX))
    labels = felzenszwalb(small, scale=260, sigma=1.1, min_size=max(10, round(gw * gh * 0.0015)))
    n = int(labels.max()) + 1
    area = np.bincount(labels.ravel(), minlength=n) / float(gw * gh)
    edges = [set(np.unique(e).tolist()) for e in (labels[0], labels[-1], labels[:, 0], labels[:, -1])]
    touch = {k: sum(k in e for e in edges) for k in set.union(*edges)}
    border = np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    most = int(np.bincount(border).argmax())   # 縁を一番長く占める塊が地（紙、空、背景の壁）。その色に近い塊も地
    ground = small[labels == most].reshape(-1, 3).mean(axis=0)
    backdrop = {most}
    for k, t in touch.items():   # 四辺に触れる塊と、二辺以上に触れて縁の色（紙・背景の地の色）に近い塊は、物ではなく地
        if t == 4 or (t >= 2 and np.abs(small[labels == k].reshape(-1, 3).mean(axis=0) - ground).max() < BACKDROP_NEAR):
            backdrop.add(k)
    a = small.astype(np.int16)
    light, chroma = a.mean(axis=2), a.max(axis=2) - a.min(axis=2)
    paper = (light > 235) & (chroma < 14)
    pmask, drawn = None, None
    if person is not None:
        pmask = np.asarray(Image.fromarray(np.asarray(person, bool).astype(np.uint8) * 255).resize((gw, gh), Image.NEAREST)) > 0
        pmask = ndimage.binary_dilation(pmask, iterations=2)   # 人物の縁のにじみの塊を、人物の外の物と数えない
        try:
            # 人物のいる絵で、行ごとの背景の色と変わらない塊（壁と床の継ぎ目の帯、脚の間に見える床）は物ではなく地。
            # 前は継ぎ目の帯と脚の間の床に物の当たりが付いた（手本の室内の人物 4 枚）。人のいない風景は草地が行の端まで続き、
            # 行ごとの背景と同じ色になるので、この見分けは人物のいる絵だけに使う
            from atelier.ai import subject_shape
            drawn = np.asarray(Image.fromarray(subject_shape.apart(base).astype(np.uint8) * 255).resize((gw, gh), Image.NEAREST)) > 0
        except Exception:   # noqa: BLE001  部品が無ければ前の見分けのまま
            drawn = None
    big, big_ids, small_union = [], set(backdrop), np.zeros((gh, gw), bool)
    for k in range(n):
        if k in backdrop or area[k] < OBJECT_LEAST / 4:
            continue
        m = labels == k
        if paper[m].mean() > 0.6:
            continue
        if pmask is not None and (pmask & m).sum() >= 0.3 * m.sum():
            continue
        if drawn is not None and drawn[m].mean() < BACKDROP_DRAWN:
            continue
        if area[k] >= OBJECT_BIG:
            big.append(m)
            big_ids.add(k)
        else:
            small_union |= m
    lab, nn = ndimage.label(small_union)
    masks = big + [lab == j for j in range(1, nn + 1)]
    masks = [m for m in masks if m.mean() >= OBJECT_LEAST]
    masks.sort(key=lambda m: -m.sum())
    out = []
    sx, sy = (w - 1) / max(1, gw - 1), (h - 1) / max(1, gh - 1)
    for m in masks[:OBJECTS_MOST]:
        ys, xs = np.nonzero(m)
        X, Y = xs * sx, ys * sy
        cx, cy = float(X.mean()), float(Y.mean())
        cov = np.cov(np.vstack([X - cx, Y - cy])) if len(X) > 2 else np.eye(2)
        vals, vecs = np.linalg.eigh(cov)
        u = vecs[:, int(np.argmax(vals))]
        v = np.array([-u[1], u[0]])
        pu, pv = (X - cx) * u[0] + (Y - cy) * u[1], (X - cx) * v[0] + (Y - cy) * v[1]
        length = float(pu.max() - pu.min())
        if not any(m is b for b in big) and len(X) * sx * sy / max(1.0, length) < THIN * min(w, h) and _between(m, labels, big_ids):
            continue   # 2 つの大きな塊（地か背景の大きな形）の境ににじんだ色の細い筋は、物ではない
        if not any(m is b for b in big) and ((xs.min() == 0 and xs.max() == gw - 1) or (ys.min() == 0 and ys.max() == gh - 1)):
            # 小さな塊を隣どうしでまとめた物が絵の端から端まで届くのは、1 つの物ではなく、絵全体（城と雪と岩、動物と光のにじみと
            # 床の影）がつながった塊。前はこの塊に外形・向きの軸・幅の軸を引き、絵の物と対応しない大きな輪と、絵を横切る線になった
            continue
        contours = find_contours(np.pad(m, 1).astype(float), 0.5)
        outline = []
        if contours:
            ring = max(contours, key=len)
            outline = [(float((x - 1) * sx), float((y - 1) * sy)) for y, x in ring]
            outline = sh.rdp(outline, 0.012 * min(w, h))
            if outline and outline[0] != outline[-1]:
                outline.append(outline[0])
        out.append({"box": (float(X.min()), float(Y.min()), float(X.max()), float(Y.max())), "center": (cx, cy),
                    "angle": round(math.degrees(math.atan2(u[1], u[0])), 1),
                    "axis": ((cx + pu.min() * u[0], cy + pu.min() * u[1]), (cx + pu.max() * u[0], cy + pu.max() * u[1])),
                    "cross": ((cx + pv.min() * v[0], cy + pv.min() * v[1]), (cx + pv.max() * v[0], cy + pv.max() * v[1])),
                    "length": float(pu.max() - pu.min()), "width": float(pv.max() - pv.min()),
                    "area": round(float(m.mean()), 4), "outline": outline})
    return out


def _object_lines(ob, add):
    """1 つの物の当たり: 形（塊の外形をならした閉じた線）、向き（主軸の端から端）、大きさ（主軸に直角な幅の端から端）。
    どれも目安の線（stroke_shapes.is_guide）で、線画の下敷きへは渡さない"""
    if len(ob["outline"]) >= 4:
        add(ob["outline"], "物の当たり")
    add(list(ob["axis"]), "物の向きの軸")
    if ob["width"] >= 2:
        add(list(ob["cross"]), "物の幅の軸")


def _between(m, labels, big_ids):
    """塊 m のすぐ外の 1 画素の輪の 7 割以上が大きな塊（地・背景の大きな形）で、そのうち 2 つ以上がそれぞれ輪の 2 割以上を占めるか。
    塊の境の色のにじみ（山と草地の境の筋）を見分ける。空の前の竿のように 1 つの塊に囲まれた細い物は、ここで落とさない"""
    import numpy as np
    from scipy import ndimage
    ring = ndimage.binary_dilation(m) & ~m
    if not ring.any():
        return False
    ids, counts = np.unique(labels[ring], return_counts=True)
    total = counts.sum()
    share = {int(i): c / total for i, c in zip(ids, counts) if int(i) in big_ids}
    return sum(share.values()) >= 0.7 and sum(v >= 0.2 for v in share.values()) >= 2

