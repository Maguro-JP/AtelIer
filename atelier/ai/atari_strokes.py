"""アタリを、色鉛筆のストロークの並び（骨組みの線とパースの線）として作る。

前のアタリは、土台の部位の輪郭を部位ごとの色で塗った絵（atari_guides.derived_atari の絵）で、人物のまわりを色の点々の輪が
囲むだけだった。中心線も 14 画素おきの破線だった。アタリは形と位置の骨組みを測って引く線と、パースの線
（docs/knowledge/tech/rough-and-atari.md）。1 色の水色の色鉛筆で、どれもつながった線として並べる。服や体の輪郭は描かない
（手・足だけは、大きさと位置の目安として、領域そのものの輪郭を引く。頭は円と十字）。

人物の骨組み（body_frame.measure の kind="figure"。土台の体の 17 点から作った物）があるときは、
頭身の区切り → 頭の形と十字 → 中心線 → 肩と腰の線 → 腕と脚の軸 → 関節の印 → 手と足 → パースの線、の順。
腕・脚は点のそろった側だけを描き、そろわない側は引かずに訳を残す。
骨組みが無いとき（kind="mass"。物・動物・風景の頼みも）は、主役の塊そのものの輪郭・中心の印・パースの線だけを描く。
ただし部位分けの番号（labels）を渡されれば、部位の塊から測った骨組みを描く（測れた物だけ。腕は腕の塊が胴と分かれたときだけ）。

図形の当てはめはしない（利用者の決まり: 「ラフ画を図形で描こうとするの不快。勿論アタリも不快」）。
手・足・主役は、読み取った領域そのものの輪郭を線で描く（楕円・台形・矩形を式や比から作らない）。
ただし頭だけは、利用者の設計「頭の円と十字」に従い、測った頭の枠に収まる円（楕円）で描く（2026-12-12）。
関節は、点の上に十字の印を引く。領域が読めない部位は、図形で埋めずに描かず、訳を残す。

パースの線（decisions 486 と F97 の取りまとめの決まり）:
- 目の高さと地面は水平に引く。目の高さは地平線（phase_tools.horizon）が読めればその高さ。読めなければ、人物は首の付け根の
  少し下、骨組みが無いときは主役の枠の上寄りに置き、仮に置いた物として assumed に残す（顔の目の行に置くと、頭の十字・横と
  重なり、頭の形の真ん中を横切った）。地面は足の裏の高さ。測れなければ引かずに訳を残す
- 消失点へ向かう線は、背景の斜めの直線 2 本から消失点を測れたときだけ、測った 2 本を引く。測れないときは引かない。
- 床の四角は置かない。足元の四角は、測った物ではなく消失点を仮に置いて作る当てはめで、絵と合わないことがあった
  （前は二点透視の床の菱形を仮に引いたが、正面の部屋（一点透視）の絵でも 45 度に回した床になった）。
  床については、足の裏で測った地面の線だけを引く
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


EYE_BELOW_NECK = 0.3    # 地平線を測れないときの目の高さ: 首の付け根から頭の高さの 0.3 倍下（人の目の高さで見た絵の見当、
                        # CLIP STUDIO TIPS 4451 の「首の付け根より少し下」。0.3 は私の推測。あおりや俯瞰では当たらない）
MASS_EYE_SHARE = 0.2    # 体の点が無いときの目の高さの仮の置き場: 主役の枠の上から高さの 0.2 倍（私の推測。仮に置いた物として残す）
AXIS_TICK = 0.25        # 体の点が無いときの中心の印の長さ（主役の高さの 1/6 を頭の高さの代わりにした倍。私の推測）


GUIDE_PRESSURE = 0.9   # 長い真っ直ぐな目安の線の一定の筆圧（強めの 0.75〜1.0 の間。担当の推測）
FLOOR_SIDE = 0.25    # 頭身の区切りの縦線は、人物の箱から頭の高さのこの倍だけ外に置く（私の推測）


def _region_loop(mask, box, U):
    """枠の中にある形の一番大きな塊そのものの輪郭（閉じた輪の点の列）。図形（楕円・台形・矩形）は当てはめない。
    mask は絵全体の真偽の配列、box は (x0, y0, x1, y1)、U は大きさの単位（落とす凹凸の目安）。読めなければ []"""
    import numpy as np
    from scipy import ndimage
    if mask is None:
        return []
    m = np.asarray(mask, bool)
    x0, y0 = max(0, int(round(box[0]))), max(0, int(round(box[1])))
    x1, y1 = min(m.shape[1], int(round(box[2]))), min(m.shape[0], int(round(box[3])))
    if x1 - x0 < 3 or y1 - y0 < 3:
        return []
    region = m[y0:y1, x0:x1]
    if not region.any():
        return []
    lab, n = ndimage.label(region)
    if n > 1:
        sizes = ndimage.sum(region, lab, range(1, n + 1))
        region = lab == (int(np.argmax(sizes)) + 1)
    ring = sh.trace(region)
    if len(ring) < 4:
        return []
    ys, xs = np.nonzero(region)
    ext = min(int(xs.max()) - int(xs.min()) + 1, int(ys.max()) - int(ys.min()) + 1)
    # 小さい塊（手・足）は、落とす凹凸の大きさを塊の小さい方の辺の 1/4 で止める（基準のままだと輪が潰れる）
    simple = sh.rdp(ring + [ring[0]], min(0.07 * U, 0.25 * ext))[:-1]
    if len(simple) < 3:
        return []
    # 角を丸める前に辺を 2 分割して点の間隔を詰める（頂点の少ない輪は、角の切り落としで幅が縮む）
    dense = []
    for a, b in zip(simple, simple[1:] + simple[:1]):
        dense.append(a)
        dense.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    soft = sh.chaikin(dense, closed=True, times=3)
    return [(x + x0, y + y0) for x, y in soft + [soft[0]]]


def head_circle(x0, top, x1, chin):
    """頭の円（楕円）: 枠に収まる、閉じた 1 周の輪。アタリの頭は円と十字で取る（利用者の設計）。
    塊そのものの輪郭で描くと、顎の所で平らに切れ、ポニーテールやゴーグルで形が崩れ、頭の円に見えなかった"""
    return sh.ellipse((x0 + x1) / 2, (top + chin) / 2, max(1.0, (x1 - x0) / 2), max(1.0, (chin - top) / 2), n=64)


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
            # 目の高さは顔の目の行ではない（顔の十字・横と重ね、頭の形の真ん中を横切った）。首の付け根の少し下に置く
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
        persp["assumed"].append("目の高さ（体の点も地平線も無いので、主役の枠の上寄りに仮に置きました）")
        persp["unread"].pop("eye_level", None)
        if "eye_level" not in persp["drawn"]:
            persp["drawn"].append("eye_level")
    return persp


def strokes(base, frame, persp=None, labels=None):
    """土台と目印から、アタリの色鉛筆のストロークを描く順に返す。返すのは (ストローク, 内訳)。
    内訳: {"drawn": [描いた線の what], "unread": {線: 引かなかった訳}, "assumed": [仮に置いた物], "count", "perspective"}。
    perspective の drawn は実際に引いたパースの線だけにする（記録と絵を食い違わせない）"""
    w, h = base.size
    lw = max(MIN_WIDTH, min(w, h) * WIDTH_SHARE)
    out, unread = [], {}

    def add(pts, what, flat=None):
        # 色鉛筆の線は、測って引く線なので強めに（私の推測）。長い真っ直ぐな目安の線（頭身の区切り・地面・目の高さ）は筆圧を一定にする:
        # 筆圧で太さが変わる筆では、長い線の途中で太さが段になって変わり、縮めて見ると線が切れて見えた
        out.append(sh.stroke(TOOL, COLOR, lw, pts, what, w, h, low=0.75, high=1.0, flat=flat))

    persp = perspective(base, frame, persp)
    assumed = list(persp.get("assumed") or [])
    skeleton = None
    body = _body_mask(frame, w, h)
    if frame.get("kind") == "figure":
        _figure(frame, add, unread, w, h, lw, body)
    else:
        missing = [u for u in (frame.get("unread") or []) if u.startswith("体の点")]
        missing = missing[0] if missing else "体の点が読めません"
        sbox = frame.get("subject_box")
        skeleton = _parts_figure(labels, add, unread, w, h, lw) if labels is not None else None
        if skeleton is not None:   # 体の点が無くても部位分けが読めた: 部位の塊から測った骨組み（測れた物だけ）
            unread["人物の骨組み"] = missing + "。部位分けの塊から測った骨組みだけを描きました"
        elif sbox is not None:
            unread["人物の骨組み"] = missing + "。骨組みを描かず、主役の形と中心の印だけにしました"
            bx0, by0, bx1, by1 = sbox
            loop = _region_loop(frame.get("subject"), sbox, (by1 - by0) / 6)
            if loop:
                add(loop, "主役の形")
            else:
                unread["主役の形"] = "主役の形を読めません"
            cx, t = (bx0 + bx1) / 2, AXIS_TICK * (by1 - by0) / 6
            # 中心は主役の上下の縁に短い印だけ（主役を頭から足まで縦に割る線にしない）
            add([(cx, by0 - t), (cx, by0 + t)], "中心の印")
            add([(cx, by1 - t), (cx, min(h - 1.0, by1 + t))], "中心の印")
        else:
            unread["人物の骨組み"] = missing + "。骨組みを描かず、主役の形と中心の印だけにしました"
            unread["主役の形"] = "主役の形を背景と分けられません"
    # パースの線
    drawn_p = []
    eye = persp.get("eye_level") if "eye_level" in persp["drawn"] else None
    ground = persp.get("ground") if "ground" in persp["drawn"] else None
    if ground is not None:
        add(_row_line(w, ground["row"]), "地面", flat=GUIDE_PRESSURE)
        drawn_p.append("ground")
    else:
        unread["地面"] = persp["unread"].get("ground", "足元を測れません")
    if eye is not None:
        # 目の高さの線は、画面の端から端まで 1 本の水平な線（アタリは目安の線なので、人物の上を通ってよい）。
        # 前は人物の上で切っていたが、切れ目で線が何本にも分かれ、目安の線として読みにくかった（調べ物の決まり: 画面の幅の 90% 以上）
        add(_row_line(w, eye["row"]), "目の高さ", flat=GUIDE_PRESSURE)
        drawn_p.append("eye_level")
    else:
        unread["目の高さ"] = persp["unread"].get("eye_level", "目の高さを測れません")
    segs = (persp.get("vanish") or {}).get("segments") or [] if "vanish" in persp["drawn"] else []
    if segs:
        for sg in segs:   # 背景の斜めの直線から測った消失点へ向かう線（decisions 486）
            add([(sg[0], sg[1]), (sg[2], sg[3])], "消失点への線")
        drawn_p.append("vanish")
    else:
        persp["unread"].setdefault("vanish", "背景に測れる斜めの直線が無いので、消失点を測れません")
    # 床の四角は置かない（消失点を仮に置いて四角を作る当てはめになる。引くのは地面の線と、
    # 背景から測れた消失点への線だけ）
    unread["床の四角"] = "床の形は土台から線で読めないので、四角を当てはめず置きません"
    persp["drawn"] = drawn_p
    persp["assumed"] = assumed
    drawn = []
    for s in out:
        if s["what"] not in drawn:
            drawn.append(s["what"])
    return out, {"drawn": drawn, "unread": unread, "assumed": assumed, "count": len(out), "perspective": persp,
                 **({"skeleton": skeleton} if skeleton is not None else {})}


PART_LEAST = 0.0005   # 部位分けの塊とみる、絵の面積に対するこの割合（これより小さい番号の欠片は読めなかったことにする。担当の推測）
# 部位分けの番号（tools/gen/edit.py の LABELS）。左右の向きは rough_blocks.LABEL_TO_BLOCK の靴と同じにする
PART_HEAD, PART_FACE, PART_HAT = 2, 11, 1
PART_TORSO = (4, 7)            # 上着、ワンピース
PART_LOWER = (5, 6, 7)         # スカート、ズボン、ワンピース
PART_LEGS = {"右": 12, "左": 13}
PART_FEET = {"右": 9, "左": 10}
PART_ARMS = {"右": 14, "左": 15}


def _parts_figure(labels, add, unread, w, h, lw):
    """体の点が無いときの骨組みを、部位分けの塊から測って引く: 頭の形と十字、首から腰の中心線、肩の線、腰の線、脚の軸、足。
    腕は腕の塊が胴と分かれて読めたときだけ。測れなかった物は引かず、訳を残す（でたらめな骨組みを描かない）。
    頭と胴の塊が両方読めなければ None（主役の形と中心の印に戻る）。返すのは測った物の名前と出どころ"""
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
    # 頭の円と十字: 頭（髪・顔・帽子）の塊の枠に収まる円（楕円）。十字の縦は顔の塊の真ん中（顔の向き）、
    # 横は頭の形の真ん中
    ys, xs = np.nonzero(head)
    x0, top, x1, chin = float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1)
    add(head_circle(x0, top, x1, chin), "頭の形")
    face = part([PART_FACE])
    fx = float(np.nonzero(face)[1].mean()) if face is not None else (x0 + x1) / 2
    add([(fx, top), (fx, chin)], "十字・縦")
    add([(x0, (top + chin) / 2), (x1, (top + chin) / 2)], "十字・横")
    measured.append("頭")
    # 中心線: 胴の塊の上の端の真ん中（首）から、下の服の上の端の真ん中（腰）まで
    ty, tx = np.nonzero(torso)
    t_top, t_bot = int(ty.min()), int(ty.max())

    def mid_of(mask, row):
        cols = np.nonzero(mask[row])[0]
        return float(cols.mean()) if len(cols) else None
    neck = (mid_of(torso, t_top), float(t_top))
    lower = part(list(PART_LOWER))
    hip_row = int(np.nonzero(lower)[0].min()) if lower is not None else t_bot
    hip_x = mid_of(lower if lower is not None else torso, hip_row)
    add([neck, (hip_x, float(hip_row))], "中心線")
    # 肩の線: 胴の塊の上から 1 割の行の幅。腰の線: 下の服の上の端の行の幅
    sh_row = t_top + max(1, int(round(0.1 * (t_bot - t_top))))
    for name, mask, row in (("肩の線", torso, sh_row), ("腰の線", lower if lower is not None else torso, hip_row)):
        cols = np.nonzero(mask[min(h - 1, row)])[0]
        if len(cols) >= 2:
            add([(float(cols.min()), float(row)), (float(cols.max()), float(row))], name)
            measured.append(name)
        else:
            unread[name] = "部位分けの塊の幅を測れません"
    # 脚の軸: 脚の塊の上の端の真ん中から下の端の真ん中まで。足: 靴の塊そのものの輪郭（台形を当てはめない）
    for s in ("右", "左"):
        leg = part([PART_LEGS[s]])
        if leg is None:
            unread[f"{s}脚の軸"] = "部位分けで脚の塊が読めません"
        else:
            ly = np.nonzero(leg)[0]
            add([(mid_of(leg, int(ly.min())), float(ly.min())), (mid_of(leg, int(ly.max())), float(ly.max()))], f"{s}脚の軸")
            measured.append(f"{s}脚")
        foot = part([PART_FEET[s]])
        if foot is None:
            unread[f"{s}足"] = "部位分けで靴の塊が読めません"
        else:
            fy, fx_ = np.nonzero(foot)
            b = (float(fx_.min()), float(fy.min()), float(fx_.max() + 1), float(fy.max() + 1))
            loop = _region_loop(foot, b, chin - top)
            if loop:
                add(loop, f"{s}足")
                measured.append(f"{s}足")
            else:
                unread[f"{s}足"] = "靴の形を部位分けの塊から読めません"
    # 腕: 腕の塊（袖から出た腕）が胴と分かれて読めたときだけ、その塊の長い向きの軸
    for s in ("右", "左"):
        arm = part([PART_ARMS[s]])
        if arm is None:
            unread[f"{s}腕の軸"] = "袖と胴が 1 つの塊で、腕を分けて読めません"
            continue
        ay, ax = np.nonzero(arm)
        P = np.stack([ax, ay], axis=1).astype(float)
        c = P.mean(axis=0)
        vals, vecs = np.linalg.eigh(np.cov((P - c).T) + np.eye(2) * 1e-6)
        u = vecs[:, 1]
        proj = (P - c) @ u
        add([tuple(c + u * float(proj.min())), tuple(c + u * float(proj.max()))], f"{s}腕の軸")
        measured.append(f"{s}腕")
    return {"source": "parts", "measured": measured}


def _figure(frame, add, unread, w, h, lw, body):
    """人物の骨組みの線（体の 17 点から作った目印と、主役の形から読んだ頭・手・足の輪郭を使う）"""
    H, W = frame["head_h"], frame["head_w"]
    x0, top, x1, chin = frame["head_box"]
    bottom = frame["bottom"]
    sx0 = frame["subject_box"][0]
    # 1. 頭身の区切り: 人物の左の外に縦の目安線と、頭の高さおきの横の区切り
    rx = max(lw * 3, sx0 - FLOOR_SIDE * H - W * 0.25)   # 主役の形（人物の箱の外 FLOOR_SIDE）と重ならない所
    # 縦の目安線は長い真っ直ぐな線なので、他の目安の線と同じく筆圧を一定にする（筆圧で点の太さが刻みをまたぐ所で、太さが段になった）
    add([(rx, top), (rx, min(h - 1.0, bottom))], "頭身の区切り", flat=GUIDE_PRESSURE)
    end = min(h - 1.0, bottom)
    k = 0
    while top + k * H <= end + 0.05 * H:   # 区切りは足の裏（地面）より下へ出さない
        y = min(top + k * H, end)
        add([(rx - W * 0.15, y), (rx + W * 0.15, y)], "頭身の区切り")
        k += 1
    # 2. 頭の円と十字: 測った頭の枠（髪を含むてっぺんから顎まで、髪の端から端まで）に収まる円（楕円）
    add(head_circle(x0, top, x1, chin), "頭の形")
    nx = frame["nose_x"]
    add([(nx, top), (nx, chin)], "十字・縦")
    add([(x0, frame["eye_y"]), (x1, frame["eye_y"])], "十字・横")
    # 3. 中心線: 首の付け根から股まで、背骨に沿って
    shs, hps = frame["shoulders"], frame["hips"]
    chest = ((shs["右"][0] + shs["左"][0]) / 2, (shs["右"][1] + shs["左"][1]) / 2)
    hip = ((hps["右"][0] + hps["左"][0]) / 2, (hps["右"][1] + hps["左"][1]) / 2)
    add(sh.spline([frame["neck"], ((chest[0] + hip[0]) / 2, (chest[1] + hip[1]) / 2), hip, frame["crotch"]]), "中心線")
    # 4. 肩の線と腰の線（短いときは関節の印だけ）
    for name, pair in (("肩の線", shs), ("腰の線", hps)):
        a, b = pair["右"], pair["左"]
        if math.hypot(b[0] - a[0], b[1] - a[1]) >= SHORT_LINE * W:
            add([a, b], name)
        else:
            unread[name] = "横向きで線が短いので、関節の印だけにしました"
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
    # 6. 関節の印: 点の上に十字の印を引く（丸を当てはめない）
    r = max(lw * 2, H * JOINT_TICK)
    for joint, store in (("肩", shs), ("肘", E), ("手首", WR), ("腰", hps), ("膝", K), ("足首", A)):
        for s in ("右", "左"):
            c = store.get(s)
            if c is not None:
                add([(c[0] - r, c[1]), (c[0] + r, c[1])], f"{s}{joint}の印")
                add([(c[0], c[1] - r), (c[0], c[1] + r)], f"{s}{joint}の印")
    # 7. 手と足は、枠の中の主役の形の塊そのものの輪郭（楕円・台形を当てはめない。読めなければ描かずに訳を残す）
    for s in ("右", "左"):
        b = frame["hands"].get(s)
        if b is not None:
            loop = _region_loop(body, b, H)
            if loop:
                add(loop, f"{s}手")
            else:
                unread[f"{s}手"] = "手の形を主役の形から読めません"
    for s in ("右", "左"):
        b = frame["feet"].get(s)
        if b is not None:
            loop = _region_loop(body, b, H)
            if loop:
                add(loop, f"{s}足")
            else:
                unread[f"{s}足"] = "足の形を主役の形から読めません"


def _body_mask(frame, w, h):
    """人物（主役）の形の画素の真偽。無ければ None"""
    import numpy as np
    m = frame.get("mask") if frame.get("kind") == "figure" else frame.get("subject")
    if m is None:
        return None
    m = np.asarray(m, bool)
    return m if m.shape == (h, w) else None
