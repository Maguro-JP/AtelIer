"""人物以外の題材の検品。題材を頼みの言葉から 10 種に分け、人が一目で気づく崩れを数字で測る。

人物の検品（手・足・顔・骨組み）は人の形を前提にしていて、建物・風景・乗り物・物・文字の絵では何も見ていなかった。
ここでは題材ごとに、模型が崩しやすく、人なら一目で分かる物を測る。
- 建物と街: 縦の線の倒れ、窓の並びの間隔、消える点のそろい
- 風景: 空と地面の間の塗り残しの帯、空が下にある逆さの絵
- 乗り物: 車輪の数（自転車・バイクなど、数の決まった物だけ）
- 動物: 足の数の崩れ（タグ）
- 物: 頼んだ数と、描いた塊の数
- 文字とロゴ: 頼んだ文字が読めるか（OCR の部品があるときだけ）
- 模様: 繰り返しのそろい
- 背景だけの絵: 頼んでいない人
測れなかった物は readable を False にし、「崩れが無い」とは返さない。部品はあるのに絵から読めない物は unreadable（工程の崩れ。
精度優先は直して確かめ直す）、部品が無い物は missing_parts（絵の崩れではない。利用者に「この検品は部品が無くて読めていない」と出す）に分ける。
線の読み取りは phase_tools の Hough（_hough_lines）と塊（_components）を使い回し、同じ計算を 2 度作らない。
閾値は合成の絵と Actions の絵で決めた。動かすときは docs/knowledge/subject-qc.md の数字と比べる。
"""
from __future__ import annotations

import math
import re

# 題材の種類。順に見て、最初に当たった種類にする（「街の中の車」は乗り物を先に見る）
SUBJECTS = ["person", "animal", "vehicle", "text", "pattern", "building", "interior", "object", "landscape", "background"]
NAMES = {"person": "人物", "animal": "動物", "vehicle": "乗り物", "building": "建物と街", "landscape": "風景",
         "interior": "室内", "object": "物", "text": "文字とロゴ", "pattern": "模様", "background": "背景だけの絵"}
WORDS = {
    "person": ("1girl", "1boy", "girl", "boy", "woman", "man", "person", "people", "portrait", "少女", "少年", "女性", "男性", "人物", "人"),
    "animal": ("dog", "cat", "bird", "horse", "animal", "fox", "wolf", "bear", "rabbit", "deer", "lion", "tiger", "cow", "sheep",
               "犬", "猫", "鳥", "馬", "動物", "狐", "狼", "熊", "兎", "鹿", "牛", "羊"),
    "vehicle": ("car", "vehicle", "truck", "bus", "bicycle", "bike", "motorcycle", "train", "airplane", "ship", "boat", "tricycle",
                "車", "自動車", "自転車", "バイク", "電車", "列車", "飛行機", "船", "乗り物", "トラック", "バス"),
    "text": ("text", "logo", "lettering", "sign", "title", "文字", "ロゴ", "看板", "題字"),
    "pattern": ("pattern", "seamless", "tile", "texture", "wallpaper", "模様", "柄", "テクスチャ", "壁紙"),
    "building": ("building", "city", "street", "house", "tower", "castle", "skyscraper", "town", "architecture",
                 "建物", "街", "町", "家", "塔", "城", "ビル", "通り"),
    "interior": ("room", "interior", "kitchen", "bedroom", "office", "classroom", "cafe", "部屋", "室内", "台所", "寝室", "教室", "カフェ"),
    "object": ("food", "cake", "apple", "cup", "tool", "camera", "pen", "guitar", "device", "machine", "still life",
               "食べ物", "ケーキ", "林檎", "りんご", "カップ", "道具", "機材", "カメラ", "ペン", "ギター", "機械", "静物"),
    "landscape": ("landscape", "scenery", "sky", "sea", "ocean", "mountain", "forest", "lake", "field", "beach",
                  "風景", "景色", "空", "海", "山", "森", "湖", "野原", "浜"),
}
NO_PEOPLE = ("no humans", "no people", "scenery only", "background only", "人なし", "人物なし", "背景だけ", "背景のみ")

# 閾値（私の推測。Actions の絵で見直す）
VERTICAL_LEAN_MOST = 4.0     # 縦の線の倒れ（度）。見上げ・見下ろしの頼みでは見ない（三点透視で縦の線が倒れるのは正しい）
WINDOW_CV_MOST = 0.35        # 1 つの壁の窓の間隔の変動係数
VANISH_SHARE_LEAST = 0.4     # 斜めの線の交点が、消える点の近くに集まる割合
GAP_ROWS_SHARE = 0.02        # 空と地面の間の、塗っていない帯の高さ（絵の高さに対する割合）
PATTERN_DIFF_MOST = 0.18     # 模様の繰り返しの、隣の区画との差（明るさの差の平均 / 255）
TEXT_SIMILAR_LEAST = 0.8     # 頼んだ文字と読んだ文字の近さ
LOW_ANGLE = ("from below", "from above", "low angle", "high angle", "worm's eye", "bird's eye", "fisheye",
             "見上げ", "見下ろし", "俯瞰", "あおり", "魚眼")
# 数の決まった乗り物の車輪（見える数の上限）。車は向きで見える数が変わるので入れない
WHEELS = {"unicycle": 1, "bicycle": 2, "bike": 2, "motorcycle": 2, "tricycle": 3,
          "一輪車": 1, "自転車": 2, "バイク": 2, "三輪車": 3}
