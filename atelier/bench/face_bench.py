"""全身の絵の小さい顔を、本物の模型で囲みの中だけ描き直すと、目が整うかを見る台。

全身の絵では瞳が 18 画素ほどしか無く、模型は瞳の中を描ききれない。アタリで顔を描き直すかどうかと、強さ・言葉を決めるために、
元の絵 1 枚から条件を変えて描き直し、全部の絵と、体の点・手足顔の検品の結果を残す。どれが良いかは絵を見て決める（点では決めない）。
使い方: python -m atelier.bench.face_bench 出力の置き場（Actions の hires-bench で only に face を入れる）"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from atelier.bench.hires_bench import PROMPT, default_model, fetch_checkers, fetch_painter

SIZE = (832, 1216)
WAYS = (("prompt", 0.4), ("prompt", 0.5), ("fix", 0.4))   # 渡す言葉（頼みの言葉のまま / 直しの言葉）と強さ


def run(out: Path) -> int:
    from atelier.ai import phase_tools as pt
    from atelier.ai import phases
    from atelier.ai.engine import Painter
    out.mkdir(parents=True, exist_ok=True)
    model, seed = os.environ.get("BENCH_MODEL") or default_model(), int(os.environ.get("BENCH_SEED") or 7)
    prompt = os.environ.get("BENCH_PROMPT") or PROMPT
    fetch_painter(model)
    fetch_checkers()
    painter, rows = Painter(model), []

    def look(name, image, seconds):
        image.save(out / f"{name}.png")
        points = phases.Checks.points(image)["points"]
        rows.append({"name": name, "seconds": round(seconds), "points": {k: [round(float(v), 1) for v in p[:2]] for k, p in points.items()},
                     "hands": phases.Checks.hands(image, prompt).get("bad")})
        (out / "face.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(name, rows[-1], flush=True)
        return points

    start = time.time()
    base = painter.paint(prompt, seed, size=SIZE).convert("RGB")
    box = pt.face_box(look("base", base, time.time() - start))
    if box is None:
        print("顔の点が読めないので、描き直しません", flush=True)
        return 1
    mask = phases._mask(base.size, [(box, "face")])
    mask.save(out / "mask.png")
    for words, strength in WAYS:
        start = time.time()
        text = prompt if words == "prompt" else phases.FIX_WORDS["face"]
        fixed = phases._inside(painter.redraw(text, seed + 733, base, mask, strength=strength, clean=True), base, mask)
        look(f"{words}-{strength}", fixed, time.time() - start)
    return 0


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1])))
