"""アタリで、元の絵の物の大きさが、人物の大きさと遠近に矛盾しないかを確かめる。

人物の背から「この奥行きでは 1 メートルが何画素か」を出し、物の枠の長い辺をメートルに直して、本物の大きさの幅と比べる。
奥行きは、絵から言えることだけで決める:
- 手に持てる物の枠の中に手首があれば、手に持っている。人物と同じ奥行き
- 地平線が測れて、物の下の端が地平線より下にある物は、床に置いた物として、下の端の高さから奥行きを出す
- どちらでもない物は、下の端が人物の足より上なら人物より奥にある。奥の物は小さく写るので、大きすぎることだけを言える
"""

# 物の長い辺の、本物の大きさ（メートル）。種類の中の小さい物から大きい物まで。前後に縮んで見える向きがあるので、小さい側は広めに取る（私の推測）
SIZES = {"bicycle": (0.6, 2.0), "car": (1.4, 5.5), "motorbike": (0.7, 2.6), "bus": (2.2, 14.0), "truck": (1.8, 16.0),
         "cat": (0.15, 0.9), "dog": (0.15, 1.4), "horse": (0.9, 3.0), "cow": (0.9, 3.0), "backpack": (0.2, 0.8),
         "umbrella": (0.3, 1.5), "handbag": (0.1, 0.7), "suitcase": (0.25, 1.0), "sports ball": (0.04, 0.6), "bottle": (0.08, 0.45),
         "wine glass": (0.08, 0.3), "cup": (0.05, 0.28), "fork": (0.05, 0.3), "knife": (0.05, 0.45), "spoon": (0.05, 0.35),
         "bowl": (0.06, 0.45), "banana": (0.06, 0.28), "apple": (0.05, 0.13), "sandwich": (0.05, 0.4), "orange": (0.05, 0.13),
         "pizza": (0.1, 0.5), "donut": (0.04, 0.18), "cake": (0.05, 0.6), "chair": (0.35, 1.4), "laptop": (0.15, 0.5),
         "cell phone": (0.05, 0.22), "book": (0.06, 0.5), "teddy bear": (0.08, 1.4), "toothbrush": (0.06, 0.25),
         "baseball bat": (0.3, 1.2), "skateboard": (0.3, 1.1), "surfboard": (0.8, 3.2), "tennis racket": (0.3, 0.8)}
NAMES = {"bicycle": "自転車", "car": "車", "motorbike": "バイク", "bus": "バス", "truck": "トラック", "cat": "猫", "dog": "犬", "horse": "馬",
         "cow": "牛", "backpack": "リュック", "umbrella": "傘", "handbag": "手提げ", "suitcase": "旅行かばん", "sports ball": "ボール",
         "bottle": "瓶", "wine glass": "グラス", "cup": "カップ", "fork": "フォーク", "knife": "ナイフ", "spoon": "スプーン", "bowl": "鉢",
         "banana": "バナナ", "apple": "りんご", "sandwich": "サンドイッチ", "orange": "オレンジ", "pizza": "ピザ", "donut": "ドーナツ",
         "cake": "ケーキ", "chair": "椅子", "laptop": "ノートパソコン", "cell phone": "携帯電話", "book": "本", "teddy bear": "ぬいぐるみ",
         "toothbrush": "歯ブラシ", "baseball bat": "バット", "skateboard": "スケートボード", "surfboard": "サーフボード",
         "tennis racket": "ラケット"}
NOT_HELD = ("bicycle", "car", "motorbike", "bus", "truck", "cat", "dog", "horse", "cow", "chair", "surfboard")   # 枠に手首が重なっても、持っているとはみない物
SPARE = 1.6        # 幅からこの倍まで外れても、絵の誇張とみて崩れにしない（私の推測）
STATURE = 1.58     # 人物の背（メートル）。頼みの人物の年や背は絵から決められないので、大人の真ん中あたりを置く（私の推測）
TORSO = 0.29       # 肩から腰までの長さの、背に対する割合（私の推測。足が絵の外の絵で、背の見当に使う）
ASKED = ("giant", "huge", "oversized", "gigantic", "enormous", "miniature", "tiny", "mini ", "minigirl", "size difference", "chibi")


def _middle(points, name):
    pair = [points[k] for k in (f"left_{name}", f"right_{name}") if k in points]
    return None if not pair else (sum(p[0] for p in pair) / len(pair), sum(p[1] for p in pair) / len(pair))


def metre(points: dict):
    """人物の奥行きでの 1 メートルの画素。肩と腰が読めなければ None。胴の長さは、座っても、足が絵の外でも変わらない"""
    shoulder, hip = _middle(points, "shoulder"), _middle(points, "hip")
    if shoulder is None or hip is None:
        return None
    torso = ((shoulder[0] - hip[0]) ** 2 + (shoulder[1] - hip[1]) ** 2) ** 0.5
    return torso / (TORSO * STATURE) if torso >= 8 else None


def disagreements(things, points: dict, prompt: str = "", eye_row=None) -> list:
    """大きさが矛盾する物。things は (種類, 枠) の並び、eye_row は地平線の行（測れたときだけ）。
    1 つは {"label", "name", "box", "size"（メートル）, "ratio"（正しい大きさにするための倍）, "why"}。
    頼みが大きさを変えた絵（巨大な物、ちびキャラ）では確かめない"""
    if any(word in prompt.lower() for word in ASKED):
        return []
    scale = metre(points)
    if scale is None:
        return []
    ankle = _middle(points, "ankle")
    wrists = [points[k] for k in ("left_wrist", "right_wrist") if k in points]
    out = []
    for label, box in things:
        if label not in SIZES:
            continue
        x0, y0, x1, y1 = map(float, box)
        grow = 0.05 * scale   # 手首は物の縁のすぐ外にあることがある（5 センチ）
        held = label not in NOT_HELD and any(x0 - grow <= x <= x1 + grow and y0 - grow <= y <= y1 + grow for x, y in wrists)
        here, both = scale, held
        if not held and ankle is not None and eye_row is not None and eye_row < min(y1, ankle[1]) - 1:
            here, both = scale * (y1 - eye_row) / (ankle[1] - eye_row), True
        elif not held and (ankle is None or y1 > ankle[1]):
            continue   # 奥行きが決められない（足が絵の外、または人物より手前）
        size = max(x1 - x0, y1 - y0) / here
        least, most = SIZES[label]
        if size > most * SPARE or (both and size < least / SPARE):
            ratio = (most if size > most else least) / size
            out.append({"label": label, "name": NAMES[label], "box": [round(v) for v in (x0, y0, x1, y1)], "size": round(size, 2),
                        "ratio": round(ratio, 2),
                        "why": f"{NAMES[label]}が人物に比べて{'大き' if size > most else '小さ'}すぎる（{size:.2f} メートル。本物は {least}〜{most} メートル）"})
    return out


def mask(size, thing):
    """描き直す所: 今の枠と、正しい大きさにした枠の両方（下の端と横の真ん中をそろえる。床や手から浮かせない）"""
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = thing["box"]
    out = Image.new("L", size, 0)
    draw = ImageDraw.Draw(out)
    middle, w, h = (x0 + x1) / 2, (x1 - x0) * thing["ratio"], (y1 - y0) * thing["ratio"]
    pad = 0.06 * max(x1 - x0, y1 - y0, w, h)
    for box in ((x0, y0, x1, y1), (middle - w / 2, y1 - h, middle + w / 2, y1)):
        draw.rectangle((box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad), fill=255)
    return out
