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
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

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
# 親指の比は、指の分かれていない塊の手を捕まえる唯一の項目なので変えない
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
RULES = "v8"   # 検品の決まりの版。"v1" は前の決まり（台で前と後を同じ絵で比べるために残す）。v5 は v4 に、指の数の読み直し（_order_read）を足した版。
# v6 は v5 に、ほかの切り出しでの読み直し（read）と、線の絵で線に囲まれた手の形を数える読み方（line_inside）を足した版。
# v7 は v6 に、指の間から見えた背景（扇の外の色に近い筋）を指と数えない決まり（_is_back）を足した版
# v8 は v7 に、21 点に頼らない手の形の読み手（tools/gen/hand_shape.py）で崩れを取り消す決まり（_shape_clears）を足した版


def _ver() -> int:
    """決まりの版の番号（"v6" なら 6）。版を足すたびに比べの並びを書き足さずに済むよう、数で比べる"""
    try:
        return int(str(RULES).lstrip("v"))
    except ValueError:
        return 0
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


LINE_CHROMA = 24    # 線の絵とみる: 色みの幅（RGB の一番大きい値と小さい値の差）がこれ未満の画素を、色の無い画素とする（私の推測）
LINE_SHARE = 0.95   # 線の絵とみる: 色の無い画素が切り出しのこの割合以上（色の絵の見本 53 枚の手の切り出しは、肌と服の色で下回る。私の推測）
LINE_DARK = 0.8     # 線の画素: 紙の明るさ（明るい方から 1 割の所）のこの倍より暗い画素（私の推測）
LINE_LEAK = 0.05    # 手の中の領域が、切り出しの縁のこの割合より多く触れたら、線が閉じずに手の外へ漏れたとみる（私の推測）
LINE_WRIST = 0.15   # 手首の区切りの線を引く所。手首の点から中指の付け根へ、手首と中指の付け根の間の長さのこの割合だけ進んだ所（私の推測）
LINE_HULL = 1.12    # 指先の閉じない線の絵で、手の 21 の点を囲む形を広げる倍。指先の点は指の先端より少し内にある（私の推測）


def is_line_art(a) -> bool:
    """切り出しが、色の無い線の絵（ラフ画・アタリ・線画）か"""
    a = np.asarray(a, float)
    chroma = a.max(2) - a.min(2)
    return float((chroma < LINE_CHROMA).mean()) >= LINE_SHARE


