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
    painter = Painter(os.environ["BENCH_MODEL"], steps=15)
    strength, scale = float(os.environ["TRY_STRENGTH"]), float(os.environ["TRY_SCALE"])
    print("元", [(h["box"], h["bad"]) for h in hand_check.check(raw)["hands"]], flush=True)
    for seed in (396, 497):
        t = time.perf_counter()
        got = painter.redraw(os.environ["BENCH_PROMPT"], seed, raw, Image.new("L", raw.size, 255), strength=strength, clean=True, max_scale=scale)
        got.convert("RGB").save(out / f"{strength}-{seed}.png")
        new = phases.keep_base_color(raw, got.resize(raw.size) if got.size != raw.size else got)
        new.convert("RGB").save(out / f"{strength}-{seed}-color.png")
        take, coarser = source_polish.finer_area(raw, new, pt.parts(raw))
        print("TRY", json.dumps([strength, seed, round(time.perf_counter() - t), round(float(take.mean()), 3), coarser,
                                 [(h["box"], h["bad"]) for h in hand_check.check(new)["hands"]]], ensure_ascii=False, default=float), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
