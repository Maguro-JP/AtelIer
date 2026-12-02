"""土台の絵（draw_tools.py）に字を重ね、角の丸い四角に切って AtelIer のアイコンにする。

字の見せ方は何通りか作って並べ、利用者が選ぶ（STYLES）。書体は OFL の Google Fonts を ICON_FONTS の置き場から読む
（.github/workflows/icon-draw.yml が取る）。差し色は製品名と同じく A と I。

  python tools/icon/atelier_icon.py <土台の絵>... （隣に <名前>-<字の見せ方>.png を書く）
"""
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

N = 1024
S = 2
W = N * S
FONTS = Path(os.environ.get("ICON_FONTS", "fonts"))
INTER = "/usr/share/fonts/opentype/inter/InterDisplay-BlackItalic.otf"
ORANGE, RED, WHITE, INK = (255, 118, 31), (229, 50, 45), (255, 255, 255), (23, 24, 27)
DARK = True   # 字の下の地が暗いか（icon が絵を見て決める）。明るい地では字を墨の色にする
NAME = "AtelIer"


def font(name: str, px: int, weight: int | None = None) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONTS / name) if not name.startswith("/") else name, px)
    if weight is not None:
        try:
            axes = [a["name"] for a in f.get_variation_axes()]
            f.set_variation_by_axes([weight if n == b"Weight" else 72 for n in axes])   # 太さ以外の軸（字の大きさに合わせる太さ）は見出しの大きさにする
        except (OSError, AttributeError):
            pass
    return f


def shadow(mask: Image.Image, blur: int, alpha: float, grow: int = 0) -> Image.Image:
    m = mask.filter(ImageFilter.MaxFilter(grow)) if grow else mask
    out = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    out.putalpha(m.filter(ImageFilter.GaussianBlur(blur)).point(lambda a: int(a * alpha)))
    return out


def word(f, xy, anchor, spacing: int = 0, accent=ORANGE, base=None, rim: bool = False) -> Image.Image:
    """AtelIer を 1 字ずつ置き、A と I だけ差し色にする。下に影（明るい地では白いにじみ）を敷く"""
    base = base or (WHITE if DARK else INK)
    lay = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    m = Image.new("L", (W, W), 0)
    widths = [f.getlength(c) + spacing for c in NAME]
    total = sum(widths) - spacing
    x0 = xy[0] - (total / 2 if anchor[0] == "m" else total if anchor[0] == "r" else 0)
    d = ImageDraw.Draw(lay)
    dm = ImageDraw.Draw(m)
    x = x0
    for c, w in zip(NAME, widths):
        dm.text((x, xy[1]), c, font=f, fill=255, anchor="l" + anchor[1])
        d.text((x, xy[1]), c, font=f, fill=accent if c in "AI" else base, anchor="l" + anchor[1])
        x += w
    out = shadow(m, 14 * S, 0.55, 5) if DARK else glow(m, 14 * S, 0.9, 9)
    if rim:   # 絵の色と字の色が近くても読めるよう、字の周りに縁を付ける
        edge = Image.new("RGBA", (W, W), (INK if base == WHITE else WHITE) + (0,))
        edge.putalpha(m.filter(ImageFilter.MaxFilter(13)))
        out.alpha_composite(edge)
    out.alpha_composite(lay)
    return out


def glow(mask: Image.Image, blur: int, alpha: float, grow: int = 0) -> Image.Image:
    """明るい地の上の字の下に敷く、白いにじみ"""
    out = shadow(mask, blur, alpha, grow)
    white = Image.new("RGBA", mask.size, WHITE + (0,))
    white.putalpha(out.getchannel("A"))
    return white


def gradient_letters(text, f, xy, anchor="rb", top=(255, 138, 31), bottom=(224, 58, 47), rim=25, rim_color=WHITE) -> Image.Image:
    m = Image.new("L", (W, W), 0)
    ImageDraw.Draw(m).text(xy, text, font=f, fill=255, anchor=anchor)
    lay = shadow(m, 10 * S, 0.6, 9)
    if rim:
        wh = Image.new("RGBA", (W, W), rim_color + (0,))
        wh.putalpha(m.filter(ImageFilter.MaxFilter(rim)))
        lay.alpha_composite(wh)
    g = np.zeros((W, W, 4), np.uint8)
    t = np.clip((np.arange(W) / W - 0.7) / 0.25, 0, 1)[:, None]
    g[..., :3] = (np.array(top) * (1 - t[..., None]) + np.array(bottom) * t[..., None]).astype(np.uint8)
    g[..., 3] = np.array(m)
    lay.alpha_composite(Image.fromarray(g, "RGBA"))
    return lay


def style_inter():
    """CharacterDesigner のアイコンの CD と同じ作りの AI"""
    return gradient_letters("AI", font(INTER, 250 * S), (W - 110 * S, W - 80 * S))


