"""土台の絵（draw_tools.py）に「AI」の字を重ね、角の丸い四角に切って AtelIer のアイコンにする。
字の作りは CharacterDesigner のアイコンの「CD」（app_icon.py）と同じ。Inter Display Black Italic、橙から赤のグラデーション、白い縁と影。

  python tools/icon/atelier_icon.py <土台の絵>... （隣に <名前>-icon.png を書く）
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

N = 1024
S = 2
W = N * S
FONT = "/usr/share/fonts/opentype/inter/InterDisplay-BlackItalic.otf"


def letters(top=(255, 138, 31), bottom=(224, 58, 47)) -> Image.Image:
    f = ImageFont.truetype(FONT, 250 * S)
    m = Image.new("L", (W, W), 0)
    ImageDraw.Draw(m).text((W - 110 * S, W - 80 * S), "AI", font=f, fill=255, anchor="rb")
    lay = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    sd = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    sd.putalpha(m.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(10 * S)).point(lambda a: int(a * 0.6)))
    lay.alpha_composite(sd, (6 * S, 8 * S))
    wh = Image.new("RGBA", (W, W), (255, 255, 255, 0))
    wh.putalpha(m.filter(ImageFilter.MaxFilter(25)))
    lay.alpha_composite(wh)
    g = np.zeros((W, W, 4), np.uint8)
    t = np.clip((np.arange(W) / W - 0.76) / 0.2, 0, 1)[:, None]
    a1, a2 = np.array(top), np.array(bottom)
    g[..., :3] = (a1 * (1 - t[..., None]) + a2 * t[..., None]).astype(np.uint8)
    g[..., 3] = np.array(m)
    lay.alpha_composite(Image.fromarray(g, "RGBA"))
    return lay.resize((N, N), Image.LANCZOS)


def icon(base: Path) -> Path:
    b = Image.open(base).convert("RGB").resize((N, N), Image.LANCZOS).convert("RGBA")
    b.alpha_composite(letters())
    mk = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mk).rounded_rectangle([0, 0, N - 1, N - 1], radius=230, fill=255)
    o = Image.new("RGBA", (N, N))
    o.paste(b, (0, 0), mk)
    out = base.with_name(base.stem + "-icon.png")
    o.save(out)
    return out


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(icon(Path(p)))
