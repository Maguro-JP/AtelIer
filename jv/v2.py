"""別の目の確かめ（B-137, 1e79f9b）: 頼みの一部かを本物の言葉の模型で聞く。
使い方: python -I v2.py <コード> <模型> <出力.jsonl> <繰り返し> [case番号の範囲 a:b]"""
import json, sys, time
code, mp, out, reps = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
rng = sys.argv[5] if len(sys.argv) > 5 else None
sys.path.insert(0, code)
from pathlib import Path
from atelier.ai import thinker
from atelier.ai.engine import Words
REAL = "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer"
B, I = "judge_belong", "judge_inventory"
CASES = [
 (B, REAL, {"skirt": 1, "pleated skirt": 1, "jacket": 1, "blue skirt": 1, "grey skirt": 1, "black jacket": 1}),
 (I, REAL, {"loafers": 1, "black hair": 1, "shoes": 1, "brown eyes": 1, "socks": 1, "white socks": 1, "smile": 1,
            "blazer": 1, "hands up": 1}),
 # ここから担当の見本・前の確かめに無い頼み（1=一部、0=関係の無い物。0 には一緒に描かれがちな物も混ぜる）
 (B, "1girl, solo, chef, kitchen, cooking", {"chef hat": 1, "apron": 1, "white jacket": 1, "wine glass": 0, "cat": 0, "guitar": 0}),
 (B, "1girl, solo, witch, flying, broom", {"witch hat": 1, "cape": 1, "broom": 1, "black cat": 0, "pumpkin": 0, "smartphone": 0}),
 (B, "1girl, solo, ballerina, dancing", {"tutu": 1, "ballet slippers": 1, "tights": 1, "bouquet": 0, "tiara": 0, "sword": 0}),
 (B, "1boy, solo, cowboy, desert", {"cowboy hat": 1, "boots": 1, "bandana": 1, "horse": 0, "cactus": 0, "laptop": 0}),
 (B, "1boy, solo, doctor, hospital", {"lab coat": 1, "stethoscope": 1, "name tag": 1, "clipboard": 0, "flowers": 0, "skateboard": 0}),
 (B, "1girl, solo, kimono, summer festival", {"obi": 1, "sandals": 1, "wide sleeves": 1, "paper fan": 0, "goldfish": 0, "headphones": 0}),
 (B, "1boy, solo, ninja, rooftop, night", {"mask": 1, "hood": 1, "shuriken": 1, "moon": 0, "cat": 0, "umbrella": 0}),
 (B, "1girl, solo, maid outfit, tea party", {"apron": 1, "headdress": 1, "frills": 1, "teapot": 0, "cake": 0, "rifle": 0}),
 (I, "1girl, solo, rain, holding umbrella, city street", {"umbrella": 1, "puddle": 1, "building": 1, "long hair": 1,
     "rainbow": 0, "dog": 0, "beach": 0, "sunflower": 0}),
 (I, "1boy, solo, soccer, stadium", {"soccer ball": 1, "jersey": 1, "grass": 1, "short hair": 1, "trophy": 0, "piano": 0,
     "snow": 0, "sword": 0}),
 (I, "1girl, solo, garden, watering plants", {"watering can": 1, "flowers": 1, "leaves": 1, "smile": 1, "butterfly": 0,
     "laptop": 0, "ocean": 0, "helmet": 0}),
 (I, "1boy, solo, office, typing on laptop", {"laptop": 1, "desk": 1, "necktie": 1, "chair": 1, "coffee mug": 0,
     "surfboard": 0, "horse": 0, "fireworks": 0}),
 (I, "1girl, solo, winter, snowing, scarf", {"snow": 1, "scarf": 1, "coat": 1, "breath": 1, "snowman": 0, "palm tree": 0,
     "swimsuit": 0, "candle": 0}),
]
if rng and rng.count(':') == 1 and not rng.startswith('-'):
    a, b = map(int, rng.split(":")); idx = range(a, b)
else:
    idx = range(len(CASES))
m = Words(Path(mp))
CALLS = [0]
_chat = Words.chat
def _counted(self, *a, **k):
    CALLS[0] += 1
    return _chat(self, *a, **k)
Words.chat = _counted
f = open(out, "a")
if "--replay" in sys.argv:
    import contextlib
    seq = json.load(open(sys.argv[sys.argv.index("--replay") + 1]))
    ctx = getattr(thinker, "one_run", None)
    t0, c0 = time.time(), CALLS[0]
    with (ctx() if ctx else contextlib.nullcontext()):
        for name, items, logged, _ in seq:
            c, t = CALLS[0], time.time()
            got = getattr(thinker, name)(REAL, items, model=m)
            f.write(json.dumps({"replay": 1, "judge": name, "items": items, "logged": logged,
                                "got": sorted(got) if got is not None else None, "calls": CALLS[0] - c,
                                "sec": round(time.time() - t, 2)}, ensure_ascii=False) + "\n"); f.flush()
    f.write(json.dumps({"replay_total": 1, "calls": CALLS[0] - c0, "sec": round(time.time() - t0, 1),
                        "one_run": bool(ctx)}) + "\n"); f.flush()
    print("replay", CALLS[0] - c0, round(time.time() - t0, 1), flush=True)
    sys.exit(0)
for r in range(reps):
    for i in idx:
        name, req, cands = CASES[i]
        items = list(cands)
        t, c0 = time.time(), CALLS[0]
        getattr(thinker, "_MEMO", {}).clear() if isinstance(getattr(thinker, "_MEMO", None), dict) else None
        got = getattr(thinker, name)(req, items, model=m)
        rec = {"rep": r, "case": i, "judge": name, "req": req, "items": cands,
               "got": sorted(got) if got is not None else None,
               "undecided": list(getattr(got, "undecided", ()) or ()), "sec": round(time.time() - t, 2), "calls": CALLS[0] - c0}
        f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush()
        print(code[-7:], rec["case"], rec["got"], rec["sec"], flush=True)
