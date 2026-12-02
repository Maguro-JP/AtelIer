"""AtelIer のアイコンの土台の絵（ペンキをぶちまけたアート）を、絵の模型で描く。

CharacterDesigner のアイコンは、絵の模型で描いた絵に字を重ねて通った（library/feedback/icon/2026-11-02/）。
図形や平らなロゴ、道具を写した案は戻されたので、絵の模型の絵を土台にする。字を重ねるのは atelier_icon.py。

  python tools/icon/draw_tools.py <出力先> <題材の番号> <種> [種 ...]
"""
import os
import sys
import time
from pathlib import Path

import torch
from diffusers import EulerAncestralDiscreteScheduler, StableDiffusionXLPipeline

QUALITY = "abstract art, fine art, vivid colors, high detail, masterpiece, best quality"
# 土台はペンキをぶちまけたアート。道具は描かない
SUBJECTS = {
    "1": "explosive splash of orange and red paint thrown onto a white canvas, dynamic splatter, drips, action painting",
    "2": "neon orange and red paint splash exploding on a pure black background, glossy liquid paint, splatter droplets",
    "3": "drip painting, layered splatters of orange, red, black and white paint, energetic gestural art",
    "4": "fluid acrylic pour art, marbled swirls of orange, red, black and white paint, cells and lacing",
    "5": "ink and paint splash on white paper, bold red and black splatter, sumi-e brush energy, minimal",
    "6": "colorful paint explosion in the shape of a burst, orange red yellow and magenta splatter on dark charcoal background",
}
AVOID = "text, letters, watermark, signature, frame, border, blurry, lowres, worst quality, low quality, person, hands, paintbrush, palette, easel, tools"
MODEL = os.environ.get("ICON_MODEL", "stabilityai/stable-diffusion-xl-base-1.0")   # 商用可。アニメの模型は抽象のアートに向かない


def main(out: str, key: str, seeds: list[int]) -> None:
    torch.set_num_threads(os.cpu_count())
    # fp32 では 14GB を超えて落ちた（CharacterDesigner のアイコンで確かめた）ので bfloat16 で読む
    p = StableDiffusionXLPipeline.from_pretrained(MODEL, torch_dtype=torch.bfloat16)
    p.scheduler = EulerAncestralDiscreteScheduler.from_config(p.scheduler.config)
    prompt = f"{SUBJECTS[key]}, {QUALITY}"
    print(f"[{key}] 言葉: {prompt}", flush=True)
    Path(out).mkdir(parents=True, exist_ok=True)
    for s in seeds:
        t = time.time()
        im = p(prompt, negative_prompt=AVOID, width=832, height=832, num_inference_steps=28, guidance_scale=6,
               generator=torch.Generator().manual_seed(s)).images[0]
        im.save(Path(out) / f"splash{key}-s{s}.png")
        print(f"[{key}] 種 {s}: {round(time.time() - t)} 秒", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], [int(s) for s in sys.argv[3:]])
