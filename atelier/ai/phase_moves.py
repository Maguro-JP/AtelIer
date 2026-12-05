"""アタリのずれを、描き直さずに絵そのものを動かして直す道具（ずらす・回す・大きさを変える・切り貼り）。

アタリの崩れ（主役の位置、重心、頭の大きさ、地平線の傾き、体から離れた部位）を、種を替えて土台から描き直して直すと、
直したい所と一緒に頼んだ物や手の形まで別の絵に変わり、くじの引き直しになった（サムネイルとアタリの間を行き来して終わらなかった）。
人が紙の上でするのと同じく、描いた物を範囲で切り取り、動かして貼り直す。どの道具も模型を使わない。

決まり（edit_tools と同じ型）:
- 入力の絵は書き換えず、新しい絵と「変えた所」（changed、L の絵）を返す
- 最後に changed の外を元の画素へ戻す。changed の外は 1 画素も変わらない（試験が見る）
- 元の所（動かす前）は、近い外の画素を写して埋める（phase_tools.erase_fill。1 色の塗りつぶしにしない）
- 窓のキャンバスの変形からも呼べるように、描く流れ（phases）の状態に触らない純粋な関数にする
"""
from __future__ import annotations

import math

from PIL import Image

FILL_GROW = 1   # 元の所を消すとき、縁の 1 画素も一緒に消す（縁に元の物の色の輪が残らない。私の推測）


def _bool(mask, size):
    import numpy as np
    return np.asarray(mask.convert("L").resize(size)) > 127


def _to_l(m):
    import numpy as np
    return Image.fromarray((np.asarray(m, bool) * 255).astype("uint8"), "L")


def _dilate(m, r):
    import numpy as np
    if r <= 0:
        return m
    from scipy import ndimage
    return ndimage.binary_dilation(m, structure=np.ones((3, 3), bool), iterations=r)


def _erode(m, r):
    import numpy as np
    if r <= 0:
        return m
    from scipy import ndimage
    return ndimage.binary_erosion(m, structure=np.ones((3, 3), bool), iterations=r)


def center_of(mask):
    """囲みの重心（x, y）。囲みが空なら None"""
    import numpy as np
    m = np.asarray(mask.convert("L")) > 127
    ys, xs = np.nonzero(m)
    if not len(xs):
        return None
    return float(xs.mean()), float(ys.mean())


def _affine(dx=0.0, dy=0.0, angle=0.0, scale=1.0, center=(0.0, 0.0)):
    """PIL の Image.transform（出力の点 → 入力の点）に渡す 6 つの数。
    中心 center の周りに、見た目で反時計回りに angle 度回し、scale 倍し、(dx, dy) ずらす（画像の座標は下が正）"""
    cx, cy = center
    t = math.radians(angle)
    s = max(1e-6, float(scale))
    a, b = math.cos(t) / s, -math.sin(t) / s
    d, e = math.sin(t) / s, math.cos(t) / s
    ox, oy = cx + dx, cy + dy
    return (a, b, cx - a * ox - b * oy, d, e, cy - d * ox - e * oy)


def transform_mask(mask, dx=0.0, dy=0.0, angle=0.0, scale=1.0, center=None):
    """囲みを、同じ量だけ動かした囲み（L の絵）。直した所を土台とラフの両方へ同じ形で記録するのに使う"""
    m = mask.convert("L")
    c = center if center is not None else (center_of(m) or (m.width / 2, m.height / 2))
    out = m.transform(m.size, Image.AFFINE, _affine(dx, dy, angle, scale, c), resample=Image.BILINEAR, fillcolor=0)
    return out.point(lambda v: 255 if v > 127 else 0)


def _fill_holes(image, holes):
    """空いた所を、近い外の画素を写して埋める（phase_tools.erase_fill と同じ埋め方）"""
    from atelier.ai import phase_tools as pt
    return pt.erase_fill(image, _to_l(holes))


def cut_place(image, mask, dx=0.0, dy=0.0, angle=0.0, scale=1.0, center=None):
    """範囲（mask の白）を切り取り、中心 center の周りに angle 度回し・scale 倍し・(dx, dy) ずらして貼り直す。
    元の所は近い外の画素で埋める（消してから描く。上から重ねて元の物を残さない）。
    返すのは (新しい絵, changed)。changed は元の所と貼った所を合わせた所で、その外は元の画素のまま"""
    import numpy as np
    src = image.convert("RGB")
    m = _bool(mask, src.size)
    if not m.any():
        return src.copy(), _to_l(np.zeros(m.shape, bool))
    c = center if center is not None else center_of(_to_l(m))
    coeffs = _affine(dx, dy, angle, scale, c)
    piece = src.transform(src.size, Image.AFFINE, coeffs, resample=Image.BICUBIC)
    dest = np.asarray(_to_l(m).transform(src.size, Image.AFFINE, coeffs, resample=Image.BILINEAR, fillcolor=0)) > 127
    # 元の所は、貼る先と重なる所も含めて全部消してから貼る。重なる所を残して埋めると、埋める種に元の物の色が入り、
    # 動かした物の色が元の所へにじんで二重に残る
    hole = _dilate(m, FILL_GROW)
    out = _fill_holes(src, hole)
    out = Image.composite(piece, out, _to_l(dest))
    changed = hole | dest
    return Image.composite(out, src, _to_l(changed)), _to_l(changed)


def shift_subject(image, subject, dx, dy):
    """主役（subject の白）を (dx, dy) だけずらす。画面の重さ・位置ずれの直し"""
    return cut_place(image, subject, dx=dx, dy=dy)


def rotate_about(image, mask, angle, center):
    """範囲を center の周りに angle 度回す（重心の直し。足の中心を軸にする）"""
    return cut_place(image, mask, angle=angle, center=center)


def scale_part(image, mask, factor, center=None):
    """範囲を center の周りに factor 倍する（等身の直し。頭を大きく・小さくする）"""
    return cut_place(image, mask, scale=factor, center=center)


def rotate_canvas(image, angle, center=None):
    """絵全体を center の周りに angle 度回す（地平線の傾きの直し）。返すのは (新しい絵, changed, 空いた角)。
    回すと角に元の絵の無い所が空く。空いた角は近い外の画素で埋めておき、角だけを描き直すかは呼ぶ側が決める"""
    import numpy as np
    src = image.convert("RGB")
    c = center if center is not None else (src.width / 2, src.height / 2)
    coeffs = _affine(0.0, 0.0, angle, 1.0, c)
    out = src.transform(src.size, Image.AFFINE, coeffs, resample=Image.BICUBIC)
    full = Image.new("L", src.size, 255)
    have = np.asarray(full.transform(src.size, Image.AFFINE, coeffs, resample=Image.BILINEAR, fillcolor=0)) > 250
    holes = ~have
    if holes.any():
        out = _fill_holes(out, holes)
    changed = np.ones((src.height, src.width), bool) if abs(angle) > 1e-9 else np.zeros((src.height, src.width), bool)
    return Image.composite(out, src, _to_l(changed)), _to_l(changed), _to_l(holes)


def seam_band(mask, width=4):
    """動かした所の縁の帯（L の絵）。貼った物と周りの継ぎ目を、この帯の中だけ描き直す・なじませるのに使う"""
    m = _bool(mask, mask.size)
    return _to_l(_dilate(m, width) & ~_erode(m, width))
