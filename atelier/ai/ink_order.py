"""線画・清書のストローク（stroke_shapes.stroke の dict）を、人が描く順に並べ直す。

人は部位ごとに描く（顔 → 髪 → 胴 → 腕 → 脚、上から下へ）。1 つの部位の中では、今のペン先に一番近い線から続けて引き、
線の端に続く線があればそのまま続ける。前は道の順（主の輪郭を絵全体で先に、補足の線をあとに。Plus は長い順）のまま引き、
顔の輪郭の次に足の輪郭、また髪へ、とペン先が絵じゅうを飛び、線があちこちから現れた（B-361）。

- 部位は部位分け（face_features.seg の番号。tools/gen/edit.py の LABELS）の、ストロークの点のまわりで一番多い番号で決める。
  線は部位の境目に乗るので、点の上だけでなく少し広げた所を見て、背景の番号は数えない
- 部位分けが無い絵は、線の密集した所（tool_ops.places）を 1 つの部位として扱い、今のペン先に一番近い所から描き終えていく
- 行ごとに走査する並べ方（左上から右下へ 1 行ずつ）にはしない（プリンターの動き。利用者の指摘で外した物）
- 開いた線は、近い方の端から引く（向きを逆にする）。髪の線は根元から毛先へ払うので向きを変えない。閉じた線（輪）は一番上から
- 本数・形・色・道具は変えない。順と向きだけを変える
"""
from __future__ import annotations

import math

import numpy as np

# 部位分けの番号 → 描く順（小さいほど先）。tools/gen/edit.py の LABELS
FACE, HAIR, BODY, ARMS, LEGS, OTHER = range(6)
PART_OF_LABEL = {11: FACE, 3: FACE, 2: HAIR, 1: HAIR, 4: BODY, 7: BODY, 8: BODY, 16: BODY, 17: BODY,
                 14: ARMS, 15: ARMS, 5: LEGS, 6: LEGS, 9: LEGS, 10: LEGS, 12: LEGS, 13: LEGS}
PART_NAMES = ("顔", "髪", "胴", "腕", "脚", "ほか")
LOOK_PX = 4        # 線の点のまわりで部位の番号を読む半径（部位分けの大きさの画素。線は部位の境目に乗るので少し広げる。私の推測）
SAMPLES = 24       # 1 本のストロークで部位を読む点の数の上限
JUMP_SHARE = 0.2   # 「大きく飛んだ」とみる、ペンを上げて移る距離（絵の幅に対する割合）


def _xy(stroke):
    return [(float(p[0]), float(p[1])) for p in stroke.get("points") or ()]


