"""捨てるブランチだけの台本。直した聞き方（sig/combo の thinker と engine）の judge_belong・judge_inventory を、
製品と同じ関数のまま本物の言葉の模型に聞く。候補の並びと逆の並びの 2 通り、本物の回の聞き方の並び（REPLAY）も流す。マージしない。
  python -I -u sig/e2e.py <コード> <模型> <出力.json>"""
import json, sys, time
from pathlib import Path
code, mp, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, code)
HERE = Path(__file__).resolve().parent
src = (HERE / "signals.py").read_text()
sys.argv = [sys.argv[0], code, mp, "/dev/null", "0"]
ns = {"__file__": str(HERE / "signals.py")}
exec(compile(src[:src.index("INV_ONE_NOEX")], "signals_cases", "exec"), ns)   # 頼みの一覧（cases）だけを使う
cases = ns["cases"]
from atelier.ai import thinker, engine  # noqa: E402
from atelier.bench import belong_bench as bb  # noqa: E402
print("how", {k: v[2] for k, v in thinker.JUDGES.items()}, flush=True)
w = engine.Words(Path(mp))
calls = {"n": 0}
orig = w.decide


def counted(*a, **k):
    calls["n"] += 1
    return orig(*a, **k)


w.decide = counted
w.ask("Reply ok.", "ok", max_tokens=2)
res = {"rows": [], "replay": None}
t0 = time.perf_counter()
for name, req, exp, s in cases:
    items = list(exp)
    row = {"judge": name, "request": req, "expect": exp, "src": s}
    for key, order in (("fwd", items), ("rev", items[::-1])):
        thinker.forget()
        c0 = calls["n"]
        got = getattr(thinker, name)(req, order, model=w)
        row[key] = None if got is None else sorted(got)
        row[key + "_undecided"] = list(getattr(got, "undecided", ()) or ())
        row[key + "_calls"] = calls["n"] - c0
    res["rows"].append(row)
    print(s, name, req[:40], json.dumps({k: row[k] for k in ("fwd", "rev")}), flush=True)
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
seen, asked, c0, t = {}, 0, calls["n"], time.perf_counter()
with thinker.one_run():
    for name, items, times in bb.REPLAY:
        for _ in range(times):
            asked += 1
            got = getattr(thinker, name)(bb.REAL, items, model=w)
            for i in items:
                seen.setdefault(f"{name}:{i}", []).append(None if got is None else (i in got))
res["replay"] = {"asked": asked, "model_calls": calls["n"] - c0, "wall": round(time.perf_counter() - t, 1),
                 "answers": {k: [v.count(True), v.count(False), v.count(None)] for k, v in sorted(seen.items())}}
print("replay", json.dumps(res["replay"], ensure_ascii=False), flush=True)
Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
print("done", round(time.perf_counter() - t0, 1), flush=True)
