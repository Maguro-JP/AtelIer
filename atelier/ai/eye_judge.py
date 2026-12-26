"""人物の絵の目の場所を決める。3 つの探し方（明るさの塊 eye_dark_search、円と色 eye_finder、顔の点の模型 eye_witness）を照らし合わせ、
確かめられた目だけを返す。確かめられない目には、光も色も 1 画素も描かない。

1 つの探し方の点数で決めると、線をどこに引いても、知らない絵で、ひげ・眉・前髪・まぶたを瞳とした（B-717。3 回直して 3 回とも別の絵で外した）。
外し方の違う探し方が同じ所を指すことだけを根拠にし、割れた目は「読めない」にする。境目は、目の場所を人が見て決めた絵と、体の点をずらした絵、
小さくした絵、目を閉じさせた絵で数えて決めた（数は docs/knowledge/decisions.md）。"""
from __future__ import annotations

import hashlib
import math

from atelier.ai import eye_witness

SWAY = 0.25         # 模型の読みの揺れ（目の幅に対する割合）。これより揺れる読みは外れが多い
OPEN = 0.25         # 目の開き（縦 ÷ 横）。閉じた目・笑って細めた目に光を置かない
NEAR = 0.35         # 模型と、塊か円の瞳が同じ所を指すとみる離れ（目の幅に対する割合）
SAME = 0.3          # 塊と円の瞳が同じ所を指すとみる離れ（目の幅に対する割合）
FACE = 2.0          # 顔と読めたとみる顔らしさ（顔と読めた絵は 8〜19、読めない絵は 0〜1）
FACE_SURE = 5.0     # これより上なら、顔に合わせた読みだけで決める（FITS は使わない）
# 顔と読めない絵（目の大きいアニメの顔、全身の小さな顔）は、円で探した両目の組が、ほかの根拠でも確かなときだけ採る
PAIR_ALONE = 4.6    # 組の点数だけで採る線（円と色の点数。正しくない組は 4.5 まで）
FITS = (1.7, 0.18)  # 組の点数の下限と、組に合わせて読んだ瞳のずれの上限（両目の離れに対する割合）
AGAIN = (1.7, 0.15, 0.1)   # 組の点数が低いときに、見つけた 2 点から探し直した組の、点数の下限・ずれの上限・前の組との離れの上限
AGREED = (4.2, 0.15)   # 塊も両目とも同じ所を指す組の、目の開き具合の下限と、ずれの上限
AGREED_NEAR = 0.2   # 塊も同じ所を指すとみる離れ（両目の離れに対する割合）
SHUT = 0.2          # 顔と読めた絵で、両目の開きがこれより小さければ、閉じた目（光を置く瞳が無い）
_SEEN: dict = {}    # 前の答え（顔の周りの画素と体の点ごと）。検品は光と色で同じ絵を 2 度探す


class EyeBox(tuple):
    """瞳の真ん中に置いた囲み（左, 上, 右, 下）。lids はまぶたの輪郭の点の並び、ring は瞳の半径（どちらも模型の読み）。
    顔と読めない絵では、場所は確かめられても、まぶたの形の読みは絵と合わないので None"""
    lids = None
    ring = None


class Eyes(list):
    """両目の (囲み, 瞳を確かめられたか)。体の点の順。両目とも確かめられないとき、absent は光を置く瞳が無い絵か
    （閉じた目・目の見えない絵）、reason は読めない理由"""
    absent = False
    reason = ""


def judge(image, points: dict, guesses) -> Eyes:
    """両目の瞳を確かめる。guesses は体の点から作った囲み（確かめられない目は、これを「見つからない」として返す）"""
    left, right = points["left_eye"][:2], points["right_eye"][:2]
    reach = 6 * max(math.dist(left, right), 6.0)
    mx, my = (left[0] + right[0]) / 2, (left[1] + right[1]) / 2
    around = image.convert("RGB").crop((int(mx - reach), int(my - reach), int(mx + reach), int(my + reach)))
    key = hashlib.sha1(around.tobytes()).digest(), image.size, tuple((k, tuple(points[k])) for k in ("left_eye", "right_eye", "left_ear", "right_ear") if k in points)
    if key not in _SEEN:
        if len(_SEEN) >= 16:
            _SEEN.clear()
        _SEEN[key] = _judge(image, points)
    found, absent, reason = _SEEN[key]
    out = Eyes((f or g, f is not None) for f, g in zip(found, guesses))
    out.absent, out.reason = absent, reason
    return out


