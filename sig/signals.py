"""捨てるブランチだけの台本。検品の判断（judge_belong・judge_inventory）の生の答えを、本物の言葉の模型で集める。
聞き方の組み合わせは集めた答えから後で数える（模型を何度も流さないため）。マージしない。
  python -I -u sig/signals.py <コード> <模型> <出力.json> <main の聞き方の回数>"""
import ast, json, sys, time
from pathlib import Path
code, mp, out, reps = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
sys.path.insert(0, code)
from atelier.ai import thinker, engine  # noqa: E402
from atelier.bench import belong_bench as bb  # noqa: E402
HERE = Path(__file__).resolve().parents[1]


def consts(path, names):
    class T(ast.NodeTransformer):
        def visit_Name(self, n):
            return ast.Constant(bb.REAL) if n.id == "REAL" else n

        def visit_Attribute(self, n):
            return ast.Constant(bb.REAL)
    env = {}
    for node in ast.parse(Path(path).read_text()).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in names:
            env[node.targets[0].id] = ast.literal_eval(T().visit(node.value))
    return env


mv = consts(HERE / "vcheck/myverify.py", {"MINE", "NEAR"})
ni = consts(HERE / "near_inventory.py", {"NEAR"})
HELD = [   # どの台にも無い、確かめにだけ使う頼み
    ("judge_belong", "1girl, solo, nurse, hospital",
     {"nurse cap": True, "laptop": False, "umbrella": False, "headphones": False, "crown": False}),
    ("judge_belong", "1boy, solo, pirate, ship deck",
     {"tricorne": True, "smartphone": False, "school bag": False, "glasses": False, "necktie": False}),
    ("judge_belong", "1girl, solo, maid, holding tray",
     {"maid headdress": True, "apron": True, "tray": True, "sword": False, "backpack": False, "headphones": False}),
    ("judge_inventory", "1girl, solo, park, sitting on bench",
     {"bench": True, "tree": True, "grass": True, "umbrella": False, "headphones": False, "school bag": False,
      "glasses": False, "hat": False}),
    ("judge_inventory", "1boy, solo, classroom, studying",
     {"desk": True, "chair": True, "book": True, "headphones": False, "glasses": False, "baseball cap": False,
      "necktie": False, "smartphone": False}),
    ("judge_inventory", "1girl, solo, snow, winter coat",
     {"snow": True, "winter coat": True, "earmuffs": False, "backpack": False, "umbrella": False, "sunglasses": False}),
]
cases = [(c["judge"], c["request"], c["expect"], "bench") for c in bb.CASES]
cases += [(j, r, e, "mine") for j, r, e in mv["MINE"]]
cases += [(j, r, e, "near") for j, r, e in mv["NEAR"]]
cases += [(c["judge"], c["request"], c["expect"], "near2") for c in ni["NEAR"]]
cases += [(j, r, e, "held") for j, r, e in HELD]
cases = [c for c in cases if c[0] in ("judge_belong", "judge_inventory")]

INV_ONE_NOEX = ("You judge one item read from a drawing. Reply yes if it is part of what the request asks for (including "
                "parts, clothing, held items and attributes of requested people or things), or if it naturally belongs to "
                "the place or scene the request describes, judged from the request itself in context. Otherwise reply no. "
                "Reply with yes or no only.")
INV_SYS_NOEX = ("You sort items read from a drawing. Reply with one JSON array only: the items from the given list "
                "that are part of what the request asks for (including parts, clothing, held items and attributes of "
                "requested people or things), or that naturally belong to the place or scene the request describes. "
                "Judged from the request itself in context. List only items given to you. If none qualify, reply [].")
STRICT = (" Reply no for an item that is only often drawn together with the request but is not asked for or included "
          "in what is asked for.")
REV_ONE = ("You judge one item read from a drawing. Reply yes if it is an extra thing that the request does not ask for "
           "and that is not part of, worn by, held in or naturally belonging to anything the request asks for, judged "
           "from the request itself in context. Otherwise reply no. Reply with yes or no only.")

w = engine.Words(Path(mp))
w.ask("Reply ok.", "ok", max_tokens=2)


def raw(system, text, max_tokens, temperature, rp, pp):
    llm = engine._llm_for(w.path)
    prompt = (f"<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{text}<|im_end|>\n<|im_start|>assistant\n"
              "<think>\n\n</think>\n\n")
    o = llm.create_completion(prompt, stop=["<|im_end|>", "<|endoftext|>"], temperature=temperature,
                              max_tokens=max_tokens, repeat_penalty=rp, presence_penalty=pp)
    return o["choices"][0]["text"].strip()


def arr(system, req, its, mode):
    t = json.dumps({"request": req, "items": its}, ensure_ascii=False)
    try:
        if mode == "d":
            r = w.decide(system, t, max_tokens=200)
        elif mode == "p":
            r = raw(system, t, 200, 0.0, 1.3, 0.5)
        else:
            r = w.ask(system, t, max_tokens=200, one_line=False)
        g = thinker.parse_belong(r, its)
        return None if g is None else sorted(g)
    except Exception as e:  # noqa: BLE001
        print("ERR", e, flush=True)
        return None


def one(system, req, c):
    try:
        return thinker.parse_one(w.decide(system, json.dumps({"request": req, "item": c}, ensure_ascii=False),
                                          max_tokens=thinker.ONE_TOKENS), c)
    except Exception as e:  # noqa: BLE001
        print("ERR", e, flush=True)
        return None


res = []
t0 = time.perf_counter()
for name, req, exp, src in cases:
    system, ones, most, how = thinker.JUDGES[name]
    one_sys = ones[0]
    items = list(exp)
    row = {"judge": name, "request": req, "expect": exp, "src": src}
    row["one"] = {c: one(one_sys, req, c) for c in items}
    row["one_strict"] = {c: one(one_sys[:one_sys.rindex(" Reply with yes")] + STRICT + " Reply with yes or no only.", req, c)
                         for c in items}
    row["one_rev"] = {c: one(REV_ONE, req, c) for c in items}
    if name == "judge_inventory":
        row["one_noex"] = {c: one(INV_ONE_NOEX, req, c) for c in items}
        row["fwd_d_noex"] = arr(INV_SYS_NOEX, req, items, "d")
        row["fwd_a_noex"] = [arr(INV_SYS_NOEX, req, items, "a") for _ in range(reps)]
    row["fwd_d"] = arr(system, req, items, "d")
    row["rev_d"] = arr(system, req, items[::-1], "d")
    row["fwd_p"] = arr(system, req, items, "p")
    row["rev_p"] = arr(system, req, items[::-1], "p")
    row["fwd_a"] = [arr(system, req, items, "a") for _ in range(reps)]
    res.append(row)
    print(src, name, req[:40], json.dumps({k: row[k] for k in ("one", "fwd_d", "rev_d", "fwd_p", "fwd_a")}), flush=True)
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
print("done", len(res), round(time.perf_counter() - t0, 1), flush=True)
