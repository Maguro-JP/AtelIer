"""完成した絵の体の点・部位分け・手と足と顔の囲みを読む。どれも手元にある測る模型だけを使い、取りには行かない。

stages は模型を使わない計算なので、ここで先に読んで渡す。読めない物は空にし、そのために欠ける物を lacking に入れる
（読めなかったことを、崩れの無いことに見せない）。人物と読めなかった絵も、模型で見て居なかった絵と、確かめられなかった絵を分ける。
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

FACE_ROUND = 1.5   # 顔の囲み: 目・耳・鼻の点の広がりを、この倍に広げる（あごと額まで入る。私の推測）
EYES_UP = 0.3      # 目だけが読めた顔の囲みの真ん中: 2 つの目の真ん中から下へ、目の間のこの割合（私の推測）
HAND_ON = 0.4      # 手の真ん中: 肘から手首への向きに、前腕のこの割合だけ手首から先（私の推測）
LIMB_ROUND = 0.45  # 手と足の囲みの半分の大きさ（前腕・すねに対する割合。私の推測）


@dataclass
class Parts:
    points: dict = field(default_factory=dict)    # 体の点（名前から (x, y)）
    labels: object = None                         # 部位分けの番号の配列
    boxes: list = field(default_factory=list)     # 手・足・顔の囲み（x0, y0, x1, y1）
    lacking: list = field(default_factory=list)   # 読めなかったために欠ける物（画面に出す言葉）
    person: bool | None = None                    # 人物の絵か。None は、体の点の模型が無くて確かめられなかった


def read(picture, stop=lambda: None, say=lambda _what: None) -> Parts:
    """stop は区切りごとに呼ぶ。例外を出すと、そこで読むのをやめる。say には、読み始める物の名前を渡す"""
    from atelier.ai import plus_pipeline
    from atelier.dev.pro_flow import find_eyes
    base = picture.convert("RGB")

    def search(image):   # 目を探すのは長くかかるので、途中でも止められるようにする
        return find_eyes.find(image, stop)
    say("人物の体")
    points = _tried(_points, base, stop)
    got = Parts(points=points or {}, labels=_tried(_labels, base, stop))
    seen = bool(got.points) or plus_pipeline.figure_seen(base)
    if not got.points:   # 目だけでも場所が分かれば、目と口の線は引ける
        say("顔の目")
        got.points = _tried(_eyes if seen else search, base, stop) or {}
        seen = seen or bool(got.points)
    got.person = True if seen else None if points is None else False
    if got.person is False:
        return got   # 体の点の模型で見ても、人物の写らない絵。欠ける物は無い
    if got.person is None:
        got.lacking.append("人物の絵なら、アタリの骨組みと、目・口・手・足の細かい線")
        return got
    say("手と足")
    hands = _tried(_hands, base, stop) or []
    got.boxes = boxes_from(got.points, base.size, hands)
    whole = "left_shoulder" in got.points or "right_shoulder" in got.points
    if not whole:
        got.lacking.append("アタリの骨組みと、手・足の細かい線" if got.points else "アタリの骨組みと、小さい目・口・手・足の細かい線")
    elif not hands:
        got.lacking.append("アタリの指の骨")
    if got.labels is None:
        got.lacking.append("服と肌を分けた影の斜線" if whole else "影の斜線")
    return got


def _tried(measure, base, stop):
    stop()
    try:
        return measure(base)
    except Exception:   # noqa: BLE001  測れなくても絵は作れる。訳は記録に残し、欠ける物は lacking で画面に出す
        stop()   # 止めたための例外は、読めなかったこととして扱わない
        logging.getLogger(__name__).warning("%s を読めませんでした", measure.__name__, exc_info=True)
        return None


def _eyes(base):
    from atelier.person import eye_strokes
    return {name: e["iris"][:2] for name, e in zip(("right_eye", "left_eye"), eye_strokes.find(base) or ())}


def _points(base):
    from huggingface_hub import try_to_load_from_cache
    from atelier.ai import two_stage
    from atelier.files.paths import HUB
    if not isinstance(try_to_load_from_cache(two_stage.POSE, "config.json", cache_dir=str(HUB)), str):
        return None
    return two_stage.keypoints(base)


def _labels(base):
    from atelier.ai import part_labels
    return part_labels.seg(base) if part_labels.ready() else None


def _hands(base):
    from atelier.person import hand_check
    return [(*p.min(axis=0), *p.max(axis=0)) for p in hand_check.finger_points(base)]


def boxes_from(points, size, hands=()) -> list:
    """体の点と、読めた手の関節の囲みから、手・足・顔の囲みを作る。手の関節が読めた側は、そちらの囲みを使う"""
    out = [_grown(b, 0.25) for b in hands]
    face = [points[n] for n in ("nose", "left_eye", "right_eye", "left_ear", "right_ear") if n in points]
    if len(face) >= 3:
        xs, ys = zip(*face)
        cx, cy, r = (min(xs) + max(xs)) / 2, max(ys), FACE_ROUND * max(max(xs) - min(xs), max(ys) - min(ys)) / 2
        out.append((cx - r, cy - r, cx + r, cy + r))
    elif len(face) == 2:   # 目だけが読めた絵
        (ax, ay), (bx, by) = face
        r = math.dist(*face)
        cx, cy = (ax + bx) / 2, (ay + by) / 2 + EYES_UP * r
        out.append((cx - r, cy - r, cx + r, cy + r))
    for side in ("left", "right"):
        for joint, end, on in (("elbow", "wrist", HAND_ON), ("knee", "ankle", 0.1)):
            a, b = points.get(f"{side}_{joint}"), points.get(f"{side}_{end}")
            if a is None or b is None:
                continue
            r = LIMB_ROUND * math.dist(a, b)
            cx, cy = b[0] + on * (b[0] - a[0]), b[1] + on * (b[1] - a[1])
            if end == "wrist" and any(x0 - r / 2 <= cx <= x1 + r / 2 and y0 - r / 2 <= cy <= y1 + r / 2 for x0, y0, x1, y1 in hands):
                continue
            out.append((cx - r, cy - r, cx + r, cy + r))
    w, h = size
    cut = [(max(0, round(x0)), max(0, round(y0)), min(w, round(x1)), min(h, round(y1))) for x0, y0, x1, y1 in out]
    return [b for b in cut if b[2] - b[0] >= 6 and b[3] - b[1] >= 6]


def _grown(box, share):
    r = share * max(box[2] - box[0], box[3] - box[1])
    return box[0] - r, box[1] - r, box[2] + r, box[3] + r
