"""目の色を比べた 2 つの囲みが、本当に両目かを確かめる。

目の色の検品は、片目と前髪の先、片目と眉、片目と鼻の横を両目とみて「左右の色が違う」と読むことがあった。そのまま色をそろえると、
正しい目や髪を塗る（B-801、B-803）。両目と確かめられない組では直さず、「確かめられない」として残す。"""
from __future__ import annotations

import math

CLOSEST = 0.7    # 2 つの離れが、体の点の目の幅のこの割合より小さければ、片目を 2 回見ている。体の点の目の幅は、本物の絵で実際の幅の 0.7〜1.4 倍
TURN = 42.0      # 2 つを結ぶ線と、体の点の両目を結ぶ線の角度の差（度）の上限。揺らした体の点で、正しい組は 35 度まで、片目と眉などの組は 50 度から（私の推測）
SURE = (0.0, 1.0)     # 瞳が見つかった囲み: 真ん中の瞳らしい画素の割合の下限と、真ん中の明るさが縁の何倍までか（瞳は周りの肌より暗い）
UNSURE = (0.5, 0.65)  # 瞳が見つからず体の点に置いた囲み: 同じ 2 つ。外れた囲みは真ん中が肌か、瞳の端に掛かるだけなので、きつくみる（私の推測）


def _iris_in_the_middle(part, least: float, bright: float) -> bool:
    import numpy as np
    from atelier.ai import phase_tools as pt
    h, w = part.shape[:2]
    if h < 5 or w < 5:
        return False
    yy, xx = np.mgrid[:h, :w]
    far = np.hypot((yy + 0.5 - h / 2) / (h / 2), (xx + 0.5 - w / 2) / (w / 2))
    core, rim, light = far < 0.45, far > 0.9, part.mean(2)
    return float(pt._iris_mask(part)[core].mean()) >= least and float(np.median(light[core])) < bright * float(np.median(light[rim]))


def placed(boxes, points: dict) -> bool:
    """2 つの囲みが、両目らしく離れて、両目らしい向きに並んでいるか"""
    (ax, ay), (bx, by) = (((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in boxes)
    left, right = (points[k][:2] for k in ("left_eye", "right_eye"))
    u, v = (bx - ax, by - ay), (right[0] - left[0], right[1] - left[1])
    if math.hypot(*u) < CLOSEST * math.hypot(*v):
        return False
    return abs(math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1]))) <= TURN


def both_eyes(image, boxes, points: dict, person: bool = False) -> bool:
    """2 つの囲みの両方の真ん中に、瞳があるか。塗る前の確かめなので、迷う組は偽にする"""
    import numpy as np
    from atelier.ai import phase_tools as pt
    if not placed(boxes, points):
        return False
    if not person:   # 毛の色や虹彩の色が決まらない動物は、並び方だけを見る
        return True
    found = [ok for _b, ok in pt.eyes_on(image, points, person=True)]
    need = SURE if len(found) == 2 and all(found) else UNSURE
    return all(_iris_in_the_middle(np.asarray(image.crop(tuple(b)).convert("RGB"), np.float32), *need) for b in boxes)
