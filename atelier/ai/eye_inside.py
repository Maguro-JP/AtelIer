"""確かめた目（eye_judge.EyeBox）の、瞳の中だけを扱う。塗ってよい画素を模型の読んだまぶたと瞳の幅で切り、瞳の光と白目を分ける。

色の塊（eye_finder.iris_weight）は、写実の目では、下まぶたの影・目尻・白目まで広がった。そのまま使うと、白目を「もうある光」と読み、
光の無い目を合格にした（B-717 で 12 枚）。まぶたと瞳の読みの無い囲み（ただの 4 つの数）は、切らずに前の形のまま扱う。"""
from __future__ import annotations

SIDE = 1.75     # 瞳の横の広がり: 模型の瞳の半径に対する倍率。アニメの瞳は模型の読みより大きい（本物の絵で 1.5 倍まで）。目尻は 2.1 倍の所
LID = 1.15      # まぶたの輪郭を、瞳の真ん中から広げる倍率。まつ毛の線と読みのずれの分
BELOW = 2.4     # 瞳の下の広がり: 瞳の半径に対する倍率。アニメの縦に長い瞳は、模型の下まぶたの線より下へはみ出す
SHADE = 0.6     # まぶたの線より下で、頬の肌のこの割合より暗い画素は瞳とみる
TINT = 0.045    # まぶたの線より下で、色の向き（3 色の割合）が頬の肌からこれだけ離れた画素は瞳とみる。下まぶたの影は、暗くても肌の色の向き
RIM = 40        # 光とみる明るさの差: 左右の瞳の暗い画素より、これだけ白い所
LINE = 8        # 瞳の輪郭の線とみる暗さ: 瞳の中の暗い画素（下から 2 割）との差
REACH = 1.6     # 光の左右で瞳の暗い画素を探す幅（瞳の半径に対する倍率）


def _middle(box):
    return (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0


def allowed(image, box, weight):
    """囲みの中の座標で、瞳があってよい所の型。weight は瞳の画素の重み（頬の肌の色を、その外から取る）"""
    import numpy as np
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = (int(v) for v in box)
    cx, cy = _middle(box)
    fine = 4   # 小さな目（瞳の幅 5 画素ほど）でも輪郭の丸めで欠けないように、細かい升で塗ってから戻す
    shape = Image.new("L", ((x1 - x0) * fine, (y1 - y0) * fine))
    ImageDraw.Draw(shape).polygon([((cx + (x - cx) * LID - x0) * fine, (cy + (y - cy) * LID - y0) * fine) for x, y in box.lids], fill=255)
    inside = np.asarray(shape.resize((x1 - x0, y1 - y0), Image.BOX)) >= 128
    yy, xx = np.mgrid[y0:y1, x0:x1] + 0.5
    # まぶたの線の下へはみ出す瞳（アニメの縦に長い目）。上のまぶたの肌には広げない
    below = ~inside & (yy > cy) & (np.hypot((xx - cx) / SIDE, (yy - cy) / BELOW) <= box.ring)
    part = np.asarray(image.crop((x0, y0, x1, y1)).convert("RGB"), np.float32) + 1.0
    cheek = (yy > cy + 0.25 * (y1 - y0)) & (weight < 0.05)
    if cheek.any():
        lum, share = part.mean(2), part / part.sum(2, keepdims=True)
        skin = lum[cheek] >= np.median(lum[cheek])
        below &= (lum < SHADE * np.median(lum[cheek][skin])) | (np.linalg.norm(share - np.median(share[cheek][skin], 0), axis=2) > TINT)
    return inside | below


def narrowed(box, weight):
    """瞳の画素の重みを、瞳の幅だけに切る（左右の白目と目尻を落とす）。読みの無い囲みは切らない"""
    import numpy as np
    ring = getattr(box, "ring", None)
    if ring is None:
        return weight
    return weight * (np.abs(np.arange(box[0], box[2]) + 0.5 - _middle(box)[0]) <= max(SIDE * ring, 2.0))


def trimmed(image, box, weight):
    """瞳の画素の重み（囲みの中の座標）を、瞳があってよい所だけに切る。瞳の真ん中に重みが無ければ None（目と合っていない塊）。
    まぶたの読みの無い囲みは切らない"""
    import numpy as np
    if weight is None or getattr(box, "ring", None) is None:
        return weight
    weight = narrowed(box, weight) * allowed(image, box, weight)
    ys, xs = np.nonzero(weight > 0.5)
    if not len(xs):
        return None
    cx, cy = _middle(box)
    off = np.hypot(xs.mean() + 0.5 + box[0] - cx, ys.mean() + 0.5 + box[1] - cy)
    return weight if off <= SIDE * max(box.ring, 1.5) else None


def middle_of(blob, box):
    """光の点を置く狙いに使う、瞳の真ん中寄りの塊。塊の枠で狙うと、目尻まで広がった塊で、点が白目の際に寄った"""
    import numpy as np
    ring = getattr(box, "ring", None)
    if ring is None:
        return blob
    cx, cy = _middle(box)
    yy, xx = np.mgrid[box[1]:box[3], box[0]:box[2]] + 0.5
    core = blob & (np.hypot(xx - cx, yy - cy) <= max(1.2 * ring, 2.0))
    return core if core.sum() >= 6 else blob


def brightest(white, area, blob, box, light: float) -> int:
    """瞳の中の一番明るい白さ。white は絵全体の白さ、area は見る所の型、blob は瞳の縁まで入れた塊
    （どちらも囲みの中の座標）、light は光とみる白さ。
    光は、左右とも瞳の暗い画素に挟まれている。片側しか瞳の無い明るい所は白目なので数えない"""
    import numpy as np
    part = white[box[1]:box[3], box[0]:box[2]]
    if not area.any():
        return 0
    ys, xs = np.nonzero(area)
    ring = getattr(box, "ring", None) or (xs.max() - xs.min() + 1) / 2
    reach = max(2, int(round(REACH * ring)))
    def between(dark):
        """左右とも reach 画素までに、この画素より RIM 以上暗い所（dark の画素）がある所"""
        pad = np.pad(np.where(dark, part, 255.0), ((0, 0), (reach, reach)), constant_values=255.0)
        width = part.shape[1]
        left = np.min([pad[:, reach - k:reach - k + width] for k in range(1, reach + 1)], 0)
        right = np.min([pad[:, reach + k:reach + k + width] for k in range(1, reach + 1)], 0)
        return part - np.maximum(left, right) >= RIM
    # 瞳の縁の画素は、瞳孔ほど暗い（アニメの瞳の輪郭の線）ときだけ使う。写実の目では、白目の外の目尻の影が縁に入っている
    line = blob & (part <= np.percentile(part[area], 20) + LINE)
    seen = area & (between(area) | between(line) | (part < light))
    return int(part[seen if seen.any() else area].max())
