"""判断の覚え（thinker の糸ごとの覚え）が、判断できなかった物を隠さず、別の模型・別の回・別の表記の答えを使い回さないこと。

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
    """fn(問い) で答える偽の言葉の模型。配列の問いは JSON を、頼みの語を書かせる問い（Request と Part の 2 行）は
    {"request": 頼み, "part": 語} を fn に渡す"""

    def __init__(self, fn, path=None):
        self.fn = fn
        self.calls = 0
        if path:
            self.path = Path(path)

    def decide(self, system, text, max_tokens=8):
        self.calls += 1
        if text.startswith("Request: "):
            req, part = text[len("Request: "):].split("\nPart: ", 1)
            return self.fn({"request": req, "part": part})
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
        # 一部の物だけ判断できなかった組（Judged の undecided）を、呼ぶ側が「判断できた」と記録しない
        part = thinker.Judged({"shoes"}, undecided=["cat"])

        class Inv:
            def inventory(self, tags, got):
                return ["shoes", "cat"]
        with mock.patch.object(thinker, "judge_inventory", lambda *a, **k: part), \
                mock.patch.object(thinker, "judge_belong", lambda *a, **k: part):
            res = rc.inventory_of(Inv(), "1girl", {}, model=object())
            kept, belong = rc.judged_extras("1girl", ["shoes", "cat"], model=object())
        self.assertEqual(res["inventory"], ["cat"])   # 判断できなかった物は数える
        self.assertFalse(res["judged"])               # 判断できた、とは記録しない
        self.assertEqual(kept, ["cat"])
        self.assertFalse(getattr(belong, "complete", True))

    def test_answer_of_another_model_is_not_used_across_threads(self):
        self.run_scope()
        go, inside = threading.Event(), threading.Event()

        def slow_cat(q):
            inside.set()
            go.wait(5)
            return "It has a cat."
        a = Answers(slow_cat, path="lists-cat.gguf")
        b = Answers(lambda q: "none", path="lists-nothing.gguf")
        t = threading.Thread(target=lambda: thinker.judge_inventory("R", ["cat"], model=a))
        t.start()
        inside.wait(5)
        thinker.judge_inventory("R", ["dog"], model=b)
        go.set()
        t.join(5)
        self.assertEqual(thinker.judge_inventory("R", ["cat"], model=b), set())   # A の答え（cat）は使わない
        self.assertEqual(b.calls, 1)   # B の挙げた答えは、この糸の回の中で使い回す

    def test_memo_is_used_only_inside_one_run(self):
        n = {"k": 0}

        def first_lists(q):
            n["k"] += 1
            return "It has an umbrella and a hat." if n["k"] == 1 else "none"
        m = Answers(first_lists)
        self.assertEqual(thinker.judge_inventory("R", ["umbrella"], model=m), {"umbrella"})
        self.assertEqual(thinker.judge_inventory("R", ["umbrella"], model=m), set())   # 回の外では覚えない
        with thinker.one_run():
            thinker.judge_inventory("R", ["hat"], model=m)
            calls = m.calls
            thinker.judge_inventory("R", ["hat", "cap"], model=m)
            self.assertEqual(m.calls, calls)   # 回の中では使い回す
        with thinker.one_run():
            thinker.judge_inventory("R", ["hat"], model=m)
            self.assertEqual(m.calls, calls + 1)   # 次の回は聞き直す

    def test_run_in_another_thread_does_not_memo_calls_outside_a_run(self):
        # 別の糸で Pro の回が開いている間も、この糸の回の外の呼び出し（AI モードなど）は覚えを引かず、毎回模型に聞く
        opened, done = threading.Event(), threading.Event()

        def other():
            with thinker.one_run():
                opened.set()
                done.wait(5)
        t = threading.Thread(target=other)
        t.start()
        opened.wait(5)
        try:
            m = Answers(lambda q: '["skirt", "jacket"]')
            for _ in range(2):
                thinker.judge_belong("R", ["skirt", "jacket"], model=m)
            first = m.calls
            m.calls = 0
            thinker.judge_belong("R", ["skirt", "jacket"], model=m)
            self.assertEqual(m.calls * 2, first)   # 2 回目も 1 回目と同じ数だけ聞いた（覚えから返していない）
            self.assertEqual(thinker.memo_size(), 0)
        finally:
            done.set()
            t.join(5)

    def test_other_spelling_is_judged_by_the_same_listing(self):
        # 表記の違う候補（大文字・複数形）は、同じ挙げた答えに語の形で照らす。覚えは書かれたままの表記ごと
        self.run_scope()
        m = Answers(lambda q: '["skirts"]')
        self.assertEqual(thinker.judge_inventory("R", ["Skirt"], model=m), {"Skirt"})
        self.assertEqual(thinker.judge_inventory("R", ["skirt"], model=m), {"skirt"})
        self.assertEqual(m.calls, 1)
        self.assertEqual(thinker.memo_size(), 3)   # 挙げた答え 1 つと、表記ごとの答え 2 つ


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
            seen.append((thinker.run_depth(), k.get("resume")))
            thinker._state().memo[("x",)] = True   # 回の中で覚えた物
            raise RuntimeError("ここで止める")
        with TemporaryDirectory() as d, mock.patch.object(phases, "draw", draw):
            s = Studio(FakeWords(), Painter(), Path(d) / "out")
            for resume in (False, True):
                with self.assertRaises(RuntimeError):
                    s._draw_phases("1girl", 1, None, (64, 96), lambda m: None, None, {}, resume=resume)
                self.assertEqual(thinker.memo_size(), 0)   # 回が終われば捨てる
        self.assertEqual(seen, [(1, False), (1, True)])
        self.assertEqual(thinker.run_depth(), 0)


if __name__ == "__main__":
    unittest.main()
