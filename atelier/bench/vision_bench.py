"""画像を読む形（thinker.inspect）が、手に限らず色々な題材の崩れを、誤魔化さずに言えるかの確かめ。Actions の vlm-check で動かす。

題材 10 種（人物、動物、乗り物、建物、風景、室内、物、文字、模様、背景だけ）を描く模型で 1 枚ずつ描き、
決まった崩れ（ずれ、重複、溶け、裏返し、色の入れ替え）を 1 か所に入れる。崩した絵と崩す前の絵の同じ囲みを
thinker.inspect に読ませ、崩した方を wrong と言えたか、崩していない方を wrong と言わなかったか、unknown で逃げたかを数える。
答え（見えた事実と理由）は vision.json と VISION の行に残す（何がおかしいと言えたかを人が読む）。

  python -m atelier.bench.vision_bench 出力の置き場
  環境変数: BENCH_MODEL、BENCH_SEED、BENCH_STEPS、BENCH_SIZE、ATELIER_MTMD（llama-mtmd-cli の道）
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

SUBJECTS = [
    ("人物", "1girl, solo, standing, full body, simple background", "duplicate"),
    ("動物", "cat, sitting, no humans, simple background", "shift"),
    ("乗り物", "car, side view, no humans, street", "melt"),
    ("建物", "house, building, no humans, scenery", "flip"),
    ("風景", "mountain, lake, sky, scenery, no humans", "shift"),
    ("室内", "room, indoors, table, chair, window, no humans", "duplicate"),
    ("物", "teapot, cup, table, still life, no humans", "melt"),
    ("文字", "sign, text, shop sign, no humans", "flip"),
    ("模様", "checkered pattern, tiles, no humans", "shift"),
    ("背景だけ", "sky, clouds, scenery, no humans", "colors"),
]


def defect(img, kind: str):
    """絵の真ん中寄りの囲みに、決まった崩れを 1 つ入れる。(崩した絵, 囲み)"""
    from PIL import Image, ImageFilter, ImageOps
    w, h = img.size
    box = (int(w * 0.3), int(h * 0.3), int(w * 0.7), int(h * 0.7))
    out = img.copy()
    x0, y0, x1, y1 = box
    part = img.crop(box)
    if kind == "shift":   # 上半分と下半分を横にずらす（継ぎ目で形が食い違う）
        top = part.crop((0, 0, part.width, part.height // 2))
        out.paste(top, (x0 + part.width // 6, y0))
    elif kind == "duplicate":   # 隣の物をもう 1 つ重ねる（数が増える）
        small = img.crop((int(w * 0.45), int(h * 0.2), int(w * 0.65), int(h * 0.45)))
        out.paste(small, (x0, y0 + part.height // 3))
    elif kind == "melt":   # 囲みの中を溶かす（形が無くなる）
        out.paste(part.filter(ImageFilter.GaussianBlur(14)), box)
    elif kind == "flip":   # 上下を裏返す（向きが食い違う。文字なら読めない向き）
        out.paste(ImageOps.flip(part), box)
    elif kind == "colors":   # 色の並びを入れ替える（空の色が食い違う）
        r, g, b = part.split()
        out.paste(Image.merge("RGB", (b, r, g)), box)
    return out, box


def run(out: Path):
    from atelier.ai import thinker
    from atelier.ai.engine import Painter
    out.mkdir(parents=True, exist_ok=True)
    model = os.environ.get("BENCH_MODEL", "cagliostrolab/animagine-xl-4.0")
    seed = int(os.environ.get("BENCH_SEED", "7"))
    steps = int(os.environ.get("BENCH_STEPS", "12"))
    w, h = (int(x) for x in os.environ.get("BENCH_SIZE", "640x640").split("x"))
    vision = thinker.Vision()
    if not vision.ready():
        raise SystemExit(f"画像を読む模型が揃いません: {vision.model} {vision.mmproj} {vision.cli}")
    # 先に 10 枚を描き終えて描く模型を捨ててから読ませる。描く模型が CPU とメモリを取ったまま読ませると、
    # 1 回の読みが 300 秒を超えて 20 回とも時間切れになった（vlm-check 46251454125）
    painter = Painter(model, steps=steps)
    drawn = [(n, name, prompt, kind, painter.paint(prompt, seed, size=(w, h)).convert("RGB"))
             for n, (name, prompt, kind) in enumerate(SUBJECTS, 1)]
    del painter
    import gc
    gc.collect()
    rows = []
    for n, name, prompt, kind, img in drawn:
        t = time.perf_counter()
        bad, box = defect(img, kind)
        img.save(out / f"{n:02d}-clean.png")
        bad.save(out / f"{n:02d}-broken.png")
        kp = out / "knowledge.json"   # 調べて覚えた事は台の中にだけ置く
        item = f"the {name} area (look for anything wrong)"
        subject = prompt.split(",")[0]
        broken = thinker.consult(vision, bad, box, prompt, item, subject, model=None, path=kp)
        clean = thinker.consult(vision, img, box, prompt, item, subject, model=None, path=kp)
        for got, truth in ((broken, True), (clean, False)):   # 見分けの数（崩したかどうかと、思考の模型の判断の一致）
            thinker.record_match(name, (got.get("answer") or {}).get("verdict", "unknown") if got.get("use") else "unknown", truth, kp)
        row = {"n": n, "subject": name, "defect": kind, "prompt": prompt, "box": box, "broken": broken, "clean": clean,
               "seconds": round(time.perf_counter() - t, 1)}
        rows.append(row)
        print("VISION " + json.dumps(row, ensure_ascii=False), flush=True)
        (out / "vision.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    def verdict(r, k):
        a = r[k]["answer"]
        return a["verdict"] if a else "none"
    said = sum(1 for r in rows if verdict(r, "broken") == "wrong" and r["broken"]["use"])
    dodged = sum(1 for r in rows if verdict(r, "broken") in ("unknown", "none"))
    false = sum(1 for r in rows if verdict(r, "clean") == "wrong" and r["clean"]["use"])
    for name, _p, _k in SUBJECTS:
        m = thinker.remembered(name, out / "knowledge.json").get("matches") or {}
        print(f"MATCH {name} {m.get('same', 0)}/{m.get('n', 0)}", flush=True)
    print(f"SUMMARY 崩れを wrong と言えた {said}/{len(rows)}、判らない・答え無し {dodged}/{len(rows)}、"
          f"崩していない絵を wrong とした {false}/{len(rows)}", flush=True)
    return rows


if __name__ == "__main__":
    run(Path(sys.argv[1] if len(sys.argv) > 1 else "vision-out"))
