"""判断の覚え（thinker._MEMO）が、判断できなかった物を隠さず、別の模型・別の回・別の表記の答えを使い回さないこと。

覚えは 1 回の描画（Pro の回）の中だけで使う。回の外では覚えず、回が替われば捨てる。覚えに当たった物があっても、
残りを聞いた模型が落ちた物は「判断できなかった」として呼ぶ側に返す（物ではない・一部ではない、にしない）。
思考の模型は偽物で、呼ばれた回数を数える"""
import json
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import thinker  # noqa: E402
from atelier.qc import request_check as rc  # noqa: E402

REQ = "scenery, sky whale, dragon"


class Answers:
    """fn(問い) で答える偽の言葉の模型"""

    def __init__(self, fn, path=None):
        self.fn = fn
        self.calls = 0
        if path:
            self.path = Path(path)

    def decide(self, system, text, max_tokens=8):
        self.calls += 1
        return self.fn(json.loads(text))


class Words:
    def __init__(self, words):
        self.words = words

    def unknown(self, tags):
        return self.words


class Scope(unittest.TestCase):
    def setUp(self):
        thinker.forget()
        self.addCleanup(thinker.forget)

    def run_scope(self):
        cm = thinker.one_run()
        cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)

    def test_things_undecided_by_a_crash_still_go_to_the_detector(self):
        # 覚えに当たった物があり、残りを聞いた模型が落ちても、落ちた語を「物ではない」として捨てない
        self.run_scope()
        st = {"fail": False}

        def things(q):
            if st["fail"]:
                raise RuntimeError("模型が落ちた")
            return json.dumps([i for i in q["items"] if i == "sky whale"])
        m = Answers(things)
        with mock.patch.object(rc, "_detector_find", lambda path, w: False):
            first = rc.fictional_of(Words(["sky whale"]), REQ, path="x.png", model=m)
            st["fail"] = True
            second = rc.fictional_of(Words(["sky whale", "dragon"]), REQ, path="x.png", model=m)
        self.assertEqual(first["fictional"], ["sky whale"])
        self.assertEqual(second["fictional"] + second["unverified"], ["sky whale", "dragon"])

    def test_partial_judgement_is_not_reported_as_judged(self):
        self.run_scope()
        m = Answers(lambda q: "maybe" if q["item"] == "cat" else "yes")

        class Inv:
            def inventory(self, tags, got):
                return ["shoes", "cat"]
        res = rc.inventory_of(Inv(), "1girl", {}, model=m)
        self.assertEqual(res["inventory"], ["cat"])   # 判断できなかった物は数える
        self.assertFalse(res["judged"])               # 判断できた、とは記録しない
        kept, belong = rc.judged_extras("1girl", ["shoes", "cat"], model=Answers(
            lambda q: ("maybe" if q["item"] == "cat" else "yes") if "item" in q else json.dumps(q["items"])))
        self.assertEqual(kept, ["cat"])
        self.assertFalse(getattr(belong, "complete", True))

    def test_answer_of_another_model_is_not_used_across_threads(self):
        self.run_scope()
        go, inside = threading.Event(), threading.Event()

        def slow_yes(q):
            inside.set()
            go.wait(5)
            return "yes"
        a = Answers(slow_yes, path="says-yes.gguf")
        b = Answers(lambda q: "no", path="says-no.gguf")
        t = threading.Thread(target=lambda: thinker.judge_inventory("R", ["cat"], model=a))
        t.start()
        inside.wait(5)
        thinker.judge_inventory("R", ["dog"], model=b)
        go.set()
        t.join(5)
        self.assertEqual(thinker.judge_inventory("R", ["cat"], model=b), set())
        self.assertEqual(b.calls, 2)   # B には cat を聞いた

    def test_memo_is_used_only_inside_one_run(self):
        n = {"k": 0}

        def first_yes(q):
            n["k"] += 1
            return "yes" if n["k"] == 1 else "no"
        m = Answers(first_yes)
        self.assertEqual(thinker.judge_inventory("R", ["umbrella"], model=m), {"umbrella"})
        self.assertEqual(thinker.judge_inventory("R", ["umbrella"], model=m), set())   # 回の外では覚えない
        with thinker.one_run():
            thinker.judge_inventory("R", ["hat"], model=m)
            calls = m.calls
            thinker.judge_inventory("R", ["hat"], model=m)
            self.assertEqual(m.calls, calls)   # 回の中では使い回す
        with thinker.one_run():
            thinker.judge_inventory("R", ["hat"], model=m)
            self.assertEqual(m.calls, calls + 1)   # 次の回は聞き直す

    def test_other_spelling_is_asked_again(self):
        self.run_scope()
        m = Answers(lambda q: "yes" if q["item"] == "Skirt" else "no")
        self.assertEqual(thinker.judge_inventory("R", ["Skirt"], model=m), {"Skirt"})
        self.assertEqual(thinker.judge_inventory("R", ["skirt"], model=m), set())
        self.assertEqual(m.calls, 2)


class ProRun(unittest.TestCase):
    def test_pro_draw_opens_one_run_and_closes_it(self):
        # Pro モードの 1 回の描画（Studio._draw_phases）の間だけ覚え、終わったら捨てる。再開は同じ回の続き
        from tempfile import TemporaryDirectory
        from atelier.ai import phases
        from atelier.ai.engine import Studio
        from tests.test_draw import FakeWords
        from tests.test_phases import Painter
        seen = []

        def draw(*a, **k):
            seen.append((thinker._MEMO_RUNS[0], k.get("resume")))
            thinker._MEMO[("x",)] = True   # 回の中で覚えた物
            raise RuntimeError("ここで止める")
        with TemporaryDirectory() as d, mock.patch.object(phases, "draw", draw):
            s = Studio(FakeWords(), Painter(), Path(d) / "out")
            for resume in (False, True):
                with self.assertRaises(RuntimeError):
                    s._draw_phases("1girl", 1, None, (64, 96), lambda m: None, None, {}, resume=resume)
                self.assertEqual(thinker._MEMO, {})   # 回が終われば捨てる
        self.assertEqual(seen, [(1, False), (1, True)])
        self.assertEqual(thinker._MEMO_RUNS[0], 0)


if __name__ == "__main__":
    unittest.main()
