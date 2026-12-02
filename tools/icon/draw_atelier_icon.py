"""AtelIer のアイコンを、AtelIer 自身のロゴを描く機能（「ロゴ・スタンプ」のメニューと同じ logo_maker.draw_logo）で描く。

絵の模型に描かせたマーク（背景を抜いた物）を、暗い地の角の丸い四角に載せてアイコンにする。
模型は重いので、手元ではなく Actions（.github/workflows/icon-draw.yml）で回す。

  python tools/icon/draw_atelier_icon.py <出力先> <案の番号> [種 ...]
  環境変数: ICON_MODEL（既定は商用可の stabilityai/stable-diffusion-xl-base-1.0）、ICON_STEPS、ICON_SIZE
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# 絵画の道具を組み合わせた題材。名前（AtelIer）の文字は模型に描かせない（崩れた字になる）
CONCEPTS = {
    "1": ("easel", "artist easel holding a canvas, with a paint palette and a paintbrush"),
    "2": ("palette", "artist paint palette with round paint dabs and a paintbrush through the thumb hole"),
    "3": ("crossed", "crossed paintbrush and pencil over a paint splash"),
    "4": ("brush", "single paintbrush painting a bold curved stroke"),
    "5": ("tube", "paint tube squeezing a ribbon of paint next to a paintbrush"),
}
MOOD = "elegant modern app icon"
COLORS = "orange, red, black and white"


def tile(mark: Image.Image, size: int = 1024) -> Image.Image:
    """マークを暗い地（上から下へ少し明るさの変わる地）の角の丸い四角に載せる"""
    from atelier.ai import logo_maker as lm
    bg = Image.new("RGBA", (size, size))
    d = ImageDraw.Draw(bg)
    for y in range(size):
        v = int(42 - 30 * y / size)
        d.line([(0, y), (size, y)], fill=(v, v, v + 5, 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=size * 56 // 256, fill=255)
    m = lm.fit(lm.trim(mark), (int(size * 0.74), int(size * 0.74)))
    bg.alpha_composite(m, ((size - m.width) // 2, (size - m.height) // 2))
    bg.putalpha(mask)
    return bg


def main(out: str, key: str, seeds: list[int]) -> None:
    from atelier.ai import logo_maker as lm
    from atelier.ai.engine import Painter
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    name, subject = CONCEPTS[key]
    w, h = (int(v) for v in os.environ.get("ICON_SIZE", "1024x1024").split("x"))
    painter = Painter(os.environ.get("ICON_MODEL", "stabilityai/stable-diffusion-xl-base-1.0"),
                      steps=int(os.environ.get("ICON_STEPS", "25")), size=(w, h))
    prompt, avoid = lm.logo_prompt(subject, MOOD, COLORS)
    print(f"[{name}] 言葉: {prompt}\n[{name}] 禁止: {avoid}", flush=True)
    for seed in seeds:
        t0 = time.time()
        mark = lm.draw_logo(painter, subject, MOOD, COLORS, seed=seed, size=(w, h), say=print)
        raw = out_dir / f"{key}-{name}-s{seed}-mark.png"
        mark.save(raw)
        tile(mark).save(out_dir / f"{key}-{name}-s{seed}-icon.png")
        print(f"[{name}] 種 {seed}: {time.time() - t0:.0f} 秒", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], [int(s) for s in sys.argv[3:]] or [7, 11])
