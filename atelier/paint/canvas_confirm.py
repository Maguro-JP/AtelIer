"""Pro の色の工程を筆で描き終えたあとに、キャンバスの見え方（canvas.flatten()）と、その工程の採った手本を、つながった所ごとに比べる。

工程の出口の見張り（atelier/ai/phases.py）が見るのは模型の描いた工程の絵だけで、キャンバスの筆の結果は誰も見ていなかった。
影と明暗の筆は明るさの膜（黒か白の膜の濃さ）しか置けないので、下のレイヤーの色が手本と違うと、膜では手本の色に戻せない。
見張りが捨てた工程の膜が残った回（B-455）は、手本では赤いマフラーがキャンバスでは茶色、灰色のスカートが紺、片方の靴が黒っぽい青になり、
平均の差では埋もれた（絵全体の差の平均は小さく、崩れは数か所の塊）。そこで平均ではなく、差の大きい所をつながった塊ごとに数え、
筆の揺れより大きい塊を崩れとして返す。返した塊は、その工程の中で手本の色へ塗り直す（後の工程に回さない）。

比べる物:
- 工程の筆が目指した見え方（ReplayJob.after。塗りは固有色、影は暗い所だけ、など工程ごとの手本）と、色の差（RGB の成分の差の大きい方）
- 影から後は、工程の絵そのものとの色味の差（明るさをそろえてから比べる）。明るさの膜は色味を変えないので、色味が違えば下の色が違う
- ハイライトから後は、工程の絵そのものと色の差（光まで置いたあとは、見え方が工程の絵と同じはず）
"""
from __future__ import annotations

import numpy as np

DIFF = 36        # 色の差（0〜255、ならしたあとの成分の差の大きい方）がこれを超える画素を違う所とみる。筆の 1 色の揺れより大きく（私の推測）
HUE = 24         # 色味の差（明るさをそろえた成分の差の大きい方）がこれを超える画素を、色味の違う所とみる（私の推測）
AREA_SHARE = 0.0002   # 崩れとみる塊の面積の下限（絵の画素の割合。832×1216 で 202 画素）。筆の縁のにじみの細い塊は数えない
THIN_PER = 300   # 線とみて除く筋の幅: 絵の短い辺 300 画素ごとに 2 画素（832 で 7 画素の窓。私の推測）
AREA_MIN = 12         # 小さな絵でも、これより小さい塊は崩れとみない（画素）
PROGRESS = 0.1        # 塗り直しで、残りの違う画素のこの割合以上が減れば、直しが進んだとみる（私の推測）
W8 = np.array([0.299, 0.587, 0.114], np.float32)
SHADE_FROM = "影"          # 色味を工程の絵と比べ始める工程
FULL_FROM = "ハイライト"    # 色を工程の絵そのものと比べ始める工程


def _blur(a: np.ndarray) -> np.ndarray:
    from atelier.paint.human_paint import _blur as blur
    return blur(a, 1)


