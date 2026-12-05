"""検品の「頼みの一部か」の判断（thinker.judge_*）が、同じ回の中で同じ頼みと同じ物に同じ答えを返し、
似た語が答えを食い合わず、頼みに近いだけの別の物を通さないこと。

本物の Pro の回（Actions 47515932338、Qwen3.5 2B）では、候補を配列で聞くと skirt と pleated skirt のどちらか片方だけを
一部と答え、答えが回ごとに入れ替わった。1 件ずつ はい・いいえ で聞くと、頼みに近いが頼んでいない物にも はい と答えた。
直した形: 頼みの語ごとに、その語が含む物を 1 回の描画につき 1 回だけ文で書かせ（読めた物は見せない）、
読めた物を語の形で照らす。思考の模型は偽物で、呼ばれた回数と渡された問いを数える"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import engine, thinker  # noqa: E402

UNIFORM = "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer"
PARTS = thinker.request_parts(UNIFORM)
SHORT = "1girl, school uniform"


class Lister:
    """頼みの語を書かせる問いに、決めた語を並べた文で答える偽の言葉の模型。配列の問い（数・物の名前か）には arrays で
    答える。渡された問いを順に残す"""

    def __init__(self, listed=(), path="a.gguf", reply=None, arrays=None):
        self.listed = list(listed)
        self.path = Path(path)
        self.reply = reply
        self.arrays = arrays
        self.asked = []

    def decide(self, system, text, max_tokens=8):
        self.asked.append(text)
        if text.startswith("{"):
            q = json.loads(text)
            return json.dumps(self.arrays(q["items"]) if self.arrays else [])
        if self.reply is not None:
            return self.reply
        return "It has " + ", ".join(self.listed) + "."

    def descriptions(self):
        return [t for t in self.asked if t.startswith("Request: ")]


class Boom(Lister):
    def decide(self, system, text, max_tokens=8):
        self.asked.append(text)
        raise RuntimeError("模型が落ちた")


class Memo(unittest.TestCase):
    def setUp(self):
        thinker.forget()
        self.addCleanup(thinker.forget)
        run = thinker.one_run()   # 覚えは 1 回の描画の中だけで使う
        run.__enter__()
        self.addCleanup(run.__exit__, None, None, None)

    def test_same_request_is_described_once_whatever_the_items(self):
        m = Lister(["skirt", "jacket"])
        first = thinker.judge_inventory(UNIFORM, ["skirt", "pleated skirt", "jacket"], model=m)
        second = thinker.judge_inventory(UNIFORM, ["jacket", "skirt", "blue skirt", "umbrella"], model=m)
        self.assertEqual(first, {"skirt", "pleated skirt", "jacket"})
        self.assertEqual(second, {"skirt", "blue skirt", "jacket"})
        self.assertEqual(len(m.descriptions()), len(PARTS))   # 候補の組と並びが変わっても、頼みの語ごとに 1 回だけ

    def test_question_shows_the_request_and_one_part_but_not_the_read_items(self):
        # 読めた物を見せると、小さい模型は読めた物に引きずられて答えた。問いは頼みと頼みの語 1 つだけ
        m = Lister(["skirt"])
        thinker.judge_belong(UNIFORM, ["skirt", "umbrella"], model=m)
        self.assertEqual(m.asked, [f"Request: {UNIFORM}\nPart: {p}" for p in PARTS])

    def test_other_request_is_described_again_and_judges_share_the_answers(self):
        m = Lister(["desk"])
        thinker.judge_inventory(UNIFORM, ["desk"], model=m)
        thinker.judge_inventory("1girl, solo, classroom", ["desk"], model=m)   # 頼みが違う
        thinker.judge_belong(UNIFORM, ["desk"], model=m)                       # 同じ頼みは同じ答えを使う
        self.assertEqual(len(m.descriptions()), len(PARTS) + 3)

    def test_changing_the_model_drops_the_memo(self):
        a = Lister(["skirt"], path="a.gguf")
        b = Lister([], path="b.gguf")
        self.assertEqual(thinker.judge_inventory(SHORT, ["skirt"], model=a), {"skirt"})
        self.assertEqual(thinker.judge_inventory(SHORT, ["skirt"], model=b), set())   # 別の模型には聞き直す
        self.assertEqual(len(b.asked), 2)
        self.assertEqual(thinker.judge_inventory(SHORT, ["skirt"], model=a), {"skirt"})
        self.assertEqual(len(a.asked), 4)   # 模型を替えた時点で前の覚えは捨ててある

    def test_empty_answer_is_none_and_not_remembered(self):
        m = Lister(reply="  ...  ")
        self.assertIsNone(thinker.judge_belong(SHORT, ["skirt"], model=m))
        self.assertIsNone(thinker.judge_belong(SHORT, ["skirt"], model=m))
        self.assertEqual(len(m.asked), 4)   # 判断できなかった答えは覚えず、次も聞く

    def test_answer_naming_nothing_is_a_no_for_every_item(self):
        # 何も挙げない答え（none）や、物を書かない答えは、判断できた（None ではない）が、どれも一部にしない
        for reply in ("none", "maybe it depends"):
            thinker.forget()
            got = thinker.judge_inventory(SHORT, ["skirt", "cat"], model=Lister(reply=reply))
            self.assertEqual(got, set(), reply)
            self.assertIsNotNone(got)
            self.assertEqual(got.undecided, ())

    def test_cut_off_answer_uses_the_words_written(self):
        # 長さの上限で途中で切れた答えは、書けた語だけを使う（切れた語の頭だけでは合わせない）
        m = Lister(reply="It has a pleated skirt and a jack")
        self.assertEqual(thinker.judge_inventory(SHORT, ["blue skirt", "jacket"], model=m), {"blue skirt"})

    def test_crash_is_none_and_not_remembered(self):
        m = Boom()
        self.assertIsNone(thinker.judge_inventory(SHORT, ["shoes", "cat"], model=m))
        self.assertIsNone(thinker.judge_inventory(SHORT, ["shoes", "cat"], model=m))
        self.assertEqual(len(m.asked), 4)

    def test_one_part_failing_leaves_unmatched_items_undecided(self):
        # 答えの出なかった語があるときは、合わなかった物を「いいえ」と決めない（その語が含んでいたかもしれない）
        class Half(Lister):
            def decide(self, system, text, max_tokens=8):
                self.asked.append(text)
                if text.endswith("Part: school uniform"):
                    raise RuntimeError("模型が落ちた")
                return "It has hair and eyes."
        got = thinker.judge_inventory(SHORT, ["black hair", "skirt"], model=Half())
        self.assertEqual(got, {"black hair"})
        self.assertEqual(got.undecided, ("skirt",))

    def test_stop_is_not_swallowed(self):
        class Stopping(Lister):
            def decide(self, system, text, max_tokens=8):
                raise engine.Stopped()
        with self.assertRaises(engine.Stopped):
            thinker.judge_belong(UNIFORM, ["skirt"], model=Stopping())

    def test_similar_words_all_match_one_written_word(self):
        # 似た語が答えを食い合わない: 文の skirt に、読めた skirt・pleated skirt・blue skirt が全部合う
        m = Lister(["skirt", "jacket"])
        got = thinker.judge_belong(UNIFORM, ["skirt", "pleated skirt", "blue skirt", "black jacket", "grey skirt"],
                                   model=m)
        self.assertEqual(got, {"skirt", "pleated skirt", "blue skirt", "black jacket", "grey skirt"})

    def test_plural_and_case_are_the_same_word(self):
        m = Lister(["Loafers", "sock"])
        self.assertEqual(thinker.judge_inventory(SHORT, ["loafer", "White Socks"], model=m), {"loafer", "White Socks"})

    def test_requested_words_match_without_the_model_naming_them(self):
        # 頼みの語そのもの（red scarf）は照らす語に入る。読めた scarf はその並びの終わりに当たる
        m = Lister(reply="none")
        self.assertEqual(thinker.judge_belong("1girl, red scarf", ["scarf", "hat"], model=m), {"scarf"})

    def test_word_at_the_head_of_another_thing_does_not_match(self):
        # 頼んだ場所や服の語を頭に付けた別の持ち物は通さない（並びの終わりが合うときだけ合う）
        m = Lister(["beach", "school uniform", "hand", "hair"])
        req = "1girl, solo, beach, school uniform"
        self.assertEqual(thinker.judge_inventory(req, ["beach ball", "school bag", "hand fan", "hair ornament",
                                                       "black hair"], model=m), {"black hair"})

    def test_unwritten_item_stays_out(self):
        m = Lister(["skirt"])
        self.assertEqual(thinker.judge_belong(UNIFORM, ["skirt", "umbrella"], model=m), {"skirt"})

    def test_listing_method_is_used_when_the_model_has_it(self):
        # 本物の言葉の模型は、書かせる問いを Words.listing（決まった答えに弱い繰り返しの罰）で聞く
        seen = []

        class WithListing(Lister):
            def listing(self, system, text, max_tokens=8):
                seen.append((system, max_tokens))
                return "It has a skirt."
        m = WithListing()
        self.assertEqual(thinker.judge_inventory(SHORT, ["skirt"], model=m), {"skirt"})
        self.assertEqual(seen, [(thinker.PART_SYSTEM, thinker.PART_TOKENS)] * 2)
        self.assertEqual(m.asked, [])   # decide は使っていない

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
            thinker.judge_belong(SHORT, ["a", "b", "c", "d", "e"], model=m)
            self.assertLessEqual(thinker.memo_size(), 3)
            self.assertEqual(len(m.asked), 2)
            thinker.judge_belong(SHORT, ["f"], model=m)   # 書かせた答えは古い物として捨ててあるので聞き直す
            self.assertEqual(len(m.asked), 4)
            self.assertLessEqual(thinker.memo_size(), 3)

    def test_old_array_answers_still_read(self):
        # ask だけを持つ模型（配列で答える古い形の偽物）も、書かせた答えとして読む
        class ArrayOnly:
            def ask(self, system, text, max_tokens=64, one_line=True):
                return '["skirt"]'
        self.assertEqual(thinker.judge_belong(UNIFORM, ["skirt", "hat"], model=ArrayOnly()), {"skirt"})

    def test_no_items_no_call(self):
        m = Lister()
        self.assertEqual(thinker.judge_things(UNIFORM, [], model=m), set())
        self.assertEqual(thinker.judge_inventory(UNIFORM, [], model=m), set())
        self.assertEqual(m.asked, [])


class Words(unittest.TestCase):
    def test_request_parts(self):
        self.assertEqual(thinker.request_parts("1girl, (red scarf:1.2), school uniform、教室,, "),
                         ["1girl", "red scarf", "school uniform", "教室"])

    def test_listed_match(self):
        self.assertTrue(thinker.listed_match("pleated skirts", ["skirt"]))
        self.assertTrue(thinker.listed_match("skirt", ["pleated skirt"]))
        self.assertFalse(thinker.listed_match("school bag", ["school", "uniform"]))
        self.assertFalse(thinker.listed_match("glasses", ["glass"]))   # 複数形をそろえても別の物の語にしない
        self.assertFalse(thinker.listed_match("anything", ["a", "the"]))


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
            w.listing("system", "text", max_tokens=7)   # 書かせる問いは決まった答えに弱い繰り返しの罰だけ
            self.assertEqual((got["temperature"], got["repeat_penalty"], got["presence_penalty"], got["max_tokens"]),
                             (0.0, engine.LISTING_REPEAT, 0.0, 7))
            got.clear()
            w.ask("system", "text", max_tokens=9)   # 会話・訳の問いの抽選は変えない
            self.assertEqual((got["temperature"], got["repeat_penalty"], got["presence_penalty"]), (0.2, 1.3, 0.5))


if __name__ == "__main__":
    unittest.main()
