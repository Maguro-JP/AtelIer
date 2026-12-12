"""Pro の線画と清書がなぞる元（墨の元）に、ラフ画とアタリの線が入っていないかを確かめる見張り。

設計: ラフ画とアタリは目安の線で、線画・清書・その後の工程には描かない。線画の元は元絵（参照の絵）、清書の元は線画のレイヤーだけ。
前は、場面の線画がアタリを直した回にラフ画とアタリの下描きを測ってなぞり、清書の線の途切れの直しが元絵に無い輪郭を足した。
描く側で元を選び直すだけでは、次の直しで別の道から入り込むので、元を渡す所で画素を数えて例外にする。

数えるのは「目安の線にだけある墨」: ラフ画・アタリの墨のうち、元の線（元絵の線、清書なら線画の線）から CLEAR 画素より離れた所。
なぞる元の墨がそこに LEAK_SHARE より多く乗っていたら、目安の線をなぞったとみる。0 画素で止めないのは、線画の影の斜線
（ink_shadow。元絵の暗い面に引く線）が、体の中を通るアタリの中心線を横切る所で数画素だけ重なるため。
"""
from __future__ import annotations

INK = 160          # これより暗い画素を墨とみる（tests/test_pro_seisho_content.py と同じ）
CLEAR = 6          # 元の線からこの画素より離れた目安の線を「目安の線にだけある線」とみる（私の推測。なぞる道のならしの幅より広い）
LEAK_SHARE = 0.1   # 目安の線にだけある画素のうち、なぞる元の墨が乗ってよい割合の上限（影の斜線が横切る分。私の推測）
LEAK_LEAST = 24    # これより少ない画素の重なりは数えない（線の端の 1〜2 画素のにじみ。私の推測）


class GuideInkLeak(RuntimeError):
    """線画か清書のなぞる元に、ラフ画かアタリの線が入っていた"""


def ink(img, size=None):
    """墨の画素（bool の配列）。透明な所は墨にしない。size があればその大きさにそろえる"""
    import numpy as np
    from PIL import Image

    im = img.convert("RGBA")
    if size is not None and im.size != tuple(size):
        im = im.resize(tuple(size), Image.Resampling.NEAREST)
    a = np.asarray(im)
    lum = a[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    return (a[..., 3] > 0) & (lum < INK)


_LINES: dict = {}


def reference_lines(reference):
    """元絵の線（trace_lines.source を元絵の大きさにそろえた物）。同じ元絵は 1 回だけ測る"""
    import numpy as np
    from PIL import Image

    from atelier.ai import trace_lines

    key = id(reference)
    got = _LINES.get(key)
    if got is not None and got[0] is reference:
        return got[1]
    truth = trace_lines.source(reference)
    if truth.shape != (reference.height, reference.width):
        truth = np.asarray(Image.fromarray(truth).resize(reference.size, Image.Resampling.NEAREST))
    _LINES.clear()   # 持つのは今の元絵の 1 枚だけ（工程ごとの絵を溜めない）
    _LINES[key] = (reference, truth)
    return truth


def guide_only(guides, allowed):
    """目安の線にだけある画素: guides（ラフ画・アタリの絵）の墨のうち、allowed（元の線）から CLEAR 画素より離れた所"""
    import numpy as np
    from scipy.ndimage import distance_transform_edt

    h, w = allowed.shape
    marks = np.zeros((h, w), bool)
    for g in guides:
        if g is not None:
            marks |= ink(g, (w, h))
    if not marks.any():
        return marks
    if not allowed.any():
        return marks
    return marks & (distance_transform_edt(~allowed) > CLEAR)


def check(source, *, guides, what, reference=None, allowed=None) -> int:
    """source（なぞる元）にラフ画・アタリの線が入っていれば GuideInkLeak。返りは目安の線にだけある画素に乗った墨の数。
    source が reference（元絵）そのものなら、目安の絵と同じ絵でないことだけを見る（色の絵の暗い面は墨ではない）。
    ほかは allowed（元の線の bool の配列）か reference の線を元の線にして数える"""
    guides = [g for g in guides if g is not None]
    if source is None:
        raise GuideInkLeak(f"{what}のなぞる元がありません")
    for g in guides:
        if g is source or (g.size == source.size and g.mode == source.mode and g.tobytes() == source.tobytes()):
            raise GuideInkLeak(f"{what}のなぞる元が、ラフ画かアタリの絵そのものです")
    if not guides or source is reference:
        return 0
    if allowed is None:
        if reference is None:
            raise GuideInkLeak(f"{what}のなぞる元を比べる元絵がありません")
        allowed = reference_lines(reference)
    h, w = allowed.shape
    only = guide_only(guides, allowed)
    n = int(only.sum())
    if not n:
        return 0
    leaked = int((ink(source, (w, h)) & only).sum())
    if leaked >= max(LEAK_LEAST, LEAK_SHARE * n):
        raise GuideInkLeak(f"{what}のなぞる元に、ラフ画・アタリにだけある線が {leaked} 画素入っています"
                           f"（目安の線にだけある {n} 画素のうち）")
    return leaked