# 繰り返しを求める模様の語。このときだけ模様の周期を測る
REPEAT_WORDS = ("checkered", "checker", "checkerboard", "plaid", "stripe", "striped", "stripes", "grid", "tartan", "gingham",
                "polka dot", "polka dots", "houndstooth", "argyle",
                "市松", "縞", "ストライプ", "格子", "チェック", "水玉", "千鳥格子", "ギンガム")
# 丸い物の語。数を頼んだとき、塊でなく円の数で数える
ROUND_WORDS = ("apple", "orange", "ball", "tomato", "coin", "plate", "donut", "peach", "lemon", "egg", "cookie",
               "林檎", "りんご", "蜜柑", "みかん", "ボール", "トマト", "硬貨", "皿", "ドーナツ", "桃", "卵", "クッキー")
# 足の数の崩れを示すタグと下限（wd-tagger の読み）
LEG_TAGS = {"extra legs": 0.35, "multiple legs": 0.5, "too many legs": 0.35, "missing limb": 0.4, "amputee": 0.5}
HAND_PEOPLE = ("1girl", "1boy", "2girls", "2boys", "multiple girls", "multiple boys", "solo", "1other")
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
           "一つ": 1, "二つ": 2, "三つ": 3, "四つ": 4, "五つ": 5, "六つ": 6, "七つ": 7, "八つ": 8, "九つ": 9, "十": 10,
           "1つ": 1, "2つ": 2, "3つ": 3, "4つ": 4, "5つ": 5, "6つ": 6, "7つ": 7, "8つ": 8, "9つ": 9}


def _has(low: str, w: str) -> bool:
    if re.fullmatch(r"[\x00-\x7f]+", w):
        return re.search(r"(?<![a-z])" + re.escape(w) + r"(?:s|es)?(?![a-z])", low) is not None
    return w in low


def kind(prompt: str) -> str:
    """頼みの言葉から題材の種類。人がいない頼み（no humans・背景だけ）は人物にしない。決め手が無ければ "unknown"
    （その場で調べる形 research_check に回す）"""
    low = str(prompt).lower()
    no_people = any(_has(low, w) for w in NO_PEOPLE)
    for k in SUBJECTS:
        if k == "background":
            continue
        if k == "person" and no_people:
            continue
        if no_people and k not in ("text", "pattern"):
            return "background"   # 人のいない頼みは、場所の語より「背景だけの絵」を先にする（人がいないかを見る）
        if any(_has(low, w) for w in WORDS[k]):
            return k
    return "unknown"


# 棚卸しの表。題材ごとに、今の検品が見ている物と見ていない物。docs/knowledge/subject-qc.md と同じ中身を持ち、試験が食い違いを見る
# 値: (見ている物, 見ていない物)。見ている物の後ろの括弧は測る部品
COVERAGE = {
    "person": (["人数（RT-DETR・タグ）", "頼んだ物（wd-tagger）", "手の指の数（hand_check）", "足・顔（hand_check）",
                "骨の比（VitPose）", "余分な部位（segformer の塊）", "反転・縮めて見る", "地平線の傾き"],
               ["持ち物の数と持ち方", "服の左右"]),
    "animal": (["頼んだ物（wd-tagger）", "顔・足の有無（subject_kind の face）", "足の数の崩れ（タグ、この検品）", "見える足の数（画素、立つ・歩く頼み、この検品）", "地平線の傾き"],
               ["座る・伏せる絵の足", "尾・耳の数"]),
    "vehicle": (["タイヤの丸み・左右のタイヤの大きさ（phase_tools）", "左右対称（正面の頼み）", "遠近の収束",
                 "車輪の数（数の決まった乗り物、この検品）"],
                ["車の向きごとの見える車輪の数", "窓・扉の数"]),
    "building": (["地平線の傾き", "遠近の収束（2 本）", "縦の線の倒れ（この検品）", "窓の並び（この検品）", "消える点のそろい（この検品）"],
                 ["窓の大きさのそろい", "階の数"]),
    "landscape": (["地平線の傾き", "水の光・葉のつや", "空と地面の間の塗り残し（この検品）", "空が下の逆さの絵（この検品）"],
                  ["山の稜線の重なり", "影の向きのそろい"]),
    "interior": (["地平線の傾き", "遠近の収束", "縦の線の倒れ（この検品）", "消える点のそろい（この検品）"],
                 ["家具の脚の数", "床と壁の境目"]),
    "object": (["頼んだ物（wd-tagger）", "画面の重さ", "頼んだ数と塊の数（この検品）", "その場で調べた項目（research_check）"],
               ["部品の並び（その場で調べた項目のうち order は測る道具が無い）"]),
    "text": (["頼んだ文字が読めるか（OCR があるとき、この検品）"], ["字の形の崩れ（OCR が無いとき）", "ロゴの左右対称"]),
    "pattern": (["繰り返しのそろい（この検品）", "頼んだ色との比べ（この検品）"], ["継ぎ目（端と端がつながるか）"]),
    "background": (["頼んでいない人（wd-tagger、この検品）", "地平線の傾き", "遠近の収束"], ["主役が無いことの確かめ"]),
}
# 描く道具の棚卸し。人物以外での動き
TOOLS = {
    "部品分け（segformer の顔・腕・脚）": "人物だけ。人物以外は塊が出ず、直しの囲みが作れない → subject_parts の空・地面・主役の面で補う",
    "囲み（hand/foot/face の枠）": "人物だけ。乗り物はタイヤの枠、遠近は線の枠（phase_tools）。建物の縦線・窓は線の枠（この検品の box）",
    "下塗りの面（主役のシルエット）": "どの題材でも動く（明るさのシルエット）。全画面の風景は主役が無く、空と地面の面に分ける（subject_parts）",
    "工程: 目的・サムネイル": "どの題材でも動く（頼み・画面の重さ）",
    "工程: アタリ": "人物前提（骨組み・等身）。物（object）は頼んだ物と画面の重さだけ。建物の遠近の線、風景の空と地面の段は STEPS で持つ",
    "工程: 線画・塗り・仕上げ": "線・塗りは題材を問わず動く。仕上げの手・足・顔は顔のある物だけ。物は縮めて見る・タイヤ・対称・遠近",
}


