"""仕上げの前の高画質の描き込みを、強さを替えて同じ絵に掛け、採る前の絵をそのまま残す（どの部位を捨てているかを目で見るため）。"""
import json
import os
import sys
import time
from pathlib import Path

from PIL import Image


def main(out: Path) -> None:
    from atelier.ai import phases, source_polish
    from atelier.ai import phase_tools as pt
    from atelier.ai.engine import Painter
    from atelier.person import hand_check
    out.mkdir(parents=True, exist_ok=True)
    hand_check.ensure_models(True)
    raw = Image.open(Path(__file__).resolve().parents[2] / "library" / "handtries" / "before-polish.png").convert("RGB")
    painter = Painter(os.environ["BENCH_MODEL"], steps=int(os.environ["TRY_STEPS"]))
    strength, scale = float(os.environ["TRY_STRENGTH"]), float(os.environ["TRY_SCALE"])
    print("元", [(h["box"], h["bad"]) for h in hand_check.check(raw)["hands"]], flush=True)
    from atelier.ai import engine, upscale
    upscale.fetch()
    t = time.perf_counter()
    upscale.upscale(Image.open(Path(__file__).resolve().parents[2] / "library" / "handtries" / "finished.png").convert("RGB"), 2).save(out / "finished-x2.png")
    print("TRY 仕上がりを 2 倍", round(time.perf_counter() - t, 1), "秒", flush=True)
    shrink = engine.hires_inpaint

    def keep_wide(image, mask, run, scale):
        """元の大きさへ縮める前の、広げて描いた絵も残す"""
        def kept(base, inside):
            big = upscale.upscale(image.convert("RGB"), 2).resize(base.size, Image.LANCZOS)   # ぼけた引き伸ばしの代わり
            big.save(out_dir / f"{name}-start.png")
            out = run(big, inside)
            out.convert("RGB").save(out_dir / f"{name}-wide.png")
            return out
        return shrink(image, mask, kept, scale)
    engine.hires_inpaint, out_dir = keep_wide, out
    for seed in (396,):
        name = f"{strength}-{os.environ['TRY_STEPS']}-{seed}"
        t = time.perf_counter()
        got = painter.redraw(os.environ["BENCH_PROMPT"], seed, raw, Image.new("L", raw.size, 255), strength=strength, clean=True, max_scale=scale)
        got.convert("RGB").save(out / f"{name}.png")
        new = phases.keep_base_color(raw, got.resize(raw.size) if got.size != raw.size else got)
        new.convert("RGB").save(out / f"{name}-color.png")
        take, coarser = source_polish.finer_area(raw, new, pt.parts(raw))
        print("TRY", json.dumps([strength, seed, round(time.perf_counter() - t), round(float(take.mean()), 3), coarser,
                                 [(h["box"], h["bad"]) for h in hand_check.check(new)["hands"]]], ensure_ascii=False, default=float), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
