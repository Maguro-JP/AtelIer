"""Pro が塗る前の、元の絵の質を上げる試し。絵全体を 1.5 倍に広げて描き足し、縮めずに完成の絵にする。

これまでの直し（engine.hires_inpaint）は 1.5 倍に広げて描いても、毎回元の大きさへ縮めていたので、描いた細かさが残らなかった。
engine.refine は学んだ大きさ（約 100 万画素）へ縮めて描くので使えない。ここは大きさを保ったまま描く。

- 強さは絵の場所ごとに変えられる（強さの地図）。弱い所は、そこの順番が来るまで元の絵に同じ揺らぎを足した物へ戻し続ける
  （Differential Diffusion、arXiv 2306.00950。学習は要らない）。1 回で全体を描くので、切り出しも貼り戻しも無い
- 渡す言葉は頼みのまま。手だけを描く回だけ、今の直しと同じく手の形の言葉を足す（手の様子は体の点で見分ける）
"""
from __future__ import annotations

import math

SCALE = 1.5
STEPS = 28         # 広げて描く歩数の元（模型の札の推奨）。実際に描くのは、これ × 強さ
WHOLE = 0.35       # 絵全体の強さ。前の実測で、形を変えずに線が締まった
KEEP = 0.3         # 正しい顔と手の強さ。0.4 では目と鼻が動いた絵があった
# 大きく描けた顔と手は、もう画素が足りている。同じ強さで描き足すと、口元の表情と瞳の色が変わり、持っている物の模様が消えた
BIG_FACE, BIG_FACE_KEEP = 80, 0.15    # 元の絵の両目の間（画素）がこれ以上なら大きい顔。全身の絵は 50、半身の絵は 107 と 132（私の推測）
BIG_HAND, BIG_HAND_MOST = 240, 0.4    # 手の枠の一辺（画素）がこれ以上なら大きい手。全身の絵は 149 と 166、半身の絵は 255〜388（私の推測）
FEATHER = 0.45     # 囲みの縁で、強さを周りへつなぐ幅（囲みの半径の割合。私の推測）
OPEN_HAND = "correct hand, five fingers, anatomically correct fingers"
# 下ろして指の隠れた手に「五本の指」と渡すと、開いた手の指を隠れた所へ描こうとして崩れた
LOWERED_HAND = "arm at side, relaxed hand, hand hanging down, curled fingers, thumb, clean hand outline"

# 上げた手のしぐさ。下ろした手だけを描く回に渡すと、下ろした手の脇に手を振る動きの線が描かれた
RAISED_TAGS = {"waving", "hand up", "hands up", "arm up", "arms up", "raised hand", "peace sign", "v", "double v", "salute", "thumbs up",
               "pointing", "pointing at viewer", "outstretched arm", "outstretched arms", "outstretched hand", "reaching", "reaching out"}


def hand_prompt(words: str, prompt: str) -> str:
    """手だけを描く回に渡す言葉。頼みの後ろの言葉は変えず、下ろした手のときだけ、上げた手のしぐさを外す"""
    if words == LOWERED_HAND:
        prompt = ", ".join(t for t in (t.strip() for t in prompt.split(",")) if t.lower() not in RAISED_TAGS)
    return f"{words}, {prompt}"