def _lines(image, most: int = 24):
    from atelier.ai import phase_tools as pt
    return pt._hough_lines(image, max_lines=most)


def vertical_lean(image) -> dict:
    """縦の線の倒れ。強い縁のうち縦に近い（縁の向きが縦から 20 度以内）画素の、縁の傾き（度）の中央値の絶対値。
    建物の縦の縁は、見上げ・見下ろしで無ければ縦に立つ。縦に近い縁が少なければ読めない。
    Hough（phase_tools）は 2 度刻みで、長い縁より窓の縁の数に引かれたので、縁の画素の向きを直に数える"""
    import numpy as np
    from scipy import ndimage
    from atelier.ai import phase_tools as pt
    L = ndimage.gaussian_filter(pt.luminance(image), 2.0)   # 画素の段差（ギザギザ）でなく、線の向きを見る
    gx = ndimage.sobel(L, axis=1)
    gy = ndimage.sobel(L, axis=0)
    mag = np.hypot(gx, gy)
    strong = mag > max(float(np.percentile(mag, 90)), 40.0)
    ang = np.degrees(np.arctan2(gy, gx))          # 勾配の向き。縦の縁は 0 か ±180
    ang = (ang + 90) % 180 - 90                   # -90..90 に畳む（明暗の向きを問わない）
    near = strong & (np.abs(ang) <= 20)
    if near.sum() < 0.002 * L.size:
        return {"readable": False, "reason": "縦の縁が足りません"}
    med = float(np.median(ang[near]))
    return {"readable": True, "lean": round(abs(med), 1), "count": int(near.sum())}


def window_grid(image) -> dict:
    """窓の並び。暗い小さな四角い塊（窓）を取り、大きさのそろった窓が同じ高さで続く並び（1 つの壁）ごとに、隣の窓との間隔の
    変動係数を測る。並びは、窓の高さと幅が並びの最初の窓の 0.8〜1.25 倍で、間隔が窓の幅の 3 倍より狭い間だけ続ける
    （広い間は別の建物）。4 つ以上の窓が続く並びが無ければ、当てはまらない物として返す。
    前は段の中の全部の窓（別の建物の窓、大きさの違う窓）をまとめて測り、整った街の絵を崩れと読んだ"""
    import numpy as np
    from scipy import ndimage
    from atelier.ai import phase_tools as pt
    L = pt.luminance(image)
    dark = L < min(90.0, float(np.percentile(L, 30)))
    lab, n = ndimage.label(dark)
    area = L.size
    wins = []
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        hh, ww = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        fill = float((lab[sl] == i).mean())
        if 0.0005 * area <= hh * ww <= 0.03 * area and 0.25 <= ww / hh <= 4 and fill >= 0.7:   # 四角く詰まった塊だけ
            wins.append(((sl[1].start + sl[1].stop) / 2, (sl[0].start + sl[0].stop) / 2, hh, ww))
    runs = []
    for x, y, hh, ww in sorted(wins, key=lambda t: (round(t[1] / max(t[2], 1)), t[0])):
        for r in runs:
            x0, y0, h0, w0 = r[0]
            lx = r[-1][0]
            if (abs(y - y0) < h0 / 3 and 0.8 <= hh / h0 <= 1.25 and 0.8 <= ww / w0 <= 1.25
                    and 0 < x - lx < 3 * w0 + w0):
                r.append((x, y, hh, ww))
                break
        else:
            runs.append([(x, y, hh, ww)])
    worst, used = None, 0
    for r in runs:
        if len(r) < 4:
            continue
        gaps = np.diff([t[0] for t in r]).astype(float)
        cv = float(gaps.std() / gaps.mean())
        used += 1
        worst = cv if worst is None else max(worst, cv)
    if worst is None:
        return {"readable": False, "applicable": False, "reason": "大きさのそろった窓が 4 つ続く並びがありません"}
    return {"readable": True, "cv": round(worst, 3), "rows": used, "windows": len(wins)}


