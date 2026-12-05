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

    def __init__(self, sampling):
        self.path = PATH
        self.sampling = sampling
        self.calls = 0

    def ask(self, system, text, max_tokens=64, one_line=False):
        import re
        self.calls += 1
        llm = engine._llm_for(self.path)
        template = (getattr(llm, "metadata", None) or {}).get("tokenizer.chat_template", "")
        prompt = (f"<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{text}<|im_end|>\n<|im_start|>assistant\n"
                  + ("<think>\n\n</think>\n\n" if "think" in template else ""))
        out = llm.create_completion(prompt, stop=["<|im_end|>", "<|endoftext|>"], max_tokens=max_tokens, **self.sampling)
        return re.sub(r"<think>.*?(</think>|$)", "", out["choices"][0]["text"], flags=re.S).strip()


def judge_with(one_by_one, order=None):
    def judge(name, request, items):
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
}

res = {}
for name, (sampling, one, order, reps) in VARIANTS.items():
    if ONLY and name not in ONLY:
        continue
    MODEL = Proxy(sampling)
    t = time.perf_counter()
    m = bb.measure(MODEL, reps, judge=judge_with(one, order))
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