def part_of(stroke, labels, size) -> int:
    """ストロークの部位（FACE〜OTHER）。labels は部位分けの番号の配列（どの大きさでもよい）、size は strokes の絵の (幅, 高さ)"""
    pts = _xy(stroke)
    if labels is None or not pts:
        return OTHER
    if pts[-1] < pts[0]:   # 向きを逆にしても同じ点を読む（読む点を間引くので、向きで部位が変わらないように）
        pts = pts[::-1]
    lh, lw = labels.shape[:2]
    sx, sy = lw / float(size[0]), lh / float(size[1])
    step = max(1, len(pts) // SAMPLES)
    votes = np.zeros(len(PART_NAMES), np.int64)
    for x, y in pts[::step]:
        cx, cy = int(round(x * sx)), int(round(y * sy))
        win = labels[max(0, cy - LOOK_PX):cy + LOOK_PX + 1, max(0, cx - LOOK_PX):cx + LOOK_PX + 1].ravel()
        for lab, n in zip(*np.unique(win, return_counts=True)):
            part = PART_OF_LABEL.get(int(lab))
            if part is not None:
                votes[part] += int(n)
    return int(np.argmax(votes)) if votes.any() else OTHER


def _keep_direction(stroke, part) -> bool:
    """向きを変えない線: 閉じた線（一番上から描く輪）と髪の線（根元から毛先へ払う）"""
    pts = stroke.get("points") or ()
    return part == HAIR or len(pts) < 2 or tuple(pts[0][:2]) == tuple(pts[-1][:2])


def _flip(stroke):
    return dict(stroke, points=list(reversed(stroke["points"])))


def _walk(items, at):
    """items（(ストローク, 部位) の表）を、今のペン先 at から一番近い端の線へ順に移る並びにする。返りは (並び, 最後のペン先)"""
    left = list(items)
    out = []
    while left:
        best, flip, gap = 0, False, math.inf
        for k, (s, part) in enumerate(left):
            pts = s["points"]
            d0 = math.dist(at, pts[0][:2]) if at is not None else 0.0
            if d0 < gap:
                best, flip, gap = k, False, d0
            if not _keep_direction(s, part):
                d1 = math.dist(at, pts[-1][:2]) if at is not None else 0.0
                if d1 < gap:
                    best, flip, gap = k, True, d1
        s, part = left.pop(best)
        s = _flip(s) if flip else s
        out.append((s, part))
        at = tuple(s["points"][-1][:2])
    return out, at


def order(strokes, size, labels=None, start=None) -> list:
    """strokes を人が描く順に並べ直した新しい表（本数は同じ）。labels（部位分けの番号の配列）があれば部位ごとに
    顔・髪・胴・腕・脚・ほかの順、無ければ線の密集した所ごとに、近い所から描き終えていく"""
    drawn = [s for s in strokes or () if s.get("points")]
    empty = [s for s in strokes or () if not s.get("points")]
    if len(drawn) < 2:
        return list(strokes or ())
    if labels is not None:
        parts = [part_of(s, labels, size) for s in drawn]
        out, at = [], start
        for part in sorted(set(parts)):
            mine = [(s, p) for s, p in zip(drawn, parts) if p == part]
            if at is None:   # 初めは、その部位の一番上の点から
                at = min((pt[:2] for s, _ in mine for pt in s["points"]), key=lambda q: (q[1], q[0]))
            got, at = _walk(mine, at)
            out += [s for s, _ in got]
        return out + empty
    from atelier.paint.tool_ops import places
    mids = np.array([_xy(s)[len(s["points"]) // 2] for s in drawn], np.float64)
    place = places(mids, size)
    left = set(range(len(drawn)))
    at = start
    out = []
    while left:
        if at is None:   # 初めは一番上の線のある所から
            first = min(left, key=lambda i: min(p[1] for p in _xy(drawn[i])))
        else:
            first = min(left, key=lambda i: min(math.dist(at, drawn[i]["points"][0][:2]),
                                                math.dist(at, drawn[i]["points"][-1][:2])))
        here = [i for i in left if place[i] == place[first]]
        got, at = _walk([(drawn[i], OTHER) for i in here], at if at is not None else tuple(drawn[first]["points"][0][:2]))
        out += [s for s, _ in got]
        left -= set(here)
    return out + empty


def travel(strokes, size, labels=None) -> dict:
    """ペンを上げて移る道のりの数字: 合計と平均（画素）、絵の幅の JUMP_SHARE を超えた回数、部位の移り目の数と、
    部位の数から決まる最少の移り目を超えた分（部位をまたいで行き来した回数）"""
    drawn = [s for s in strokes or () if s.get("points")]
    hops = [math.dist(a["points"][-1][:2], b["points"][0][:2]) for a, b in zip(drawn, drawn[1:])]
    got = {"strokes": len(drawn), "travel": round(sum(hops), 1), "mean": round(sum(hops) / len(hops), 2) if hops else 0.0,
           "jumps": sum(1 for d in hops if d > JUMP_SHARE * size[0])}
    if labels is not None:
        parts = [part_of(s, labels, size) for s in drawn]
        moves = sum(1 for a, b in zip(parts, parts[1:]) if a != b)
        got.update({"part_moves": moves, "part_back": moves - max(0, len(set(parts)) - 1)})
    return got
