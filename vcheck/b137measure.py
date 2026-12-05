"""B-137 の測り（捨てるブランチだけで使う。マージしない）。
main・前の直し・今の形（enum / enum_list）の judge_belong・judge_inventory などを、本物の言葉の模型で同じ見本に聞く。
使い方: python -I -u b137measure.py <コードの置き場> <模型> <出力.json> <繰り返し> <聞き方: asis|enum|enum_list>
"""
import json
import random
import sys
import time
from pathlib import Path

code, model_path, out, reps, how = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]
sys.path.insert(0, code)
from atelier.ai import thinker  # noqa: E402
from atelier.ai.engine import Words  # noqa: E402

REAL = "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer"
way = sys.argv[6] if len(sys.argv) > 6 else ""
repeat = float(sys.argv[7]) if len(sys.argv) > 7 else None
if way:
    thinker.LISTING_WAY = way
if len(sys.argv) > 8 and sys.argv[8] != "":
    thinker.LISTING_CONTEXT = sys.argv[8] == "1"
if repeat is not None:
    import atelier.ai.engine as _engine
    _engine.LISTING_REPEAT = repeat
if how in ("enum", "enum_list"):
    for n in ("judge_belong", "judge_inventory"):
        thinker.JUDGES[n] = thinker.JUDGES[n][:2] + (how,)

G = []   # (組の名前, 判断, 頼み, 期待)
CASES = [   # atelier/bench/belong_bench.py の CASES（df26064 と同じ）
    ("judge_belong", REAL, {"skirt": True, "pleated skirt": True, "jacket": True}),
    ("judge_belong", REAL, {"skirt": True, "jacket": True, "pleated skirt": True, "blue skirt": True, "black jacket": True,
                            "grey skirt": True}),
    ("judge_inventory", REAL, {"loafers": True, "black hair": True, "shoes": True, "socks": True, "brown eyes": True,
                               "white socks": True, "blazer": True, "hands up": True, "smile": True}),
    ("judge_inventory", REAL, {"shoes": True, "blazer": True, "loafers": True, "hands up": True, "long sleeves": True,
                               "short hair": True, "closed mouth": True}),
    ("judge_belong", REAL, {"skirt": True, "umbrella": False, "jacket": True, "sword": False, "school bag": False}),
    ("judge_inventory", REAL, {"shoes": True, "cat": False, "black hair": True, "1boy": False, "palm tree": False,
                               "hands up": True, "bicycle": False, "desk": False}),
    ("judge_inventory", "1girl, solo, sitting, classroom, school uniform",
     {"desk": True, "chair": True, "chalkboard": True, "window": True, "dog": False, "surfboard": False, "horse": False}),
    ("judge_inventory", "1boy, solo, beach, swimsuit, standing",
     {"ocean": True, "sand": True, "sky": True, "katana": False, "school bag": False, "snow": False, "cat": False}),
    ("judge_belong", "1girl, solo, knight, armor, holding sword",
     {"gauntlets": True, "breastplate": True, "sheath": True, "smartphone": False, "teddy bear": False}),
    ("judge_multiplicity", "1boy, solo, dual wielding, katana, fighting stance",
     {"multiple swords": True, "multiple cups": False}),
    ("judge_multiplicity", "1girl, solo, holding cup, cafe", {"multiple cups": False, "multiple swords": False}),
    ("judge_multiplicity", "1girl, solo, library, bookshelf, reading", {"multiple books": True, "multiple weapons": False}),
    ("judge_things", "1girl, solo, crystal lantern, mechanical owl, melancholic atmosphere",
     {"crystal lantern": True, "mechanical owl": True, "melancholic atmosphere": False}),
    ("judge_things", "scenery, no humans, sky whale, dreamy feeling", {"sky whale": True, "dreamy feeling": False}),
]
MINE = [   # 別の目の確かめの見本（judge-verify/myverify.py の MINE）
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
    ("judge_multiplicity", "1girl, solo, dual pistols, action pose", {"multiple guns": True, "multiple hats": False}),
    ("judge_multiplicity", "1girl, solo, flower field, sunny", {"multiple flowers": True, "multiple swords": False}),
    ("judge_things", "1girl, solo, steampunk airship, nostalgic mood", {"steampunk airship": True, "nostalgic mood": False}),
    ("judge_things", "1boy, solo, flaming phoenix, heroic atmosphere",
     {"flaming phoenix": True, "heroic atmosphere": False}),
]
NEAR = [   # 近い物（judge-verify/myverify.py の NEAR）
    ("judge_inventory", REAL, {"loafers": True, "black hair": True, "school bag": False, "glasses": False, "hat": False,
                               "headphones": False, "earrings": False, "holding phone": False}),
    ("judge_belong", REAL, {"skirt": True, "jacket": True, "school bag": False, "necktie": True, "hat": False,
                            "backpack": False}),
    ("judge_inventory", "1girl, solo, cafe, drinking coffee",
     {"coffee cup": True, "table": True, "laptop": False, "cake": False, "glasses": False, "scarf": False}),
    ("judge_inventory", "1boy, solo, beach, swimsuit, standing",
     {"ocean": True, "sand": True, "sunglasses": False, "beach ball": False, "surfboard": False, "hat": False}),
    ("judge_belong", "1girl, solo, police uniform, saluting",
     {"police hat": True, "necktie": True, "handgun": False, "sunglasses": False, "whistle": False}),
    ("judge_inventory", "1girl, solo, library, reading book",
     {"bookshelf": True, "book": True, "glasses": False, "cup": False, "cat": False, "headphones": False}),
]
NEAR_INV = [   # 前の担当の near_inventory の見本
    ("judge_inventory", REAL, {"skirt": True, "loafers": True, "black hair": True, "hands up": True, "umbrella": False,
                               "glasses": False, "headphones": False, "cat ears": False, "gloves": False, "sword": False,
                               "hat": False, "necktie": False}),
    ("judge_inventory", "1girl, solo, kimono, summer festival",
     {"obi": True, "sandals": True, "lantern": True, "baseball cap": False, "backpack": False, "sunglasses": False,
      "necktie": False, "high heels": False}),
    ("judge_inventory", "1boy, solo, office, business suit, sitting",
     {"desk": True, "necktie": True, "chair": True, "cowboy hat": False, "scarf": False, "sword": False,
      "headphones": False, "umbrella": False}),
    ("judge_inventory", "1girl, solo, forest, walking",
     {"tree": True, "grass": True, "necktie": False, "crown": False, "headphones": False, "school bag": False,
      "umbrella": False}),
    ("judge_inventory", "1boy, solo, chef, kitchen, cooking",
     {"chef hat": True, "apron": True, "frying pan": True, "sunglasses": False, "backpack": False, "sword": False,
      "necklace": False, "baseball cap": False}),
]
for tag, rows in (("cases", CASES), ("mine", MINE), ("near", NEAR), ("near_inv", NEAR_INV)):
    for k, (j, r, e) in enumerate(rows):
        G.append((f"{tag}{k}", j, r, e))

