"""絵の色・明るさを、模型を使わずに少しだけ変える（チャットの「色を少し暖かく」「選んだ所だけ明るく」「背景をぼかして」）。

模型で描き直すと形まで変わるので、色と明るさだけの頼みは画素の計算で行う。1 回の量は小さくし（明るさなら 12%）、
重ねて頼めば強くなる形にする。結果は窓が新しいレイヤーに置き、囲みの外は元の画素のまま残す。
"""
from __future__ import annotations

from PIL import Image, ImageChops, ImageEnhance, ImageFilter

SUBJECT_TOL = 12   # 地の色と同じと見る差（0〜255）


def apply(img: Image.Image, kind: str, amount: float = 1.0) -> Image.Image:
    """kind は chat_ops.ADJUST の名前。amount は 1 が普通の 1 段"""
    rgb = img.convert("RGB")
    a = max(0.2, min(3.0, float(amount)))
    if kind in ("warm", "cool"):
        r, g, b = rgb.split()
        d = int(round(10 * a))   # 1 段で赤と青を 10 ずつ（0〜255）
        if kind == "cool":
            d = -d
        r = r.point(lambda v: max(0, min(255, v + d)))
        b = b.point(lambda v: max(0, min(255, v - d)))
        g = g.point(lambda v: max(0, min(255, v + d // 4)))
        out = Image.merge("RGB", (r, g, b))
    elif kind in ("bright", "dark"):
        out = ImageEnhance.Brightness(rgb).enhance(1 + 0.12 * a * (1 if kind == "bright" else -1))
    elif kind in ("vivid", "mute"):
        out = ImageEnhance.Color(rgb).enhance(1 + 0.2 * a * (1 if kind == "vivid" else -1))
    elif kind in ("contrast", "soft"):
        out = ImageEnhance.Contrast(rgb).enhance(1 + 0.15 * a * (1 if kind == "contrast" else -1))
    else:
        raise ValueError(kind)
    if img.mode == "RGBA":
        out.putalpha(img.getchannel("A"))
    return out


def blur_background(img: Image.Image, subject: Image.Image | None, radius: float = 6.0) -> Image.Image:
    """subject（人物などの白い所が残す所の L）の外をぼかす。subject が無ければ絵全体をぼかす"""
    rgb = img.convert("RGB")
    blurred = rgb.filter(ImageFilter.GaussianBlur(radius))
    if subject is None:
        return blurred
    keep = subject.convert("L").resize(rgb.size).filter(ImageFilter.GaussianBlur(1.5))
    return Image.composite(rgb, blurred, keep)


def subject_mask(img: Image.Image) -> Image.Image | None:
    """四隅から続く地の色を背景として、残りを人物の所にする（切り抜きの模型を使わない、速い近似）。
    地が分からない（全部が背景か、全部が人物に見える）ときは None"""
    from atelier.logo import logo_maker as logo
    # 地の色との差は小さく見る（12）。ロゴ向けの 40 では、明るい地の上の肌が地と同じに見え、顔までぼけた
    cut = logo.remove_background(img.convert("RGB"), tol=SUBJECT_TOL)
    alpha = cut.getchannel("A") if cut.mode == "RGBA" else None
    if alpha is None:
        return None
    lo, hi = alpha.getextrema()
    if lo == hi:
        return None
    return alpha


def changed(a: Image.Image, b: Image.Image) -> bool:
    return ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is not None