def line_inside(a, lm, hull=False):
    """線の絵で、線に囲まれて手のひらとつながった所（手の中）を真偽の配列で返す。線が閉じずに手の外へ漏れたら None。
    手のひらの真ん中（手首と指の付け根 4 つの点の平均）から、線を越えずに行ける所を塗る。指は輪郭の線で囲まれて手のひらと
    つながり、指の間の隙間は指先の側で手の外とつながる。線を 1 画素太らせて、鉛筆の線の小さな途切れを閉じる"""
    a = np.asarray(a, float)
    lum = a.mean(2)
    paper = float(np.percentile(lum, 90)) or 1.0
    open_ = np.where(lum < paper * LINE_DARK, 0, 255).astype(np.uint8)
    im = Image.fromarray(open_).filter(ImageFilter.MinFilter(3))
    # 手首で区切る。手のひらは手首から腕・袖・体の中へ線を越えずにつながり、塗りが人の形全体に広がって手の形にならなかった。
    # 手首の点を通り、手首から中指の付け根へ向かう向きに直角な線を引く
    up = np.asarray(lm[9], float) - np.asarray(lm[0], float)
    up = up / (np.linalg.norm(up) or 1.0)
    side = np.array([-up[1], up[0]]) * 900
    wrist = np.asarray(lm[0], float) + up * LINE_WRIST * float(np.linalg.norm(np.asarray(lm[9], float) - np.asarray(lm[0], float)))
    ImageDraw.Draw(im).line([tuple(wrist - side), tuple(wrist + side)], fill=0, width=3)
    b = np.asarray(im)
    h, w = b.shape
    c = np.mean([lm[k] for k in (0, 5, 9, 13, 17)], axis=0)
    seed = None
    for r in range(0, 16):   # 真ん中が線の上なら、近くの線でない所から塗る
        ys, xs = np.mgrid[-r:r + 1, -r:r + 1]
        for dy, dx in sorted(zip(ys.ravel(), xs.ravel()), key=lambda t: t[0] ** 2 + t[1] ** 2):
            y, x = int(c[1]) + int(dy), int(c[0]) + int(dx)
            if 0 <= y < h and 0 <= x < w and b[y, x] == 255:
                seed = (x, y)
                break
        if seed:
            break
    if seed is None:
        return None
    walls = im.copy()
    ImageDraw.floodfill(im, seed, 128, thresh=0)
    inside = np.asarray(im) == 128
    edge = np.concatenate([inside[0], inside[-1], inside[:, 0], inside[:, -1]])
    if float(edge.mean()) <= LINE_LEAK:
        return inside
    if not hull:
        return None
    # 指先を線で閉じない描き方（指の間だけを暗く描く）では、指先から手の外へ漏れた。手の 21 の点を囲む形を、手のひらの
    # 真ん中から LINE_HULL 倍に広げた外を線とみなして、もう一度塗る
    pts = np.asarray(lm, float)
    ring = c + (pts - c) * LINE_HULL
    try:
        from scipy.spatial import ConvexHull   # 無いときは点の並びの外周で代える
        poly = ring[ConvexHull(ring).vertices]
    except Exception:
        ang = np.arctan2(ring[:, 1] - c[1], ring[:, 0] - c[0])
        poly = ring[np.argsort(ang)]
    mask = Image.new("L", walls.size, 0)
    ImageDraw.Draw(mask).polygon([tuple(p) for p in poly], fill=255)
    walls = Image.fromarray(np.where(np.asarray(mask) == 255, np.asarray(walls), 0).astype(np.uint8)).copy()   # fromarray の絵は読むだけで、floodfill が黙って何もしない（Pillow 12）
    if np.asarray(walls)[seed[1], seed[0]] != 255:
        return None
    ImageDraw.floodfill(walls, seed, 128, thresh=0)
    inside = np.asarray(walls) == 128
    return inside if inside.any() else None


READ_AGAIN = 0.8   # 読み直しに使う切り出しの、手らしさの下限（measure の手らしさの決まり NORMS の presence の下限と同じ）
READ_AGREE = 3     # 一番手らしい切り出しで崩れが出た手を、通すのに要る「崩れ無く指 4 本を数えた」ほかの切り出しの数。固定の見本の
# 崩れた手は多くて 1 つだった（x06）。2 でも見逃しは 0 だったが、切り出しを左右反転・余白の色替えで増やすと崩れた手でも 2〜3 つ
# になったので、崩れた手の最大との間を 2 つ空ける


def crops(im, box, rot):
    """best_crop の候補の切り出しを、手らしさの高い順に (手らしさ, 切り出し) で返す"""
    x0, y0, x1, y1 = box
    cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2
    ux, uy = np.sin(np.radians(rot)), -np.cos(np.radians(rot))
    cands = [(cx - ux * r * t, cy - uy * r * t, k) for t in (0, 0.5, 0.9) for k in (0.4, 0.6, 0.8, 1.0) if r * k * 2 >= 64]
    out = []
    for x, y, k in cands or [(cx, cy, 1.0)]:
        for d in (-35, 0, 35):
            c = im.crop((int(x - r * k), int(y - r * k), int(x + r * k), int(y + r * k)))
            c = c.rotate(rot + d, expand=True, fillcolor=im.getpixel((0, 0)))
            out.append((landmarks(c)[2], len(out), c))
    out.sort(key=lambda t: (-t[0], t[1]))   # 同じ手らしさなら候補の順（best_crop と同じ物を先頭にする）
    return [(p, c) for p, _, c in out]


