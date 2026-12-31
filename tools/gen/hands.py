"""絵の中の手を測る。指が何本あるか、どこから生えているか、長さの釣り合いを数字で出す。

目で見る検品（checker）は、指の溶けや付け根のずれを見落とし、崩れた手を「5本」と数えて通した
（2026-10-15 の鬼娘。親指が手首から生え、指の付け根がばらばらだった）。そこで、手の関節 21 点を読む模型
（MediaPipe の手の模型、Apache-2.0。.cache/gen/mediapipe に置く）で関節の位置を読み、
  - 模型が読んだ指の線の上に、本当に手の色があるか（無ければ、その指は描かれていない・ずれている）
  - 指どうしの長さの比、手のひらと中指の比、親指の長さ
を測って、決まりの範囲（下の NORMS）と比べる。模型は「手らしい形」に寄せて点を置くので、
点の比だけでは崩れが隠れる。絵の色と突き合わせる所が肝心。

手を指先が上になる向きに回してから読ませる（下向きのまま読ませると、点が手の外に散った）。

  python3 tools/gen/hands.py <絵> --hand x0,y0,x1,y1:角度 [--hand ...]
  python3 tools/gen/hands.py <絵> --auto
--auto は手のひらを探す模型（hand_detector.tflite）で枠と角度を出し、見つからなければ肘と手首から見当する。
角度は、指先が上を向くまでに絵を回す角度（度。指先が下なら 180）。
--auto は肘と手首（tools/gen/joints.py）から枠と角度を出す。手は前腕の延長に付くので、手首から前腕の向きへ
前腕の 0.5 倍進んだ所を中心、前腕の 1.1 倍を一辺にする。握った手や手首を強く曲げた手では外れうるので、
外れた枠は .hand*.png の赤い線で見て、--hand で指定し直す。
"""
from __future__ import annotations

import cdhome
import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
MODEL = cdhome.HOME / "gen" / "mediapipe" / "hand_landmarks_detector.tflite"
FINGERS = {"thumb": [1, 2, 3, 4], "index": [5, 6, 7, 8], "middle": [9, 10, 11, 12], "ring": [13, 14, 15, 16],
           "pinky": [17, 18, 19, 20]}
EDGES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (0, 9), (9, 10), (10, 11), (11, 12),
         (0, 13), (13, 14), (14, 15), (15, 16), (0, 17), (17, 18), (18, 19), (19, 20), (5, 9), (9, 13), (13, 17)]
# 中指の長さ（付け根から先まで）を 1 とした比。3D の素体の手（tools/engine/pose_stand.py --hand L --twist 60、
# 手の甲を正面に向けた立ち姿）で測った値 palm 1.30・thumb 0.98・index 0.86・ring 0.88・pinky 0.72・手の色 5 本とも 1.0、
# 手らしさ 0.82 を中心に幅を持たせた。親指は付け根の関節（手首の近く）から数えるので、中指とほぼ同じ長さになる。
# cover は指の線の上で手の色だった割合。崩れた鬼娘の手は人差し指 0.42・薬指 0.67 で、ここで外れた
NORMS = {"presence": (0.8, 1.01), "thumb": (0.8, 1.12), "index": (0.80, 1.0), "ring": (0.85, 1.02),
         "pinky": (0.55, 0.85), "palm": (0.85, 1.35), "cover": (0.85, 1.01)}
# v3: 手のひら・人差し指・薬指・小指の比の範囲を、崩れていない手の値が入る幅まで広げる。上半身の近い構図では、指の向きで
# 長さが縮んで見え、崩れていない手の値（決める用の見本で、手のひら 0.61〜3.38、人差し指 0.77〜1.47、薬指 0.70〜1.74、小指 0.87〜1.64）が
# 崩れた手の値と重なって、崩れていない手を崩れと読んでいた（固定の見本 library/handqc、run 46243214021）。
# 親指の比は、指の分かれていない塊の手を捕まえる唯一の項目なので変えない。
# 既定にはしない（RULES の注釈）。縮んで見える長さは閾値ではなく測り方で直す
NORMS_V3 = dict(NORMS, index=(0.75, 1.5), ring=(0.7, 1.75), pinky=(0.55, 1.7), palm=(0.6, 3.4))   # 決める用の見本だけで決めた

# これより低い手らしさは「読めない」として、崩れとは別に返す。try の絵で、袖に隠れた手・布だけの枠は 0.0〜0.15、
# 写っている手は 0.74〜0.96 だった
READABLE = 0.5
_IT = None


class Unavailable(RuntimeError):
    """手の模型か、それを読む部品（ai-edge-litert）が無い。崩れではなく「読めない」として扱う"""


def _litert():
    try:
        from ai_edge_litert.interpreter import Interpreter
    except ImportError as e:
        raise Unavailable("手の模型を読む部品 ai-edge-litert が無い（sh tools/gen/setup.sh で入る）") from e
    return Interpreter


def _model(path):
    if not path.exists():
        raise Unavailable(f"手の模型 {path.name} が無い（sh tools/gen/setup.sh で入る）")
    return str(path)


def _interp():
    global _IT
    if _IT is None:
        _IT = _litert()(_model(MODEL))
        _IT.allocate_tensors()
    return _IT


