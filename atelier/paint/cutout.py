"""絵の背景を抜き、余白を切り、決まった大きさに収める。"""
from __future__ import annotations

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps


def remove_background(img: Image.Image, tol: int = 40) -> Image.Image:
    """四隅からつながった地の色だけを透明にする（ロゴの中の同じ色は残す）。もう透明があればそのまま"""
    img = img.convert("RGBA")
    if img.getchannel("A").getextrema()[0] < 250:
        return img
    rgb = img.convert("RGB")
    w, h = rgb.size
    corners = [rgb.getpixel(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    bg = tuple(sorted(c[i] for c in corners)[1] for i in range(3))
    near = ImageChops.difference(rgb, Image.new("RGB", rgb.size, bg)).convert("L").point(lambda d: 255 if d <= tol else 0)
    # 四隅から塗りつぶして、外とつながった地だけを取る
    flood = near.convert("RGB")
    for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if near.getpixel(p) == 255:
            ImageDraw.floodfill(flood, p, (128, 0, 0), thresh=0)
    outside = flood.getchannel("R").point(lambda v: 255 if v == 128 else 0)
    alpha = ImageOps.invert(outside).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    img.putalpha(alpha)
    return img


def trim(img: Image.Image) -> Image.Image:
    """透明でない所の外枠で切る"""
    box = img.convert("RGBA").getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    return img.crop(box) if box else img


def fit(img: Image.Image, size: tuple[int, int], margin: int = 0) -> Image.Image:
    """透明の地の size の中に、余白を残して縦横比のまま収め、真ん中に置く"""
    img = trim(img.convert("RGBA"))
    w, h = size[0] - 2 * margin, size[1] - 2 * margin
    s = min(w / img.width, h / img.height)
    small = img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.LANCZOS)
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    out.alpha_composite(small, ((size[0] - small.width) // 2, (size[1] - small.height) // 2))
    return out


def square(img: Image.Image, size: int = 1024, margin: int = 64) -> Image.Image:
    return fit(img, (size, size), margin)
