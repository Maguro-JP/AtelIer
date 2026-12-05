"""捨てるブランチだけの台本。挙げさせて照らす聞き方（sig/thinker_enum.py、手元の 7af651a の thinker と同じ物）を、
signals.py と同じ頼みで本物の言葉の模型に聞く。マージしない。
  python -I -u sig/enum.py <コード> <模型> <出力.json>"""
import importlib.util, json, sys, time
from pathlib import Path
code, mp, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, code)
HERE = Path(__file__).resolve().parent
sys.argv = [sys.argv[0], code, mp, "/dev/null", "0"]
spec = importlib.util.spec_from_file_location("thinker_enum", HERE / "thinker_enum.py")
te = importlib.util.module_from_spec(spec)
spec.loader.exec_module(te)
from atelier.ai import engine  # noqa: E402
src = (HERE / "signals.py").read_text()
ns = {"__file__": str(HERE / "signals.py")}
exec(compile(src[:src.index("INV_ONE_NOEX")], "signals_cases", "exec"), ns)   # 頼みの一覧（cases）だけを使う
cases = ns["cases"]
w = engine.Words(Path(mp))
w.ask("Reply ok.", "ok", max_tokens=2)
res = {"rows": [], "listings": {}}
t0 = time.perf_counter()
for name, req, exp, s in cases:
    if req not in res["listings"]:
        raw = w.decide(te.LISTING_SYSTEM, json.dumps({"request": req}, ensure_ascii=False), max_tokens=te.LISTING_TOKENS)
        res["listings"][req] = {"raw": raw, "parsed": te.parse_listing(raw)}
        print("LIST", req[:50], json.dumps(res["listings"][req]["parsed"]), flush=True)
    listed = res["listings"][req]["parsed"]
    got = None if listed is None else {c: te.listed_match(c, listed) for c in exp}
    res["rows"].append({"judge": name, "request": req, "expect": exp, "src": s, "enum": got})
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
print("done", round(time.perf_counter() - t0, 1), flush=True)
