"""説明の付かない領域（名前の付けられない物が描かれた側の検品・第2段。設計: unnamed-object-check-design の案B）。

語彙に無い見た目は名前で呼べない。ここでは名前ではなく「塊」で捉える: 部位分け（segformer）の類・
検出器の箱・骨組みの線で「説明できる領域」を塗り、人物の輪郭の内側に囲まれて残った塊を
「説明の付かない領域」として枠で返す。人物の近傍だけに絞る既定（設計の承認点）より狭く、輪郭の内側だけを見る。
誤検出が多いので、崩れには数えず、直しにも使わない。体の検品（sanity）の結果に記録し、phases のラフ画と
アタリで件数を知らせるだけにする。誤った検品は正しい絵を描き直させて壊す。枠を四角ごと周りの色で埋める直しを
入れたら、胸の前に抱えた持ち物（部位分けでは背景）が消え、四角の中の腕の縁まで塗り替わり、腕と胴の隙間が閉じた。
本物の回で知らせのうち本物が何割かを測り、測り方を直してから、崩れに数えるかを決める。
部品（部位分け）が無い環境では黙って無効（available が False）で、崩れにはしない。

正直な限界: 人物の輪郭の外へ突き出た物や、背景と地続きの物は、背景とつながるので拾えない。
腕と胴の間の背景のように、外へ抜けずに囲まれた背景も拾う（だから崩れにも直しにも使わない）。
背景や物に溶けた物（漏れC）は、この段でも原理的に届かない"""
from __future__ import annotations

UNEXPLAINED_LEAST = 0.002   # 画面に対する面積の下限（私の推測。本物の回で誤検出率を測ってから詰める）
BONE_RADIUS = 0.03          # 骨の線の太さ（絵の短辺に対する割合。私の推測）

# 骨組みのつながり（atelier/person/sanity.py の ARM_CHAINS / LEG_CHAINS と、胴のつながり。COCO の点の名前）
CHAINS = (("left_shoulder", "left_elbow"), ("left_elbow", "left_wrist"),
          ("right_shoulder", "right_elbow"), ("right_elbow", "right_wrist"),
          ("left_hip", "left_knee"), ("left_knee", "left_ankle"),
          ("right_hip", "right_knee"), ("right_knee", "right_ankle"),
          ("left_shoulder", "right_shoulder"), ("left_shoulder", "left_hip"),
          ("right_shoulder", "right_hip"), ("left_hip", "right_hip"),
          ("nose", "left_shoulder"), ("nose", "right_shoulder"))


def bones_of(kp) -> list:
    """体の点（hand_check._keypoints の返す {名前: (x, y)}）から、骨の線の組を作る。点が無ければ空"""
    kp = kp or {}
    return [(kp[a], kp[b]) for a, b in CHAINS if a in kp and b in kp]


def _paint_line(mask, ax, ay, bx, by, r) -> None:
    import numpy as np

    h, w = mask.shape
    steps = max(1, int(max(abs(bx - ax), abs(by - ay))))
    for t in np.linspace(0.0, 1.0, steps + 1):
        cx, cy = int(round(ax + (bx - ax) * t)), int(round(ay + (by - ay) * t))
        mask[max(0, cy - r):min(h, cy + r + 1), max(0, cx - r):min(w, cx + r + 1)] = True


def regions(seg, boxes=(), bones=(), least: float = UNEXPLAINED_LEAST) -> list:
    """部位分け（番号の配列）から、説明の付かない領域の枠 [[x0, y0, x1, y1], ...] を返す（純粋関数）。
    説明できる領域 = 部位分けの類がある所（0 以外）＋検出器の箱＋骨の線。
    残りのうち、人物の輪郭の内側に囲まれた塊（外の背景とつながっていない塊）だけを、面積の下限以上で返す。
    人物が読めていない（類が 1 つも無い）絵では何も返さない"""
    import numpy as np
    from scipy import ndimage

    seg = np.asarray(seg)
    if seg.ndim != 2 or seg.size == 0 or not (seg > 0).any():
        return []
    h, w = seg.shape
    explained = seg > 0
    for b in boxes or ():
        x0, y0, x1, y1 = (int(round(float(v))) for v in b[:4])
        explained[max(0, y0):min(h, y1), max(0, x0):min(w, x1)] = True
    r = max(1, int(round(min(h, w) * BONE_RADIUS)))
    for (ax, ay), (bx, by) in bones or ():
        _paint_line(explained, float(ax), float(ay), float(bx), float(by), r)
    pockets = ndimage.binary_fill_holes(seg > 0) & ~explained
    lab, n = ndimage.label(pockets)
    out = []
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        if sl is None or int((lab[sl] == i).sum()) < least * h * w:
            continue
        ys, xs = sl
        out.append([int(xs.start), int(ys.start), int(xs.stop), int(ys.stop)])
    out.sort(key=lambda b: (b[1], b[0]))
    return out


def check(image) -> dict:
    """絵（道か PIL）の説明の付かない領域。返す形は {"available": bool, "regions": [[x0, y0, x1, y1], ...]} で、
    tests/test_unexplained_check.py で固定している。部位分けの部品が無い環境では黙って available を False にする。
    検出器の箱は、座標が絵の画素に写せない（パディングした正方形の座標で返る）ため、ここでは渡さない。
    regions() 自体は箱を受けられるので、写せる検出器ができたら渡す"""
    try:
        from pathlib import Path

        if isinstance(image, (str, Path)):
            import numpy as np
            from PIL import Image

            from atelier.files.paths import use_tools_gen
            use_tools_gen()
            import edit
            seg = np.asarray(edit.parts(str(image)))
            kp = None
            try:
                from atelier.person import hand_check as handcheck
                kp = handcheck._keypoints(Image.open(image).convert("RGB"))
            except Exception:   # noqa: BLE001  体の点が無くても、部位分けだけで測る
                kp = None
        else:
            from atelier.person import hand_check as handcheck
            seg = handcheck.parts_of(image)
            try:
                kp = handcheck._keypoints(image)
            except Exception:   # noqa: BLE001  体の点が無くても、部位分けだけで測る
                kp = None
        return {"available": True, "regions": regions(seg, bones=bones_of(kp))}
    except Exception:   # noqa: BLE001  部品か模型が無い。知らせるだけの段なので、黙って無効でよい
        return {"available": False, "regions": []}
