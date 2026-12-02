"""AtelIer のアイコンの土台の絵（絵画の道具）を、CharacterDesigner のアイコンと同じ模型と設定で描く。

CharacterDesigner のアイコンは、Animagine XL 4.0 で描いた絵に字を重ねて通った（library/feedback/icon/2026-11-02/）。
図形や平らなロゴの案は戻されたので、同じ作り方にする。字を重ねるのは atelier_icon.py。

  python tools/icon/draw_tools.py <出力先> <題材の番号> <種> [種 ...]
"""
import os
import sys
import time
from pathlib import Path

import torch
from diffusers import EulerAncestralDiscreteScheduler, StableDiffusionXLPipeline

QUALITY = "detailed illustration, beautiful lighting, simple white background, masterpiece, high score, great score, absurdres"
SUBJECTS = {
    "1": "no humans, still life, wooden artist palette with colorful oil paint, paintbrushes, small easel with canvas, painting tools, warm sunlight",
    "2": "no humans, close-up, paintbrush with orange paint on the tip, wooden palette with paint, paint tubes, painting tools, vivid colors",
    "3": "no humans, flat lay, top-down view, wooden artist palette, many paintbrushes, paint tubes, pencils, palette knife, painting tools",
    "4": "no humans, artist easel with canvas, palette and paintbrushes on a stool, sunlit atelier, window, warm light, painting tools",
}
AVOID = "lowres, text, watermark, signature, frame, border, blurry, worst quality, low quality, humans, person, hands"


def main(out: str, key: str, seeds: list[int]) -> None:
    torch.set_num_threads(os.cpu_count())
    # fp32 では 14GB を超えて落ちた（CharacterDesigner のアイコンで確かめた）ので bfloat16 で読む
    p = StableDiffusionXLPipeline.from_pretrained("cagliostrolab/animagine-xl-4.0", torch_dtype=torch.bfloat16)
    p.scheduler = EulerAncestralDiscreteScheduler.from_config(p.scheduler.config)
    prompt = f"{SUBJECTS[key]}, {QUALITY}"
    print(f"[{key}] 言葉: {prompt}", flush=True)
    Path(out).mkdir(parents=True, exist_ok=True)
    for s in seeds:
        t = time.time()
        im = p(prompt, negative_prompt=AVOID, width=832, height=832, num_inference_steps=24, guidance_scale=5,
               generator=torch.Generator().manual_seed(s)).images[0]
        im.save(Path(out) / f"tools{key}-s{s}.png")
        print(f"[{key}] 種 {s}: {round(time.time() - t)} 秒", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], [int(s) for s in sys.argv[3:]])
