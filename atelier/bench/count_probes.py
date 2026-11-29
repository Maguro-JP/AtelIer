"""答えの分かっている合成の絵（点・線・棒、指の本数を変えた単純な手の形）。数え間違いが目（読み取りの大きさ・細かさ）か
頭（何を数えるかの理解）かを分けるために使う"""
from __future__ import annotations

import math

KINDS = ("dots", "lines", "bars", "hand")
COUNTS = (3, 4, 5, 6, 7)


def probe(kind: str, n: int, size: int = 448, blur: float = 0.0):
    from PIL import Image, ImageDraw, ImageFilter
    s = 448
    im = Image.new("RGB", (s, s), "white")
    d = ImageDraw.Draw(im)
    if kind == "dots":
        for k in range(n):
            a = 2 * math.pi * k / n
            x, y = s / 2 + 140 * math.cos(a), s / 2 + 140 * math.sin(a)
            d.ellipse([x - 22, y - 22, x + 22, y + 22], fill=(30, 30, 30))
    elif kind == "lines":
        for k in range(n):
            x = s * (k + 1) / (n + 1)
            d.line([x, 80, x - 30, 370], fill=(30, 30, 30), width=8)
    elif kind == "bars":
        for k in range(n):
            x = s * (k + 1) / (n + 1)
            d.rectangle([x - 14, 120 + (k % 2) * 40, x + 14, 380], fill=(40, 80, 200))
    elif kind == "hand":
        skin = (236, 196, 170)
        cx, cy = s / 2, s * 0.66
        d.ellipse([cx - 90, cy - 85, cx + 90, cy + 85], fill=skin)
        d.rectangle([cx - 55, cy + 40, cx + 55, s], fill=skin)   # 手首
        for k in range(n):
            a = math.radians(-160 + 140 * (k + 0.5) / n) if n > 1 else -math.pi / 2
            x0, y0 = cx + 70 * math.cos(a), cy + 70 * math.sin(a)
            x1, y1 = cx + 190 * math.cos(a), cy + 190 * math.sin(a)
            d.line([x0, y0, x1, y1], fill=skin, width=24)
            d.ellipse([x1 - 12, y1 - 12, x1 + 12, y1 + 12], fill=skin)
    if size != s:
        im = im.resize((size, size), Image.LANCZOS)
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    return im
