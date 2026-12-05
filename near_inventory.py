"""捨てるブランチだけの台本。棚卸し（judge_inventory）が、頼みに近いが頼んでいない物（頼んでいない持ち物・服・飾り）を
一部と答える割合を、今の聞き方（1 件ずつ、one）・配列と合わせる聞き方（both）・直す前（thinker_old の配列）で比べる。マージしない。

  python -u near_inventory.py 模型.gguf 出力.json
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atelier.ai import thinker, thinker_old          # noqa: E402
from atelier.ai.engine import Words                 # noqa: E402
from atelier.bench import belong_bench              # noqa: E402

REAL = belong_bench.REAL
NEAR = [
    {"judge": "judge_inventory", "request": REAL, "expect": {
        "skirt": True, "loafers": True, "black hair": True, "hands up": True,
        "umbrella": False, "glasses": False, "headphones": False, "cat ears": False, "gloves": False,
        "sword": False, "hat": False, "necktie": False}},
    {"judge": "judge_inventory", "request": "1girl, solo, kimono, summer festival", "expect": {
        "obi": True, "sandals": True, "lantern": True,
        "baseball cap": False, "backpack": False, "sunglasses": False, "necktie": False, "high heels": False}},
    {"judge": "judge_inventory", "request": "1boy, solo, office, business suit, sitting", "expect": {
        "desk": True, "necktie": True, "chair": True,
        "cowboy hat": False, "scarf": False, "sword": False, "headphones": False, "umbrella": False}},
    {"judge": "judge_inventory", "request": "1girl, solo, forest, walking", "expect": {
        "tree": True, "grass": True,
        "necktie": False, "crown": False, "headphones": False, "school bag": False, "umbrella": False}},
    {"judge": "judge_inventory", "request": "1boy, solo, chef, kitchen, cooking", "expect": {
        "chef hat": True, "apron": True, "frying pan": True,
        "sunglasses": False, "backpack": False, "sword": False, "necklace": False, "baseball cap": False}},
]


def main():
    path, dest = sys.argv[1], sys.argv[2]
    w = Words(Path(path))
    assert w.ready(), path
    res = {}
    base = thinker.JUDGES["judge_inventory"]
    for label in ("one", "both", "old"):
        if label == "old":
            def judge(name, request, items):
                return getattr(thinker_old, name)(request, items, model=w)
        else:
            thinker.JUDGES["judge_inventory"] = base[:3] + (label,)

            def judge(name, request, items):
                return getattr(thinker, name)(request, items, model=w)
        t = time.perf_counter()
        r = belong_bench.measure(w, 2, NEAR, judge=judge)
        print(label, "near", json.dumps(r["summary"]), round(time.perf_counter() - t, 1), flush=True)
        for row in r["rows"]:
            print(label, "row", row["request"][:30], row["item"], row["expect"], row["answers"], flush=True)
        res[label] = r
        Path(dest).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    thinker.JUDGES["judge_inventory"] = base
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
