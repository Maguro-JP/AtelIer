"""描き終えた絵の画素を、縦横 2 倍に増やす。

仕上げの前の高画質の描き込み（phases.py の polish）は、絵を 1.5 倍に広げて描いたあと、元の大きさに縮めて返していた。画素の数は増えず、
拡大すると粗いままだった（B-898）。縮める前の絵を途中の置き場に残し、描き終えた絵と同じ形の所はその細かさを、形の違う所
（直した手、赤ペンの後など）は線を保つ拡大（upscale.py）を使う。色は描き終えた絵に合わせるので、絵の見え方は変わらない。
"""
from __future__ import annotations

from pathlib import Path

NAME = "finer.png"       # 縮める前の絵の、途中の置き場での名前
TIMES = 2                # 描き終えた絵を縦横何倍にするか
MOST = 24_000_000        # 増やしたあとの画素の数の上限。超える絵はそのまま渡す（メモリの山を抑える。私の推測）
SAME, APART = 6.0, 12.0  # 描き終えた絵との色の差が SAME までなら同じ形、APART からは違う形とみる（間は混ぜる。私の推測）


def keep(folder, large, size, area=None) -> None:
    """縮める前の絵 large を残す。area（大きさ size の囲み）があれば、前に残した絵の囲みの中だけを替える"""
    from PIL import Image
    path = Path(folder) / NAME
    large = large.convert("RGB")
    if large.width <= size[0]:
        return
    if area is not None:
        if not path.is_file():
            return   # 絵の全体の分が無い。囲みの外に使える細かさが無い
        with Image.open(path) as f:
            before = f.convert("RGB")
        if before.size != large.size:
            return
        large = Image.composite(large, before, area.convert("L").resize(large.size, Image.BILINEAR))
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    large.save(part, format="PNG")
    part.replace(path)


def same_shape(picture, large):
    """描き終えた絵 picture と、縮める前の絵 large の形が同じ所の濃さ（0〜1、picture の大きさ）"""
    import numpy as np
    from PIL import Image, ImageFilter
    from scipy import ndimage as nd
    a, b = (np.asarray(im.filter(ImageFilter.GaussianBlur(1)), np.float32)
            for im in (picture.convert("RGB"), large.convert("RGB").resize(picture.size, Image.LANCZOS)))
    off = nd.maximum_filter(np.abs(a - b).max(axis=2), 5)
    return nd.gaussian_filter(np.clip((APART - off) / (APART - SAME), 0.0, 1.0), 1.5)


def finer(picture, folder=None, on_step=None, enlarge=None):
    """picture を縦横 TIMES 倍にした絵。大きすぎる絵は None。enlarge は線を保つ拡大（絵, 倍率, 進みの知らせ）"""
    import numpy as np
    from PIL import Image
    from atelier.ai import upscale
    enlarge = enlarge or upscale.upscale
    picture = picture.convert("RGB")
    size = (picture.width * TIMES, picture.height * TIMES)
    if size[0] * size[1] > MOST:
        return None
    out = enlarge(picture, TIMES, on_step)
    path = Path(folder) / NAME if folder else None
    if path is None or not path.is_file():
        return out
    with Image.open(path) as f:
        large = f.convert("RGB")
    if abs(large.width * picture.height - large.height * picture.width) > max(large.size) * 2:
        return out   # 縦横の比が違う絵は重ならない
    same = same_shape(picture, large)
    if not same.any():
        return out
    detail = upscale.keep_colors(picture, enlarge(large, TIMES, on_step).resize(size, Image.LANCZOS), radius=TIMES)
    same = np.asarray(Image.fromarray(same.astype(np.float32)).resize(size, Image.BILINEAR))[..., None]
    mixed = np.asarray(detail, np.float32) * same + np.asarray(out, np.float32) * (1.0 - same)
    return Image.fromarray(np.clip(mixed + 0.5, 0, 255).astype(np.uint8))
