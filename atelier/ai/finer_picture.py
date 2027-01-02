"""描き終えた絵の画素を、縦横 2 倍に増やす。

仕上げの前の高画質の描き込み（phases.py の polish）は、絵を 1.5 倍に広げて描いたあと、元の大きさに縮めて返していた。画素の数は増えず、
拡大すると粗いままだった（B-898）。縮める前の絵は、縁も線も縮めたあとよりくっきりしている。筆が手本のとおりに描いた所は縮める前の絵を使い、
検品に通らなかった手・顔と、あとから直した所は、描き終えた絵を線を保つ拡大（upscale.py）で増やして使う。
"""
from __future__ import annotations

from pathlib import Path

NAME = "finer.png"       # 縮める前の絵の、途中の置き場での名前
TIMES = 2                # 描き終えた絵を縦横何倍にするか
MOST = 24_000_000        # 増やしたあとの画素の数の上限。超える絵はそのまま渡す（メモリの山を抑える。私の推測）
REFERENCE, AREA = "finer-from.png", "finer-area.png"   # 筆が手本にした絵と、縮める前の絵を使ってよい所（検品に通った所）
SAME, APART = 10.0, 20.0  # 描き終えた絵と手本の色の差が SAME までなら手本のとおり、APART からは違う絵とみる（間は混ぜる。私の推測）
TINT = 6.0               # 広い面の色を手本に寄せる量の上限。大きくすると、直った縁に前の色がにじむ（私の推測）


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


def keep_reference(folder, reference, area) -> None:
    """筆が手本にした絵 reference と、縮める前の絵を使ってよい所 area（True の面）を残す"""
    from PIL import Image
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    reference.convert("RGB").save(folder / REFERENCE)
    Image.fromarray(area.astype("uint8") * 255).save(folder / AREA)


def drawn_as(picture, reference):
    """描き終えた絵 picture が、手本 reference のとおりに描けている所の濃さ（0〜1）。筆の揺れは同じとみて、あとから直した所
    （赤ペン、トーン、手で描いた線など）は違うとみる"""
    import numpy as np
    from PIL import ImageFilter
    from scipy import ndimage as nd
    a, b = (np.asarray(im.convert("RGB").filter(ImageFilter.GaussianBlur(2)), np.float32) for im in (picture, reference))
    off = nd.maximum_filter(np.abs(a - b).max(axis=2), 5)
    return np.clip((APART - off) / (APART - SAME), 0.0, 1.0)


def in_tint(large, reference):
    """縮める前の絵 large の、広い面の色の寄りだけを手本にそろえる。縁と細かさには触らない（寄せる量は TINT まで）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as nd
    small = np.asarray(large.resize(reference.size, Image.LANCZOS), np.float32)
    off = np.asarray(reference.convert("RGB"), np.float32) - small
    off = np.clip(np.dstack([nd.gaussian_filter(off[..., k], 12) for k in range(3)]), -TINT, TINT)
    off = np.dstack([np.asarray(Image.fromarray(off[..., k]).resize(large.size, Image.BILINEAR)) for k in range(3)])
    return Image.fromarray(np.clip(np.asarray(large, np.float32) + off + 0.5, 0, 255).astype(np.uint8))


def finer(picture, folder=None, on_step=None, enlarge=None):
    """picture を縦横 TIMES 倍にした絵。大きすぎる絵は None。enlarge は線を保つ拡大（絵, 倍率, 進みの知らせ）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as nd
    from atelier.ai import upscale
    enlarge = enlarge or upscale.upscale
    picture = picture.convert("RGB")
    size = (picture.width * TIMES, picture.height * TIMES)
    if size[0] * size[1] > MOST:
        return None
    out = enlarge(picture, TIMES, on_step)
    got = [_read(folder, name) for name in (NAME, REFERENCE, AREA)]
    if any(x is None for x in got) or got[1].size != picture.size or got[2].size != picture.size:
        return out
    large, reference, area = got
    use = drawn_as(picture, reference) * nd.binary_erosion(np.asarray(area.convert("L")) > 0, iterations=3, border_value=1)
    use = nd.gaussian_filter(use.astype(np.float32), 1.5)
    if use.max() <= 0.0:
        return out
    fine = enlarge(in_tint(large.convert("RGB"), reference), TIMES, on_step).resize(size, Image.LANCZOS)
    use = np.asarray(Image.fromarray(use).resize(size, Image.BILINEAR))[..., None]
    mixed = np.asarray(fine, np.float32) * use + np.asarray(out, np.float32) * (1.0 - use)
    return Image.fromarray(np.clip(mixed + 0.5, 0, 255).astype(np.uint8))


def _read(folder, name):
    from PIL import Image
    path = Path(folder) / name if folder else None
    if path is None or not path.is_file():
        return None
    with Image.open(path) as f:
        f.load()
        return f.copy()
