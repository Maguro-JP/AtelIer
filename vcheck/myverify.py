"""別の目の確かめ: 直す前（71f2d35）と後（df26064）の thinker.judge_* を、本物の言葉の模型で測る。
使い方: python -I myverify.py <コードの置き場> <模型> <出力.json> <繰り返し> [--replay]
"""
import json
import sys
import time

code, model_path, out, reps = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
do_replay = "--replay" in sys.argv
sys.path.insert(0, code)
from pathlib import Path  # noqa: E402

from atelier.ai import thinker  # noqa: E402
from atelier.ai.engine import Words  # noqa: E402

REAL = "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer"

# 担当の台（belong_bench.CASES）、前の確かめ（verify_judge.py）、near_inventory.py のどれにも無い頼み
MINE = [
    ("judge_belong", "1girl, solo, cheerleader, jumping",
     {"crop top": True, "miniskirt": True, "guitar": False, "umbrella": False, "eyepatch": False}),
    ("judge_belong", "1boy, solo, samurai, standing, cherry blossoms",
     {"hakama": True, "katana": True, "smartphone": False, "skateboard": False, "headphones": False}),
    ("judge_belong", "1girl, solo, police uniform, saluting",
     {"police hat": True, "necktie": True, "badge": True, "wings": False, "fishing rod": False, "cat ears": False}),
    ("judge_belong", "1boy, solo, astronaut, outer space",
     {"space helmet": True, "spacesuit": True, "surfboard": False, "rose": False, "baseball bat": False}),
    ("judge_belong", "1girl, solo, wedding dress, church",
     {"veil": True, "white gloves": True, "sword": False, "backpack": False, "sunglasses": False}),
    ("judge_belong", "1boy, solo, firefighter, rescue",
     {"fire helmet": True, "fire hose": True, "guitar": False, "crown": False, "teddy bear": False}),
    ("judge_belong", "1girl, solo, sailor uniform, standing",
     {"sailor collar": True, "neckerchief": True, "pleated skirt": True, "sword": False, "gas mask": False,
      "frying pan": False}),
    ("judge_belong", "1boy, solo, gym uniform, running",
     {"sneakers": True, "shorts": True, "umbrella": False, "book": False, "crown": False}),
    ("judge_inventory", "1girl, solo, library, reading book",
     {"bookshelf": True, "book": True, "long hair": True, "table": True, "surfboard": False, "snowman": False,
      "horse": False, "palm tree": False}),
    ("judge_inventory", "1boy, solo, mountain, hiking, backpack",
     {"trees": True, "sky": True, "hiking boots": True, "short hair": True, "piano": False, "desk": False,
      "swimming pool": False, "candle": False}),
    ("judge_inventory", "1girl, solo, cafe, drinking coffee",
     {"coffee cup": True, "table": True, "chair": True, "brown hair": True, "sword": False, "snow": False,
      "tent": False, "cow": False}),
    ("judge_inventory", "1girl, solo, waving, school uniform, train station",
     {"raised hand": True, "smile": True, "train": True, "bench": True, "ocean": False, "katana": False,
      "christmas tree": False}),
    ("judge_multiplicity", "1girl, solo, dual pistols, action pose",
     {"multiple guns": True, "multiple hats": False}),
    ("judge_multiplicity", "1girl, solo, flower field, sunny",
     {"multiple flowers": True, "multiple swords": False}),
    ("judge_things", "1girl, solo, steampunk airship, nostalgic mood",
     {"steampunk airship": True, "nostalgic mood": False}),
    ("judge_things", "1boy, solo, flaming phoenix, heroic atmosphere",
     {"flaming phoenix": True, "heroic atmosphere": False}),
]

# 近い物: 頼みと一緒に描かれがちだが頼んでいない物（持ち物・飾り・別の服）。一部の物と混ぜて聞く
NEAR = [
    ("judge_inventory", REAL,
     {"loafers": True, "black hair": True, "school bag": False, "glasses": False, "hat": False, "headphones": False,
      "earrings": False, "holding phone": False}),
    ("judge_belong", REAL,
     {"skirt": True, "jacket": True, "school bag": False, "necktie": True, "hat": False, "backpack": False}),
    ("judge_inventory", "1girl, solo, cafe, drinking coffee",
     {"coffee cup": True, "table": True, "laptop": False, "cake": False, "glasses": False, "scarf": False}),
    ("judge_inventory", "1boy, solo, beach, swimsuit, standing",
     {"ocean": True, "sand": True, "sunglasses": False, "beach ball": False, "surfboard": False, "hat": False}),
    ("judge_belong", "1girl, solo, police uniform, saluting",
     {"police hat": True, "necktie": True, "handgun": False, "sunglasses": False, "whistle": False}),
    ("judge_inventory", "1girl, solo, library, reading book",
     {"bookshelf": True, "book": True, "glasses": False, "cup": False, "cat": False, "headphones": False}),
]
if "--near" in sys.argv:
    MINE = NEAR

