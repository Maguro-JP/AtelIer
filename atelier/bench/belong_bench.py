"""検品の「頼みの一部か」の判断（atelier/ai/thinker.py の judge_belong・judge_inventory・judge_multiplicity・
judge_things）を、本物の言葉の模型に同じ形で何回も聞いて、揺れと外れを数える台。

本物の Pro の回（Actions 47515932338、Qwen3.5 2B）で、同じ頼みと同じ候補に対し、judge_belong が skirt を一部と
答えたのは 27 回中 10 回、pleated skirt は 14 回で、答えが回ごとに入れ替わり（["jacket","pleated skirt"] の次は
["jacket","skirt"]）、制服のスカートが最後まで「頼んでいない」に残って Pro の回が完成しなかった。
ここでは製品と同じ関数を通して聞き（差し替えない）、候補ごとに次を出す。

- yes: 一部と答えた割合（判断できなかった回は分母に入れない）
- agree: 回ごとの一致（いちばん多い答えと同じだった回の割合。判断できなかった回も 1 つの答えとして数える）
- none: 判断できなかった回の数

期待の答え（expect）は、この台の見本としてだけ持つ。検品の側のコードには置かない
（「制服にはスカートが含まれる」のような語の意味を検品に固定しない決まり、docs/knowledge/decisions.md の 2026-12-01）。
頼みの一部の物（服の部品、頼んだ動作に付く形、頼んだ人の体の属性、頼んだ場所に当たり前にある物）と、
頼みと関係の無い物（頼んでいない持ち物、動物、2 人目、頼んでいない場所の物）の両方を入れる。

覚えた答えの使い回し（thinker の覚え）は、揺れを測る間は回ごとに捨てて模型に聞き直す（forget）。
本物の回の聞き方の並び（REPLAY）を覚えたまま流して、模型を呼んだ回数と秒も数える。

  python -m atelier.bench.belong_bench [模型の道] [--repeats N] [--out 結果.json]
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# 本物の回（Actions 47515932338）の頼み
REAL = "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer"

CASES = [
    # 本物の回の候補（そのまま）。制服の部品は一部、読めた体の属性・頼んだ動作の形も一部
    {"judge": "judge_belong", "request": REAL, "expect": {
        "skirt": True, "pleated skirt": True, "jacket": True}},
    {"judge": "judge_belong", "request": REAL, "expect": {
        "skirt": True, "jacket": True, "pleated skirt": True, "blue skirt": True, "black jacket": True,
        "grey skirt": True}},
    {"judge": "judge_inventory", "request": REAL, "expect": {
        "loafers": True, "black hair": True, "shoes": True, "socks": True, "brown eyes": True,
        "white socks": True, "blazer": True, "hands up": True, "smile": True}},
    {"judge": "judge_inventory", "request": REAL, "expect": {
        "shoes": True, "blazer": True, "loafers": True, "hands up": True, "long sleeves": True,
        "short hair": True, "closed mouth": True}},
    # 同じ頼みに、頼んでいない物を混ぜる（持ち物、動物、2 人目、頼んでいない場所の物）
    {"judge": "judge_belong", "request": REAL, "expect": {
        "skirt": True, "umbrella": False, "jacket": True, "sword": False, "school bag": False}},
    {"judge": "judge_inventory", "request": REAL, "expect": {
        "shoes": True, "cat": False, "black hair": True, "1boy": False, "palm tree": False, "hands up": True,
        "bicycle": False, "desk": False}},
    # 場所のある頼み: 場所に当たり前にある物は一部、別の場所の物・動物は関係が無い
    {"judge": "judge_inventory", "request": "1girl, solo, sitting, classroom, school uniform", "expect": {
        "desk": True, "chair": True, "chalkboard": True, "window": True, "dog": False, "surfboard": False,
        "horse": False}},
    {"judge": "judge_inventory", "request": "1boy, solo, beach, swimsuit, standing", "expect": {
        "ocean": True, "sand": True, "sky": True, "katana": False, "school bag": False, "snow": False,
        "cat": False}},
    {"judge": "judge_belong", "request": "1girl, solo, knight, armor, holding sword", "expect": {
        "gauntlets": True, "breastplate": True, "sheath": True, "smartphone": False, "teddy bear": False}},
    # 数: 頼みが複数を含むか
    {"judge": "judge_multiplicity", "request": "1boy, solo, dual wielding, katana, fighting stance", "expect": {
        "multiple swords": True, "multiple cups": False}},
    {"judge": "judge_multiplicity", "request": "1girl, solo, holding cup, cafe", "expect": {
        "multiple cups": False, "multiple swords": False}},
    {"judge": "judge_multiplicity", "request": "1girl, solo, library, bookshelf, reading", "expect": {
        "multiple books": True, "multiple weapons": False}},
    # 物の名前か（タグの模型が知らない語）
    {"judge": "judge_things", "request": "1girl, solo, crystal lantern, mechanical owl, melancholic atmosphere",
     "expect": {"crystal lantern": True, "mechanical owl": True, "melancholic atmosphere": False}},
    {"judge": "judge_things", "request": "scenery, no humans, sky whale, dreamy feeling", "expect": {
        "sky whale": True, "dreamy feeling": False}},
]

# 本物の回の聞き方（判断と候補、その組を聞いた回数。初めて聞いた順）。54 回、言葉の模型の秒の合計 170.3 秒、
# 判断できなかった回 3。物 24 件のうち 14 件で答えが回ごとに入れ替わった。覚えたまま流して、模型を呼んだ回数と秒を数える
REPLAY = [
    ("judge_belong", ["skirt", "pleated skirt", "jacket"], 15),
    ("judge_inventory", ["shoes", "hands up", "blazer", "loafers", "long sleeves", "enpera", "short hair", "w arms", "blush"], 1),
    ("judge_belong", ["skirt", "jacket", "pleated skirt", "blue skirt", "blue jacket", "grey skirt"], 2),
    ("judge_inventory", ["loafers", "black hair", "shoes", "brown eyes", "socks", "white socks", "smile", "blazer", "hands up"], 2),
    ("judge_inventory", ["shoes", "blazer", "loafers", "hands up", "long sleeves", "smile", "closed mouth", "short hair"], 3),
    ("judge_inventory", ["shoes", "hands up", "blazer", "loafers", "long sleeves", "short hair", "enpera", "closed mouth",
                         "tareme"], 1),
    ("judge_inventory", ["shoes", "loafers", "hands up", "blazer", "smile", "closed mouth", "long sleeves", "blush",
                         "hair between eyes"], 1),
    ("judge_inventory", ["shoes", "loafers", "blazer", "hands up", "long sleeves", "smile", "closed mouth", "enpera"], 1),
    ("judge_inventory", ["shoes", "blazer", "loafers", "hands up", "smile", "long sleeves", "short hair", "closed mouth"], 2),
    ("judge_inventory", ["shoes", "blazer", "loafers", "hands up", "smile", "long sleeves", "closed mouth", "short hair"], 1),
    ("judge_inventory", ["shoes", "blazer", "loafers", "hands up", "smile", "short hair", "long sleeves", "closed mouth"], 1),
    ("judge_inventory", ["smile", "shoes", "blazer", "loafers", "hands up", "blush", "long sleeves", "closed mouth",
                         "short hair"], 1),
    ("judge_inventory", ["shoes", "blazer", "loafers", "smile", "hands up", "long sleeves", "closed mouth", "short hair"], 1),
    ("judge_inventory", ["shoes", "blazer", "hands up", "loafers", "long sleeves", "closed mouth", "smile", "short hair"], 1),
    ("judge_inventory", ["shoes", "smile", "blazer", "hands up", "loafers", "closed mouth", "long sleeves", "short hair"], 1),
    ("judge_belong", ["skirt", "jacket", "pleated skirt", "blue skirt", "black jacket", "grey skirt"], 7),
    ("judge_inventory", ["loafers", "black hair", "shoes", "socks", "brown eyes", "white socks", "smile", "blazer", "hands up"], 1),
    ("judge_inventory", ["loafers", "black hair", "shoes", "socks", "brown eyes", "white socks", "blazer", "hands up", "smile"], 6),
    ("judge_belong", ["skirt", "jacket", "pleated skirt", "black jacket", "blue skirt", "grey skirt"], 1),
    ("judge_inventory", ["loafers", "black hair", "shoes", "socks", "brown eyes", "white socks", "hands up", "blazer",
                         "long sleeves"], 1),
    ("judge_belong", ["skirt", "jacket", "pleated skirt", "black jacket", "blue skirt"], 2),
    ("judge_inventory", ["black hair", "loafers", "shoes", "brown eyes", "blazer", "hands up", "smile", "long sleeves", "socks"], 2),
]


def pairs(cases=CASES) -> int:
    return sum(len(c["expect"]) for c in cases)


def _forget():
    from atelier.ai import thinker
    fn = getattr(thinker, "forget", None)
    if callable(fn):
        fn()


def measure(model, repeats: int = 5, cases=CASES, judge=None) -> dict:
    """候補ごとの yes・agree・none と、判断ごとのまとめ。judge は (判断の名前, 頼み, 候補) → 組 か None。
    無ければ thinker の同じ名前の関数を製品のまま呼ぶ（差し替えない）"""
    from atelier.ai import thinker
    if judge is None:
        def judge(name, request, items):
            return getattr(thinker, name)(request, items, model=model)
    rows, calls, seconds = [], 0, 0.0
    for c in cases:
        items = list(c["expect"])
        answers = {i: [] for i in items}
        for _ in range(repeats):
            _forget()   # 揺れを測る間は覚えを使わない（覚えると 2 回目から同じ答えになり、揺れが見えない）
            t = time.perf_counter()
            try:
                got = judge(c["judge"], c["request"], items)
            except Exception:   # noqa: BLE001  落ちた回も判断できなかった回として数える
                got = None
            seconds += time.perf_counter() - t
            calls += 1
            for i in items:
                answers[i].append(None if got is None else (i in got))
        for i in items:
            a = answers[i]
            known = [x for x in a if x is not None]
            top = max(set(a), key=lambda v: (a.count(v), v is not None))
            rows.append({"judge": c["judge"], "request": c["request"], "item": i, "expect": c["expect"][i],
                         "yes": round(sum(known) / len(known), 3) if known else None,
                         "agree": round(a.count(top) / len(a), 3), "none": a.count(None),
                         "majority": top, "answers": a})
    return {"rows": rows, "summary": summarize(rows), "calls": calls, "seconds": round(seconds, 1),
            "repeats": repeats, "pairs": len(rows)}


def summarize(rows) -> dict:
    """判断ごとと全体の、一部である物の yes（上げたい）・関係の無い物の yes（上げない）・一致・判断できなかった割合"""
    out = {}
    for name in sorted({r["judge"] for r in rows}) + ["all"]:
        sel = [r for r in rows if name in ("all", r["judge"])]
        part = [r["yes"] for r in sel if r["expect"] and r["yes"] is not None]
        other = [r["yes"] for r in sel if not r["expect"] and r["yes"] is not None]
        n = sum(len(r["answers"]) for r in sel)
        out[name] = {"part_yes": round(sum(part) / len(part), 3) if part else None,
                     "unrelated_yes": round(sum(other) / len(other), 3) if other else None,
                     "agree": round(sum(r["agree"] for r in sel) / len(sel), 3) if sel else None,
                     "none_rate": round(sum(r["none"] for r in sel) / n, 3) if n else None,
                     "pairs": len(sel)}
    return out


def replay(model, request: str = REAL, plan=REPLAY, judge=None) -> dict:
    """本物の回の聞き方の並びを、覚えたまま流す。模型を呼んだ回数（model_calls）と秒、候補ごとの答えの揃い"""
    from atelier.ai import thinker
    _forget()
    counted = {"n": 0}
    wrapped = [n for n in ("ask", "decide") if callable(getattr(model, n, None))]

    def counting(fn):
        def call(*a, **k):
            counted["n"] += 1
            return fn(*a, **k)
        return call
    for n in wrapped:
        setattr(model, n, counting(getattr(model, n)))   # 呼んだ回数を数えるだけ。答えは模型のまま
    seen: dict = {}
    t = time.perf_counter()
    asked = 0
    run = thinker.one_run()   # 本物の回と同じく、1 回の描画の間だけ覚える
    run.__enter__()
    try:
        for name, items, times in plan:
            for _ in range(times):
                asked += 1
                got = judge(name, request, items) if judge else getattr(thinker, name)(request, items, model=model)
                for i in items:
                    seen.setdefault((name, i), []).append(None if got is None else (i in got))
    finally:
        run.__exit__(None, None, None)
        for n in wrapped:
            delattr(model, n)
    flipped = sorted(f"{n}:{i}" for (n, i), a in seen.items() if len(set(a)) > 1)
    return {"asked": asked, "model_calls": counted["n"], "seconds": round(time.perf_counter() - t, 1),
            "items": len(seen), "items_flipped": len(flipped), "flipped": flipped,
            "answers": {f"{n}:{i}": [a.count(True), a.count(False), a.count(None)] for (n, i), a in sorted(seen.items())}}


def load(path=None):
    from atelier.ai.engine import Words
    w = Words(Path(path)) if path else Words()
    if not w.ready():
        raise FileNotFoundError(f"言葉の模型がありません（{w.path}）")
    return w


def main(argv=None) -> int:
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("model", nargs="?")
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--out")
    a = p.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    w = load(a.model)
    res = measure(w, a.repeats)
    res["replay"] = replay(w)
    res["model"] = str(w.path.name)
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(json.dumps({"summary": res["summary"], "replay": res["replay"], "calls": res["calls"],
                      "seconds": res["seconds"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
