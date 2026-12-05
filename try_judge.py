"""判断の揺れと外れの原因を 1 つずつ変えて測る（捨てるブランチの台本。マージしない）。

  python try_judge.py 模型の道 結果.json [variant,...]
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atelier.ai import engine, thinker  # noqa: E402
from atelier.bench import belong_bench as bb  # noqa: E402

PATH = Path(sys.argv[1])
OUT = Path(sys.argv[2])
ONLY = sys.argv[3].split(",") if len(sys.argv) > 3 and sys.argv[3] else None

NOW = dict(temperature=0.2, repeat_penalty=1.3, presence_penalty=0.5)      # 直す前の抽選
GREEDY = dict(temperature=0.0, repeat_penalty=1.0, presence_penalty=0.0)   # 決まった答え
NOPEN = dict(temperature=0.2, repeat_penalty=1.0, presence_penalty=0.0)    # 抽選のまま罰だけ外す
PENONLY = dict(temperature=0.0, repeat_penalty=1.3, presence_penalty=0.5)  # 罰のまま抽選だけ外す


class Proxy:
    """言葉の模型を、決めた抽選の設定で答えさせる（製品の chat と同じ組み方）"""

    def __init__(self, sampling, words=False):
        self.words = words
        self.path = PATH
        self.sampling = sampling
        self.calls = 0

    def ask(self, system, text, max_tokens=64, one_line=False):
        self.calls += 1
        if self.words:
            r = self._ask(system, text, max_tokens)
            low = r.strip().lower()
            return "yes" if low.startswith("part") else "no" if low.startswith("separate") else r
        return self._ask(system, text, max_tokens)

    def _ask(self, system, text, max_tokens):
        import re
        llm = engine._llm_for(self.path)
        template = (getattr(llm, "metadata", None) or {}).get("tokenizer.chat_template", "")
        prompt = (f"<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{text}<|im_end|>\n<|im_start|>assistant\n"
                  + ("<think>\n\n</think>\n\n" if "think" in template else ""))
        out = llm.create_completion(prompt, stop=["<|im_end|>", "<|endoftext|>"], max_tokens=max_tokens, **self.sampling)
        return re.sub(r"<think>.*?(</think>|$)", "", out["choices"][0]["text"], flags=re.S).strip()


BASE = dict(thinker.JUDGES)
B = {
    "judge_belong": ("You judge one item read from a drawing against the request. Reply yes only if the item is itself part "
                     "of, or included in, something the request names (for example a part of a requested outfit). Reply no "
                     "if it is a separate thing that the request does not name, even if it often goes together with what "
                     "was requested. Reply with yes or no only."),
    "judge_inventory": ("You judge one item read from a drawing against the request. Reply yes if it is part of what the "
                        "request asks for (parts, clothing and attributes of requested people or things, or the form of a "
                        "requested action), or if it naturally belongs to the place or scene the request describes (for "
                        "example the sea at a beach, desks in a classroom). Reply no if it is a separate object, person or "
                        "animal that the request does not name, even if it often goes together with what was requested. "
                        "Reply with yes or no only."),
    "judge_multiplicity": ("The item says that more than one of something was drawn. Reply yes only if the request itself "
                           "asks for more than one of that thing (for example a requested two-sword fighting style or a "
                           "pair of matching items). Reply no if the request asks for one of it or does not mention it. "
                           "Reply with yes or no only."),
    "judge_things": ("You judge whether a word from the request names a physical thing or a creature that would be visible "
                     "if it were drawn, including imaginary things and creatures from stories. Styles, quality words, "
                     "actions, moods and abstract words do not count. Reply with yes or no only."),
}
C = {k: v.replace("Reply yes", "Reply part").replace("reply yes", "reply part").replace("Reply no", "Reply separate")
     .replace("Reply with yes or no only.", "Reply with one word only: part or separate.") for k, v in B.items()}
PROMPTS = {"base": {}, "B": B, "C": C}


def judge_with(one_by_one, order=None, prompts="base"):
    def judge(name, request, items):
        thinker.JUDGES = {k: (v[0], PROMPTS[prompts].get(k, v[1]), v[2]) for k, v in BASE.items()}
        thinker.ONE_BY_ONE = one_by_one
        its = list(items)
        if order == "reverse":
            its = its[::-1]
        elif order == "sorted":
            its = sorted(its)
        return getattr(thinker, name)(request, its, model=MODEL)
    return judge


VARIANTS = {
    # 名前: (抽選, 1 件ずつか, 並べ方, 回数)
    "list_now": (NOW, False, None, 5),
    "list_nopenalty": (NOPEN, False, None, 5),
    "list_penalty_greedy": (PENONLY, False, None, 2),
    "list_greedy": (GREEDY, False, None, 2),
    "list_greedy_reverse": (GREEDY, False, "reverse", 2),
    "list_greedy_sorted": (GREEDY, False, "sorted", 2),
    "one_now": (NOW, True, None, 5),
    "one_greedy": (GREEDY, True, None, 2),
    "one_greedy_B": (GREEDY, True, None, 1, "B"),
    "one_greedy_C": (GREEDY, True, None, 1, "C"),
    "one_now_B": (NOW, True, None, 3, "B"),
}

res = {}
for name, spec in VARIANTS.items():
    sampling, one, order, reps = spec[:4]
    prompts = spec[4] if len(spec) > 4 else "base"
    if ONLY and name not in ONLY:
        continue
    MODEL = Proxy(sampling, words=prompts == "C")
    thinker.JUDGES = {k: (v[0], PROMPTS[prompts].get(k, v[1]), v[2]) for k, v in BASE.items()}
    t = time.perf_counter()
    m = bb.measure(MODEL, reps, judge=judge_with(one, order, prompts))
    m["model_calls"] = MODEL.calls
    thinker.ONE_BY_ONE = one
    MODEL.calls = 0
    m["replay"] = bb.replay(MODEL)
    m["replay"]["model_calls"] = MODEL.calls // 1   # replay も ask を数える（Proxy の数と同じになる）
    m["wall"] = round(time.perf_counter() - t, 1)
    res[name] = m
    print("VARIANT", name, json.dumps({"summary": m["summary"]["all"], "by": {k: v for k, v in m["summary"].items() if k != "all"},
                                        "calls": m["calls"], "model_calls": m["model_calls"], "seconds": m["seconds"],
                                        "replay": m["replay"]}, ensure_ascii=False), flush=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


# 2 回目: 逆の問い（D）と、頼みをタグの並びで渡す問い（F）
NOT = {
    "judge_belong": ("You judge whether one item read from a drawing is something extra that the request did not ask for: "
                     "it is not part of, or included in, any requested thing (for example a separate object, person or "
                     "animal that the request does not name), judged from the request itself in context. "
                     "Reply with yes or no only."),
    "judge_inventory": ("You judge whether one item read from a drawing is something extra that the request did not ask "
                        "for: it is not part of any requested person or thing (not their clothing, body or the form of a "
                        "requested action) and it does not naturally belong to the place or scene the request describes, "
                        "judged from the request itself in context. Reply with yes or no only."),
    "judge_multiplicity": ("The item says that more than one of something was drawn. Reply yes if the request asks for "
                           "only one of that thing or does not ask for more than one of it. Reply no if the request itself "
                           "asks for more than one of it. Reply with yes or no only."),
    "judge_things": ("You judge whether a word from the request is not a physical thing or creature: a style, a quality "
                     "word, an action, a mood or an abstract word. Reply with yes or no only."),
}
F = {
    "judge_belong": ("The request is a list of tags. Reply yes only if the item is one of the tags, or is a part of what "
                     "one of the tags names (for example a part of a requested outfit). Reply no if no tag names it or "
                     "names something it is a part of. Reply with yes or no only."),
    "judge_inventory": ("The request is a list of tags. Reply yes only if the item is one of the tags, is a part, clothing "
                        "or body attribute of what a tag names, is the form of an action a tag names, or naturally belongs "
                        "to a place or scene a tag names. Reply no otherwise. Reply with yes or no only."),
    "judge_multiplicity": ("The request is a list of tags. The item says that more than one of something was drawn. Reply "
                           "yes only if a tag asks for more than one of that thing. Reply no otherwise. "
                           "Reply with yes or no only."),
    "judge_things": BASE["judge_things"][1],
}


def custom(model, kind):
    def one(system, request, item):
        return thinker.parse_one(model.ask(system, json.dumps({"request": request, "item": item}, ensure_ascii=False),
                                           max_tokens=4), item)

    def judge(name, request, items):
        out = set()
        for i in items:
            if kind == "D":
                a = one(BASE[name][1], request, i)
                b = one(NOT[name], request, i)
                if a is None or b is None:
                    continue
                if a and not b:
                    out.add(i)
            elif kind == "F":
                tags = [t.strip() for t in request.split(",") if t.strip()]
                if one(F[name], tags, i):
                    out.add(i)
        return out
    return judge


for name, kind in (("one_greedy_D", "D"), ("one_greedy_F", "F")):
    if not ONLY or name not in ONLY:
        continue
    MODEL = Proxy(GREEDY)
    t = time.perf_counter()
    m = bb.measure(MODEL, 1, judge=custom(MODEL, kind))
    m["model_calls"] = MODEL.calls
    MODEL.calls = 0
    m["replay"] = bb.replay(MODEL, judge=custom(MODEL, kind))
    m["wall"] = round(time.perf_counter() - t, 1)
    res[name] = m
    print("VARIANT", name, json.dumps({"summary": m["summary"]["all"], "calls": m["calls"],
                                        "model_calls": m["model_calls"], "seconds": m["seconds"],
                                        "replay": m["replay"]}, ensure_ascii=False), flush=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
