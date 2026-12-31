"""下げた手の描き直しを、土台・強さ・広げ方を替えて描き、採否に使う数字と一緒に全部残す（確かめ用。main には入れない）。"""
import json
import os
import sys
import time
from pathlib import Path

from PIL import Image

BOXES = {"01": (110, 567, 264, 721), "02": (107, 569, 267, 730)}


def main(out: Path) -> None:
    from atelier.ai import phases, upscale
    from atelier.ai.engine import Painter
    from atelier.person import hand_check
    out.mkdir(parents=True, exist_ok=True)
    hand_check.ensure_models(True)
    src = os.environ["TRY_SOURCE"]
    raw = Image.open(Path(__file__).resolve().parents[2] / "library" / "handtries" / f"source-{src}.png").convert("RGB")
    box = BOXES[src]
    strength, scale, sharp = float(os.environ["TRY_STRENGTH"]), float(os.environ["TRY_SCALE"]), os.environ["TRY_SHARP"] == "1"
    if sharp:
        upscale.fetch()
    painter = Painter(os.environ["BENCH_MODEL"], steps=int(os.environ["TRY_STEPS"]))
    print("元", [(h["box"], h["bad"]) for h in hand_check.check(raw)["hands"]], flush=True)
    for seed in (884, 1761, 2638):
        t = time.perf_counter()
        got = painter.redraw(phases.FIX_WORDS["hand"], seed, raw, phases._mask(raw.size, [(box, "hand")]), strength=strength,
                             clean=True, max_scale=scale, sharp=sharp).convert("RGB")
        got.save(out / f"{seed}.png")
        try:
            gain = phases.Checks.hand_change(raw, got, [box])
        except Exception as e:  # 数字が出なくても絵は残す
            gain = repr(e)
        print("TRY", json.dumps([src, strength, scale, sharp, seed, round(time.perf_counter() - t), gain,
                                 [(h["box"], h["bad"]) for h in hand_check.check(got)["hands"]]], ensure_ascii=False, default=float), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
