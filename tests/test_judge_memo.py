"""検品の「頼みの一部か」の判断（thinker.judge_*）が、同じ頼みと同じ物に同じ答えを返し、似た語が答えを食い合わないこと。

本物の Pro の回（Actions 47515932338、Qwen3.5 2B）では、同じ頼みと同じ候補でも答えが回ごとに入れ替わり、
候補を配列で聞くと skirt と pleated skirt のどちらか片方だけを一部と答えて、制服のスカートが「頼んでいない」に残った。
直した形: 1 件ずつ はい・いいえ で聞き、(模型、問い、頼み、物) ごとの答えを覚えて使い回し、判断の問いは
抽選も繰り返しの罰も使わない（Words.decide）。思考の模型は偽物で、呼ばれた回数と渡された物を数える"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import engine, thinker  # noqa: E402

UNIFORM = "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer"


class PerItem:
    """1 件ずつの問いに、決めた物だけ yes と答える偽の言葉の模型。渡された物を順に残す"""

    def __init__(self, yes=(), path="a.gguf", reply=None):
        self.yes = set(yes)
        self.path = Path(path)
        self.reply = reply
        self.items = []
        self.lists = []

    def decide(self, system, text, max_tokens=8):
        asked = json.loads(text)
        if "items" in asked:   # 頼みの一部か（belong）の 2 つ目の問い: 1 件ずつで yes だった物を配列で聞き直す
            self.lists.append(asked["items"])
            return json.dumps([i for i in asked["items"] if i in self.yes])
        item = asked["item"]
        self.items.append(item)
        if self.reply is not None:
            return self.reply
        return "yes" if item in self.yes else "no"


class Boom(PerItem):
    def decide(self, system, text, max_tokens=8):
        self.items.append(json.loads(text)["item"])
        raise RuntimeError("模型が落ちた")


class Memo(unittest.TestCase):
    def setUp(self):
        thinker.forget()
        self.addCleanup(thinker.forget)
        run = thinker.one_run()   # 覚えは 1 回の描画の中だけで使う
        run.__enter__()
        self.addCleanup(run.__exit__, None, None, None)

    def test_same_request_and_items_ask_the_model_once(self):
        m = PerItem(yes={"skirt", "pleated skirt", "jacket"})
        first = thinker.judge_inventory(UNIFORM, ["skirt", "pleated skirt", "jacket"], model=m)
        second = thinker.judge_inventory(UNIFORM, ["jacket", "skirt", "pleated skirt"], model=m)   # 並べ方が違っても同じ物
        self.assertEqual(first, {"skirt", "pleated skirt", "jacket"})
        self.assertEqual(second, first)
        self.assertEqual(m.items, ["skirt", "pleated skirt", "jacket"])   # 2 回目は模型を呼ばない

    def test_only_new_items_are_asked(self):
        m = PerItem(yes={"skirt", "blue skirt"})
        thinker.judge_inventory(UNIFORM, ["skirt", "jacket"], model=m)
        got = thinker.judge_inventory(UNIFORM, ["skirt", "jacket", "blue skirt"], model=m)
        self.assertEqual(got, {"skirt", "blue skirt"})
        self.assertEqual(m.items, ["skirt", "jacket", "blue skirt"])

    def test_other_request_or_other_judge_asks_again(self):
        m = PerItem(yes={"desk"})
        thinker.judge_inventory(UNIFORM, ["desk"], model=m)
        thinker.judge_inventory("1girl, solo, classroom", ["desk"], model=m)   # 頼みが違う
        thinker.judge_belong(UNIFORM, ["desk"], model=m)                       # 問いが違う
        self.assertEqual(m.items, ["desk", "desk", "desk"])
        self.assertEqual(m.lists, [["desk"], ["desk"]])

    def test_changing_the_model_drops_the_memo(self):
        a = PerItem(yes={"skirt"}, path="a.gguf")
        b = PerItem(yes=(), path="b.gguf")
        self.assertEqual(thinker.judge_inventory(UNIFORM, ["skirt"], model=a), {"skirt"})
        self.assertEqual(thinker.judge_inventory(UNIFORM, ["skirt"], model=b), set())   # 別の模型には聞き直す
        self.assertEqual(b.items, ["skirt"])
        self.assertEqual(thinker.judge_inventory(UNIFORM, ["skirt"], model=a), {"skirt"})
        self.assertEqual(a.items, ["skirt", "skirt"])   # 模型を替えた時点で前の覚えは捨ててある

    def test_unparsable_answer_is_none_and_not_remembered(self):
        m = PerItem(reply="maybe it depends")
        self.assertIsNone(thinker.judge_belong(UNIFORM, ["skirt"], model=m))
        self.assertIsNone(thinker.judge_belong(UNIFORM, ["skirt"], model=m))
        self.assertEqual(m.items, ["skirt", "skirt"])   # 判断できなかった物は覚えず、次も聞く

    def test_crash_is_none_and_not_remembered(self):
        m = Boom()
        self.assertIsNone(thinker.judge_inventory(UNIFORM, ["shoes", "cat"], model=m))
        self.assertIsNone(thinker.judge_inventory(UNIFORM, ["shoes", "cat"], model=m))
        self.assertEqual(m.items, ["shoes", "cat", "shoes", "cat"])

    def test_stop_is_not_swallowed(self):
        class Stopping(PerItem):
            def decide(self, system, text, max_tokens=8):
                raise engine.Stopped()
        with self.assertRaises(engine.Stopped):
            thinker.judge_belong(UNIFORM, ["skirt"], model=Stopping())

    def test_similar_words_are_judged_one_by_one(self):
        # 似た語が同じ問いに並ばない: 1 回の問いに渡すのは 1 つの物だけ
        seen = []

        class Look(PerItem):
            def decide(self, system, text, max_tokens=8):
                seen.append(json.loads(text))
                return "yes"
        got = thinker.judge_inventory(UNIFORM, ["skirt", "pleated skirt", "blue skirt"], model=Look())
        self.assertEqual(got, {"skirt", "pleated skirt", "blue skirt"})
        self.assertEqual([s["item"] for s in seen], ["skirt", "pleated skirt", "blue skirt"])
        self.assertTrue(all(s["request"] == UNIFORM and "items" not in s for s in seen))

    def test_belong_needs_yes_one_by_one_and_in_a_list(self):
        # 頼みの一部か: 1 件ずつ聞いて yes で、配列（候補の並びと逆の並び）のどちらかにも挙がった物だけを一部にする
        # （1 件ずつだけでは頼んでいない持ち物にも yes と答え、配列 1 回だけでは似た語の片方を落とした）
        asked = []

        class Two(PerItem):
            def decide(self, system, text, max_tokens=8):
                q = json.loads(text)
                asked.append(q.get("item") or q["items"])
                if "items" in q:   # 配列では似た語の初めの方だけを選ぶ
                    return json.dumps([next(i for i in q["items"] if "skirt" in i)])
                return "yes" if q["item"] in ("skirt", "pleated skirt", "bag") else "no"
        got = thinker.judge_belong(UNIFORM, ["skirt", "bag", "cat", "pleated skirt"], model=Two())
        self.assertEqual(got, {"skirt", "pleated skirt"})   # 並びを逆にした問いで、もう片方も挙がる
        self.assertEqual(asked, ["skirt", "bag", "cat", "pleated skirt", ["skirt", "bag", "cat", "pleated skirt"],
                                 ["pleated skirt", "cat", "bag", "skirt"]])

    def test_belong_list_unreadable_is_undecided_and_not_remembered(self):
        class Half(PerItem):
            def decide(self, system, text, max_tokens=8):
                q = json.loads(text)
                self.items.append(q.get("item") or tuple(q["items"]))
                return "yes" if "item" in q else "hmm"
        m = Half()
        self.assertIsNone(thinker.judge_belong(UNIFORM, ["skirt"], model=m))
        self.assertIsNone(thinker.judge_belong(UNIFORM, ["skirt"], model=m))
        self.assertEqual(m.items, ["skirt", ("skirt",), ("skirt",), "skirt", ("skirt",), ("skirt",)])

    def test_belong_list_shows_all_candidates_even_remembered_ones(self):
        m = PerItem(yes={"skirt", "blue skirt"})
        thinker.judge_belong(UNIFORM, ["skirt"], model=m)
        self.assertEqual(thinker.judge_belong(UNIFORM, ["skirt", "blue skirt"], model=m), {"skirt", "blue skirt"})
        self.assertEqual(m.items, ["skirt", "blue skirt"])   # 1 件ずつの問いは覚えていない物だけ
        self.assertEqual(m.lists[2:], [["skirt", "blue skirt"], ["blue skirt", "skirt"]])   # 配列には全部を並べる

    def test_belong_no_from_one_by_one_skips_the_list(self):
        m = PerItem(yes=())
        self.assertEqual(thinker.judge_belong(UNIFORM, ["cat", "dog"], model=m), set())
        self.assertEqual(m.lists, [])

    def test_multiplicity_and_things_are_asked_as_one_list(self):
        got = []

        class Lister:
            def ask(self, system, text, max_tokens=64, one_line=True):
                got.append(json.loads(text))
                return '["multiple swords"]'
        m = Lister()
        self.assertEqual(thinker.judge_multiplicity(UNIFORM, ["multiple swords", "multiple cups"], model=m),
                         {"multiple swords"})
        self.assertEqual(got[0]["items"], ["multiple swords", "multiple cups"])
        self.assertEqual(thinker.judge_multiplicity(UNIFORM, ["multiple cups", "multiple swords"], model=m),
                         {"multiple swords"})
        self.assertEqual(len(got), 1)   # 覚えた物は聞き直さない

    def test_unrelated_item_stays_out(self):
        m = PerItem(yes={"skirt"})
        self.assertEqual(thinker.judge_belong(UNIFORM, ["skirt", "umbrella"], model=m), {"skirt"})

    def test_memo_has_a_limit(self):
        m = PerItem(yes=())
        with mock.patch.object(thinker, "MEMO_MOST", 3):
            thinker.judge_belong(UNIFORM, ["a", "b", "c", "d", "e"], model=m)
            self.assertLessEqual(len(thinker._MEMO), 3)
            thinker.judge_belong(UNIFORM, ["e"], model=m)   # 新しい物は残っている
            self.assertEqual(m.items, ["a", "b", "c", "d", "e"])
            thinker.judge_belong(UNIFORM, ["a"], model=m)   # 古い物は捨ててあるので聞き直す
            self.assertEqual(m.items[-1], "a")
            self.assertEqual(len(m.items), 6)

    def test_old_array_answers_still_read(self):
        # ask だけを持つ模型（配列で答える古い形の偽物）も、1 件ずつの問いへの配列の答えとして読む
        class ArrayOnly:
            def ask(self, system, text, max_tokens=64, one_line=True):
                return '["skirt"]'
        self.assertEqual(thinker.judge_belong(UNIFORM, ["skirt", "hat"], model=ArrayOnly()), {"skirt"})

    def test_no_items_no_call(self):
        m = PerItem()
        self.assertEqual(thinker.judge_things(UNIFORM, [], model=m), set())
        self.assertEqual(m.items, [])


class ParseOne(unittest.TestCase):
    def test_forms(self):
        self.assertTrue(thinker.parse_one("Yes.", "skirt"))
        self.assertFalse(thinker.parse_one("no", "skirt"))
        self.assertTrue(thinker.parse_one('["skirt"]', "skirt"))
        self.assertFalse(thinker.parse_one("[]", "skirt"))
        self.assertIsNone(thinker.parse_one("not sure", "skirt"))
        self.assertIsNone(thinker.parse_one("", "skirt"))


class Decide(unittest.TestCase):
    def test_decide_uses_no_sampling_and_no_penalty(self):
        # 判断の問いは、いつも一番確からしい語を選び、問いにある語を出しにくくする罰を掛けない
        got = {}

        class Llm:
            metadata = {"tokenizer.chat_template": "<|im_start|>"}

            def create_completion(self, prompt, stop=None, **kw):
                got.update(kw)
                return {"choices": [{"text": "yes"}], "usage": {"completion_tokens": 1}}
        with mock.patch.object(engine, "_llm_for", lambda path: Llm()):
            w = engine.Words(Path("x.gguf"))
            self.assertEqual(w.decide("system", "text", max_tokens=4), "yes")
            self.assertEqual((got["temperature"], got["repeat_penalty"], got["presence_penalty"], got["max_tokens"]),
                             (0.0, 1.0, 0.0, 4))
            got.clear()
            w.ask("system", "text", max_tokens=9)   # 会話・訳の問いの抽選は変えない
            self.assertEqual((got["temperature"], got["repeat_penalty"], got["presence_penalty"]), (0.2, 1.3, 0.5))


if __name__ == "__main__":
    unittest.main()
