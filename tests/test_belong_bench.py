"""判断の揺れを測る台（atelier/bench/belong_bench.py）が、正しく数えること。言葉の模型は偽物"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import thinker  # noqa: E402
from atelier.bench import belong_bench as bb  # noqa: E402


class Flip:
    """1 件ずつの問いに、呼ばれるたびに yes と no を交互に返す偽物（揺れる模型）"""

    def __init__(self):
        self.path = Path("flip.gguf")
        self.n = 0

    def decide(self, system, text, max_tokens=8):
        self.n += 1
        return "yes" if self.n % 2 else "no"


class Fixed:
    def __init__(self, reply):
        self.path = Path("fixed.gguf")
        self.reply = reply
        self.n = 0

    def decide(self, system, text, max_tokens=8):
        self.n += 1
        return self.reply


class Bench(unittest.TestCase):
    def setUp(self):
        thinker.forget()
        self.addCleanup(thinker.forget)

    def test_cases_cover_both_sides_and_the_real_run(self):
        self.assertGreaterEqual(bb.pairs(), 20)
        expects = [v for c in bb.CASES for v in c["expect"].values()]
        self.assertIn(True, expects)
        self.assertIn(False, expects)
        real = [c for c in bb.CASES if c["request"] == bb.REAL]
        items = {i for c in real for i in c["expect"]}
        for i in ("skirt", "pleated skirt", "jacket", "blue skirt", "black jacket", "grey skirt", "loafers", "hands up"):
            self.assertIn(i, items)

    def test_measure_forgets_between_repeats_and_sees_the_flip(self):
        m = Flip()
        res = bb.measure(m, 2, cases=[{"judge": "judge_inventory", "request": bb.REAL, "expect": {"skirt": True}}])
        row = res["rows"][0]
        self.assertEqual(row["answers"], [True, False])   # 覚えを捨てて 2 回聞いた
        self.assertEqual((row["yes"], row["agree"], row["none"]), (0.5, 0.5, 0))

    def test_summary_splits_part_and_unrelated(self):
        res = bb.measure(Fixed("yes"), 1, cases=[{"judge": "judge_inventory", "request": bb.REAL,
                                                  "expect": {"skirt": True, "cat": False}}])
        s = res["summary"]["all"]
        self.assertEqual((s["part_yes"], s["unrelated_yes"], s["agree"], s["none_rate"]), (1.0, 1.0, 1.0, 0.0))

    def test_none_is_counted_apart(self):
        res = bb.measure(Fixed("perhaps"), 2, cases=[{"judge": "judge_things", "request": "x",
                                                      "expect": {"lantern": True}}])
        row = res["rows"][0]
        self.assertEqual((row["yes"], row["none"], row["agree"]), (None, 2, 1.0))

    def test_replay_counts_model_calls_with_the_memo(self):
        class AllYes:
            path = Path("yes.gguf")

            def decide(self, system, text, max_tokens=8):
                q = json.loads(text)
                return json.dumps(q["items"]) if "items" in q else "yes"
        m = AllYes()
        r = bb.replay(m)
        self.assertEqual(r["asked"], sum(t for _, _, t in bb.REPLAY))
        # 覚えた物は聞き直さない: 1 件ずつの問いは物ごとに 1 回、頼みの一部か（belong）の配列（並びと逆の並びの 2 回）は、
        # まだ聞いていない物が入っていた組の分だけ
        seen, lists = set(), 0
        for name, items, _ in bb.REPLAY:
            new = [i for i in items if (name, i) not in seen]
            seen |= {(name, i) for i in items}
            lists += 2 * (bool(new) and name == "judge_belong")
        self.assertEqual(r["model_calls"], len(seen) + lists)
        self.assertEqual(r["items_flipped"], 0)
        self.assertNotIn("decide", vars(m))   # 数えるための包みは外してある

    def test_expectations_stay_out_of_the_check(self):
        # 期待の答えは台の見本だけ。検品の側は台を読まない（語の意味を検品に固定しない決まり）
        import re
        for p in [*(ROOT / "atelier" / "qc").glob("*.py"), ROOT / "atelier" / "ai" / "thinker.py"]:
            text = p.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"^\s*(from|import)\s+[\w.]*bench", text, re.M), p.name)
            self.assertNotIn('"grey skirt"', text, p.name)
        json.dumps(bb.CASES)   # 見本は JSON にして残せる形


if __name__ == "__main__":
    unittest.main()
