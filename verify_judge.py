"""捨てるブランチだけの台本。直す前（thinker_old）と後（thinker）を、同じ模型・同じ機械で測り比べる。
担当の台（belong_bench.CASES）に無い頼みと候補を使う。マージしない。

  python -u verify_judge.py 模型.gguf 出力.json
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

NEW_CASES = [
    {"judge": "judge_belong", "request": "1girl, solo, maid, standing", "expect": {
        "apron": True, "maid headdress": True, "guitar": False, "dog": False}},
    {"judge": "judge_belong", "request": "1boy, solo, chef, kitchen, cooking", "expect": {
        "chef hat": True, "apron": True, "frying pan": True, "violin": False, "horse": False}},
    {"judge": "judge_belong", "request": "1girl, solo, witch, flying, riding broom", "expect": {
        "witch hat": True, "broom": True, "car": False, "microphone": False}},
    {"judge": "judge_belong", "request": "1girl, solo, kimono, summer festival", "expect": {
        "obi": True, "sandals": True, "laptop": False, "space helmet": False}},
    {"judge": "judge_belong", "request": "1girl, solo, nurse, hospital", "expect": {
        "nurse cap": True, "baseball bat": False, "crown": False}},
    {"judge": "judge_inventory", "request": "1girl, solo, forest, walking", "expect": {
        "tree": True, "grass": True, "brown hair": True, "sofa": False, "television": False, "shark": False}},
    {"judge": "judge_inventory", "request": "1boy, solo, office, business suit, sitting", "expect": {
        "desk": True, "computer": True, "necktie": True, "fishing rod": False, "pig": False, "sand": False}},
    {"judge": "judge_inventory", "request": "1girl, solo, snowing, winter coat, outdoors", "expect": {
        "snow": True, "black hair": True, "surfboard": False, "sunflower": False, "swimsuit": False}},
    {"judge": "judge_multiplicity", "request": "1girl, solo, juggling balls", "expect": {
        "multiple balls": True, "multiple hats": False}},
    {"judge": "judge_multiplicity", "request": "2girls, holding hands, park", "expect": {
        "multiple girls": True, "multiple dogs": False}},
    {"judge": "judge_things", "request": "1girl, solo, floating island, sense of wonder", "expect": {
        "floating island": True, "sense of wonder": False}},
    {"judge": "judge_things", "request": "1boy, solo, glowing rune sword, epic mood", "expect": {
        "glowing rune sword": True, "epic mood": False}},
]

# 本物の回の頼みで、問いの 5 つの物を両方の判断で聞く（並びを変えた組も）
REAL_CASES = [
    {"judge": "judge_belong", "request": REAL, "expect": {
        "skirt": True, "pleated skirt": True, "jacket": True, "loafers": True, "hands up": True}},
    {"judge": "judge_inventory", "request": REAL, "expect": {
        "skirt": True, "pleated skirt": True, "jacket": True, "loafers": True, "hands up": True}},
    {"judge": "judge_belong", "request": REAL, "expect": {
        "hands up": True, "loafers": True, "jacket": True, "pleated skirt": True, "skirt": True}},
]

# 覚えを使わずに、同じ物を別の組・別の並びで聞く（覚えがあると最初の組の答えが回の終わりまで残るので、組で変わるかを見る）
SETS = [
    ["skirt"], ["pleated skirt"], ["jacket"],
    ["skirt", "jacket"], ["jacket", "skirt"],
    ["grey skirt", "blue skirt", "skirt"],
    ["pleated skirt", "jacket", "black jacket", "skirt", "umbrella"],
    ["umbrella", "skirt", "sword", "pleated skirt", "school bag", "jacket"],
    ["skirt", "pleated skirt", "jacket", "blue skirt", "black jacket", "grey skirt"],
]


def old_judge(model):
    def judge(name, request, items):
        return getattr(thinker_old, name)(request, items, model=model)
    return judge


def new_judge(model):
    def judge(name, request, items):
        return getattr(thinker, name)(request, items, model=model)
    return judge


def sets_check(model, judge, label):
    out = []
    for items in SETS:
        thinker.forget()
        got = judge("judge_belong", REAL, items)
        out.append({"items": items, "got": None if got is None else sorted(got)})
        print(label, "set", json.dumps(out[-1]), flush=True)
    return out


def main():
    path, dest = sys.argv[1], sys.argv[2]
    w = Words(Path(path))
    assert w.ready(), path
    res = {}
    for label, judge, reps in (("new", new_judge(w), 2), ("old", old_judge(w), 3)):
        t = time.perf_counter()
        r = {"cases": belong_bench.measure(w, reps, belong_bench.CASES, judge=judge),
             "new_cases": belong_bench.measure(w, reps, NEW_CASES, judge=judge),
             "real_cases": belong_bench.measure(w, reps, REAL_CASES, judge=judge)}
        print(label, "cases", json.dumps(r["cases"]["summary"]), flush=True)
        print(label, "new_cases", json.dumps(r["new_cases"]["summary"]), flush=True)
        print(label, "real_cases", json.dumps(r["real_cases"]["summary"]), flush=True)
        for row in r["real_cases"]["rows"] + r["new_cases"]["rows"]:
            print(label, "row", row["judge"], row["request"][:30], row["item"], row["expect"], row["answers"], flush=True)
        r["sets"] = sets_check(w, judge, label)
        rp = belong_bench.replay(w, judge=judge)
        r["replay"] = rp
        print(label, "replay", json.dumps({k: rp[k] for k in ("asked", "model_calls", "seconds", "items",
                                                             "items_flipped")}), flush=True)
        print(label, "replay_answers", json.dumps(rp["answers"]), flush=True)
        r["seconds"] = round(time.perf_counter() - t, 1)
        res[label] = r
        Path(dest).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