def style_bodoni():
    """細い線と太い線の差の大きいセリフの斜体で、名前を下に横書き"""
    return word(font("BodoniModa-Italic.ttf", 236 * S, 900), (W / 2, W - 110 * S), "mb", rim=True)


def band(f, spacing: int, stroke: int = 0) -> Image.Image:
    """下に黒い帯を敷き、白い字で名前を載せる（A と I は差し色）。帯は地によらず暗いので、字は白にする"""
    lay = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rectangle([0, W - 300 * S, W, W - 90 * S], fill=(10, 10, 12, 232))
    m = Image.new("L", (W, W), 0)
    txt = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    widths = [f.getlength(c) + spacing for c in NAME]
    x = W / 2 - (sum(widths) - spacing) / 2
    y = W - 195 * S
    dm, dt = ImageDraw.Draw(m), ImageDraw.Draw(txt)
    for c, w in zip(NAME, widths):
        col = (255, 128, 40) if c in "AI" else WHITE
        dm.text((x, y), c, font=f, fill=255, anchor="lm", stroke_width=stroke)
        dt.text((x, y), c, font=f, fill=col, anchor="lm", stroke_width=stroke, stroke_fill=col)
        x += w
    lay.alpha_composite(glow(m, 10 * S, 0.25, 0))
    lay.alpha_composite(txt)
    return lay


def style_italiana():
    """細いローマン体を字間を空けて並べる（線を太らせて読めるようにする）"""
    return band(font("Italiana-Regular.ttf", 170 * S), 14 * S, stroke=3 * S)


def style_band_bodoni():
    """黒い帯に、太いセリフ体の名前"""
    return band(font("BodoniModa.ttf", 170 * S, 700), 10 * S)


def style_band_inter():
    """黒い帯に、字間を空けた太めのゴシック体の名前"""
    return band(font("/usr/share/fonts/opentype/inter/InterDisplay-SemiBold.otf", 150 * S), 16 * S)


def style_marker():
    """ペンキで書いたような手書きの AI を右下に"""
    top, bottom = (WHITE, (255, 230, 210)) if DARK else (INK, (60, 40, 36))
    return gradient_letters("AI", font("PermanentMarker-Regular.ttf", 300 * S), (W - 100 * S, W - 70 * S),
                            top=top, bottom=bottom, rim=17, rim_color=INK if DARK else WHITE)


def style_syne():
    """絵の上に大きな AI を半透明の白で重ね、絵が字の中に透けて見える形"""
    m = Image.new("L", (W, W), 0)
    ImageDraw.Draw(m).text((W / 2, W / 2 + 10 * S), "AI", font=font("Syne.ttf", 460 * S, 800), fill=255, anchor="mm")
    lay = shadow(m, 18 * S, 0.35)
    wh = Image.new("RGBA", (W, W), (WHITE if DARK else INK) + (0,))
    wh.putalpha(m.point(lambda a: int(a * (0.82 if DARK else 0.72))))
    lay.alpha_composite(wh)
    return lay


def style_bungee():
    """角の立った太い書体の AI。白い字に墨の縁と影"""
    return gradient_letters("AI", font("Bungee-Regular.ttf", 260 * S), (W - 100 * S, W - 80 * S), top=WHITE, bottom=WHITE,
                            rim=21, rim_color=INK)


def style_lilita():
    """丸みのある太い書体で名前を下に。白い字に墨の縁、A と I は差し色"""
    return word(font("LilitaOne-Regular.ttf", 210 * S), (W / 2, W - 100 * S), "mb", base=WHITE, rim=True)


STYLES = {"inter": style_inter, "bodoni": style_bodoni, "italiana": style_italiana, "band_bodoni": style_band_bodoni, "band_inter": style_band_inter,
          "marker": style_marker, "syne": style_syne,
          "bungee": style_bungee, "lilita": style_lilita}


def icon(base: Path, style: str) -> Path:
    global DARK
    b = Image.open(base).convert("RGB").resize((W, W), Image.LANCZOS).convert("RGBA")
    # 字の置かれる下の 3 分の 1 の明るさで、字を白にするか墨にするかを決める
    DARK = float(np.asarray(b.convert("L").crop((0, W * 2 // 3, W, W))).mean()) < 140
    b.alpha_composite(STYLES[style]())
    b = b.resize((N, N), Image.LANCZOS)
    mk = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mk).rounded_rectangle([0, 0, N - 1, N - 1], radius=230, fill=255)
    o = Image.new("RGBA", (N, N))
    o.paste(b, (0, 0), mk)
    out = base.with_name(f"{base.stem}-{style}.png")
    o.save(out)
    return out


if __name__ == "__main__":
    for p in sys.argv[1:]:
        for st in STYLES:
            print(icon(Path(p), st))
