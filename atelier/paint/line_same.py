"""線画・清書の直しの絵で、描いてある線と同じ線（1〜2 画素の揺れ）を、直す所から外す。

裏が線を直した絵は、直した囲みの中の線を引き直した物なので、形の変わっていない線も 1〜2 画素ずれ、太さも少し違う。前は手本の線の
画素が 1 つでも違えば「消えた線」とみて紙の色で覆い、同じ線をもう一度引いた。768×1152 の清書で、上半分の線が 1 画素揺れただけの
直しの絵が届くと、描けていた顔・髪・手の線がまとめて消え、一番消えたコマでは線の画素 59,993 のうち 41,079 が紙になった（B-820）。
目に見えない揺れは直す所ではない。揺れより離れて動いた線・消えた線・足された線だけを直し、ほかは描いてある線のまま残す。
"""
from __future__ import annotations

import numpy as np

SAME = 2.0        # 同じ線の揺れとみる幅（832 画素の幅の絵で。画素。キャンバスの確かめ canvas_confirm も 1〜2 画素のずれを揺れとみる）
SAME_SIDE = 832
SAME_ROUND = 0.5  # 画素の並びへの丸めで足す幅
SAME_LEAST = 1.0  # 揺れの幅がこれより細い小さな絵では、揺れとみる所を作らない（どの違いも直す）
REACH = 2.0       # 離れて動いた所から、この幅（揺れの幅の何倍か）までの違いも一緒に直す（動いた線の縁を残さない。私の推測）
JOINT_LEAST = 5   # つながった・離れたとみるすき間の、一番小さい大きさ（画素。私の推測）
MOVED_SHARE = 0.5  # ひと続きの違いのうち、本当に動いた所がこの割合より多ければ、全部を直す（私の推測）
LINK = 2          # 1 本の線の違いの途切れをつなぐ幅（画素。1 では 832×1216 の線画で動いた線の縁が 19 画素残り、2 で 0）
CORE = 5          # 直す所からこの幅（画素）の線は、芯の濃さも今の手本にそろえる（太い線の幅の半分ほど。私の推測）
SKIRT = 1         # 直す所の線の縁のぼけ（画素）


def near(mask: np.ndarray, r: float) -> np.ndarray:
    """mask と、そこから r 画素までの所（まっすぐの距離）。画面のスレッドで呼ぶので、距離の表を作らずにずらして重ねる"""
    out = np.zeros_like(mask)
    h, w = mask.shape
    k = int(r)
    for dy in range(-k, k + 1):
        for dx in range(-k, k + 1):
            if dy * dy + dx * dx <= r * r:
                out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] |= mask[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
    return out


def joined(a: np.ndarray, b: np.ndarray, r: float) -> np.ndarray:
    """線の有無 a の 2 つの線の間の、幅 2r までのすき間のうち、b では端から端まで線でつながった所（bool）。
    並んだ線が一緒に揺れただけの所はすき間が残るので入らない。縁の段の 1 画素の欠けと、JOINT_LEAST 画素より小さい所も入れない"""
    from atelier.paint.stroke_marks import label
    out = np.zeros_like(a)
    h, w = a.shape
    new = b & ~a

    def shift(m, dy, dx):
        got = np.zeros_like(m)
        got[max(0, -dy):h - max(0, dy), max(0, -dx):w - max(0, dx)] = m[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)]
        return got
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        run = shift(new, dy, dx)   # a の画素の次から g 画素が、続けて今だけの線か
        for g in range(1, int(2 * r) + 1):
            if g > 1:
                run = run & shift(new, dy * g, dx * g)
                hit = a & run & shift(a, dy * (g + 1), dx * (g + 1))
                for i in range(1, g + 1):
                    out |= shift(hit, -dy * i, -dx * i)
    if not out.any():
        return out
    lab, n = label(out)
    big = np.bincount(lab.ravel(), minlength=n + 1) >= JOINT_LEAST
    big[0] = False
    return big[lab]


def same_width(size) -> float:
    """この大きさの絵で、同じ線の揺れとみる幅（画素）。小さな絵では 0（揺れとみる所を作らない）"""
    w = SAME * min(1.0, min(size) / SAME_SIDE) + SAME_ROUND   # 大きな絵でも 2 画素まで（3 画素離れた線は残りとして見える）
    return w if w >= SAME_LEAST else 0.0


def real_change(was: np.ndarray, now: np.ndarray) -> np.ndarray:
    """線の有無 was（描いてある手本）と now（今の手本）の違いのうち、本当に直す所（bool）。揺れの幅より離れて動いた・消えた・足された
    線と、線と線のすき間がつながった・離れた所"""
    from atelier.paint.stroke_marks import label
    diff = was ^ now
    r = same_width(was.shape)
    if not r or not diff.any():
        return diff
    ys, xs = np.nonzero(diff)
    m = int(3 * r) + 2   # 違う所のまわりだけを見る
    box = (slice(max(0, ys.min() - m), ys.max() + m + 1), slice(max(0, xs.min() - m), xs.max() + m + 1))
    a, b = was[box], now[box]
    far = (a & ~near(b, r)) | (b & ~near(a, r))
    got = (a ^ b) & near(far, REACH * r)
    got |= joined(a, b, r) | joined(b, a, r)   # つながったすき間と、離れたすき間
    # ひと続きの違いの半分より多くが本当に動いていれば、残りも同じ線の動いた所なので一緒に直す。動いた向きに沿って走る所は
    # 横へ 1〜2 画素しか動かず、そこだけ描いてある線のまま残すと、動いた線の途中が前の位置へ折れた
    # （1 本の線の縁の違いも所々で途切れるので、LINK 画素までの途切れをつないだつながりでも見る）
    d = a ^ b
    for link in (d, near(d, LINK)):
        lab, n = label(link)
        every, moved = (np.bincount(lab[m], minlength=n + 1) for m in (d, got))
        whole = moved > MOVED_SHARE * every
        whole[0] = False
        got |= d & whole[lab]
    out = np.zeros_like(diff)
    out[box] = got
    return out


def settle(previous, sample):
    """描いてある手本 previous に、今の手本 sample の本当に直す所だけを写した手本（RGB の配列）。揺れただけの線は previous の線のまま。
    どちらもキャンバスの大きさの絵"""
    from atelier.paint.refine_ops import target_ink
    from atelier.paint.tool_ops import rgb_on_white
    a, b = rgb_on_white(previous), rgb_on_white(sample)
    if a.shape != b.shape:
        return b
    was, now = target_ink(a), target_ink(b)
    diff = was ^ now
    real = real_change(was, now)
    if (real == diff).all():
        return b
    keep = near(diff & ~real, SKIRT) & ~near(real, SKIRT)   # 揺れただけの線の縁
    # 線の有無が同じ画素の濃さの違いも、揺れただけの線では描いてある方のまま。直す所のそばの線は、芯まで今の手本にそろえる
    # （芯だけ前の絵にすると、ぼけた縁に濃い芯の混ざった線になり、なぞった線が乱れて前の線の点が残った）
    keep |= was & now & ~near(real, CORE)
    return np.where(keep[..., None], a, b).astype(np.uint8)