def _hue_gap(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """a の明るさを b にそろえてからの成分の差の大きい方（明るさの膜で変わらない、色味の差）"""
    la, lb = a @ W8, b @ W8
    k = (np.maximum(lb, 1.0) / np.maximum(la, 1.0))[..., None]
    return np.abs(np.clip(a * k, 0, 255) - b).max(axis=2)


def _order(kind: str, start: str) -> bool:
    from atelier.paint import pro_layers as pro
    kinds = list(pro.KINDS)
    return kind in kinds and start in kinds and kinds.index(kind) >= kinds.index(start)


def inspect(kind: str, canvas, aimed=None, stage=None, inside=None) -> dict:
    """canvas（今の見え方）を、aimed（工程の筆が目指した見え方）と stage（工程の絵）に比べる。どれも同じ大きさの RGB の絵か None。
    inside は比べる所（工程の絵がキャンバスに置かれた所。None なら全部）。
    返す: {"regions": [{"box", "px", "diff", "why"}], "px": 崩れの画素の合計, "mask": 崩れの所, "target": 直す先の見え方 (h, w, 3)}"""
    c = np.asarray(canvas.convert("RGB"), np.float32)
    h, w = c.shape[:2]
    bad = np.zeros((h, w), bool)
    why = np.zeros((h, w), np.uint8)   # 1: 筆が目指した見え方と違う、2: 色味が工程の絵と違う、3: 色が工程の絵と違う
    target = c.copy()
    sc = _blur(c)
    s = ss = None
    if stage is not None:
        s = np.asarray(stage.convert("RGB"), np.float32)
        ss = _blur(s)

    def off_stage(x):
        """ならした見え方 x が、工程の絵と違うとみる所（影から後の工程だけ。前の工程は工程の絵と比べない）"""
        if ss is None:
            return np.zeros((h, w), bool)
        if _order(kind, FULL_FROM):
            return np.abs(x - ss).max(axis=2) > DIFF
        if _order(kind, SHADE_FROM):
            return (_hue_gap(x, ss) > HUE) & (np.abs(x - ss).max(axis=2) > DIFF)
        return np.zeros((h, w), bool)
    if aimed is not None:
        a = np.asarray(aimed.convert("RGB"), np.float32)
        sa = _blur(a)
        gap = np.abs(sc - sa).max(axis=2) > DIFF
        # 筆が目指した見え方そのものが工程の絵と違うとみられる所（ハイライトの手本は下より明るい所だけで、工程の絵が下より暗い所は
        # 下の見え方のまま）は、筆の手本と工程の絵が食い違う。そこは工程の絵の比べだけで見る（直す先は工程の絵）。
        # 前は両方で見たので、筆の手本へ塗り直すと次の確かめが工程の絵と違うと見つけ、工程の絵へ塗り直すと筆の手本と違うと見つけ、
        # 2 つの手本の間を行き来して同じ所を塗り直し続けた（285×350 の剣士のハイライトで 9 回、違う画素は 1,632 → 1,273）
        gap &= ~off_stage(sa)
        bad |= gap
        why[gap] = 1
        target = np.where(gap[..., None], a, target)
    if stage is not None:
        gap = off_stage(sc) & ~bad
        why[gap] = 3 if _order(kind, FULL_FROM) else 2
        bad |= gap
        target = np.where(gap[..., None], s, target)
    if inside is not None:
        bad &= inside
    if stage is not None:
        # 手本の線（線画・清書の線）の所は比べない。線は下絵で、色の工程は線の下も面で塗り、線は最後の仕上げが描く
        # （利用者の決まり: 線は色で消えてよい）。色の工程の途中のキャンバスに手本の線が無いのは崩れではない
        from atelier.paint import pro_layers as pro
        from scipy import ndimage as _nd
        s8 = np.asarray(stage.convert("RGB"), np.uint8)
        lines = (pro.without_lines(s8) != s8).any(axis=2)
        bad &= ~_nd.binary_dilation(lines, iterations=2)
    from scipy import ndimage
    # 細い所（線の幅ほどの筋）は崩れとみない。清書の線は道具でなぞった線で、手本の線と画素の位置が 1〜2 画素ずれるのは揺れ。
    # 塗り直しても線は清書のレイヤーが持つので減らず、線の縁の筋が毎回崩れとして残った（128×192 の試しで 1,038 画素）
    k = 2 * max(2, round(min(h, w) / THIN_PER)) + 1
    full = bad
    bad = ndimage.binary_opening(bad, structure=np.ones((k, k), bool))
    lab, n = ndimage.label(bad, structure=np.ones((3, 3), bool))
    least = least_px(h, w)
    regions, mask = [], np.zeros((h, w), bool)
    if n:
        sizes = ndimage.sum(np.ones_like(lab), lab, index=np.arange(1, n + 1))
        boxes = ndimage.find_objects(lab)
        diff = np.abs(c - target).max(axis=2)
        for i, (size, sl) in enumerate(zip(sizes, boxes), 1):
            if size < least or sl is None:
                continue
            part = lab[sl] == i
            mask[sl] |= part
            kinds = np.bincount(why[sl][part], minlength=4)
            regions.append({"box": [int(sl[1].start), int(sl[0].start), int(sl[1].stop), int(sl[0].stop)],
                            "px": int(size), "diff": round(float(diff[sl][part].mean()), 1),
                            "why": ("筆が目指した見え方", "色味", "色")[int(np.argmax(kinds[1:]))]})
    regions.sort(key=lambda r: -r["px"])
    # 窓（k 画素の四角）は、細い筋を除いて崩れかどうかを決めるためだけに使う。塗り直す所は、窓の四角の集まりではなく、違う所そのものの
    # 形にする。四角の集まりのまま塗り直すと、違う所の途中までが四角いブロックで塗り替わり、残りが段になって見えた（B-610）。
    # 戻すのは塊から窓の幅（k 画素）の内だけ（塊から先へ長く伸びる線の筋は、今まで通り塗り直さない）
    paint = full & _near(mask, k)
    return {"regions": regions, "px": int(mask.sum()), "mask": mask,
            "target": np.where(paint[..., None], target, c).astype(np.uint8)}


def least_px(h: int, w: int) -> int:
    """崩れとみる塊の、一番小さい大きさ（画素）"""
    return max(AREA_MIN, round(AREA_SHARE * h * w))


def progressed(last: int, found: dict) -> bool:
    """塗り直しで直しが進んだか。前の回の違う画素の数 last から、塊 1 つ分（least_px）か、残りの PROGRESS の割合以上減ったとき。
    1 画素でも減れば進みとみていたので、筆の揺れで数画素ずつ減る所があると、その画素の数だけ確かめと塗り直しを繰り返した
    （400 画素が 1 画素ずつ減ると 401 回。実寸では 1 回に 3 秒ほどの比べと新しい直しのレイヤーが付く）"""
    drop = last - found["px"]
    return drop > 0 and (drop >= least_px(*found["mask"].shape) or drop >= PROGRESS * last)


def _near(mask: np.ndarray, reach: float) -> np.ndarray:
    """mask と、そこから reach 画素より近い所（まっすぐの距離なので、広げた形は四角でなく丸い）"""
    from scipy import ndimage
    if not mask.any():
        return mask
    return ndimage.distance_transform_edt(~mask) <= reach


def say(kind: str, found: dict, left: bool = False) -> str:
    """崩れの知らせ（帯と記録に出す 1 行）"""
    rs = found["regions"]
    head = "、".join(f"{r['why']}が {r['diff']:.0f} 違う {r['px']} 画素" for r in rs[:3])
    if left:
        return f"「{kind}」のキャンバスが手本と違う所が {len(rs)} か所（{found['px']} 画素）残りました（塗り直しても減らない）: {head}"
    return f"「{kind}」のキャンバスが手本と違う所が {len(rs)} か所（{found['px']} 画素）あったので、この工程の中で塗り直しました: {head}"