def strength_map(size, spots, whole: float = WHOLE):
    """場所ごとの強さ（高さ×幅の配列）。spots は [(枠, 強さ)] で、後ろの物が勝つ。囲みの縁は周りの強さへなだらかにつなぐ"""
    import numpy as np
    w, h = size
    out = np.full((h, w), float(whole), np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for (x0, y0, x1, y1), k in spots:
        r = max(x1 - x0, y1 - y0) * 0.6
        away = np.hypot(xx - (x0 + x1) / 2, yy - (y0 + y1) / 2) / max(r, 1.0)
        t = np.clip((1 + FEATHER - away) / FEATHER, 0, 1)
        out = out * (1 - t) + k * t
    return out


def starts(strengths, steps: int):
    """場所ごとに、何歩目から描き始めるか（0 が初め、steps なら描かない）"""
    import numpy as np
    return steps - np.floor(np.asarray(strengths) * steps + 1e-4).astype(int)


def hand_words(box, points: dict) -> str:
    """その手に渡す形の言葉。手首が肘より下で、腰の高さの近くか下にあれば、下ろした手とみる"""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    best = None
    for side in ("left", "right"):
        wrist, elbow, hip, shoulder = (points.get(f"{side}_{k}") for k in ("wrist", "elbow", "hip", "shoulder"))
        if wrist is None:
            continue
        gap = math.hypot(wrist[0] - cx, wrist[1] - cy)
        down = bool(elbow is not None and hip is not None and shoulder is not None and wrist[1] > elbow[1]
                    and wrist[1] > hip[1] - 0.2 * abs(hip[1] - shoulder[1]))
        if best is None or gap < best[0]:
            best = (gap, down)
    near = best is not None and best[0] < 2 * max(box[2] - box[0], box[3] - box[1])
    return LOWERED_HAND if near and best[1] else OPEN_HAND


def face_keep(points: dict) -> float:
    """顔に掛ける強さ"""
    left, right = points.get("left_eye"), points.get("right_eye")
    big = left is not None and right is not None and math.hypot(left[0] - right[0], left[1] - right[1]) >= BIG_FACE
    return BIG_FACE_KEEP if big else KEEP


def hand_strength(box, value: float) -> float:
    """崩れた手に掛ける強さ"""
    return min(value, BIG_HAND_MOST) if max(box[2] - box[0], box[3] - box[1]) >= BIG_HAND else value


def enlarge(image, scale: float = SCALE):
    """拡大の模型で scale 倍に広げる（8 の倍数にそろえる）。色は元の絵に合わせる"""
    from PIL import Image
    from atelier.ai import upscale
    src = image.convert("RGB")
    size = tuple(int(round(v * scale / 8)) * 8 for v in src.size)
    return upscale.keep_colors(src, upscale.x4(src, net=upscale.first()).resize(size, Image.Resampling.LANCZOS), radius=scale)


def draw_large(painter, prompt: str, seed: int, big, strengths, steps: int = STEPS):
    """広げた絵 big を、大きさを保ったまま描き足す。strengths は数か、strength_map の配列（big と同じか小さい大きさ）"""
    import numpy as np
    import torch
    import torch.nn.functional as F
    from diffusers import AutoPipelineForImage2Image
    from diffusers.utils.torch_utils import randn_tensor
    from atelier.ai.engine import english_only, fit_tokens, negative_for, clip_skip_arg
    from atelier.models.catalog import image_model
    info = image_model(painter.model)
    pipe = painter.load()
    painter.clear_extras(pipe)
    img2img = AutoPipelineForImage2Image.from_pipe(pipe)   # 読んだ模型の部品をそのまま使う
    grid = np.asarray(strengths, np.float32)
    top = float(grid.max())
    args = dict(prompt=fit_tokens(getattr(pipe, "tokenizer", None), "", english_only(prompt), ""),
                negative_prompt=negative_for(info, painter.avoid), num_inference_steps=steps, strength=top,
                guidance_scale=painter.guidance, generator=torch.Generator("cpu").manual_seed(seed))
    if clip_skip_arg(info, info.family):
        args["clip_skip"] = clip_skip_arg(info, info.family)
    painter.lighten(img2img, getattr(painter, "redraw_plan", None))
    if grid.ndim:
        vae, device = img2img.vae, img2img._execution_device
        with torch.no_grad():
            px = img2img.image_processor.preprocess(big).to(device, vae.dtype)
            clean = vae.encode(px).latent_dist.mode() * vae.config.scaling_factor
        # 縁だけにかかった小さな所も落とさないよう、広い方の強さで縮める
        small = F.adaptive_max_pool2d(torch.from_numpy(grid)[None, None], clean.shape[-2:])
        begin = torch.from_numpy(starts(small.numpy(), steps))
        first = int(begin.min())
        state = {}

        def hold(p, i, _t, kw):
            lat = kw["latents"]
            if not state:
                state["clean"] = clean.to(lat.device, lat.dtype)
                state["noise"] = randn_tensor(clean.shape, generator=torch.Generator("cpu").manual_seed(seed),
                                              device=lat.device, dtype=lat.dtype)   # 描き始めに足した揺らぎと同じ物
                state["begin"] = begin.to(lat.device)
            at = first + i + 1
            wait = state["begin"] >= at
            if bool(wait.any()):
                # scheduler は 1 歩進んだあとの濃さで足す（範囲の直しの部品と同じ使い方）
                was = p.scheduler.add_noise(state["clean"], state["noise"], _t.reshape(1))
                kw["latents"] = torch.where(wait, was, lat)
            return kw
        args.update(image=clean, callback_on_step_end=hold, callback_on_step_end_tensor_inputs=["latents"])
    else:
        args["image"] = big
    return img2img(**args).images[0].convert("RGB")


def inside(drawn, big, strengths):
    """強さ 0 の所を、広げた絵の画素のまま残す（模型の読み書きだけで変わる色を入れない）"""
    import numpy as np
    from PIL import Image
    k = np.clip(np.asarray(strengths, np.float32) / 0.15, 0, 1)[..., None]
    a, b = np.asarray(big, np.float32), np.asarray(drawn, np.float32)
    return Image.fromarray(np.clip(np.rint(a + (b - a) * k), 0, 255).astype(np.uint8))


TONE = 1 / 10     # 色むらを元の絵に合わせる広さ（短い辺の割合）。瞳や飾りより広くし、そろった瞳の色は戻さない（私の推測）


def tone(drawn, big):
    """描き足した絵の、広い範囲の明るさと色を、元の絵に合わせる。描き足すと絵全体の色が少しくすみ、日なたの色が薄くなった"""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import gaussian_filter
    a, b = np.asarray(big, np.float32), np.asarray(drawn, np.float32)
    r = min(big.size) * TONE
    move = np.stack([gaussian_filter(a[..., c] - b[..., c], r) for c in range(3)], axis=2)
    return Image.fromarray(np.clip(np.rint(b + move), 0, 255).astype(np.uint8))