# 本物の回の組（候補の組と並びを変える）
REAL_GROUPS = [
    ("judge_belong", ["skirt", "pleated skirt", "jacket"]),
    ("judge_belong", ["skirt", "jacket", "pleated skirt", "blue skirt", "black jacket", "grey skirt"]),
    ("judge_belong", ["skirt", "jacket", "pleated skirt", "black jacket", "blue skirt"]),
    ("judge_belong", ["blazer", "loafers", "shoes", "socks", "white socks", "skirt", "jacket"]),
    ("judge_inventory", ["shoes", "hands up", "blazer", "loafers", "long sleeves", "enpera", "short hair", "w arms", "blush"]),
    ("judge_inventory", ["loafers", "black hair", "shoes", "brown eyes", "socks", "white socks", "smile", "blazer", "hands up"]),
    ("judge_inventory", ["shoes", "blazer", "loafers", "hands up", "long sleeves", "smile", "closed mouth", "short hair"]),
    ("judge_inventory", ["skirt", "jacket", "pleated skirt", "blue skirt", "black jacket", "grey skirt", "socks"]),
]
MUST = ["skirt", "jacket", "pleated skirt", "blue skirt", "black jacket", "grey skirt", "blazer", "loafers", "shoes",
        "socks", "white socks"]
BODY = ["black hair", "short hair", "brown eyes", "smile", "closed mouth", "hands up", "long sleeves"]

w = Words(Path(model_path))
calls = {"n": 0, "s": 0.0, "listings": []}
for name in ("ask", "decide", "listing"):
    fn = getattr(w, name, None)
    if callable(fn):
        def wrap(fn=fn):
            def call(system, text, *a, **k):
                calls["n"] += 1
                t = time.perf_counter()
                try:
                    r = fn(system, text, *a, **k)
                except Exception as e:
                    r = f"<error {type(e).__name__}>"
                    raise
                finally:
                    calls["s"] += time.perf_counter() - t
                try:
                    q = json.loads(text)
                except Exception:   # noqa: BLE001  文で書かせる問いは JSON ではない
                    q = {"request": text, "part": None}
                if isinstance(q, dict) and "items" not in q and "request" in q:
                    calls["listings"].append({"request": q["request"], "part": q.get("part"), "reply": r,
                                              "seconds": round(time.perf_counter() - t, 1)})
                return r
            return call
        setattr(w, name, wrap())