def read(im, box, rot):
    """手の枠を読んで測る（measure の返り値と同じ (m, bad, 重ねた絵)）。一番手らしい切り出しで測り、崩れが出たら、
    v6 では手らしさ READ_AGAIN 以上のほかの切り出しで測り直す。手の点を読む模型は、切り出しの大きさと角度で点が指から
    ずれ、同じ手が切り出しごとに「数が揺れる」「手の色が外れる」「親指が短い」と違う崩れになった（固定の見本の崩れていない手で、
    手らしさ 0.99 の切り出しどうしでも崩れの有無が入れ替わった）。崩れ無く指 4 本を数えた切り出しが READ_AGREE 以上あれば、
    その読みを採る。数えられなかった読み（曲げた指・読めない）は数えた読みに入れない（読めない手を通さない）。
    固定の見本の崩れた手（枠 23）は、どれも崩れ無く 4 本と数えた切り出しが 1 つ以下だった"""
    cs = crops(im, box, rot)
    p0, c0 = cs[0]
    m, bad, view = measure(c0)
    if not bad or _ver() < 6 or any(str(b).startswith("読めない") for b in bad):
        return m, bad, view
    clean = []
    for p, c in cs[1:]:
        if p < READ_AGAIN:
            break
        m2, bad2, view2 = measure(c)
        if not bad2 and m2["fingers"].get("count") == 4:
            clean.append((m2, bad2, view2))
            if len(clean) >= READ_AGREE:
                break
    if len(clean) >= READ_AGREE:
        m2, bad2, view2 = clean[0]
        m2["read_again"] = {"first": list(bad), "clean": len(clean)}
        return m2, bad2, view2
    if _ver() >= 8:
        why = _shape_clears(bad, cs)
        if why:
            m = dict(m, fingers=dict(m.get("fingers") or {}, count=4, by="shape"), shape={"first": list(bad), "why": why})
            return m, [], view
    return m, bad, view


SHAPE_LEAST = 0.95   # v8: 手の形の読み手で読む切り出しの、手らしさの下限（決める用の見本だけで選んだ値）
SHAPE_TOP = 6        # v8: 手らしさの高い順に、上からこの数の切り出しまでを読む
SHAPE_AGREE = 1      # v8: 読めた切り出しがこの数以上あり、その全部が 5 本と読めたときだけ、21 点の読み方の崩れを取り消す
SHAPE_NEVER = ("読めない", "手の形が読めない", "指が多い", "指の間に薄い指")
SHAPE_ONLY = "指を数えられない"   # v8: 取り消してよい崩れの文。これ以外の文（指が足りない、くっついている、長さ、手の色）が 1 つでもあれば取り消さない


def _shape_clears(bad, cs):
    """v8: 21 点の読み方が崩れと言った手を、手の形の読み手（hand_shape）で読み直し、取り消してよければ訳を返す（だめなら ""）。
    21 点の読み方は、点が指からずれると、崩れていない手を「2 本にしか見えない」「切った線ごとに数が揺れる」と読んだ
    （固定の見本の崩れていない手 83 本のうち 55 本）。手の形の読み手は点を指を切る所に使わない。
    取り消すのは、崩れの文が全部「指を数えられない」で、手らしさの高い切り出しを読めた分の全部で、外形の山・骨組みの端点・
    円を横切る弧の 3 つがそろって 5 本と読めたときだけ。1 つでも 5 本でない切り出し、6 本以上の読みがあれば取り消さない。
    前の形（どれか 1 つの切り出しで山と端点が 5 なら取り消す）は、指を消した・くっつけた・写して 6 本にした崩れた手を
    148 本のうち 32 本通した。崩れた手でも、切り出しによっては手の形が 5 本に見えるため（指を写した手の外形の山が 5 など）。
    取り消さない物: 読めない手、指が多い・薄い指と言った手、指が足りない・くっついている・長さ・手の色の文が付いた手、
    線の絵の切り出し（試していない）。手の形の部品（scikit-image）が無ければ取り消さない"""
    if any(any(n in str(b) for n in SHAPE_NEVER) for b in bad):
        return ""
    if not all(str(b).startswith(SHAPE_ONLY) for b in bad):
        return ""
    try:
        import hand_shape
    except ImportError:
        return ""
    n5 = 0
    for p, c in cs[:SHAPE_TOP]:
        if p < SHAPE_LEAST:
            break
        sq, lm, _pres = landmarks(c)
        if lm is None:
            continue
        a = np.asarray(sq).astype(float)
        if is_line_art(a):
            continue
        try:
            f = hand_shape.shape_read(a, lm)
        except ImportError:   # scikit-image が無い
            return ""
        if hand_shape.many(f) or not hand_shape.five(f):
            return ""
        n5 += 1
    return f"手の形の読み手が 5 本（{n5} 個の切り出しの全部）" if n5 >= SHAPE_AGREE else ""