def _judge(image, points):
    from atelier.ai import eye_dark_search, phase_tools
    left, right = points["left_eye"][:2], points["right_eye"][:2]
    try:
        face = eye_witness.read(image, points)
    except eye_witness.Missing as e:
        return [None, None], False, str(e)
    dark = [_middle(b) for b in eye_dark_search.search(image, left, right) if b]
    eyes = _from_face(face, dark, []) if face else [None, None]
    circles, pair = [], None
    if not all(eyes):   # 円の探し方は一番時間が掛かる。塊と模型だけで両目とも確かめられた絵では、円は答えを変えない
        boxes, pair = phase_tools.circle_eyes(image, points)
        circles = [_middle(b) for b in boxes if b]
        eyes = _from_face(face, dark, circles) if face else [None, None]
    if pair and (face is None or face.sure < FACE_SURE):
        eyes = _from_pair(image, face, dark, pair, eyes, sorted(circles))
    if left[0] > right[0]:
        eyes = eyes[::-1]
    if any(eyes):
        return _boxes(image, eyes, face), False, ""
    shut = face is not None and face.sure >= FACE_SURE and max(e.open for e in face.eyes) < SHUT
    absent = shut or not (dark or circles)
    return [None, None], absent, "" if absent else "瞳の場所を確かめられません"


def _middle(box):
    return (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0


def _from_face(face, dark, circles) -> list:
    """顔に合わせた模型の読みと、塊・円が同じ所を指す目。[(瞳の真ん中, 模型の読み) | None]（画面の左、右）"""
    out = [(e.at, e) if e.sway < SWAY and e.open >= OPEN and any(math.dist(p, e.at) < NEAR * e.wide for p in dark + circles) else None
           for e in face.eyes]
    if face.sure < FACE:
        return out
    wide = sum(e.wide for e in face.eyes) / 2
    for p in circles:   # 模型の読みは揺れても、塊と円が同じ所を指し、模型の読みの中央もそこにある目
        k = min((0, 1), key=lambda i: math.dist(face.eyes[i].at, p))
        e = face.eyes[k]
        if out[k] is None and e.open >= OPEN and math.dist(e.at, p) < NEAR * wide and any(math.dist(p, q) < SAME * wide for q in dark):
            out[k] = p, e
    return out


def _from_pair(image, face, dark, pair, eyes, circles) -> list:
    """顔と読めない絵で、円で探した両目の組を採れるか。採れなければ eyes のまま"""
    from atelier.ai import phase_tools
    a, b, score, opened = pair
    if len(circles) != 2 or not _with_face(face, circles):   # 片目が閉じている組は、開いている側を確かめる物が無い
        return eyes
    off = eye_witness.fits(image, a, b)
    apart = math.dist(a, b)
    agreed = len(dark) == 2 and all(any(math.dist(p, q) < AGREED_NEAR * apart for q in dark) for p in circles)
    if ((face is None or face.sure < FACE) and score >= PAIR_ALONE or score >= FITS[0] and off < FITS[1]
            or agreed and opened >= AGREED[0] and off < AGREED[1]):
        return [e or (p, None) for e, p in zip(eyes, circles)]
    if score >= FITS[0]:
        return eyes
    # 点数は体の点からの離れも数えるので、点が片目へ寄った絵では、合った組も低い。見つけた 2 点を体の点の代わりにして探し直し、
    # 同じ所に戻り、どちらにも瞳の形の塊があるときだけ採る（塊の形を見ないと、閉じた目の線の組が 1 つ残った）
    boxes, pair = phase_tools.circle_eyes(image, {"left_eye": b, "right_eye": a})
    if pair is None or not all(boxes) or pair[2] < AGAIN[0]:
        return eyes
    again = sorted(_middle(x) for x in boxes)
    if (max(math.dist(p, q) for p, q in zip(again, circles)) < AGAIN[2] * apart and _with_face(face, again) and phase_tools.pupils_sound(image, boxes)
            and eye_witness.fits(image, *pair[:2]) < AGAIN[1]):
        return [e or (p, None) for e, p in zip(eyes, again)]
    return eyes


def _with_face(face, circles) -> bool:
    """顔と読めた絵で、組のどちらかと違う所を、顔に合わせた模型がはっきり指していないか。
    顔と読めない絵の読みと、揺れの大きい読みは当てにしないので問わない"""
    return face is None or face.sure < FACE or all(
        e.sway >= SWAY or math.dist(p, e.at) < NEAR * e.wide for p, e in zip(circles, face.eyes))


def _boxes(image, eyes, face) -> list:
    """瞳の真ん中に、両目の離れの 0.3 倍ずつ広げた囲み（EyeBox）。片目しか無い絵は、模型の読んだ両目の離れと目の幅から決める"""
    got = [e for e in eyes if e]
    apart = math.dist(got[0][0], got[1][0]) if len(got) == 2 else math.dist(*(e.at for e in face.eyes))
    wide = [e.wide for _p, e in got if e]
    apart = max(apart, 1.7 * sum(wide) / len(wide) if wide else 0)
    r, out = max(3.0, 0.3 * apart), []
    for e in eyes:
        if e is None:
            out.append(None)
            continue
        (x, y), read = e
        box = EyeBox((max(0, int(round(x - r))), max(0, int(round(y - r))), min(image.width, int(round(x + r))), min(image.height, int(round(y + r)))))
        if read:
            box.lids, box.ring = read.lids, read.ring
        out.append(box)
    return out
