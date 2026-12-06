"""棚卸し（tools/gen/tagger.inventory）で、頼みの文字列の中にある読みをどう数えるか（decisions の 2026-12-01
「判断できないときは定義で埋めず、読めた語と頼みの語の突き合わせのまま返す」と「描けている物を頼んでいないと言わない」、
2026-12-02「頼んでいない物は、読めた物は全部、崩れとして数える」）。

頼みの文字列の中にある読み（sunflower field の sunflower と flower、handgun の gun、bookshelf の book）は、
頼んだ物か、頼んだ物の一部か、別の物か（cat ears の cat、scar の car）を、思考の模型がその回の頼みで判断する。
思考の模型が判断できない回（模型が落ちた回と、言葉の模型が無い利用者の毎回）は、突き合わせのまま
「頼みの文字列にある読みは頼んだ物」とみて数えない。数えると、頼んだ物を「頼んでいない」として直しに回し、
AI モードでは描かない物に足して、頼んだ sunflower field の sunflower を打ち消して描き直す。

頼みにそのまま書いた物（holding sword の sword）は、思考の模型にも渡さない。答えから落ちると頼んだ物を描かない物に
足すことになり、前は伝わっていた頼みが伝わらなくなるため。
"""
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))

from PIL import Image  # noqa: E402

import tagger  # noqa: E402  tools/gen/tagger.py
from atelier.ai import phases  # noqa: E402
from atelier.qc import request_check as requestcheck  # noqa: E402

# どれも本物の wd-vit-tagger-v3 の selected_tags.csv にある名前（children・holding handgun は語彙に無いので入れない）
VOCAB = ("sunflower", "sunflower field", "flower", "flower field", "field", "handgun", "gun", "holding", "holding gun",
         "book", "book stack", "bookshelf", "shelf", "night", "night sky", "sky", "child", "strawberry",
         "strawberry shortcake", "car", "car interior", "interior", "cat", "cat ears", "chair", "sword", "holding sword",
         "scar", "sun")

# 頼みの文字列の中にある読み。どれも前（部分一致）は頼んだ物とみて数えていなかった
IN_REQUEST = (("1girl, sunflower field", ("sunflower", "flower")),
              ("1girl, holding handgun", ("gun",)),
              ("1girl, flower field", ("flower",)),
              ("1girl, book stack", ("book",)),
              ("1girl, bookshelf", ("book",)),
              ("1girl, night sky", ("night",)),
              ("children", ("child",)),
              ("1girl, strawberry shortcake", ("strawberry",)),
              ("1girl, car interior", ("car",)))


class WithVocabulary(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(tagger, "_lexicon", lambda: tagger._lexicon_of(VOCAB))
        patch.start()
        self.addCleanup(patch.stop)


class Boom:
    """思考の模型が落ちる回"""

    def ask(self, system, user, **kw):
        raise RuntimeError("模型が落ちた")


class Reply:
    """思考の模型の偽物。決まった答えを返し、渡された候補を覚える"""

    def __init__(self, text):
        self.text, self.items = text, None

    def ask(self, system, user, **kw):
        self.items = json.loads(user)["items"]
        return self.text


def run_check(tags, got, model):
    """タグの読みだけを偽物にし、本物の requestcheck.check（inventory_of）を通す。棚卸しは本物の tagger の関数"""
    fake = types.SimpleNamespace(read=lambda path, threshold=0.35: dict(got),
                                 missing=lambda prompt, g: [],
                                 extras=tagger.extras,
                                 duplicates=tagger.duplicates,
                                 unknown=lambda prompt: [],
                                 inventory=tagger.inventory,
                                 inventory_in_request=tagger.inventory_in_request)
    with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), \
            mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
        return requestcheck.check(Image.new("RGB", (8, 8), "white"), tags, model=model)


class UnjudgedRoundTest(WithVocabulary):
    """判断できない回は突き合わせのまま。頼みの文字列にある読みは頼んだ物とみて、崩れにしない"""

    def check_unjudged(self, model):
        for prompt, read in IN_REQUEST:
            with self.subTest(prompt=prompt):
                got = {"1girl": 0.99, **{t: 0.8 for t in read}, "chair": 0.5}
                res = run_check(prompt, got, model=model)
                self.assertFalse(res["inv_judged"])
                # 頼んでいない椅子だけが崩れになる（棚卸しは止まっていない）
                self.assertEqual(phases._inventory(res), ["頼んでいない: chair"])
                self.assertEqual(requestcheck.counted_inventory(res), ["chair"], "描かない物に足すのは椅子だけ")

    def test_thinker_falls(self):
        self.check_unjudged(Boom())

    def test_no_language_model(self):
        # 言葉の模型が無い利用者は、毎回この回になる
        self.check_unjudged(None)


class JudgedRoundTest(WithVocabulary):
    """判断できた回は、頼みの文字列にある読みも思考の模型に渡し、頼みの一部と判断されなかった物を数える"""

    def test_cat_of_cat_ears_is_counted_when_judged_not_asked(self):
        thinker = Reply("[]")
        res = run_check("1girl, cat ears", {"1girl": 0.99, "cat ears": 0.9, "cat": 0.6}, model=thinker)
        self.assertIn("cat", thinker.items)
        self.assertEqual(requestcheck.counted_inventory(res), ["cat"])

    def test_car_inside_scar_is_counted_when_judged_not_asked(self):
        res = run_check("1girl, scar", {"1girl": 0.99, "scar": 0.9, "car": 0.6}, model=Reply("[]"))
        self.assertEqual(requestcheck.counted_inventory(res), ["car"])

    def test_words_the_thinker_places_in_the_request_are_not_counted(self):
        thinker = Reply(json.dumps(["sunflower field", "sunflower", "flower"]))
        got = {"1girl": 0.99, "sunflower field": 0.9, "sunflower": 0.8, "flower": 0.7, "chair": 0.5}
        res = run_check("1girl, sunflower field", got, model=thinker)
        self.assertTrue(res["inv_judged"])
        self.assertEqual(requestcheck.counted_inventory(res), ["chair"])
        self.assertEqual(sorted(res["inv_belong"]), ["flower", "sunflower"])

    def test_thing_written_as_requested_is_not_left_to_the_thinker(self):
        # 頼みにそのまま書いた物は、思考の模型が答えから落としても頼んでいないと数えない
        for prompt, t in (("1girl, holding sword", "sword"), ("1girl, chair", "chair"), ("1girl, cat ears", "cat ears")):
            with self.subTest(prompt=prompt):
                thinker = Reply("[]")
                res = run_check(prompt, {"1girl": 0.99, t: 0.9, "flower": 0.5}, model=thinker)
                self.assertNotIn(t, thinker.items)
                self.assertEqual(requestcheck.counted_inventory(res), ["flower"])


class TaggerSplitTest(WithVocabulary):
    def test_inventory_leaves_words_in_request_to_the_thinker(self):
        # inventory は突き合わせで数える物（判断できない回に数える物）、inventory_in_request は思考の模型に決めさせる物
        for prompt, read in IN_REQUEST:
            with self.subTest(prompt=prompt):
                got = {t: 0.8 for t in read}
                self.assertEqual(tagger.inventory(prompt, got), [])
                self.assertEqual(sorted(tagger.inventory_in_request(prompt, got)), sorted(read))


if __name__ == "__main__":
    unittest.main()