def measure(img, rule=None):
    sq, lm, presence = landmarks(img)
    a = np.asarray(sq).astype(float)
    # 手のひらの色は指の付け根の 4 点で取る。手首の点は袖口に乗りやすく、手首との中点では袖の色を手の色と取り違えた
    palm_pts = [lm[k] for k in (5, 9, 13, 17)]
    palm_col = np.median([a[int(np.clip(p[1], 0, 447)), int(np.clip(p[0], 0, 447))] for p in palm_pts], axis=0)
    # v6: 線の絵（ラフ画・アタリ）では、手の中も指の間も紙の白で、手の色で指と隙間を分けられない（指 4 本と隙間 3 つを
    # 7 本の筋と数えた）。線に囲まれて手のひらとつながった所（line_inside）を手として、指の形を数える
    inside = None
    line = _ver() >= 6 and is_line_art(a)
    how = None
    if line:
        inside = line_inside(a, lm)
        how = "inside"
        if inside is None:
            inside = line_inside(a, lm, hull=True)
            how = "hull" if inside is not None else "open"

    def on_hand(p):
        x, y = int(np.clip(p[0], 0, 447)), int(np.clip(p[1], 0, 447))
        if inside is not None:
            return bool(inside[y, x])
        return on_skin(a[y, x], palm_col, rule)

    lens = {k: length(lm, v) for k, v in FINGERS.items()}
    mid = lens["middle"] or 1.0
    m = {"presence": round(presence, 2), "palm": round(float(np.linalg.norm(lm[9] - lm[0])) / mid, 2)}
    for k in ("thumb", "index", "ring", "pinky"):
        m[k] = round(lens[k] / mid, 2)
    # 指の線（付け根から先の手前 1 割まで）の上で手の色だった割合。先端は輪郭の線に乗るので外す
    m["cover"] = {k: round(float(np.mean([on_hand(p) for p in np.linspace(lm[v[0]], lm[v[0]] + (lm[v[-1]] - lm[v[0]]) * 0.9, 24)])), 2)
                  for k, v in FINGERS.items()}
    m["fingers"] = count_fingers(a, lm, palm_col, inside=inside)
    if line:
        m["line"] = how   # inside: 線で閉じた手の形。hull: 指先の開いた線を手の点の外周で閉じた形。open: 囲めなかった（色の読み方のまま測る）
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
    for k, (lo, hi) in (NORMS_V3 if _ver() >= 3 else NORMS).items():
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
    if _ver() >= 4:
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


