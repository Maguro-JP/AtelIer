"""高画質に描いた手の指を、描いた大きさの絵で数える。

手の検品は、指を横に 5 か所で切って筋を数える。高画質の描き込みは絵を広げて描くので、標準の大きさに縮めると指が数画素の幅になり、
離れた 5 本の指でも、切る所によって隣の指とくっついて見える。その「数が揺れる」を崩れと読んで、きれいに描けた手を捨て、標準の画質の
手に戻していた（B-905）。描いた大きさの絵で崩れの無い手だけを、数えられたとする。

縮めた絵を広げ直して数えることはしない。本物の模型の絵の手 127 個で試すと、読みの変わった 1 個は、親指の割れた手を通した。
"""
from __future__ import annotations

WAVER = "数が揺れる"     # 検品が、切った所ごとに指の数が違ったときに書く言葉


def _wavers(hand) -> bool:
    """指の数が揺れただけで、ほかに崩れの無い手か"""
    bad = hand.get("bad") or []
    return len(bad) == 1 and WAVER in bad[0]


def wavering(got: dict) -> bool:
    """検品の結果に、指の数が揺れただけの手があるか"""
    return any(_wavers(h) for h in got.get("hands") or [])


def clean_boxes(large: dict, times: float) -> list:
    """描いた大きさの絵の検品 large で、崩れの無い手の囲み。times（縮める前の倍率）で割って、標準の大きさの座標で返す"""
    return [tuple(v / times for v in h["box"]) for h in large.get("hands") or []
            if h.get("box") and h.get("seen", True) and not h.get("bad")]


def settled(got: dict, clean) -> dict:
    """検品の結果 got のうち、指の数が揺れただけの手で、囲みが clean のどれかと同じ手を、崩れ無しにした結果"""
    hands, gone = [], []
    for i, hand in enumerate(got.get("hands") or [], 1):
        if _wavers(hand) and hand.get("box") and any(_same(hand["box"], b) for b in clean):
            gone.append(f"手 {i}: {hand['bad'][0]}")
            hand = dict(hand, bad=[], counted_large=True)
        hands.append(hand)
    return dict(got, hands=hands, bad=[b for b in got.get("bad") or [] if b not in gone]) if gone else got


def _same(a, b) -> bool:
    """2 つの囲みが同じ手か（中心のずれが、囲みの 3 割まで）"""
    w, h = a[2] - a[0], a[3] - a[1]
    return abs((a[0] + a[2]) - (b[0] + b[2])) / 2 < 0.3 * w and abs((a[1] + a[3]) - (b[1] + b[3])) / 2 < 0.3 * h
