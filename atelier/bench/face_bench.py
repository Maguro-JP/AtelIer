"""全身の絵の小さい顔と崩れた手を、本物の模型で囲みの中だけ描き直すと、整うかを見る台。

全身の絵では瞳が 18 画素ほどしか無く、模型は瞳の中を描ききれない。アタリで顔を描き直すかどうかと、強さ・言葉を決めるために、
元の絵 1 枚から条件を変えて描き直し、全部の絵と、体の点・手足顔の検品の結果を残す。どれが良いかは絵を見て決める（点では決めない）。
使い方: python -m atelier.bench.face_bench 出力の置き場（Actions の hires-bench で only に face か hand を入れる）"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from atelier.bench.hires_bench import PROMPT, default_model, fetch_checkers, fetch_painter

SIZE = (832, 1216)
# 渡す言葉（頼みの言葉のまま / 直しの言葉 / 両方）と強さ
WAYS = {"face": (("prompt", 0.4), ("prompt", 0.3)),
        "hand": (("fix", 0.6), ("both", 0.6), ("fix", 0.75), ("both", 0.75), ("both", 0.9))}

# 下ろして指の隠れた手に渡す、手の形の言葉。「五本の指」とだけ渡すと、開いた手の指を隠れた所へ描こうとして崩れた
LOWERED = "arm at side, relaxed hand, hand hanging down, curled fingers, thumb, clean hand outline"


def ways(only: str) -> tuple[str, list]:
    """「hand:pose-0.6,both-0.75@2」を (所, [(言葉, 強さ, 広げる倍率)]) にする。「:」が無ければ WAYS の組"""
    part, _, asked = only.partition(":")
    if not asked:
        return part, [(w, s, None) for w, s in WAYS[part]]
    out = []
    for one in asked.split(","):
        way, _, scale = one.partition("@")
        words, _, strength = way.rpartition("-")
        out.append((words, float(strength), float(scale) if scale else None))
    return part, out


def run(out: Path) -> int:
    from atelier.ai import phase_dirt as pd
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

    part, todo = ways(os.environ.get("BENCH_ONLY") or "face")
    start = time.time()
    if os.environ.get("BENCH_PICTURE"):   # 決まった絵から描き直す（同じ崩れを、条件だけ変えて比べる）
        from PIL import Image
        base = Image.open(os.environ["BENCH_PICTURE"]).convert("RGB")
    else:
        base = painter.paint(prompt, seed, size=SIZE).convert("RGB")
    points = look("base", base, time.time() - start)
    if part == "face":
        spots = [(pt.face_box(points), "face")]
    else:   # アタリと同じ、崩れた手の 1 つ目
        from atelier.person import hand_check
        spots = [r for r in hand_check.bad_regions(phases.Checks.hands(base, prompt)) if r[1] == "hand"][:1]
    if not spots or spots[0][0] is None:
        print("描き直す所が見つかりません", flush=True)
        return 1
    mask = phases._mask(base.size, [(tuple(b), k) for b, k in spots])
    mask.save(out / "mask.png")
    usual = painter.upscale
    for words, strength, scale in todo:
        painter.upscale = scale or usual
        start = time.time()
        text = {"prompt": prompt, "fix": phases.FIX_WORDS[part], "both": f"{phases.FIX_WORDS[part]}, {prompt}",
                "pose": LOWERED, "posefull": f"{LOWERED}, {prompt}"}[words]
        drawn = painter.redraw(text, seed + 733, base, mask, strength=strength, clean=True)
        fixed = phases._inside(phases.keep_base_color(base, drawn) if part == "face" else drawn, base, mask)
        look(f"{words}-{strength}" + (f"-x{scale}" if scale else ""), fixed, time.time() - start)
        # アタリの採否と同じ物差し: 孤立した斑点の増えた数と、門が見送る理由
        print("  採否", pd.spots_added(base, fixed), pd.admit(base, fixed)[1], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1])))