def landmarks(img):
    """正方形に余白を足して 224 に縮め、関節 21 点（448 画素の座標）と、手らしさ（0〜1）を返す"""
    it = _interp()
    w, h = img.size
    s = max(w, h)
    sq = Image.new("RGB", (s, s), img.getpixel((0, 0)))
    sq.paste(img, ((s - w) // 2, (s - h) // 2))
    x = np.asarray(sq.resize((224, 224), Image.LANCZOS), np.float32)[None] / 255.0
    it.set_tensor(it.get_input_details()[0]["index"], x)
    it.invoke()
    out = {d["name"]: it.get_tensor(d["index"]) for d in it.get_output_details()}
    return sq.resize((448, 448), Image.LANCZOS), out["Identity"].reshape(21, 3)[:, :2] * 2, float(out["Identity_1"].ravel()[0])


def length(lm, ids):
    return float(sum(np.linalg.norm(lm[ids[i + 1]] - lm[ids[i]]) for i in range(len(ids) - 1)))


SHADE_LEAST = 0.4   # 手の色: 手のひらの明るさのこの倍まで暗い所は、影の掛かった肌として手の色に数える（私の推測）
LIGHT_MOST = 1.2   # 手の色: 手のひらの明るさのこの倍まで明るい所は、光の当たった肌として手の色に数える（私の推測）
HUE_MOST = 0.03     # 手の色: 色の比率（r/和、g/和）の差がこれ以内なら、同じ肌の色とみる（私の推測）
# 検品の決まりの版。"v1" は前の決まり（台で前と後を同じ絵で比べるために残す）。
# "v3"（比の範囲を広げる）と "v4"（手の色の外れた指 1 本を崩れにしない、3 本の線で 4 本と数える）も、台で前と後を
# 比べるためだけに残し、既定にしない。どちらも崩れていない手の読み違いに合わせて閾値を緩めた物で、手のひらの比 2.5 の手、
# 指 1 本が服の色に溶けた手、指先の側の 2 本の線で 5 本と読める 6 本指の手を崩れとして出さずに通した。
# 誤った検品は閾値を動かさずに測り方を直して消す（docs/knowledge/decisions.md の 2026-11-28）
RULES = "v2"
COLOR_RULE = "shade"   # 手の色の比べ方。"shade" は明るさの違いを許して色合いで比べる。"rgb" は前の比べ方（RGB の差の和 < 90）


def on_skin(px, palm_col, rule=None):
    """1 つの画素が手の色か。前は RGB の差の和だけで比べていて、影の掛かった肌や握った手の内側を
    手の色でないと読み、崩れていない手を崩れにした（run 46192219280 の握った手で、親指の手の色 0.67）"""
    rule = rule or COLOR_RULE
    px = np.asarray(px, float)
    pc = np.asarray(palm_col, float)
    if rule == "rgb":
        return np.abs(px - pc).sum() < 90
    if np.abs(px - pc).sum() < 90:
        return True
    lp, lc = px.sum(), pc.sum()
    if lc <= 0 or lp <= 0:
        return False
    ratio = lp / lc
    if not SHADE_LEAST <= ratio <= LIGHT_MOST:
        return False
    hp, hc = px[:2] / lp, pc[:2] / lc
    return bool(np.abs(hp - hc).max() <= HUE_MOST)


def measure(img, rule=None):
    sq, lm, presence = landmarks(img)
    a = np.asarray(sq).astype(float)
    # 手のひらの色は指の付け根の 4 点で取る。手首の点は袖口に乗りやすく、手首との中点では袖の色を手の色と取り違えた
    palm_pts = lm[list(FAN)]
    if not np.isfinite(presence) or not np.isfinite(lm).all():
        return {"presence": 0.0}, ["読めない: 手の関節の座標が不正です"], sq
    # 負の座標は反対側の画素を読み、右端・下端の外は例外になって検品全体が止まる。
    # 画素を端に寄せず、手の色を取れない枠を既存の「読めない手」として差し戻す。
    h, w = a.shape[:2]
    if (palm_pts < 0).any() or (palm_pts >= (w, h)).any():
        return {"presence": round(presence, 2)}, ["読めない: 手のひらが検品の枠から外れています"], sq
    palm_col = np.median([a[int(p[1]), int(p[0])] for p in palm_pts], axis=0)

    def on_hand(p):
        x, y = int(np.clip(p[0], 0, 447)), int(np.clip(p[1], 0, 447))
        return on_skin(a[y, x], palm_col, rule)

    lens = {k: length(lm, v) for k, v in FINGERS.items()}
    mid = lens["middle"] or 1.0
    m = {"presence": round(presence, 2), "palm": round(float(np.linalg.norm(lm[9] - lm[0])) / mid, 2)}
    for k in ("thumb", "index", "ring", "pinky"):
        m[k] = round(lens[k] / mid, 2)
    # 指の線（付け根から先の手前 1 割まで）の上で手の色だった割合。先端は輪郭の線に乗るので外す
    m["cover"] = {k: round(float(np.mean([on_hand(p) for p in np.linspace(lm[v[0]], lm[v[0]] + (lm[v[-1]] - lm[v[0]]) * 0.9, 24)])), 2)
                  for k, v in FINGERS.items()}
    m["fingers"] = count_fingers(a, lm, palm_col)
    bad = []
    # 手らしさが低いときは、枠に手が写っていない（袖や布に隠れた、枠が外れた）。点はでたらめなので比を崩れとして数えない
    if presence < READABLE:
        return m, ["読めない: 手らしさ " + str(m["presence"])], _overlay(sq, lm)
    # 手のひらが中指の半分より短いのは、点が指の上につぶれた読み（カップを包んで重なった両手で 0.23、0.46）
    if m["palm"] < 0.5:
        return m, ["読めない: 点がつぶれた（手のひら " + str(m["palm"]) + "）"], _overlay(sq, lm)
    # 長さの比は伸びた指でしか測れない。折った指は絵の上で短く見え、ピースの薬指（0.56）を短すぎると数えた。
    # 付け根から先までの直線が、関節をたどった長さの 9 割に満たない指は折れているとして比べない
    bent = {k for k, v in FINGERS.items() if np.linalg.norm(lm[v[-1]] - lm[v[0]]) < 0.9 * (length(lm, v) or 1.0)}
    m["bent"] = sorted(bent)
    # 閉じた手で長さの比を比べない直しは入れない。指の分かれていない塊の手も、曲げた指 4 本と読まれて閉じた手に
    # なり、親指の比の崩れが消えて見逃した（run 46204453024 の種 2 の手 2）
    closed = False
    for k, (lo, hi) in (NORMS_V3 if RULES in ("v3", "v4") else NORMS).items():
        vals = m[k].items() if isinstance(m[k], dict) else [(k, m[k])]
        if k in bent:
            continue
        if closed and k in ("thumb", "index", "ring", "pinky", "palm"):
            continue
        for name, v in vals:
            # 折った指は指の線が握った物や手のひらの上を通るので、指の色も比べない（剣の柄を握った手の 5 本が 0.0〜0.29 だった）
            if k == "cover" and name in bent:
                continue
            if not lo <= v <= hi:
                bad.append(f"{name}{'の手の色' if k == 'cover' else ''} {v}（{lo}〜{hi}）")
    # v4: 手の色は、指 2 本以上が外れたときだけ崩れとする。1 本だけ外れるのは、袖・持った物・影が 1 本の指に掛かったときが
    # 多く、崩れていない手を崩れと読んでいた（固定の見本の決める用で、1 本だけ外れた手は崩れていない手 7・崩れた手 2。
    # 崩れた手 2 はどちらもほかの項目でも捕まる）
    if RULES == "v4":
        color = [b for b in bad if "の手の色 " in b]
        if len(color) == 1:
            bad.remove(color[0])
    # 指の数。模型の点はいつも 5 本に置くので、点の数では数えられない（6 本指の絵でも 5 本と読む）。
    # 指の付け根から先を横に切り、付け根から先まで続く手の色の筋を数える（count_fingers）。数えられなければ何も言わない
    n = m["fingers"]
    if n["count"] is not None and n["count"] > 4:
        bad.append(f"指が多い（親指の外に {n['count']} 本。4 本のはず）")
    # 足りないと言うのは、指どうしが指 1 本の幅より離れていて、重なって隠れた指が無いと言えるときだけ。
    # 横から見た手や重ねた手は指が隠れるので、3 本に見えても崩れとは限らない（腰に当てた手、重ねた両手）
    elif n["count"] is not None and n["count"] < 4 and not bent and n.get("apart", 0) >= 1.0:
        bad.append(f"指が足りない（親指の外に {n['count']} 本。4 本のはず）")
    if n.get("fused") and not bent:
        bad.append("指がくっついている（指 2 本分の幅の塊）")
    # 足りないとは言い切れない 3 本以下（指どうしが近い）と、伸ばした指を数えられない手も、崩れとして直す。
    # 読めない手を「崩れが無い」として通すと、4 本指の手やくっついた指が検品を逃れた。握った手（折った指）は数えないのが正しいので外す
    elif n["count"] is not None and n["count"] < 4 and not bent:
        if not any(b.startswith("指が足りない") for b in bad):
            bad.append(f"指を数えきれない（親指の外に {n['count']} 本しか見えない。指が足りないか重なっている）")
    elif n["count"] is None and not bent and not n.get("fused") and "曲げた指" not in n.get("reason", ""):
        bad.append(f"指を数えられない（{n.get('reason') or '読めない'}）")
    if n.get("ghost"):
        bad.append(f"指の間に薄い指がある（{n['ghost']} 本。余分な指が透けて描かれている）")
    return m, bad, _overlay(sq, lm)


FAN = (5, 9, 13, 17)        # 人差し指〜小指の付け根
CUTS = (0.3, 0.4, 0.5, 0.6, 0.7)   # 付け根から指先までのどこで切るか（割合）


def _sample(a, xy):
    """xy（x, y の並び）の上の色を、隣の 4 画素から重みを付けて取る"""
    h, w = a.shape[:2]
    x = np.clip(xy[:, 0], 0, w - 1.001)
    y = np.clip(xy[:, 1], 0, h - 1.001)
    x0, y0 = x.astype(int), y.astype(int)
    fx, fy = (x - x0)[:, None], (y - y0)[:, None]
    return (a[y0, x0] * (1 - fx) * (1 - fy) + a[y0, x0 + 1] * fx * (1 - fy)
            + a[y0 + 1, x0] * (1 - fx) * fy + a[y0 + 1, x0 + 1] * fx * fy)


FAINT = 0.03   # 肌と似た色の壁の前の輪郭線とみる、両側より暗い割合（本物の模型の手で 0.03〜0.09。壁と肌のむらは 0.01 まで）


def _hue_step(col, palm_col, least):
    """1 本の筋が、手のひらと同じ赤みの側と、赤みの無い側に分かれるなら、その境の位置。分かれなければ None。
    指の影や光では、赤みは筋の中でなだらかに変わる。両側の赤みの差が手のひらの半分を超える境だけで切る"""
    warm = float(palm_col[0] - palm_col[2])
    least = max(3, int(np.ceil(least)))
    if warm < WARM_LEAST or len(col) < 2 * least:
        return None
    red = (col[:, 0] - col[:, 2]) / warm
    best = None
    for k in range(least, len(red) - least + 1):
        a, b = float(np.median(red[:k])), float(np.median(red[k:]))
        if max(a, b) >= WARM_SHARE and min(a, b) < 0.5 and abs(a - b) > 0.5:
            gap = abs(float(red[:k].mean() - red[k:].mean()))
            if best is None or gap > best[0]:
                best = (gap, k)
    return None if best is None else best[1]


def _strips(a, lm, t, palm_col, tol, ext=1.0, depth=0.07):
    """指の扇を横に切る 1 本の線の上で、両側を区切られた手の色の筋（中心と幅）を返す。
    線は 4 本の指の点（付け根から指先へ t の所）を結び、両端の指から指 1 本分だけ外へ延ばす。
    筋を区切るのは、手の色でない所と、両側より暗い谷（アニメの絵の指の間の線）。
    線の端に触れた筋は数えない。指の外に重なった体の肌や同じ色の髪は、輪郭の線の外で端まで続くので、
    ここで落ちる（前の数え方は、手の色の続く所を全部数え、4 本指の手を 5〜6 本と数えた）"""
    pts = np.array([lm[k] + (lm[k + 3] - lm[k]) * t for k in FAN])
    s = float(np.median(np.linalg.norm(np.diff(pts, axis=0), axis=1))) or 1.0
    u0 = (pts[0] - pts[1]) / (np.linalg.norm(pts[0] - pts[1]) or 1.0)
    u1 = (pts[3] - pts[2]) / (np.linalg.norm(pts[3] - pts[2]) or 1.0)
    poly = np.vstack([pts[0] + u0 * s * ext, pts, pts[3] + u1 * s * ext])
    L = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(poly, axis=0), axis=1))])
    q = np.arange(0.0, L[-1], 1.0)
    xy = np.stack([np.interp(q, L, poly[:, 0]), np.interp(q, L, poly[:, 1])], 1)
    col = _sample(a, xy)
    lp = float(np.mean(palm_col)) or 1.0
    lum = np.convolve(np.pad(col.mean(1), 2, mode="edge"), [0.06, 0.24, 0.4, 0.24, 0.06], "valid")
    n = len(lum)
    cut = np.abs(col - palm_col).sum(1) >= tol
    w = max(3, int(s * 0.3))
    for i in range(1, n - 1):
        if lum[i] <= lum[i - 1] and lum[i] <= lum[i + 1]:
            if min(lum[max(0, i - w):i].max(), lum[i + 1:i + 1 + w].max()) - lum[i] > depth * lp:
                cut[i] = True
    # 肌と似た色の壁の前では、一番外の指の輪郭線が薄く、上の谷に数えられない。筋が線の端まで続いて指が 1 本消え、
    # きれいに描けた手を「数えられない」と落とした。外側に縁が 1 つも無いときだけ、その側で一番深い薄い谷を縁とする
    # （足す縁は片側に 1 つなので、指の数は増えない）
    for lo, hi in ((0, int(L[1])), (int(np.ceil(L[-2])) + 1, n)):
        if cut[lo:hi].any():
            continue
        dips = [(min(lum[max(0, i - w):i].max(), lum[i + 1:i + 1 + w].max()) - lum[i], i) for i in range(max(1, lo), min(n - 1, hi))
                if lum[i] <= lum[i - 1] and lum[i] <= lum[i + 1]]
        if dips and max(dips)[0] > FAINT * lp:
            cut[max(dips)[1]] = True
    out, i = [], 0
    while i < n:
        if cut[i]:
            i += 1
            continue
        j = i
        while j < n and not cut[j]:
            j += 1
        if i > 0 and j < n and j - i >= 0.2 * s:
            k = _hue_step(col[i:j], palm_col, 0.2 * s)   # 指と隣の隙間が、輪郭の線の薄い所でつながった筋
            for p0, p1 in ((i, j),) if k is None else ((i, i + k), (i + k, j)):
                out.append((xy[(p0 + p1) // 2], float(p1 - p0)))
        i = j
    return out


def straightness(lm) -> list[float]:
    """人差し指〜小指の、付け根から指先までの直線と関節をたどった長さの比（1 が伸びた指）"""
    return [float(np.linalg.norm(lm[k + 3] - lm[k]) / (length(lm, [k, k + 1, k + 2, k + 3]) or 1.0)) for k in FAN]


def count_fingers(a, lm, palm_col, tol: float = 120.0, *, ghost_paths=None) -> dict:
    """親指の外の指の本数を数える。数えられないときは count を None にする（自信の無い数で手を落とさない）。

    指の付け根から指先までを 5 か所で横に切り、切った線ごとに、手の色の筋を取る（_strips）。
    筋を切った線から切った線へ、横の位置が筋の幅の半分より動かないものをつなぎ、3 本以上の線に続いた物を 1 本の指とする。
    指は付け根から先まで続くが、指の間の隙間や影の切れ端は 1〜2 本の線にしか出ない。
    次のときは数えない。
      - 指が 1 本でも曲がっている（握った手。曲げた指は横に切っても筋にならず、握り拳を 3 本と数えた）
      - 指が 2 本以下に見える（横から見た手や閉じた指。重なって隠れた指は数えられない）
      - 指として数えた本数と同じ数の筋が出た線が 4 本に満たない（線ごとに数が揺れる）
      - 指の幅の 2 倍より広い筋がある（体の肌や閉じた指の塊が指の扇の中に入っている）"""
    a = np.asarray(a, float)
    palm_col = np.asarray(palm_col, float)
    out = {"count": None, "rows": [], "reason": ""}
    # 指の向きは問わない（切る線は指の軸に直角に取る）。上向きの手だけを数えていたので、下に垂らした手・横に伸ばした手の
    # 指は数えられないまま通っていた。指先が付け根から手首と反対の向きに離れていない手（点がつぶれた読み）だけを外す
    tips = np.mean([lm[k + 3] for k in FAN], axis=0)
    bases = np.mean([lm[k] for k in FAN], axis=0)
    if np.linalg.norm(tips - bases) < 8 or float((tips - bases) @ (bases - lm[0])) <= 0:
        out["reason"] = "指先が付け根から伸びていない"
        return out
    if min(straightness(lm)) < 0.8:
        out["reason"] = "曲げた指がある"
        return out
    axis = np.mean([lm[k + 3] - lm[k] for k in FAN], axis=0)
    axis = axis / (np.linalg.norm(axis) or 1.0)
    perp = np.array([-axis[1], axis[0]])
    rows = [[(float(c @ perp), w, c) for c, w in _strips(a, lm, t, palm_col, tol)] for t in CUTS]
    chains: list[dict] = []
    for r, strips in enumerate(rows):
        for c, w, xy in strips:
            near = [ch for ch in chains if ch["last"] == r - 1 and abs(ch["c"] - c) < 0.5 * max(w, ch["w"][-1])]
            if near:
                ch = min(near, key=lambda ch: abs(ch["c"] - c))
                ch.update(c=c, last=r)
                ch["w"].append(w)
                ch["at"].append((xy, w))
            else:
                chains.append({"c": c, "w": [w], "last": r, "at": [(xy, w)]})
    ground = _ground(a, lm, palm_col)
    opened = [ch["c"] for ch in chains if _gap(a, ch, palm_col, perp, lm) or _is_ground(a, ch, palm_col, ground, perp)]
    gaps = {id(xy) for ch in chains if ch["c"] in opened for xy, _w in ch["at"]}
    chains = [ch for ch in chains if id(ch["at"][0][0]) not in gaps]
    rows = [[(c, w) for c, w, xy in r if id(xy) not in gaps] for r in rows]
    out["rows"] = [len(r) for r in rows]
    fingers = [ch for ch in chains if len(ch["w"]) >= 3]
    n = len(fingers)
    if n <= 2:
        out["reason"] = f"指が {n} 本にしか見えない（重なって隠れている）"
        return out
    width = float(np.median([np.mean(ch["w"]) for ch in fingers]))
    agree = sum(len(r) == n for r in rows)
    # くっついた指: 3 本に見え、そのうち 1 本だけが残りの指の 1.6〜3 倍の幅（指 2 本と間の隙間）で、付け根から先まで続く。
    # 指 2 本が 1 本の塊になった形で、これまでは「広い手の色がある」として数えずに通していた
    ws = sorted(float(np.mean(ch["w"])) for ch in fingers)
    if n == 3 and agree >= 4 and 1.6 * ws[1] <= ws[2] <= 3.0 * ws[1] and len(fingers[int(np.argmax([np.mean(ch["w"]) for ch in fingers]))]["w"]) >= 4:
        out.update(reason="指がくっついている（指 2 本分の幅の塊）", fused=True, width=round(ws[1], 1))
        return out
    # 5 本の線のうち 4 本で同じ数が出たときだけ数える。3 本で通すと、崩れて読めない手（腕が絡んだ絵）を 3 本、5 本と言い切った
    # v4: 正しい数（親指の外に 4 本）で 5 本の線のうち 3 本がそろったときは、4 本と数える。崩れていない手でも、指先の細い所や
    # 袖に掛かる所で線が 1〜2 本外れ、「数が揺れる」と崩れにしていた（固定の見本の決める用で、崩れていない手 7・崩れた手 0）。
    # 3 本・5 本で 3 本の線がそろったときは、前と同じく言い切らない（崩れた手を 3 本・5 本と言い切った）
    if agree < 4 and not (RULES == "v4" and n == 4 and agree >= 3):
        out["reason"] = f"切った線ごとに数が揺れる（{n} 本と同じ線が {agree} 本）"
        return out
    if any(w > 2.0 * width for r in rows for _, w in r):
        out["reason"] = "指の扇に、指の 2 倍より広い手の色がある"
        return out
    out["count"] = n
    out["width"] = round(width, 1)
    # 指の点どうしの一番狭い間（真ん中で切った所）。指 1 本の幅より広く離れていれば、指どうしは重なっていない
    mid = np.array([lm[k] + (lm[k + 3] - lm[k]) * 0.5 for k in FAN])
    out["apart"] = round(float(np.linalg.norm(np.diff(mid, axis=0), axis=1).min()) / (width or 1.0), 2)
    out["ghost"] = ghost_fingers(a, lm, palm_col, fingers, perp, width, paths=ghost_paths, opened=opened)
    return out


WARM_LEAST = 24.0   # 手のひらの赤みの強さ（赤と青の差）がこれより弱い手（青い光、灰色の肌、線の絵）は、赤みで隙間を見分けない
WARM_SHARE = 0.6    # 指の筋の赤みの強さが手のひらのこの割合に満たない筋だけを、指の間に見える背景かどうか調べる
TIP_STEP = 60.0     # 筋の先で色（6 画素の間の RGB の差の和）がこれより急に変われば、そこで指先が終わったとみる。指先は 200 以上、ぼけた背景の中は 47 まで


GROUND_NEAR = 0.35  # 筋の色と背景の色の差が、手のひらと背景の差のこの割合より小さければ、筋は背景とみる（私の推測）
GROUND_LEAST = 45.0 # 手のひらと背景の色の差（RGB の差の和）がこれより小さい絵では、背景の色で隙間を見分けない（私の推測）


def _ground(a, lm, palm_col):
    """指先の外に見える背景の色。4 本の指先の先と、指先どうしの間の先の色のうち、多い方の 1 色。そろわなければ None
    （別の物や体が重なり、背景を 1 色と言えない）"""
    h, w = a.shape[:2]
    tips = [lm[k + 3] + (lm[k + 3] - lm[k]) * 0.35 for k in FAN]
    pts = np.array(tips + [(p + q) / 2 for p, q in zip(tips, tips[1:])])
    pts = pts[(pts[:, 0] >= 1) & (pts[:, 1] >= 1) & (pts[:, 0] < w - 2) & (pts[:, 1] < h - 2)]
    if len(pts) < 4:
        return None
    col = _sample(a, pts)
    col = col[np.abs(col - a[0, 0]).sum(1) >= 2.0] if len(col) and np.abs(a[0, 0]).sum() < 6 else col   # 回した枠の外の黒
    if len(col) < 4:
        return None
    mid = np.median(col, axis=0)
    if (np.abs(col - mid).sum(1) < 40).mean() < 0.7 or np.abs(mid - palm_col).sum() < GROUND_LEAST:
        return None
    return mid


def _is_ground(a, chain, palm_col, ground, perp) -> bool:
    """指として続いた筋が、指先の外と同じ背景の色か。淡い桃色の壁の前の手は、手の色との差（tol）が壁まで届き、4 本の指と
    隙間 3 つを 7 本と読んで、5 本指の正しい手を描き直させ、4 本指の手に替えた（B-548）"""
    if ground is None:
        return False
    apart = float(np.abs(palm_col - ground).sum())
    near = [float(np.abs(np.median(_sample(a, np.linspace(-0.3 * w, 0.3 * w, 15)[:, None] * perp + xy), axis=0) - ground).sum()) for xy, w in chain["at"]]
    return max(near) < GROUND_NEAR * apart


def _gap(a, chain, palm_col, perp, lm) -> bool:
    """指として続いた筋が、実は指の間に見える背景か。背景が肌に近い明るい桃色だと、手の色との差（tol）だけでは
    隙間も手の色に数えられ、4 本の指と隙間 2 つを 6 本と読んで、正しい手を描き直させた。
    赤みの弱さだけでは決めない（光の当たった白い指先も赤みが弱く、6 本指の手を 4 本に数え落とす）。指は指先で必ず終わり、
    隙間は指先の外の背景へ切れ目なく続くので、筋を先へ延ばして、輪郭の線か急な色の変わり目に当たるかを見る"""
    warm = float(palm_col[0] - palm_col[2])
    if warm < WARM_LEAST:
        return False
    seen = []
    for xy, w in chain["at"]:   # 輪郭の線が混ざらないよう、筋の真ん中だけを見る
        col = np.median(_sample(a, np.linspace(-0.3 * w, 0.3 * w, 15)[:, None] * perp + xy), axis=0)
        seen.append(float(col[0] - col[2]))
    if float(np.median(seen)) >= WARM_SHARE * warm:
        return False
    first, last = chain["at"][0][0], chain["at"][-1][0]
    way = last - first
    span = float(np.linalg.norm(way))
    if span < 4:
        return False
    way = way / span
    reach = float(np.median([np.linalg.norm(lm[k + 3] - lm[k]) for k in FAN]))
    q = last + np.arange(0.0, reach, 1.0)[:, None] * way
    h, w = a.shape[:2]
    q = q[(q[:, 0] >= 1) & (q[:, 1] >= 1) & (q[:, 0] < w - 2) & (q[:, 1] < h - 2)]
    # 回して切り出した枠の外は 1 色で埋まっている。そこへ入る縁を指先と取り違えないよう、手前で止める
    # （背景が初めから枠の外と同じ 1 色の絵では、縁が無いので止めない）
    outside = np.abs(_sample(a, q) - a[0, 0]).sum(1) < 2.0 if len(q) else np.zeros(0, bool)
    if outside.any() and not outside[0]:
        q = q[:max(0, int(np.argmax(outside)) - 10)]
    if len(q) < 0.5 * reach:   # 枠の端に近く、指先の外を見られない
        return False
    side = np.array([-way[1], way[0]])
    col = np.mean([_sample(a, q + side * d) for d in (-2, -1, 0, 1, 2)], axis=0)
    step = 6
    return float(np.abs(col[step:] - col[:-step]).sum(1).max()) < TIP_STEP


def ghost_fingers(a, lm, palm_col, fingers, perp, width, *, paths=None, opened=()) -> int:
    """数えた指の間に、薄く出た余分な指（下の色が透けた指）がいくつあるか。
    指の間の隙間のうち、指 1 本の幅の 0.6 倍より広い所の真ん中の色を、切った線ごとに見る。
    隙間の色が、手の色と扇の外（背景）の色の間（手の色への近さが背景の 3〜8 割）にある線が 3 本以上なら、薄い指とする。
    5 本と数えた手の指の間に、6 本目が薄く描かれた絵は、指の数でも形でも検品を逃れていた"""
    cs = sorted(ch["c"] for ch in fingers)
    if len(cs) < 2:
        return 0
    pts0 = np.array([lm[k] + (lm[k + 3] - lm[k]) * 0.5 for k in FAN])
    out_pts = np.array([pts0[0] + (pts0[0] - pts0[1]) * 1.2, pts0[3] + (pts0[3] - pts0[2]) * 1.2])
    bg = _sample(a, out_pts).mean(0)
    d_bg = float(np.abs(bg - palm_col).sum())
    if d_bg < 60:   # 扇の外も手の色に近い（体の肌の前の手）。薄い指と見分けられない
        return 0
    n = 0
    for c0, c1 in zip(cs, cs[1:]):
        if c1 - c0 < 1.6 * width:   # 隙間が指 0.6 本分に満たない
            continue
        if any(c0 < c < c1 for c in opened):   # 背景の見えている隙間と分かった所。背景が手の色に近いだけで、薄い指ではない
            continue
        hits = 0
        trail = []
        for t in CUTS:
            pts = np.array([lm[k] + (lm[k + 3] - lm[k]) * t for k in FAN])
            proj = pts @ perp
            # 切った線の上で、隙間の真ん中（c0 と c1 の中点）に当たる位置を、指の点の並びから補う
            order = np.argsort(proj)
            mid = (c0 + c1) / 2
            xy = np.array([np.interp(mid, proj[order], pts[order, 0]), np.interp(mid, proj[order], pts[order, 1])])
            col = _sample(a, xy[None])[0]
            r = float(np.abs(col - palm_col).sum()) / d_bg
            hits += 0.3 <= r <= 0.8
            if paths is not None:
                trail.append(tuple(xy))
        if hits >= 3:
            n += 1
            if paths is not None:
                paths.append((trail, width, palm_col.copy(), bg.copy()))
    return n


def _overlay(sq, lm):
    d = ImageDraw.Draw(sq)
    for i, j in EDGES:
        d.line([tuple(lm[i]), tuple(lm[j])], fill=(255, 0, 0), width=2)
    return sq


def auto_boxes(src, least=0.3):
    """肘と手首から、手の枠と、指先を上に向ける回転の角度を出す（--hand と同じ書式の文字列）"""
    sys.path.insert(0, str(Path(__file__).parent))
    import joints
    pts = {p["name"]: p for p in joints.find(src)}
    # 前腕が手前へ縮んで見えると、前腕の長さだけでは枠が手より小さくなる。鼻から足首までの高さの 4.5% を下限にする
    ankles = [pts[k]["y"] for k in ("left_ankle", "right_ankle") if pts[k]["score"] >= least]
    if ankles:
        tall = max(ankles) - pts["nose"]["y"]
    else:
        # 上半身の絵には足首が無い。でたらめな足首で枠が顔まで広がったので、肩幅（全身の高さのおよそ 1/4）から見当する
        tall = abs(pts["left_shoulder"]["x"] - pts["right_shoulder"]["x"]) * 4
    out = []
    for side in ("left", "right"):
        e, w = pts[f"{side}_elbow"], pts[f"{side}_wrist"]
        if min(e["score"], w["score"]) < least:
            continue
        dx, dy = w["x"] - e["x"], w["y"] - e["y"]
        fore = float(np.hypot(dx, dy)) or 1.0
        cx, cy = w["x"] + dx * 0.5, w["y"] + dy * 0.5
        r = max(fore * 0.55, tall * 0.045)
        # 前腕の向きを上（-y）に回す角度。PIL の rotate は反時計回りが正
        ang = float(np.degrees(np.arctan2(dx, -dy)))
        out.append(f"{int(cx - r)},{int(cy - r)},{int(cx + r)},{int(cy + r)}:{ang:.0f}")
    return out


def _anchors():
    """手のひらを探す模型の下敷きの点（192 画素、刻み 8 で 2 つずつ、刻み 16 で 6 つずつ。計 2016）"""
    out = []
    for stride, per in ((8, 2), (16, 6)):
        n = 192 // stride
        for y in range(n):
            for x in range(n):
                out += [((x + 0.5) / n, (y + 0.5) / n)] * per
    return np.array(out, np.float32)


_PD = None


def detect_palms(im, least=0.5):
    """手のひらを探す模型（MediaPipe）で手の場所を探し、--hand と同じ書式の枠を返す。
    肘が枠の外にある上半身の絵では、肘と手首から見当できなかった（2026-10-17、関節の確からしさ 0.12〜0.25）"""
    global _PD
    if _PD is None:
        _PD = _litert()(_model(MODEL.parent / "hand_detector.tflite"))
        _PD.allocate_tensors()
    w, h = im.size
    s = max(w, h)
    sq = Image.new("RGB", (s, s), (0, 0, 0))
    sq.paste(im, ((s - w) // 2, (s - h) // 2))
    x = np.asarray(sq.resize((192, 192), Image.BILINEAR), np.float32)[None] / 255.0
    _PD.set_tensor(_PD.get_input_details()[0]["index"], x)
    _PD.invoke()
    out = {d["name"]: _PD.get_tensor(d["index"]) for d in _PD.get_output_details()}
    raw, score = out["Identity"][0], 1 / (1 + np.exp(-np.clip(out["Identity_1"][0, :, 0], -50, 50)))
    anc = _anchors()
    found = []
    for i in np.argsort(-score):
        if score[i] < least:
            break
        cx, cy = raw[i, 0] / 192 + anc[i, 0], raw[i, 1] / 192 + anc[i, 1]
        if any(abs(cx - fx) < 0.05 and abs(cy - fy) < 0.05 for fx, fy, *_ in found):
            continue  # 同じ手を 2 度数えない
        side = max(raw[i, 2], raw[i, 3]) / 192
        wx, wy = raw[i, 4] / 192 + anc[i, 0], raw[i, 5] / 192 + anc[i, 1]      # 手首
        mx, my = raw[i, 8] / 192 + anc[i, 0], raw[i, 9] / 192 + anc[i, 1]      # 中指の付け根
        found.append((cx, cy, side, mx - wx, my - wy))
    boxes = []
    for cx, cy, side, dx, dy in found:
        # 手のひらの枠を指の向きへ半分ずらし、2.6 倍に広げると指先まで入る（MediaPipe の手の追跡と同じ）
        n = float(np.hypot(dx, dy)) or 1.0
        cx, cy = cx + dx / n * side * 0.5, cy + dy / n * side * 0.5
        r = side * 1.3 * s
        px, py = cx * s - (s - w) / 2, cy * s - (s - h) / 2
        ang = float(np.degrees(np.arctan2(dx, -dy)))
        boxes.append(f"{int(px - r)},{int(py - r)},{int(px + r)},{int(py + r)}:{ang:.0f}")
    return boxes


def best_crop(im, box, rot, *, return_transform=False):
    """--auto の枠は肘と手首からの見当なので、大きさと角度を少しずつ変えて、手らしさが最も高い切り出しを選ぶ。
    模型は手が枠いっぱいで指先が上のときにしか読めず、見当のままでは写っている手の 4 つに 3 つを読めなかった"""
    x0, y0, x1, y1 = box
    cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2
    best = None
    # 一辺 64 画素より小さく切ると、指だけの拡大を手と読んだ（手らしさ 0.97 で、点は指の上にでたらめに乗った）
    # 中心も前腕の向きに沿って手首側へずらす。手が前腕に比べて小さい絵（上半身で手を上げた絵）では、見当の中心が顔まで行き過ぎた
    ux, uy = np.sin(np.radians(rot)), -np.cos(np.radians(rot))
    cands = [(cx - ux * r * t, cy - uy * r * t, k) for t in (0, 0.5, 0.9) for k in (0.4, 0.6, 0.8, 1.0) if r * k * 2 >= 64]
    for x, y, k in cands or [(cx, cy, 1.0)]:
        for d in (-35, 0, 35):
            rect = (int(x - r * k), int(y - r * k), int(x + r * k), int(y + r * k))
            c = im.crop(rect).rotate(rot + d, expand=True, fillcolor=im.getpixel((0, 0)))
            p = landmarks(c)[2]
            if best is None or p > best[0]:
                best = (p, c, rect, rot + d)
    return best[1:] if return_transform else best[1]


ROOMS = (1.35, 1.5, 1.75, 2.0)   # 読んだ点の広がりに対する枠の余白。切り方を変えて読み直す回数でもある（私の推測の値）


def _refit(im, best, room):
    """読んだ手の点から枠を取り直した切り出し。手らしさの高い切り出しは手が枠いっぱいで、指先を切り落とすことがある。
    点の広がりの room 倍の正方形を、手首から中指の付け根への向きを上にして切り直す（MediaPipe の追跡と同じやり方）"""
    c, rect, rot = best
    lm = landmarks(c)[1].astype(float)
    # landmarks は、正方形に余白を足した 448 画素の座標で返す。回して広げた切り出しの点を、元の絵の座標へ戻す
    t = np.radians(rot)
    back = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])
    mid = np.array([(rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2])
    pts = (lm - 224) * max(c.size) / 448 @ back.T + mid
    way = pts[9] - pts[0]
    turn = float(np.degrees(np.arctan2(way[0], -way[1])))
    t = np.radians(turn)
    up = np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])
    flat = (pts - mid) @ up.T
    lo, hi = flat.min(0), flat.max(0)
    r = float((hi - lo).max()) / 2 * room
    if not np.isfinite(r) or r < 32 or r > max(im.size):   # 小さすぎる切り出しは手と読み違え（best_crop）、大きすぎる枠は点がでたらめ
        return None
    x, y = up.T @ ((lo + hi) / 2) + mid
    big = r * 1.42   # 回した四角の角まで絵の画素で埋める（角が 1 色だと、指先の外が見えない）
    wide = im.crop((round(x - big), round(y - big), round(x + big), round(y + big)))
    wide = wide.rotate(turn, resample=Image.BICUBIC, fillcolor=im.getpixel((0, 0)))
    at = (wide.width - 2 * r) / 2
    return wide.crop((round(at), round(at), round(at + 2 * r), round(at + 2 * r)))


def _kind(note):
    """指摘の種類（数値と括弧の中を除いた語）。切り方で変わる数値の違いを、別の指摘と数えないため"""
    return re.sub(r" [0-9.]+", "", re.sub(r"（.*", "", note)).strip()


def measure_steady(im, box, rot):
    """手を 5 通りに切り出して測り、読めた回の過半数で出た指摘だけを崩れとして返す（数値, 指摘）。
    読めない回は指摘を数え切らずに終わるので、票に混ぜない（混ぜると、崩れの票が足りずに通る）。読めない回の方が多い手は、読めない手とする。
    1 回の切り出しでは、枠の数画素の違いで指の数や長さの比が揺れ、正しい 5 本指の手を「指が多い」と読んで描き直した（B-497）。
    固定の見本では、崩れた手 21 を 1 つも通さずに、崩れていない手の指摘が減った。
    最初の切り出しで手と読めないときは、枠を取り直せないので、その結果のまま返す"""
    first = best_crop(im, box, rot, return_transform=True)
    m, bad, _ = measure(first[0])
    if any(b.startswith("読めない") for b in bad):
        return m, bad
    reads = [(m, bad)]
    for room in ROOMS:
        c = _refit(im, first, room)
        if c is not None:
            m, bad, _ = measure(c)
            reads.append((m, bad))
    if len(reads) <= len(ROOMS):
        return reads[0]
    blind = [r for r in reads if any(b.startswith("読めない") for b in r[1])]
    if len(blind) * 2 > len(reads):
        return blind[0]
    reads = [r for r in reads if r not in blind]
    votes = {}
    for _m, notes in reads:
        for k in {_kind(b) for b in notes}:
            votes[k] = votes.get(k, 0) + 1
    kept = {k for k, n in votes.items() if n * 2 > len(reads)}
    # 数値は、残った指摘に最も近い読みから取る（同じなら先に読んだ方）。その読みに無い指摘は、出た読みの文を足す
    m, notes = min(reads, key=lambda r: len({_kind(b) for b in r[1]} ^ kept))
    out = [b for b in notes if _kind(b) in kept]
    for k in kept - {_kind(b) for b in out}:
        out.append(next(b for _m, more in reads for b in more if _kind(b) == k))
    return m, sorted(out, key=lambda b: next(i for i, b2 in enumerate(b for _m, more in reads for b in more) if b2 == b))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--hand", action="append", default=[], metavar="x0,y0,x1,y1:角度")
    ap.add_argument("--auto", action="store_true", help="肘と手首から枠を出す")
    a = ap.parse_args()
    if a.auto:
        # 手のひらの模型を先に使う。肘と手首からの見当は、肘が枠の外にあると出ず、手の大きさも外しやすい
        a.hand += detect_palms(Image.open(a.src).convert("RGB")) or auto_boxes(a.src)
    if not a.hand:
        ap.error("手の枠が無い（--hand を付けるか、--auto で肘と手首が読める絵にする）")
    im = Image.open(a.src).convert("RGB")
    ok = True
    for i, h in enumerate(a.hand):
        box, _, rot = h.partition(":")
        crop = best_crop(im, tuple(int(v) for v in box.split(",")), float(rot or 0)) if a.auto else \
            im.crop(tuple(int(v) for v in box.split(","))).rotate(float(rot or 0), expand=True, fillcolor=im.getpixel((0, 0)))
        m, bad, view = measure(crop)
        view.save(f"{a.src}.hand{i}.png")
        print(json.dumps({"hand": h, "measure": m, "outside": bad}, ensure_ascii=False))
        ok = ok and not bad
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
