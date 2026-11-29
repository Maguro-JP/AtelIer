"""思考の模型に崩れの囲みの絵を見せる直し（look_mend）を、題材 10 種の本物の絵で、言葉だけの補完と比べる。
題材ごとに 1 枚描き、検品（頼んだ物、題材の検品、人物なら手）で崩れと囲みを見つけ、囲みごとに 2 通りで直す。
- words: 今までの形（thinker.complement の言葉だけの補完）
- look: 思考の模型に囲みの絵を見せ、崩れていないと見たら描き直さず、崩れと見たら絵を見て決めた直しで描き直し、直した囲みをもう一度見せる
直す前と後の崩れの数、思考の模型の判断、直した絵（before / words / look）を、ログ（LOOK の行）と artifact に出す"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from atelier.bench.subject_bench import PROMPTS


def flaws_and_boxes(img, prompt):
    """検品の崩れの数と、囲みの付いた崩れ（(枠, 崩れの言葉)）の並び"""
    from atelier.qc import hand_check, request_check, subject_check
    req = request_check.check(img, prompt, fetch=True)
    flaws = [f"描かれていない: {m}" for m in req.get("missing", [])] if req.get("readable") else []
    boxes = []
    sc = subject_check.phase_flaws(img, prompt, req)
    flaws += list(sc.get("flaws", []))
    boxes += [(list(b), str(t)) for b, t in sc.get("regions", [])]
    if subject_check.kind(prompt) == "person":
        hc = hand_check.check(img, asked=prompt, tags=req.get("read") if req.get("readable") else None)
        flaws += list(hc.get("bad", []))
        boxes += [(list(x["box"]), "; ".join(x.get("bad", []))) for x in hc.get("hands", []) + hc.get("feet", []) if x.get("bad")]
    return flaws, boxes


def vision_from_env():
    """比べる思考の模型（BENCH_VISION_MODEL・BENCH_VISION_MMPROJ の gguf の名前）。無ければ thinker の既定"""
    from atelier.ai import thinker
    from atelier.files.paths import find_gguf
    m, p = os.environ.get("BENCH_VISION_MODEL"), os.environ.get("BENCH_VISION_MMPROJ")
    return thinker.Vision(find_gguf(m) if m else None, find_gguf(p) if p else None)


def judge_samples(out: Path, vision) -> dict:
    """見分けの数: 固定の見本（library/handqc）の判定の付いた手に、2 回の問い（そのままと左右反転）の判断を掛け、見本の判定と合うかを数える"""
    from PIL import Image
    from atelier.ai import look_mend
    from atelier.bench.phase_bench import FIXED_HANDS
    labels = json.loads((FIXED_HANDS / "labels.json").read_text(encoding="utf-8"))["hands"]
    most = int(os.environ.get("BENCH_MOST_SAMPLES", "40"))
    items = [(stem, it) for stem, its in sorted(labels.items()) for it in its if it["judge"] in ("ok", "broken")]
    step = max(1, len(items) // most)
    table = {"broken": {"wrong": 0, "ok": 0, "unknown": 0}, "ok": {"wrong": 0, "ok": 0, "unknown": 0}}
    parts_table = {"broken": {"wrong": 0, "ok": 0, "unknown": 0}, "ok": {"wrong": 0, "ok": 0, "unknown": 0}}   # 部品ごとの検品（手の模型）
    from atelier.bench.phase_bench import iou
    from atelier.qc import hand_check
    checked = {}
    rows = []
    for stem, it in items[::step][:most]:
        f = next((p for p in (FIXED_HANDS / f"{stem}.png", FIXED_HANDS / f"{stem}.jpg") if p.exists()), None)
        if f is None:
            continue
        img = Image.open(f).convert("RGB")
        t = time.perf_counter()
        got = look_mend.judge(vision, img, tuple(it["box"]), "a picture", "hand")
        table[it["judge"]][got["verdict"]] += 1
        # 同じ手を、部品ごとの検品（手の模型）でも見る。枠が重なる手が崩れと言えば wrong、重なる手が無ければ unknown（見つけていない）
        if stem not in checked:
            try:
                checked[stem] = hand_check.check(img)
            except Exception as e:   # noqa: BLE001
                checked[stem] = {"hands": [], "reason": f"{type(e).__name__}"}
        hits = [x for x in checked[stem].get("hands", []) if iou(x["box"], it["box"]) >= 0.5]
        part_verdict = "unknown" if not hits else ("wrong" if any(x.get("bad") for x in hits) else "ok")
        parts_table[it["judge"]][part_verdict] += 1
        row = {"stem": stem, "box": it["box"], "judge": it["judge"], "verdict": got["verdict"], "answers": got["answers"],
               "parts_verdict": part_verdict, "parts_reason": checked[stem].get("reason", ""), "seconds": round(time.perf_counter() - t, 1)}
        rows.append(row)
        print("JUDGE " + json.dumps(row, ensure_ascii=False), flush=True)
    print("JUDGE_TABLE " + json.dumps({"thinker": table, "parts": parts_table}, ensure_ascii=False), flush=True)
    (out / "judge.json").write_text(json.dumps({"table": table, "parts": parts_table, "rows": rows}, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    return table


def run(out: Path):
    from PIL import Image, ImageDraw
    from atelier.ai import look_mend, phases, thinker
    from atelier.ai.engine import Painter
    out.mkdir(parents=True, exist_ok=True)
    model = os.environ.get("BENCH_MODEL", "cagliostrolab/animagine-xl-4.0")
    seed = int(os.environ.get("BENCH_SEED", "7"))
    steps = int(os.environ.get("BENCH_STEPS", "20"))
    w, h = (int(x) for x in os.environ.get("BENCH_SIZE", "640x640").split("x"))
    kinds = [k for k in os.environ.get("BENCH_SUBJECT", ",".join(PROMPTS)).split(",") if k]
    most = int(os.environ.get("BENCH_MOST_BOXES", "2"))
    vision = vision_from_env()
    if os.environ.get("BENCH_MODE") == "judge":
        return judge_samples(out, vision)
    painter = Painter(model, steps=steps)
    print("VISION ready", vision.ready(), flush=True)
    rows = []
    for kind in kinds:
        prompt = PROMPTS[kind][0]
        t = time.perf_counter()
        before = painter.paint(prompt, seed, size=(w, h))
        before.save(out / f"{kind}-before.png")
        flaws0, boxes = flaws_and_boxes(before, prompt)
        # 囲みの無い崩れ（数の違い、描かれていない物、背景の違い）は、思考の模型に場所を決めさせて囲みにする
        boxed = {t for _b, t in boxes}
        placed = []
        for flaw in [f for f in flaws0 if f not in boxed][:most]:
            got = look_mend.place(vision, before, prompt, flaw)
            placed.append({"flaw": flaw, "action": got["action"], "answers": got["answers"], "note": got["note"]})
            boxes += [(list(b), t) for b, t in got["boxes"]]
        row = {"kind": kind, "prompt": prompt, "before": len(flaws0), "before_flaws": flaws0, "boxes": len(boxes),
               "placed": placed, "fixes": []}
        cur_w, cur_l = before, before
        for box, what in boxes[:most]:
            mask = Image.new("L", before.size, 0)
            ImageDraw.Draw(mask).rectangle(box, fill=255)
            if phases._share(mask) > phases.GROW_MOST:
                row["fixes"].append({"box": box, "skipped": "囲みが絵の半分を超える"})
                continue
            hint = thinker.complement(prompt, "仕上げ", what, [what], [], [(box, "region")])
            sent = thinker.merge(prompt, hint.get("words", ""))
            raw = painter.redraw(sent, seed, cur_w, mask, strength=0.45, clean=True)
            cur_w = phases._inside(raw, cur_w, mask)
            seen = look_mend.look(vision, cur_l, mask, prompt, what)
            fix = {"box": box, "what": what, "words_hint": hint.get("words"), "seen": seen}
            sent2 = thinker.merge(prompt, seen.get("words") or hint.get("words", ""))   # 検品の崩れは必ず直す
            raw2 = painter.redraw(sent2, seed, cur_l, mask, strength=seen.get("strength") or 0.45, clean=True)
            cur_l = phases._inside(raw2, cur_l, mask)
            fix["after_seen"] = look_mend.recheck(vision, cur_l, mask, prompt, what)
            row["fixes"].append(fix)
        cur_w.save(out / f"{kind}-words.png")
        cur_l.save(out / f"{kind}-look.png")
        row["words"] = len(flaws_and_boxes(cur_w, prompt)[0])
        row["look"] = len(flaws_and_boxes(cur_l, prompt)[0])
        row["seconds"] = round(time.perf_counter() - t, 1)
        rows.append(row)
        print("LOOK " + json.dumps(row, ensure_ascii=False, default=str), flush=True)
        (out / "bench.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return rows


if __name__ == "__main__":
    run(Path(sys.argv[1] if len(sys.argv) > 1 else "look-out"))