def _strips(a, lm, t, palm_col, tol, ext=1.0, depth=0.07, inside=None):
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
    if inside is not None:
        # 線の絵: 線に囲まれた手の中（line_inside）でない所で区切る。指の間の紙の白は手の外とつながっているので筋にならない
        ix = np.clip(np.round(xy[:, 0]).astype(int), 0, inside.shape[1] - 1)
        iy = np.clip(np.round(xy[:, 1]).astype(int), 0, inside.shape[0] - 1)
        cut = ~inside[iy, ix]
    else:
        cut = np.abs(col - palm_col).sum(1) >= tol
    w = max(3, int(s * 0.3))
    for i in range(1, n - 1):
        if lum[i] <= lum[i - 1] and lum[i] <= lum[i + 1]:
            if min(lum[max(0, i - w):i].max(), lum[i + 1:i + 1 + w].max()) - lum[i] > depth * lp:
                cut[i] = True
    backs = _backs(col, q, L[-1], s * ext, palm_col) if inside is None and _ver() >= 7 else []
    out, i = [], 0
    while i < n:
        if cut[i]:
            i += 1
            continue
        j = i
        while j < n and not cut[j]:
            j += 1
        if i > 0 and j < n and j - i >= 0.2 * s and not _is_back(col[i:j], palm_col, backs, 0.2 * s):
            out.append((xy[(i + j) // 2], float(j - i)))
        i = j
    return out


BACK_APART = 60   # 扇の外の色が手のひらの色とこの差（RGB の差の和）以上離れているときだけ、背景の色として比べる（ghost_fingers と同じ）
BACK_END = 0.6    # 切る線の両端の、指の点より外へ延ばした長さのうち、外のこの割合を扇の外の色として取る（内の残りは端の指の半分に掛かる）


def _backs(col, q, length, ext_len, palm_col):
    """v7: 切る線の両端（端の指の点より外）の色のうち、手のひらの色から BACK_APART 以上離れた物を、背景の色として返す。
    端が親指や体の肌に掛かったときは手のひらの色に近いので使わない"""
    out = []
    for piece in (q < ext_len * BACK_END, q > length - ext_len * BACK_END):
        if piece.any():
            b = np.median(col[piece], axis=0)
            if np.abs(b - palm_col).sum() >= BACK_APART:
                out.append(b)
    return out


def _is_back(cols, palm_col, backs, least) -> bool:
    """v7: 筋の色（真ん中の値）が、手のひらの色より扇の外の背景の色に近ければ、指の間から見えた背景とする。
    肌に近い壁の前の手で、指の間の壁（手のひらとの差の和 102）を、暗い輪郭に挟まれた手の色の筋と読み、
    親指と指 3 本の手を指 4 本と数えて崩れを言わなかった（本物の Pro モードの回の最後の絵の右の手）。
    ただし、筋の中に手のひらの色に近い画素が指の一番細い幅（least。_strips が筋として数える幅と同じ）以上続けば、
    指がある筋なので背景としない。指とその横のぼけた影が 1 本の筋につながると、真ん中の値は影の色に寄り、
    6 本指の手の端の指を背景と読んで落とした（固定の見本 x06 で「指が多い（5 本）」が「数が揺れる」になった）"""
    if not backs:
        return False
    m = np.median(cols, axis=0)
    near_palm = float(np.abs(m - palm_col).sum())
    if not any(float(np.abs(m - b).sum()) < near_palm for b in backs):
        return False
    to_palm = np.abs(cols - palm_col).sum(1)
    to_back = np.min([np.abs(cols - b).sum(1) for b in backs], axis=0)
    run = best = 0
    for hand_like in to_palm < to_back:
        run = run + 1 if hand_like else 0
        best = max(best, run)
    return best < least


def _order_read(rows):
    """切った線ごとの筋（横の位置と幅）を、並びの順でつないで指を読み直す。count_fingers のつなぎ方（筋の幅の半分より
    動かない筋だけをつなぐ）が切れたときの 2 つ目の読み方。読めなければ None を返す（数を言い切らない）。
      - 一番多く出た本数 n の線が 5 本のうち 4 本以上（n が 4 本のときは 3 本以上。count_fingers の v4 と同じ）
      - n が 3 本以上（2 本以下は重なって隠れた指と見分けられない）
      - n 本の線どうしで、左から i 番目の筋が、隣の筋との間の半分より横へ動かない（並びの順でつないでよい）
    並びの順は、指の扇が傾いても入れ替わらない。動いた量を筋どうしの間で測るので、扇が指から傾いた読みでも
    同じ指をつなげる。一方、筋が隣の筋の所まで動く線（指が入れ替わって見える、切れ端が混ざる）はつながない"""
    counts = [len(r) for r in rows]
    if not counts:
        return None
    n = max(set(counts), key=lambda k: (counts.count(k), -k))
    agree = counts.count(n)
    if n < 3 or not (agree >= 4 or (n == 4 and agree >= 3)):
        return None
    same = [sorted(r) for r in rows if len(r) == n]
    for a, b in zip(same, same[1:]):
        gap = float(np.median(np.diff([c for c, _ in a])))
        if gap <= 0 or any(abs(ca - cb) >= 0.5 * gap for (ca, _), (cb, _) in zip(a, b)):
            return None
    return [{"c": float(np.mean([r[i][0] for r in same])), "w": [r[i][1] for r in same]} for i in range(n)]


def straightness(lm) -> list[float]:
    """人差し指〜小指の、付け根から指先までの直線と関節をたどった長さの比（1 が伸びた指）"""
    return [float(np.linalg.norm(lm[k + 3] - lm[k]) / (length(lm, [k, k + 1, k + 2, k + 3]) or 1.0)) for k in FAN]


def count_fingers(a, lm, palm_col, tol: float = 120.0, inside=None) -> dict:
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
    rows = [[(float(c @ perp), w) for c, w in _strips(a, lm, t, palm_col, tol, inside=inside)] for t in CUTS]
    out["rows"] = [len(r) for r in rows]
    chains: list[dict] = []
    for r, strips in enumerate(rows):
        for c, w in strips:
            near = [ch for ch in chains if ch["last"] == r - 1 and abs(ch["c"] - c) < 0.5 * max(w, ch["w"][-1])]
            if near:
                ch = min(near, key=lambda ch: abs(ch["c"] - c))
                ch.update(c=c, last=r)
                ch["w"].append(w)
            else:
                chains.append({"c": c, "w": [w], "last": r})
    fingers = [ch for ch in chains if len(ch["w"]) >= 3]
    n = len(fingers)
    if n <= 2:
        # 線ごとには 3 本以上の筋が出ているのに、上のつなぎ方が切れて 2 本以下になったときも、並びの順で読み直す
        # （指が点の扇から傾くと、どの線にも 4 本の筋があるのに「0 本にしか見えない」と読んだ）
        again = _order_read(rows) if _ver() >= 5 else None
        if again is None:
            out["reason"] = f"指が {n} 本にしか見えない（重なって隠れている）"
            return out
        fingers, n = again, len(again)
        out["read"] = "order"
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
    if agree < 4 and not (_ver() >= 4 and n == 4 and agree >= 3):
        # 「揺れる」と言う前に、筋を並びの順でつなぐ読み方でもう一度読む（_order_read）。模型の点の扇が指から
        # 傾いてずれると、同じ指の筋が線ごとに筋の幅の半分より横へ動き、上のつなぎ方では 1 本の指が切れ切れになった
        # （固定の見本の崩れていない手で、5 本の線のうち 4 本に 4 本の筋が出ていても「揺れる」と読めなかった）
        again = _order_read(rows) if _ver() >= 5 and out.get("read") != "order" else None
        if again is None:
            out["reason"] = f"切った線ごとに数が揺れる（{n} 本と同じ線が {agree} 本）"
            return out
        fingers, n = again, len(again)
        out["read"] = "order"
        width = float(np.median([np.mean(ch["w"]) for ch in fingers]))
    if any(w > 2.0 * width for r in rows for _, w in r):
        out["reason"] = "指の扇に、指の 2 倍より広い手の色がある"
        return out
    out["count"] = n
    out["width"] = round(width, 1)
    # 指の点どうしの一番狭い間（真ん中で切った所）。指 1 本の幅より広く離れていれば、指どうしは重なっていない
    mid = np.array([lm[k] + (lm[k + 3] - lm[k]) * 0.5 for k in FAN])
    out["apart"] = round(float(np.linalg.norm(np.diff(mid, axis=0), axis=1).min()) / (width or 1.0), 2)
    out["ghost"] = ghost_fingers(a, lm, palm_col, fingers, perp, width)
    return out


def ghost_fingers(a, lm, palm_col, fingers, perp, width) -> int:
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
        hits = 0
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
        n += hits >= 3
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


def best_crop(im, box, rot):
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
            c = im.crop((int(x - r * k), int(y - r * k), int(x + r * k), int(y + r * k)))
            c = c.rotate(rot + d, expand=True, fillcolor=im.getpixel((0, 0)))
            p = landmarks(c)[2]
            if best is None or p > best[0]:
                best = (p, c)
    return best[1]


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
        if a.auto:
            m, bad, view = read(im, tuple(int(v) for v in box.split(",")), float(rot or 0))
        else:
            m, bad, view = measure(im.crop(tuple(int(v) for v in box.split(","))).rotate(float(rot or 0), expand=True,
                                                                                         fillcolor=im.getpixel((0, 0))))
        view.save(f"{a.src}.hand{i}.png")
        print(json.dumps({"hand": h, "measure": m, "outside": bad}, ensure_ascii=False))
        ok = ok and not bad
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
