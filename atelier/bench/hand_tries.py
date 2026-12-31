"""下げた手だけを、強さ・種・広げる倍率を替えて描き直し、検品の答えと一緒に残す（検品が捨てた絵を、目で見るため）。"""
import json
import os
import sys
import time
from pathlib import Path

from PIL import Image

BOX = (110, 567, 264, 721)   # library/handtries/lowered-hand.jpg の下げた手


def main(out: Path) -> None:
    from atelier.ai import phases
    from atelier.ai.engine import Painter
    from atelier.person import hand_check
    out.mkdir(parents=True, exist_ok=True)
    hand_check.ensure_models(True)
    raw = Image.open(Path(__file__).resolve().parents[2] / "library" / "handtries" / "lowered-hand.jpg").convert("RGB")
    painter = Painter(os.environ["BENCH_MODEL"], steps=15)
    strength, scale = float(os.environ["TRY_STRENGTH"]), float(os.environ["TRY_SCALE"])
    spots = [(BOX, "hand")]
    words = phases.fix_words(spots)
    print("元", [(h["box"], h["bad"]) for h in hand_check.check(raw)["hands"]], flush=True)
    for seed in (740, 1473, 2206):
        t = time.perf_counter()
        got = painter.redraw(words, seed, raw, phases._mask(raw.size, spots), strength=strength, clean=True, max_scale=scale)
        got.convert("RGB").save(out / f"{strength}-x{scale}-{seed}.jpg", quality=95)
        hands = [(h["box"], h["bad"]) for h in hand_check.check(got)["hands"]]
        gain = phases.Checks.hand_change(raw, got, [BOX])
        print("TRY", json.dumps([strength, scale, seed, round(time.perf_counter() - t), hands, gain], ensure_ascii=False, default=float), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