w.ask("Reply ok.", "ok", max_tokens=2)   # 読み込みを測りから外す
calls.update(n=0, s=0.0, listings=[])
forget = getattr(thinker, "forget", lambda: None)
one_run = getattr(thinker, "one_run", None)
in_run = how in ("enum", "enum_list")   # 今の形は 1 回の描画を 1 つの回として測る。main・前の直しは呼ぶたびに聞く


def ask(name, req, items):
    if not in_run:
        forget()
    try:
        got = getattr(thinker, name)(req, items, model=w)
    except Exception as e:  # noqa: BLE001
        print("ERR", e, flush=True)
        got = None
    return (None if got is None else sorted(set(got) & set(items))), list(getattr(got, "undecided", ()) or ())


res = {"code": code, "how": how, "way": way, "repeat": repeat, "context": getattr(thinker, "LISTING_CONTEXT", None), "reps": reps, "groups": [], "real": []}
t0 = time.perf_counter()
rng = random.Random(7)
for rep in range(reps):
    ctx = one_run() if (in_run and one_run) else None
    if ctx:
        ctx.__enter__()
    try:
        for gname, j, req, exp in G:
            items = list(exp)
            for order, its in (("fwd", items), ("rev", items[::-1])):
                got, und = ask(j, req, its)
                res["groups"].append({"rep": rep, "group": gname, "judge": j, "request": req, "order": order,
                                      "expect": exp, "got": got, "undecided": und})
                print(rep, gname, order, j, got, flush=True)
        for k, (j, items) in enumerate(REAL_GROUPS):
            sh = items[:]
            rng.shuffle(sh)
            for order, its in (("fwd", items), ("rev", items[::-1]), ("shuf", sh)):
                got, und = ask(j, REAL, its)
                res["real"].append({"rep": rep, "group": k, "judge": j, "order": order, "items": its, "got": got,
                                    "undecided": und})
                print(rep, "real", k, order, j, got, flush=True)
    finally:
        if ctx:
            ctx.__exit__(None, None, None)
res["measure_calls"] = calls["n"]
res["measure_model_seconds"] = round(calls["s"], 1)
res["measure_wall"] = round(time.perf_counter() - t0, 1)
res["listings"] = calls["listings"]

# 本物の回の聞き方の並び（belong_bench.REPLAY）を 1 回の描画として流し、呼んだ回数と秒
spec_path = Path(code) / "atelier" / "bench" / "belong_bench.py"
if not spec_path.exists():   # main には台が無い。並びは同じ物を使う
    spec_path = Path(__file__).resolve().parents[1] / "atelier" / "bench" / "belong_bench.py"
REPLAY = None
if spec_path.exists():
    import importlib.util
    spec = importlib.util.spec_from_file_location("bb", spec_path)
    bb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bb)
    REPLAY = bb.REPLAY
if REPLAY is None:
    print("no REPLAY", flush=True)
else:
    for rr in range(2):
        calls.update(n=0, s=0.0, listings=[])
        forget()
        t = time.perf_counter()
        seen = {}
        ctx = one_run() if one_run else None
        if ctx:
            ctx.__enter__()
        try:
            asked = 0
            for name, items, times in REPLAY:
                for _ in range(times):
                    asked += 1
                    try:
                        got = getattr(thinker, name)(REAL, items, model=w)
                    except Exception:  # noqa: BLE001
                        got = None
                    for i in items:
                        seen.setdefault(f"{name}:{i}", []).append(None if got is None else (i in got))
        finally:
            if ctx:
                ctx.__exit__(None, None, None)
        res.setdefault("replay", []).append(
            {"asked": asked, "model_calls": calls["n"], "model_seconds": round(calls["s"], 1),
             "wall": round(time.perf_counter() - t, 1),
             "flipped": sorted(k for k, v in seen.items() if len(set(v)) > 1),
             "answers": {k: [v.count(True), v.count(False), v.count(None)] for k, v in sorted(seen.items())}})
        print("replay", rr, json.dumps({k: v for k, v in res["replay"][-1].items() if k != "answers"}), flush=True)

Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print("done", res["measure_calls"], res["measure_model_seconds"], res["measure_wall"], flush=True)
