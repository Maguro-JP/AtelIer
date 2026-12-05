"""検品の「頼みの一部か」の判断（thinker.judge_*）が、同じ回の中で同じ頼みと同じ物に同じ答えを返し、
似た語が答えを食い合わず、頼みに近いだけの別の物を通さないこと。

本物の Pro の回（Actions 47515932338、Qwen3.5 2B）では、候補を配列で聞くと skirt と pleated skirt のどちらか片方だけを
一部と答え、答えが回ごとに入れ替わった。1 件ずつ はい・いいえ で聞くと、頼みに近いが頼んでいない物にも はい と答えた。
直した形: 頼みに書かれた物が含む物を 1 回の描画につき 1 回だけ挙げさせ（読めた物は見せない）、読めた物を語の形で照らす。
思考の模型は偽物で、呼ばれた回数と渡された問いを数える"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import engine, thinker  # noqa: E402

UNIFORM = "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer"


class Lister:
    """挙げさせる問いに決めた語を答える偽の言葉の模型。配列の問い（数・物の名前か）には arrays で答える。
    渡された問いを順に残す"""

    def __init__(self, listed=(), path="a.gguf", reply=None, arrays=None):
        self.listed = list(listed)
        self.path = Path(path)
        self.reply = reply
        self.arrays = arrays
        self.asked = []

    def decide(self, system, text, max_tokens=8):
        q = json.loads(text)
        self.asked.append(q)
        if "items" in q:
            return json.dumps(self.arrays(q["items"]) if self.arrays else [])
        if self.reply is not None:
            return self.reply
        return json.dumps(self.listed)

    def listings(self):
        return [q["request"] for q in self.asked if "items" not in q]


class Boom(Lister):
    def decide(self, system, text, max_tokens=8):
        self.asked.append(json.loads(text))
        raise RuntimeError("模型が落ちた")


class Memo(unittest.TestCase):
    def setUp(self):
        thinker.forget()
        self.addCleanup(thinker.forget)
        run = thinker.one_run()   # 覚えは 1 回の描画の中だけで使う
        run.__enter__()
        self.addCleanup(run.__exit__, None, None, None)

    def test_same_request_lists_once_whatever_the_items(self):
        m = Lister(["skirt", "jacket"])
        first = thinker.judge_inventory(UNIFORM, ["skirt", "pleated skirt", "jacket"], model=m)
        second = thinker.judge_inventory(UNIFORM, ["jacket", "skirt", "blue skirt", "umbrella"], model=m)
        self.assertEqual(first, {"skirt", "pleated skirt", "jacket"})
        self.assertEqual(second, {"skirt", "blue skirt", "jacket"})
        self.assertEqual(m.listings(), [UNIFORM])   # 候補の組と並びが変わっても、挙げさせるのは 1 回だけ

    def test_listing_question_does_not_show_the_read_items(self):
        # 読めた物を見せると、小さい模型は読めた物に引きずられて答えた。問いは頼みだけ
        m = Lister(["skirt"])
        thinker.judge_belong(UNIFORM, ["skirt", "umbrella"], model=m)
        self.assertEqual(m.asked, [{"request": UNIFORM}])

    def test_other_request_lists_again_and_judges_share_the_listing(self):
        m = Lister(["desk"])
        thinker.judge_inventory(UNIFORM, ["desk"], model=m)
        thinker.judge_inventory("1girl, solo, classroom", ["desk"], model=m)   # 頼みが違う
        thinker.judge_belong(UNIFORM, ["desk"], model=m)                       # 同じ頼みは同じ答えを使う
        self.assertEqual(m.listings(), [UNIFORM, "1girl, solo, classroom"])

    def test_changing_the_model_drops_the_memo(self):
        a = Lister(["skirt"], path="a.gguf")
        b = Lister([], path="b.gguf")
        self.assertEqual(thinker.judge_inventory(UNIFORM, ["skirt"], model=a), {"skirt"})
        self.assertEqual(thinker.judge_inventory(UNIFORM, ["skirt"], model=b), set())   # 別の模型には聞き直す
        self.assertEqual(len(b.asked), 1)
        self.assertEqual(thinker.judge_inventory(UNIFORM, ["skirt"], model=a), {"skirt"})
        self.assertEqual(len(a.asked), 2)   # 模型を替えた時点で前の覚えは捨ててある

    def test_unparsable_answer_is_none_and_not_remembered(self):
        m = Lister(reply="maybe it depends")
        self.assertIsNone(thinker.judge_belong(UNIFORM, ["skirt"], model=m))
        self.assertIsNone(thinker.judge_belong(UNIFORM, ["skirt"], model=m))
        self.assertEqual(len(m.asked), 2)   # 判断できなかった答えは覚えず、次も聞く

    def test_array_of_non_strings_is_none(self):
        self.assertIsNone(thinker.judge_inventory(UNIFORM, ["skirt"], model=Lister(reply="[1, 2]")))

    def test_empty_listing_is_a_no_for_every_item(self):
        # 空の配列は「何も含まない」という答え。判断できた（None ではない）が、どれも一部にしない
        got = thinker.judge_inventory(UNIFORM, ["skirt", "cat"], model=Lister(reply="[]"))
        self.assertEqual(got, set())
        self.assertIsNotNone(got)
        self.assertEqual(got.undecided, ())

    def test_cut_off_listing_keeps_the_closed_words(self):
        # 長さの上限で途中で切れた答えは、閉じた語だけを使う（切れた語は使わない）
        m = Lister(reply='["skirt", "jacket", "blaz')
        self.assertEqual(thinker.judge_inventory(UNIFORM, ["blue skirt", "jacket", "blazer"], model=m),
                         {"blue skirt", "jacket"})

    def test_crash_is_none_and_not_remembered(self):
        m = Boom()
        self.assertIsNone(thinker.judge_inventory(UNIFORM, ["shoes", "cat"], model=m))
        self.assertIsNone(thinker.judge_inventory(UNIFORM, ["shoes", "cat"], model=m))
        self.assertEqual(len(m.asked), 2)

    def test_stop_is_not_swallowed(self):
        class Stopping(Lister):
            def decide(self, system, text, max_tokens=8):
                raise engine.Stopped()
        with self.assertRaises(engine.Stopped):
            thinker.judge_belong(UNIFORM, ["skirt"], model=Stopping())

    def test_similar_words_all_match_one_listed_word(self):
        # 似た語が答えを食い合わない: 挙がった skirt に、読めた skirt・pleated skirt・blue skirt が全部合う
        m = Lister(["skirt", "jacket"])
        got = thinker.judge_belong(UNIFORM, ["skirt", "pleated skirt", "blue skirt", "black jacket", "grey skirt"],
                                   model=m)
        self.assertEqual(got, {"skirt", "pleated skirt", "blue skirt", "black jacket", "grey skirt"})

    def test_more_specific_listed_word_matches_the_general_read_word(self):
        m = Lister(["pleated skirt", "white socks"])
        self.assertEqual(thinker.judge_inventory(UNIFORM, ["skirt", "socks", "shoes"], model=m), {"skirt", "socks"})

    def test_plural_and_case_are_the_same_word(self):
        m = Lister(["Loafers", "sock"])
        self.assertEqual(thinker.judge_inventory(UNIFORM, ["loafer", "White Socks"], model=m), {"loafer", "White Socks"})

    def test_word_inside_another_thing_does_not_match(self):
        # 頼んだ場所や服の語を頭に付けた別の持ち物は通さない（並びの終わりが合うときだけ合う）
        m = Lister(["beach", "school uniform", "hand", "hair"])
        req = "1girl, solo, beach, school uniform"
        self.assertEqual(thinker.judge_inventory(req, ["beach ball", "school bag", "hand fan", "hair ornament",
                                                       "black hair"], model=m), {"black hair"})

    def test_unlisted_item_stays_out(self):
        m = Lister(["skirt"])
        self.assertEqual(thinker.judge_belong(UNIFORM, ["skirt", "umbrella"], model=m), {"skirt"})

    def test_enum_list_also_asks_the_array_for_unmatched_items(self):
        # 照らして合わなかった物だけを配列で聞き、挙がった物も一部にする形（測って選ぶための形）
        m = Lister(["skirt"], arrays=lambda items: [i for i in items if i == "loafers"])
        with mock.patch.dict(thinker.JUDGES, {"judge_inventory": thinker.JUDGES["judge_inventory"][:2] + ("enum_list", None)}):
            got = thinker.judge_inventory(UNIFORM, ["skirt", "loafers", "umbrella"], model=m)
        self.assertEqual(got, {"skirt", "loafers"})
        self.assertEqual([q["items"] for q in m.asked if "items" in q], [["loafers", "umbrella"]])

    def test_enum_list_unreadable_array_keeps_the_listing_no(self):
        m = Lister(["skirt"], arrays=None)
        m.decide = lambda system, text, max_tokens=8: ("hmm" if "items" in json.loads(text) else '["skirt"]')
        with mock.patch.dict(thinker.JUDGES, {"judge_belong": thinker.JUDGES["judge_belong"][:2] + ("enum_list", None)}):
            got = thinker.judge_belong(UNIFORM, ["skirt", "umbrella"], model=m)
        self.assertEqual(got, {"skirt"})
        self.assertEqual(got.undecided, ())   # 挙げさせた答えで「いいえ」と決まっている

    def test_multiplicity_and_things_are_asked_as_one_list(self):
        got = []

        class ArrayAsk:
            def ask(self, system, text, max_tokens=64, one_line=True):
                got.append(json.loads(text))
                return '["multiple swords"]'
        m = ArrayAsk()
        self.assertEqual(thinker.judge_multiplicity(UNIFORM, ["multiple swords", "multiple cups"], model=m),
                         {"multiple swords"})
        self.assertEqual(got[0]["items"], ["multiple swords", "multiple cups"])
        self.assertEqual(thinker.judge_multiplicity(UNIFORM, ["multiple cups", "multiple swords"], model=m),
                         {"multiple swords"})
        self.assertEqual(len(got), 1)   # 覚えた物は聞き直さない

    def test_memo_has_a_limit(self):
        m = Lister([])
        with mock.patch.object(thinker, "MEMO_MOST", 3):
            thinker.judge_belong(UNIFORM, ["a", "b", "c", "d", "e"], model=m)
            self.assertLessEqual(thinker.memo_size(), 3)
            self.assertEqual(len(m.asked), 1)
            thinker.judge_belong(UNIFORM, ["f"], model=m)   # 挙げさせた答えは古い物として捨ててあるので聞き直す
            self.assertEqual(len(m.asked), 2)
            self.assertLessEqual(thinker.memo_size(), 3)

    def test_old_array_answers_still_read(self):
        # ask だけを持つ模型（配列で答える古い形の偽物）も、挙げさせた答えとして読む
        class ArrayOnly:
            def ask(self, system, text, max_tokens=64, one_line=True):
                return '["skirt"]'
        self.assertEqual(thinker.judge_belong(UNIFORM, ["skirt", "hat"], model=ArrayOnly()), {"skirt"})

    def test_no_items_no_call(self):
        m = Lister()
        self.assertEqual(thinker.judge_things(UNIFORM, [], model=m), set())
        self.assertEqual(thinker.judge_inventory(UNIFORM, [], model=m), set())
        self.assertEqual(m.asked, [])


class ParseListing(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(thinker.parse_listing('["a", "b", "a"]'), ["a", "b"])
        self.assertEqual(thinker.parse_listing('Here: ["a"] done'), ["a"])
        self.assertEqual(thinker.parse_listing("[]"), [])
        self.assertEqual(thinker.parse_listing('["a", "b'), ["a"])
        self.assertIsNone(thinker.parse_listing("not sure"))
        self.assertIsNone(thinker.parse_listing(""))
        self.assertIsNone(thinker.parse_listing("[1, 2]"))
        self.assertIsNone(thinker.parse_listing('["'))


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
            got.clear()
            w.decide("system", "text", max_tokens=6, penalties=True)   # 検品の配列は会話と同じ罰のまま抽選だけ外す
            self.assertEqual((got["temperature"], got["repeat_penalty"], got["presence_penalty"], got["max_tokens"]),
                             (0.0, 1.3, 0.5, 6))


if __name__ == "__main__":
    unittest.main()
