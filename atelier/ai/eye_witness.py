"""人物の目の場所の確かめ役。顔の点の模型（MediaPipe Face Landmarker の face_landmarks_detector）で、両目の瞳とまぶたを読む。

円と色の探し方（eye_finder）も、暗い塊の探し方（eye_dark_search）も、知らない絵では、ひげ・眉・前髪・まぶたを瞳とした。どちらの点数でも
その誤りは見分けられなかった（B-717）。写真で学んだこの模型は、アニメの絵ではひとりで決められるほど当たらないが、外し方が違うので、
同じ所を指すかを見る役に使う。使い方の決まりは eye_judge。

読みは切り出し方で揺れる。揺れの大きい読みは外れていることが多いので、切り出しを 6 通りに変えて読み、揺れも一緒に返す。
模型はリポジトリに入れて配る（2.5 MB、Apache License 2.0。docs/references.md）。取りに行く形にすると、つながらない利用者の目の直しが
丸ごと止まる。模型を動かす部品（ai-edge-litert）は手の検品と同じ物で、無ければ Missing を出す。"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

MODEL = Path(__file__).resolve().parents[1] / "assets" / "face" / "face_landmarks_detector.tflite"
SHA256 = "c7d54204ce0448474c7f3fa9af494787c0965cbdd6f20fc72867e43046bd43d5"
SIDE = 256            # 模型の入力の 1 辺
MISSING = "目の場所を確かめる部品（ai-edge-litert）が無いので、目の光と色は見ていません"
# 読み直しの切り出し: (広さの倍率, 傾き（ラジアン）, 左右を返すか)
VIEWS = ((1, 0, False), (1.25, 0, False), (0.88, 0, False), (1.05, 0.17, False), (1.05, -0.17, False), (1, 0, True))
# 両目の場所を決めて読むとき（fits）の切り出し: (両目の離れに対する、広さの半分, 真ん中を目の下へ下げる幅)
GUESSES = ((1.6, 0.35), (1.6, 0.55), (2, 0.45), (2, 0.65), (2.5, 0.6), (2.5, 0.85))
# 1 つの目の点の番号: 目尻と目頭、上のまぶた、下のまぶた、瞳の真ん中、瞳の縁、まぶたの輪郭（一回り）
EYES = (((33, 133), (159, 158, 160), (145, 153, 144), 468, (469, 470, 471, 472),
         (33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7)),
        ((362, 263), (386, 385, 387), (374, 380, 373), 473, (474, 475, 476, 477),
         (362, 398, 384, 385, 386, 387, 388, 466, 263, 249, 390, 373, 374, 380, 381, 382)))
_READER = None
_SEEN: dict = {}      # 前の読み（顔の周りの画素と体の点ごと）。検品は光と色で同じ絵を 2 度読む


class Missing(RuntimeError):
    """模型か、模型を動かす部品が無い"""


@dataclass(frozen=True)
class Eye:
    """1 つの目の読み（絵の座標）"""
    at: tuple          # 瞳の真ん中（6 回の読みの中央の値）
    wide: float        # 目の幅（目尻から目頭）
    sway: float        # 読みの揺れ: 真ん中から一番遠い読みまでの離れ ÷ 目の幅
    open: float        # 目の開き（縦 ÷ 横）の、6 回で一番小さい物
    ring: float        # 瞳の半径
    lids: tuple        # まぶたの輪郭の点の並び


@dataclass(frozen=True)
class Face:
    eyes: tuple        # 画面の左の目、右の目
    sure: float        # 顔らしさ（模型の値。6 回の読みの中央の値。0 に近いと、顔と読めていない）


def _reader():
    global _READER
    if _READER is None:
        try:
            from ai_edge_litert.interpreter import Interpreter
        except ImportError as e:
            raise Missing(MISSING) from e
        if not MODEL.exists():
            raise Missing("目の場所を確かめる模型が無いので、目の光と色は見ていません")
        it = Interpreter(model_content=MODEL.read_bytes(), num_threads=1)
        it.allocate_tensors()
        out = it.get_output_details()
        size = {o["index"]: int(it.get_tensor(o["index"]).size) for o in out}
        _READER = it, it.get_input_details()[0]["index"], next(i for i, n in size.items() if n >= 1000), [i for i, n in size.items() if n == 1]
    return _READER


def available() -> bool:
    try:
        _reader()
    except Missing:
        return False
    return True


def _once(image, cx, cy, half, turn):
    """(cx, cy) を真ん中に、半分の広さ half・傾き turn の四角を切り出して読む。(点の並び（絵の座標）, 顔らしさ)"""
    import numpy as np
    from PIL import Image
    it, put, points, scores = _reader()
    c, s, z = math.cos(turn), math.sin(turn), 2 * half / SIDE
    m = (z * c, -z * s, cx - half * c + half * s, z * s, z * c, cy - half * s - half * c)
    cut = image.transform((SIDE, SIDE), Image.AFFINE, m, Image.BICUBIC)
    it.set_tensor(put, (np.asarray(cut, np.float32) / 255)[None])
    it.invoke()
    p = it.get_tensor(points).reshape(-1, 3)[:, :2]
    sure = max(float(it.get_tensor(i).ravel()[0]) for i in scores)
    return np.stack([m[0] * p[:, 0] + m[1] * p[:, 1] + m[2], m[3] * p[:, 0] + m[4] * p[:, 1] + m[5]], axis=1), sure


def _fit(points):
    """読んだ顔に合わせた切り出し（真ん中の x, y, 半分の広さ, 傾き）"""
    face, across = points[:468], points[263] - points[33]
    low, high = face.min(0), face.max(0)
    return float(low[0] + high[0]) / 2, float(low[1] + high[1]) / 2, 0.75 * float(max(high - low)), math.atan2(across[1], across[0])


def _start(points):
    """体の点からの初めの切り出し"""
    a, b = points["left_eye"][:2], points["right_eye"][:2]
    right, left = sorted((tuple(a), tuple(b)))
    apart = max(math.dist(a, b), 6.0)
    turn = max(-0.7, min(0.7, math.atan2(left[1] - right[1], left[0] - right[0]))) if apart > 8 else 0.0
    mid = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    ears = [points[k] for k in ("left_ear", "right_ear") if k in points]
    head = max([apart] + [1.1 * math.dist(mid, e[:2]) for e in ears if len(e) < 3 or e[2] > 0.3])
    return mid[0] - 0.55 * head * math.sin(turn), mid[1] + 0.55 * head * math.cos(turn), 1.9 * head, turn


def read(image, points: dict):
    """体の点（left_eye と right_eye。耳があれば頭の大きさに使う）の周りの顔を読む。顔に合わせられなければ None"""
    import numpy as np
    from PIL import ImageOps
    image = image.convert("RGB")
    cx, cy, half, turn = _start(points)
    around = image.crop((int(cx - half), int(cy - half), int(cx + half) + 1, int(cy + half) + 1))
    key = hashlib.sha1(around.tobytes()).digest(), round(cx, 3), round(cy, 3), round(half, 3), round(turn, 4)
    if key in _SEEN:
        return _SEEN[key]
    got = None
    for _again in range(3):   # 読んだ顔の枠に切り出しを合わせ直す
        found, _sure = _once(image, cx, cy, half, turn)
        cx, cy, half, turn = _fit(found)
        if not 4 < half < 4000:
            break
    else:
        left, top = int(cx - 2 * half), int(cy - 2 * half)
        mirror = ImageOps.mirror(image.crop((left, top, int(cx + 2 * half), int(cy + 2 * half))))
        reads, sures = [], []
        for wide, lean, flip in VIEWS:
            if flip:
                p, sure = _once(mirror, mirror.width - (cx - left), cy - top, half * wide, -turn - lean)
                p = np.stack([mirror.width - p[:, 0] + left, p[:, 1] + top], axis=1)
            else:
                p, sure = _once(image, cx, cy, half * wide, turn + lean)
            reads.append((p, flip))
            sures.append(sure)
        got = Face(tuple(_eye(reads, k) for k in range(2)), float(np.median(sures)))
    if len(_SEEN) >= 16:
        _SEEN.clear()
    _SEEN[key] = got
    return got


def fits(image, left, right) -> float:
    """顔と読めない絵のための読み方。画面の左の瞳が left、右の瞳が right だと置いて、その 2 点に顔が合うように切り出して読む。
    返すのは、読んだ 2 つの瞳のずれの大きい方（6 回の読みの中央の値。両目の離れに対する割合）。
    前髪の先と本物の瞳を組にした 2 点は、合わせて切り出しても、読んだ瞳がそこに乗らない"""
    import numpy as np
    image = image.convert("RGB")
    apart = max(math.dist(left, right), 1e-6)
    turn = math.atan2(right[1] - left[1], right[0] - left[0])
    mx, my = (left[0] + right[0]) / 2, (left[1] + right[1]) / 2
    off = []
    for wide, down in GUESSES:
        p, _sure = _once(image, mx - down * apart * math.sin(turn), my + down * apart * math.cos(turn), wide * apart, turn)
        off.append([math.dist(p[EYES[k][3]], at) / apart for k, at in enumerate((left, right))])
    return float(np.median(off, 0).max())


def _eye(reads, k) -> Eye:
    """読みの並びから、画面の左から k 番目の目"""
    import numpy as np
    at, wide, opened, ring, lids = [], [], [], [], []
    for p, flip in reads:
        corner, up, low, iris, rim, outline = EYES[1 - k if flip else k]
        w = max(math.dist(*p[list(corner)]), 1e-6)
        at.append(p[iris])
        wide.append(w)
        opened.append(float(np.mean([math.dist(p[u], p[v]) for u, v in zip(up, low)])) / w)
        ring.append(float(np.mean([math.dist(p[r], p[iris]) for r in rim])))
        if not flip:
            lids.append(p[list(outline)])
    at, w = np.array(at), float(np.median(wide))
    mid = np.median(at, 0)
    return Eye((float(mid[0]), float(mid[1])), w, float(np.hypot(*(at - mid).T).max()) / w, min(opened), float(np.median(ring)),
               tuple((float(x), float(y)) for x, y in np.median(lids, 0)))