def vanish_spread(image) -> dict:
    """消える点のそろい。斜めの線どうしの交点のうち、交点の中央値から絵の対角の 15% 以内に入る割合。
    斜めの線が 4 本無ければ読めない（2 本なら phase_tools.vanishing で足りる）"""
    dg = [(t, r) for t, r, _v in _lines(image, most=32) if 15 <= t <= 75 or 105 <= t <= 165]
    if len(dg) < 4:   # 斜めの線が 3 本までなら、消える点は phase_tools.vanishing（2 本）が見る。正面の壁は斜めの線が無くて当たり前
        return {"readable": False, "applicable": False, "reason": f"斜めの線が {len(dg)} 本です"}
    pts = []
    for i in range(len(dg)):
        for j in range(i + 1, len(dg)):
            (t1, r1), (t2, r2) = dg[i], dg[j]
            a1, a2 = math.radians(t1), math.radians(t2)
            det = math.cos(a1) * math.sin(a2) - math.cos(a2) * math.sin(a1)
            if abs(det) < 0.05:
                continue
            pts.append(((r1 * math.sin(a2) - r2 * math.sin(a1)) / det, (math.cos(a1) * r2 - math.cos(a2) * r1) / det))
    if len(pts) < 3:   # 斜めの線がほぼ平行（正面に近い室内・壁）。消える点が絵の外にあって当たり前なので、当てはまらない物にする
        return {"readable": False, "applicable": False, "reason": "交点が見つかりません"}
    w, h = image.size
    xs = sorted(p[0] for p in pts)
    ys = sorted(p[1] for p in pts)
    mx, my = xs[len(xs) // 2], ys[len(ys) // 2]
    near = 0.15 * math.hypot(w, h)
    share = sum(math.hypot(x - mx, y - my) <= near for x, y in pts) / len(pts)
    return {"readable": True, "share": round(share, 3), "point": (round(mx, 1), round(my, 1)), "lines": len(dg)}


def sky_ground(image) -> dict:
    """空と地面のつながり。行ごとの明るさのばらつきが無く、紙の白に近い行が続く帯（塗り残し）の高さと、
    上半分と下半分の青み（空が下にある逆さの絵）を測る"""
    import numpy as np
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    h = a.shape[0]
    lum = a.mean(axis=2)
    flat_white = (lum.mean(axis=1) > 235) & (lum.std(axis=1) < 6)
    # 上と下の端の白い行（紙の縁）は数えない。絵の真ん中 80% の中の一番長い帯
    run = best = 0
    for y in range(int(h * 0.1), int(h * 0.9)):
        run = run + 1 if flat_white[y] else 0
        best = max(best, run)
    blue = a[..., 2] - (a[..., 0] + a[..., 1]) / 2
    top, bottom = float(blue[: h // 3].mean()), float(blue[-h // 3:].mean())
    top_l, bottom_l = float(lum[: h // 3].mean()), float(lum[-h // 3:].mean())
    upside = bottom > top + 25 and bottom_l > top_l + 25   # 下の 3 分の 1 が上より青く明るい（空が下）
    return {"readable": True, "gap": round(best / h, 3), "upside_down": bool(upside)}


def pattern_repeat(image, tiles: int = 4) -> dict:
    """模様の繰り返しのそろい。明るさの自己相関で周期を読み、周期の区画どうしの差の平均を測る。周期が読めなければ読めない"""
    import numpy as np
    from atelier.ai import phase_tools as pt
    L = pt.luminance(image).astype(np.float32)
    h, w = L.shape
    best = None
    for axis, n in ((1, w), (0, h)):
        prof = L.mean(axis=0 if axis == 1 else 1)
        prof = prof - prof.mean()
        if prof.std() < 0.5:   # 向きに変化が無い（縦縞の縦の向き）。誤差だけの相関を周期と読まない
            continue
        ac = np.correlate(prof, prof, mode="full")[n - 1:]
        ac = ac / ac[0]
        lo = max(4, n // 16)
        hi = n // 2
        if hi <= lo:
            continue
        p = int(np.argmax(ac[lo:hi])) + lo
        if ac[p] > 0.3 and (best is None or ac[p] > best[2]):
            best = (axis, p, float(ac[p]))
    if best is None:
        return {"readable": False, "reason": "繰り返しの周期が読めません"}
    axis, p, _c = best
    diffs = []
    for k in range(min(tiles, (w if axis == 1 else h) // p - 1)):
        if axis == 1:
            d = np.abs(L[:, k * p:(k + 1) * p] - L[:, (k + 1) * p:(k + 2) * p]).mean()
        else:
            d = np.abs(L[k * p:(k + 1) * p] - L[(k + 1) * p:(k + 2) * p]).mean()
        diffs.append(float(d) / 255)
    if not diffs:
        return {"readable": False, "reason": "周期が絵の半分より長い"}
    return {"readable": True, "period": p, "diff": round(max(diffs), 3)}


def asked_count(prompt: str) -> int | None:
    """頼んだ物の数（"three apples"、"3 cups"、"林檎が三つ"）。数が無ければ None。人の数（1girl など）は数えない"""
    low = str(prompt).lower()
    m = re.search(r"(?<![a-z0-9])(\d{1,2})\s+(?!girls?\b|boys?\b|others?\b)([a-z]+)", low)
    if m:
        return int(m.group(1))
    for w, n in NUMBERS.items():
        if re.fullmatch(r"[a-z]+", w):
            if re.search(r"(?<![a-z])" + w + r"\s+(?!girls?\b|boys?\b)[a-z]+", low):
                return n
        elif w in low:
            return n
    return None


def count_blobs(image, least: float = 0.01) -> dict:
    """主役の塊の数。シルエットの連結成分のうち、絵の面積の least 以上の物。全画面が 1 つの塊なら読めない"""
    import numpy as np
    from atelier.ai import phase_tools as pt
    got = pt._components(image)
    if got is None:
        return {"readable": False, "missing_part": True, "reason": "塊を分ける部品（scipy）がありません"}
    lab, sizes, _big = got
    area = lab.size
    big = [s for s in sizes if s >= least * area]
    if len(big) == 1 and big[0] > 0.8 * area:
        return {"readable": False, "reason": "全画面が 1 つの塊です"}
    return {"readable": True, "count": int(len(big)), "share": round(float(np.sum(big)) / area, 3)}


def asked_text(prompt: str) -> str | None:
    """頼んだ文字（引用符か「」の中）。無ければ None"""
    m = re.search(r"[\"“「『]([^\"”」』]{1,40})[\"”」』]", str(prompt))
    return m.group(1).strip() if m else None


def read_text(image) -> dict:
    """絵の中の文字を OCR で読む。rapidocr_onnxruntime（Apache-2.0）か pytesseract（Apache-2.0、tesseract が要る）のどちらか。
    どちらも無ければ読めない"""
    try:
        from rapidocr_onnxruntime import RapidOCR
        import numpy as np
        res, _t = RapidOCR()(np.asarray(image.convert("RGB")))
        return {"readable": True, "text": " ".join(r[1] for r in res or [])}
    except ImportError:
        pass
    except Exception as e:   # noqa: BLE001  OCR が落ちても描く流れを止めない。読めなかったと返す
        return {"readable": False, "reason": f"OCR が落ちました（{type(e).__name__}）"}
    try:
        import pytesseract
        return {"readable": True, "text": pytesseract.image_to_string(image.convert("RGB"))}
    except Exception as e:   # noqa: BLE001
        return {"readable": False, "missing_part": True, "reason": f"文字を読む部品がありません（{type(e).__name__}）。AI のメニューの「検品の部品を取り直す」から入れられます"}


def similar(a: str, b: str) -> float:
    import difflib
    na = re.sub(r"\s+", "", a.lower())
    nb = re.sub(r"\s+", "", b.lower())
    if not na:
        return 0.0
    if na in nb:
        return 1.0
    return round(difflib.SequenceMatcher(None, na, nb).ratio(), 3)


def _tag(tags, name):
    return float((tags or {}).get(name, 0.0))


def check(image, prompt: str, tags: dict | None = None, ocr=read_text) -> dict:
    """題材ごとの検品。返す欄: kind・flaws（崩れの文）・numbers・unreadable（絵から読めなかった物と理由）・
    missing_parts（部品が無くて読めていない検品）・regions。tags は wd-tagger の読み（request_check の read）。無ければ missing_parts に入れる"""
    k = kind(prompt)
    low = str(prompt).lower()
    flaws, numbers, unreadable, regions, missing = [], {"kind": k}, [], [], []

    def need(name, res):
        """読めたか。部品が無いのは絵の崩れでないので missing に、部品はあるのに絵から読めないのは unreadable（工程の崩れ）に入れる。
        当てはまらない（正面の壁に斜めの線が無い）物はどちらにも入れない"""
        if res.get("readable"):
            return True
        if res.get("applicable") is False:
            return False
        (missing if res.get("missing_part") else unreadable).append(f"{name}: {res.get('reason', '読めません')}")
        return False

    if k in ("building", "interior"):
        if not any(_has(low, w) for w in LOW_ANGLE):
            v = vertical_lean(image)
            if need("縦の線", v):
                numbers["vertical_lean"] = v["lean"]
                if v["lean"] > VERTICAL_LEAN_MOST:
                    flaws.append(f"建物の縦の線が倒れている（{v['lean']} 度）")
        vs = vanish_spread(image)
        if need("消える点", vs):
            numbers["vanish_share"] = vs["share"]
            if vs["share"] < VANISH_SHARE_LEAST:
                flaws.append(f"消失点がそろわない（交点の集まり {vs['share']}）")
    if k == "building" and any(_has(low, w) for w in ("window", "windows", "窓")):
        wg = window_grid(image)
        if need("窓の並び", wg):
            numbers["window_cv"] = wg["cv"]
            if wg["cv"] > WINDOW_CV_MOST:
                flaws.append(f"窓の並びの間隔がばらつく（変動 {wg['cv']}）")
    if k in ("landscape", "background"):
        sg = sky_ground(image)
        numbers["gap"] = sg["gap"]
        if sg["gap"] > GAP_ROWS_SHARE:
            flaws.append(f"空と地面の間が塗られていない（帯 {sg['gap']}）")
        if sg["upside_down"]:
            flaws.append("空と地面が逆さ（下の方が空の色）")
    if k == "vehicle":
        want = next((n for w, n in WHEELS.items() if _has(low, w)), None)
        if want is not None:
            wc = wheel_circles(image)
            if need("車輪", wc):
                numbers["wheels"] = wc["count"]
                # 足りない車輪だけを崩れにする。多い方は、模型の絵ではサドル・枠の曲がりも円に読めて数えすぎた
                # （Actions の自転車の絵で 5 個）。増えた車輪は、まだ測れていない崩れとして残す
                if wc["count"] < want:
                    flaws.append(f"車輪の数が違う（{wc['count']} 個、頼んだ物は {want} 個）")
                    regions += [(b, "tire") for b in wc["boxes"]]
    if k == "animal":
        if tags is None:
            missing.append("足の数のタグ: 頼んだ物の検品の部品がありません")
        else:
            hit = [f"{t} {_tag(tags, t):.2f}" for t, least in LEG_TAGS.items() if _tag(tags, t) >= least and not _has(low, t)]
            if hit:
                flaws.append("足の数が崩れている（" + "、".join(hit) + "）")
    if k in ("object", "animal", "vehicle"):
        n = asked_count(prompt)
        if n is not None:
            if any(_has(low, w) for w in ROUND_WORDS):
                # 丸い物は、くっついて 1 つの塊になる（Actions の林檎 6 つを塊では 2 つと読んだ）。円の数で数える
                cb = wheel_circles(image)
            else:
                cb = count_blobs(image)
            if need("物の数", cb):
                numbers["blobs"] = cb["count"]
                round_ = any(_has(low, w) for w in ROUND_WORDS)
                # 塊で数えると、触れ合う物は 1 つにまとまる（Actions の正しいカップ 2 つの絵を 1 個と読んだ）。
                # 塊が頼んだ数より少ないのは崩れにせず、気づくだけ（numbers の blobs_fewer）にする
                if cb["count"] > n or (round_ and cb["count"] != n):
                    flaws.append(f"物の数が違う（{cb['count']} 個、頼んだ物は {n} 個）")
                elif cb["count"] < n:
                    numbers["blobs_fewer"] = True
    if k == "text":
        want = asked_text(prompt)
        if want is None:
            numbers["text_asked"] = None   # 頼みに引用符の文字が無い。比べる相手が無いので測らない
        else:
            rt = ocr(image)
            if need("文字", rt):
                s = similar(want, rt["text"])
                numbers["text_similar"] = s
                if s < TEXT_SIMILAR_LEAST:
                    flaws.append(f"頼んだ文字が読めない（近さ {s}）")
    if k == "pattern" and any(_has(low, w) for w in REPEAT_WORDS):
        # 繰り返しを頼んだ模様（市松・縞・格子）だけを測る。ばらまきの模様（花柄など）は周期が無くて当たり前で、
        # 測ると正しい絵を「読めない」として描き直させた
        pr = pattern_repeat(image)
        if need("模様", pr):
            numbers["pattern_diff"] = pr["diff"]
            if pr["diff"] > PATTERN_DIFF_MOST:
                flaws.append(f"模様の繰り返しがそろわない（差 {pr['diff']}）")
    if k == "background":
        if tags is None:
            missing.append("人のタグ: 頼んだ物の検品の部品がありません")
        else:
            hit = [t for t in HAND_PEOPLE if _tag(tags, t) >= 0.4]
            if hit:
                flaws.append("背景だけの絵の人数が 0 でない（" + "、".join(hit) + "）")
    ef, en, eu = extra_checks(image, prompt, k)
    flaws += ef
    numbers.update(en)
    unreadable += eu
    return {"kind": k, "flaws": flaws, "numbers": numbers, "unreadable": unreadable, "missing_parts": missing,
            "regions": regions, "readable": not unreadable and not missing}


def phase_flaws(image, prompt: str, req: dict | None = None, research=None) -> dict:
    """精度優先の工程から呼ぶ入口。題材の検品と、表に無い題材のときのその場の調べ物を 1 つにする。
    人物は今の検品（手・足・顔・骨組み）が見るので、ここでは何もしない。どの例外でも描く流れを止めない"""
    try:
        tags = (req or {}).get("read") if (req or {}).get("readable") else None
        res = check(image, prompt, tags=tags)
        if res["kind"] == "person":
            return {"flaws": [], "regions": [], "numbers": {}, "unreadable": [], "missing_parts": []}
        if res["kind"] == "unknown":
            from atelier.qc import research_check
            rc = research_check.check(image, prompt, research=research)
            res["flaws"] += rc["flaws"]
            res["unreadable"] += rc["unreadable"]
            res["missing_parts"] += rc.get("missing_parts", [])
            res["numbers"].update({f"調べた項目 {k}": v for k, v in rc["numbers"].items()})
        return res
    except Exception as e:   # noqa: BLE001  検品の部品が落ちても描く流れを止めない。読めなかったと残す
        return {"flaws": [], "regions": [], "numbers": {}, "missing_parts": [],
                "unreadable": [f"題材の検品が落ちました（{type(e).__name__}）"]}


# 4 本足で立つ動物と、2 本足の動物。立つ・歩く・走るの頼みのときだけ足を数える（座る・伏せる絵は足が隠れて当たり前）
QUADRUPEDS = ("horse", "dog", "cat", "cow", "sheep", "deer", "fox", "wolf", "bear", "lion", "tiger", "goat", "pig", "elephant",
              "馬", "犬", "猫", "牛", "羊", "鹿", "狐", "狼", "熊", "獅子", "虎", "山羊", "豚", "象")
BIPEDS = ("bird", "chicken", "penguin", "duck", "鳥", "鶏", "ペンギン", "鴨")
STANDING = ("standing", "walking", "running", "trotting", "full body", "立つ", "立って", "歩く", "走る", "全身")
SITTING = ("sitting", "lying", "sleeping", "curled", "座", "伏せ", "寝")


def subject_mask(image):
    """主役のマスク。行ごとの左右の縁の色を背景の色とし、そこから色の離れた画素の一番大きい塊（背景が一色に近い絵向け）"""
    import numpy as np
    from scipy import ndimage
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    # 背景は行ごとに左右の縁の色の中央値にする（空と地面のように、上下で色の違う背景でも主役を分ける）
    edge = np.concatenate([a[:, :8], a[:, -8:]], axis=1)
    bg = np.median(edge, axis=1)[:, None, :]
    spread = float(np.percentile(np.linalg.norm(edge - bg, axis=2), 90))
    m = np.linalg.norm(a - bg, axis=2) > max(40.0, spread * 1.5)
    m = ndimage.binary_opening(m, iterations=2)
    lab, n = ndimage.label(m)
    if n == 0:
        return None
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    big = int(np.argmax(sizes)) + 1
    if sizes[big - 1] < 0.005 * m.size:
        return None
    return lab == big


def count_legs(image) -> dict:
    """見える足の数。主役のマスクの下の方（枠の高さの 80〜92%）の行で、塊の切れ目で分かれた区間の数の最頻値。
    足の太さより細い区間（毛・尾の先）は数えない。主役が読めなければ読めない"""
    import numpy as np
    m = subject_mask(image)
    if m is None:
        return {"readable": False, "reason": "主役が背景から分かれません"}
    ys, xs = np.nonzero(m)
    y0, y1 = ys.min(), ys.max()
    x0, x1 = xs.min(), xs.max()
    hgt = y1 - y0 + 1
    least = max(2, int((x1 - x0 + 1) * 0.015))
    # 足は地面（主役の下の端）まで届く。尾の先・垂れた毛は届かないので、下の端の 4% の行に画素のある区間だけを数える
    # （Actions の馬の絵で、尾の先を 3 本目の足と数えていた）
    foot = m[int(y1 - hgt * 0.04):y1 + 1, x0:x1 + 1].any(axis=0)
    counts = []
    for y in range(int(y0 + hgt * 0.80), int(y0 + hgt * 0.92)):
        row = m[y, x0:x1 + 1].astype(int)
        edges = np.diff(np.concatenate([[0], row, [0]]))
        starts, ends = np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0]
        counts.append(int(sum((e - s) >= least and foot[s:e].any() for s, e in zip(starts, ends))))
    if not counts:
        return {"readable": False, "reason": "主役が小さすぎます"}
    legs = max(set(counts), key=counts.count)
    return {"readable": True, "legs": legs, "box": [int(x0), int(y0 + hgt * 0.75), int(x1) + 1, int(y1) + 1]}


def legs_expected(prompt: str) -> int | None:
    low = str(prompt).lower()
    if any(_has(low, w) for w in SITTING) or not any(_has(low, w) for w in STANDING):
        return None
    if any(_has(low, w) for w in QUADRUPEDS):
        return 4
    if any(_has(low, w) for w in BIPEDS):
        return 2
    return None


# 頼みの色の語と RGB。模様の色を頼んだ色と比べる
COLORS = {"red": (210, 40, 40), "white": (245, 245, 245), "black": (20, 20, 20), "blue": (40, 80, 210), "green": (50, 160, 60),
          "yellow": (240, 210, 40), "pink": (240, 150, 180), "purple": (130, 60, 170), "orange": (240, 140, 40),
          "brown": (130, 80, 40), "gray": (128, 128, 128), "grey": (128, 128, 128), "navy": (20, 30, 90),
          "赤": (210, 40, 40), "白": (245, 245, 245), "黒": (20, 20, 20), "青": (40, 80, 210), "緑": (50, 160, 60),
          "黄": (240, 210, 40), "桃": (240, 150, 180), "紫": (130, 60, 170), "橙": (240, 140, 40), "茶": (130, 80, 40), "灰": (128, 128, 128)}
COLOR_FAR = 90.0          # 頼んだ色から離れているとする距離（RGB）。私の推測
COLOR_STRAY_MOST = 0.15   # 頼んでいない色の面の割合の上限


def asked_colors(prompt: str) -> list[str]:
    low = str(prompt).lower()
    return [c for c in COLORS if _has(low, c)]


def color_match(image, names) -> dict:
    """絵の画素を頼んだ色の一番近い物に振り分け、どの色からも遠い画素の割合（stray）と、頼んだ色ごとの割合を測る"""
    import numpy as np
    a = np.asarray(image.convert("RGB").resize((128, 128)), dtype=np.float32).reshape(-1, 3)
    ref = np.array([COLORS[n] for n in names], dtype=np.float32)
    d = np.linalg.norm(a[:, None, :] - ref[None], axis=2)
    near = d.argmin(axis=1)
    far = d.min(axis=1) > COLOR_FAR
    share = {n: round(float(((near == i) & ~far).mean()), 3) for i, n in enumerate(names)}
    return {"readable": True, "stray": round(float(far.mean()), 3), "share": share}


def extra_checks(image, prompt: str, k: str) -> tuple[list, dict, list]:
    """足の数（画素）と模様の色。check から呼ぶ"""
    flaws, numbers, unreadable = [], {}, []
    if k == "animal":
        want = legs_expected(prompt)
        if want is not None:
            lg = count_legs(image)
            if not lg["readable"]:
                unreadable.append(f"足の数（画素）: {lg['reason']}")
            else:
                numbers["legs"] = lg["legs"]
                if lg["legs"] != want:
                    flaws.append(f"足の数が違う（見える足 {lg['legs']} 本、{want} 本のはず）")
    if k == "pattern":
        names = asked_colors(prompt)
        if names:
            cm = color_match(image, names)
            numbers["color_stray"] = cm["stray"]
            missing = [n for n, s in cm["share"].items() if s < 0.05]
            if cm["stray"] > COLOR_STRAY_MOST:
                flaws.append(f"模様に頼んでいない色がある（面の {cm['stray']}）")
            if missing:
                flaws.append("模様に頼んだ色が無い（" + "、".join(missing) + "）")
    return flaws, numbers, unreadable


def wheel_circles(image, side: int = 192) -> dict:
    """車輪の数。縁の画素から、勾配の向きに沿って円の中心に投票する（円のハフ変換）。半径は絵の短い辺の 8〜30%。
    円周の 35% 以上に縁が乗る円を、重ならないように強い順に数える。phase_tools のタイヤの塊は暗い小さな塊も数え、
    細い輪の自転車の車輪を数えられなかった（Actions の自転車の絵で 8 個）"""
    import numpy as np
    from scipy import ndimage
    from atelier.ai import phase_tools as pt
    w, h = image.size
    k = side / max(w, h)
    small = image.convert("RGB").resize((max(1, int(w * k)), max(1, int(h * k))))
    L = ndimage.gaussian_filter(pt.luminance(small), 1.0)
    gx, gy = ndimage.sobel(L, axis=1), ndimage.sobel(L, axis=0)
    mag = np.hypot(gx, gy)
    ys, xs = np.nonzero(mag > max(float(np.percentile(mag, 88)), 20.0))
    if len(xs) < 50:
        return {"readable": False, "reason": "縁が足りません"}
    ux, uy = gx[ys, xs] / mag[ys, xs], gy[ys, xs] / mag[ys, xs]
    H, W = L.shape
    found = []
    for r in range(int(min(H, W) * 0.08), int(min(H, W) * 0.30) + 1, 2):
        acc = np.zeros((H, W), np.float32)
        for sgn in (1, -1):
            cx = np.round(xs + sgn * r * ux).astype(int)
            cy = np.round(ys + sgn * r * uy).astype(int)
            ok = (cx >= 0) & (cx < W) & (cy >= 0) & (cy < H)
            np.add.at(acc, (cy[ok], cx[ok]), 1)
        acc = ndimage.uniform_filter(acc, 3) * 9
        share = acc / (2 * np.pi * r)
        y, x = np.unravel_index(int(np.argmax(share)), share.shape)
        while share[y, x] >= 0.35:
            found.append((float(share[y, x]), x, y, r))
            share[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1] = 0
            y, x = np.unravel_index(int(np.argmax(share)), share.shape)
    found.sort(reverse=True)
    keep = []
    for s_, x, y, r in found:
        if all(np.hypot(x - kx, y - ky) > 0.9 * (r + kr) for _s, kx, ky, kr in keep):   # 車輪どうしは重ならない
            keep.append((s_, x, y, r))
    boxes = [[int((x - r) / k), int((y - r) / k), int((x + r) / k), int((y + r) / k)] for _s, x, y, r in keep]
    return {"readable": True, "count": len(keep), "boxes": boxes, "shares": [round(s_, 3) for s_, _x, _y, _r in keep]}


# 気づくだけの検品（notices）。正確には数えられないが「おかしいかもしれない」を出す目安。工程の崩れにはしない
# （描き直しを回さない。誤りが正しい絵を壊さないように）。絵を見せるときに場所の印と 1 行で利用者に出す
NOTICE_TAGS = {"multiple tails": "尾が多いかもしれない", "extra tail": "尾が多いかもしれない", "extra ears": "耳が多いかもしれない",
               "extra legs": "足が多いかもしれない", "multiple legs": "足が多いかもしれない", "extra arms": "腕が多いかもしれない",
               "missing limb": "足か腕が欠けているかもしれない", "fused": "部品が溶けてつながっているかもしれない"}
NOTICE_LEAST = 0.15   # タグの読みの下限。崩れ（LEG_TAGS の 0.35 など）より低く、気づくだけに使う
HOLD_WORDS = ("holding", "持つ", "持って", "抱え")


def notices(image, prompt: str, tags: dict | None = None) -> list[dict]:
    """気づくだけの崩れ。返すのは [{"box": [x0, y0, x1, y1] か None, "text": 1 行}]。人物の頼みでは何も返さない
    （人物の検品の流れを変えない）。どの例外でも空を返す"""
    try:
        k = kind(prompt)
        if k == "person":
            return []
        low = str(prompt).lower()
        out = []
        for t, say in NOTICE_TAGS.items():
            v = _tag(tags, t)
            if v >= NOTICE_LEAST and not _has(low, t) and not any(o["text"] == say for o in out):
                out.append({"box": None, "text": f"{say}（タグ {t} {v:.2f}）"})
        if k == "vehicle":
            want = next((n for w, n in WHEELS.items() if _has(low, w)), None)
            if want is not None:
                wc = wheel_circles(image)
                if wc.get("readable") and wc["count"] > want:
                    # 車輪と読めた円が多い。サドル・枠の曲がり・溶けた所も円に読むので、どれかがおかしいかもしれない、まで
                    for b in wc["boxes"]:
                        out.append({"box": b, "text": f"車輪か枠がおかしいかもしれない（丸が {wc['count']} 個、{want} 個のはず）"})
        n = asked_count(prompt)
        if n is not None and not any(_has(low, w) for w in ROUND_WORDS) and k in ("object", "animal", "vehicle"):
            cb = count_blobs(image)
            if cb.get("readable") and cb["count"] < n:
                out.append({"box": None, "text": f"物の数が足りないかもしれない（塊 {cb['count']} 個、頼んだ物は {n} 個。触れ合う物は 1 つに数える）"})
        if tags is not None and any(_has(low, w) for w in HOLD_WORDS) and _tag(tags, "holding") < 0.2:
            out.append({"box": None, "text": f"持ち物を持っていないかもしれない（タグ holding {_tag(tags, 'holding'):.2f}）"})
        return out
    except Exception:   # noqa: BLE001  気づくだけの検品は、落ちても絵を止めない
        return []