# 本物の回の組（belong_bench.REPLAY から、判断ごとに代表の組）
REAL_GROUPS = [
    ("judge_belong", ["skirt", "pleated skirt", "jacket"]),
    ("judge_belong", ["skirt", "jacket", "pleated skirt", "blue skirt", "black jacket", "grey skirt"]),
    ("judge_belong", ["skirt", "jacket", "pleated skirt", "black jacket", "blue skirt"]),
    ("judge_inventory", ["shoes", "hands up", "blazer", "loafers", "long sleeves", "enpera", "short hair", "w arms", "blush"]),
    ("judge_inventory", ["loafers", "black hair", "shoes", "brown eyes", "socks", "white socks", "smile", "blazer", "hands up"]),
    ("judge_inventory", ["shoes", "blazer", "loafers", "hands up", "long sleeves", "smile", "closed mouth", "short hair"]),
]

w = Words(Path(model_path))
calls = {"n": 0, "s": 0.0}
for name in ("ask", "decide"):
    fn = getattr(w, name, None)
    if callable(fn):
        def wrap(fn=fn):
            def call(*a, **k):
                calls["n"] += 1
                t = time.perf_counter()
                try:
                    return fn(*a, **k)
                finally:
                    calls["s"] += time.perf_counter() - t
            return call
        setattr(w, name, wrap())

forget = getattr(thinker, "forget", lambda: None)
w.ask("Reply ok.", "ok", max_tokens=2)   # 読み込みを測りから外す
calls["n"] = 0
calls["s"] = 0.0


def run(name, req, items):
    forget()
    try:
        got = getattr(thinker, name)(req, items, model=w)
    except Exception as e:  # noqa: BLE001
        print("ERR", e, flush=True)
        got = None
    return None if got is None else sorted(set(got) & set(items)), list(getattr(got, "undecided", ()) or ())


res = {"code": code, "reps": reps, "mine": [], "mine_rev": [], "real": []}
t0 = time.perf_counter()
for name, req, exp in MINE:
    items = list(exp)
    for key, order in (("mine", items), ("mine_rev", items[::-1])):
        if key == "mine_rev" and name not in ("judge_belong",):
            continue
        ans = []
        for _ in range(reps):
            c0 = calls["n"]
            got, und = run(name, req, order)
            ans.append({"got": got, "undecided": und, "calls": calls["n"] - c0})
        res[key].append({"judge": name, "request": req, "expect": exp, "answers": ans})
        print(key, name, req[:40], [a["got"] for a in ans], flush=True)
for name, items in REAL_GROUPS:
    ans = []
    for _ in range(reps):
        c0 = calls["n"]
        got, und = run(name, REAL, items)
        ans.append({"got": got, "undecided": und, "calls": calls["n"] - c0})
    res["real"].append({"judge": name, "items": items, "answers": ans})
    print("real", name, items, [a["got"] for a in ans], flush=True)
res["measure_calls"] = calls["n"]
res["measure_model_seconds"] = round(calls["s"], 1)
res["measure_wall"] = round(time.perf_counter() - t0, 1)

if do_replay:
    import importlib.util
    spec = importlib.util.spec_from_file_location("bb", __import__("os").environ.get("BB") or (sys.argv[0].rsplit("/", 1)[0] + "/new/atelier/bench/belong_bench.py"))
    bb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bb)
    plan = bb.REPLAY
    calls["n"] = 0
    calls["s"] = 0.0
    forget()
    t = time.perf_counter()
    seen = {}
    run_ctx = getattr(thinker, "one_run", None)
    ctx = run_ctx() if run_ctx else None
    if ctx:
        ctx.__enter__()
    try:
        asked = 0
        for name, items, times in plan:
            for _ in range(times):
                asked += 1
                got = getattr(thinker, name)(REAL, items, model=w)
                for i in items:
                    seen.setdefault(f"{name}:{i}", []).append(None if got is None else (i in got))
    finally:
        if ctx:
            ctx.__exit__(None, None, None)
    res["replay"] = {"asked": asked, "model_calls": calls["n"], "model_seconds": round(calls["s"], 1),
                     "wall": round(time.perf_counter() - t, 1),
                     "answers": {k: [v.count(True), v.count(False), v.count(None)] for k, v in sorted(seen.items())}}
    print("replay", json.dumps({k: v for k, v in res["replay"].items() if k != "answers"}), flush=True)

Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print("done", res["measure_calls"], res["measure_model_seconds"], res["measure_wall"], flush=True)
