"""頼んでいない物の棚卸しは、読めた物を全部数える（decisions の 2026-12-02「頼んでいない物は、読めた物は全部、
崩れとして数える」、検品から崩れを逃がさない決まり）。

棚卸し（tools/gen/tagger.inventory）は、次の 3 つで読めた物を数え落としていた。
1. 確からしさの高い順に上限の件数で打ち切っていた。アニメ絵では髪・目・表情・服のタグが上に並ぶので、
   枠が埋まり、低めに読めた椅子・鉢植え・猫が候補に入らなかった。
2. 物の名前ではないタグ（構図・質感）を外す語を部分一致で見ていたので、heart（art）、shotgun（shot）、
   flashlight（light）、drink（ink）、bodysuit（body）のような物の名前まで捨てていた。
3. 頼みの文字列に部分一致する読みを外していたので、cat ears を頼んで描かれた猫（cat）が数えられなかった。
頼みの一部か・場所に当たり前かは思考の模型がその回の頼みで判断し、判断できなければ突き合わせのまま数える。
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
from atelier.ai import thinker  # noqa: E402
from atelier.qc import request_check as requestcheck  # noqa: E402

# アニメ絵の読みの形: 髪・目・表情・服の属性のタグが上に並び、物は低めに読める
ATTRIBUTES = {"1girl": 0.99, "solo": 0.98, "long hair": 0.95, "smile": 0.93, "blue eyes": 0.92,
              "looking at viewer": 0.9, "simple background": 0.9, "white background": 0.88, "open mouth": 0.85,
              "blush": 0.84, "bangs": 0.8, "brown hair": 0.79, "white shirt": 0.75, "pleated skirt": 0.74,
              "school uniform": 0.73, "skirt": 0.72, "shirt": 0.7, "long sleeves": 0.68, "bow": 0.66,
              "hair ornament": 0.6, "closed mouth": 0.55, "standing": 0.5}
THINGS = {"chair": 0.45, "potted plant": 0.42, "cat": 0.40}


class Reply:
    """思考の模型の偽物。ask が決まった答えを返す"""

    def __init__(self, text):
        self.text = text

    def ask(self, system, user, **kw):
        return self.text


class Boom:
    def ask(self, system, user, **kw):
        raise RuntimeError("模型が落ちた")


def run_check(tags, got, model):
    """タグの読みだけを偽物にし、本物の requestcheck.check（inventory_of）を通す"""
    fake = types.SimpleNamespace(read=lambda path, threshold=0.35: dict(got),
                                 missing=lambda prompt, g: [],
                                 extras=tagger.extras,
                                 duplicates=tagger.duplicates,
                                 unknown=lambda prompt: [],
                                 inventory=tagger.inventory)
    with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), \
            mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
        return requestcheck.check(Image.new("RGB", (8, 8), "white"), tags, model=model)


class InventoryNotCappedTest(unittest.TestCase):
    def test_things_read_below_many_attributes_are_candidates(self):
        got = {**ATTRIBUTES, **THINGS}
        out = tagger.inventory("1girl, school uniform", got)
        for t in THINGS:
            self.assertIn(t, out, "属性のタグで枠が埋まっても、読めた物は候補に残す")
        self.assertEqual(out, sorted(out, key=lambda t: -got[t]), "確からしさの高い順に並べる")

    def test_many_things_are_all_candidates(self):
        got = {f"thing number {i:02d}": 0.9 - i * 0.01 for i in range(30)}
        self.assertEqual(len(tagger.inventory("1girl", got)), 30)

    def test_check_counts_things_when_thinker_cannot_judge(self):
        # 判断できなかった回は突き合わせのまま数える。数え落とさない
        res = run_check("1girl, school uniform", {**ATTRIBUTES, **THINGS}, model=Boom())
        self.assertFalse(res["inv_judged"])
        for t in THINGS:
            self.assertIn(t, res["inventory"])

    def test_check_counts_things_the_thinker_does_not_place_in_the_request(self):
        belong = [t for t in ATTRIBUTES if t not in ("1girl", "solo", "simple background", "white background")]
        res = run_check("1girl, school uniform", {**ATTRIBUTES, **THINGS}, model=Reply(json.dumps(belong)))
        self.assertEqual(res["inventory"], list(THINGS))
        self.assertEqual(requestcheck.counted_inventory(res), list(THINGS))


class InventoryWholeWordsTest(unittest.TestCase):
    def test_thing_names_containing_skip_words_are_candidates(self):
        names = ["heart", "shotgun", "flashlight", "lighthouse", "drink", "pink bow", "bodysuit", "triangle"]
        got = {t: 0.6 for t in names}
        self.assertEqual(sorted(tagger.inventory("1girl", got)), sorted(names))

    def test_non_thing_tags_are_still_left_out(self):
        got = {"simple background": 0.9, "upper body": 0.9, "cowboy shot": 0.9, "monochrome": 0.9,
               "lineart": 0.9, "chair": 0.5}
        self.assertEqual(tagger.inventory("1girl", got), ["chair"])

    def test_read_word_inside_an_asked_word_is_a_candidate(self):
        # cat ears の cat は耳の形の言い方で、猫そのものは頼んでいない。cathedral の中の cat も同じ
        self.assertEqual(tagger.inventory("1girl, cat ears", {"cat ears": 0.9, "cat": 0.6}), ["cat"])
        self.assertEqual(tagger.inventory("1girl, cathedral", {"cat": 0.6}), ["cat"])

    def test_asked_thing_itself_is_not_a_candidate(self):
        # 頼んだ物そのもの（持ち方・色・置き場の言い方の付いた頼み）は描けている物なので、頼んでいない物と言わない
        self.assertEqual(tagger.inventory("1girl, holding sword", {"sword": 0.9}), [])
        self.assertEqual(tagger.inventory("1girl, red scarf", {"scarf": 0.9}), [])
        self.assertEqual(tagger.inventory("1girl, sword on back", {"sword": 0.9}), [])
        self.assertEqual(tagger.inventory("1girl, sitting on chair in a cafe", {"chair": 0.9}), [])
        self.assertEqual(tagger.inventory("1girl, chair", {"chair": 0.9}), [])
        self.assertEqual(tagger.inventory("1girl, holding sword", {"holding": 0.9}), [], "頼んだ動きそのもの")
        self.assertEqual(tagger.inventory("1girl, red_scarf", {"scarf": 0.9}), [], "下線で書いた頼み")

    def test_words_cut_out_of_asked_words_are_candidates(self):
        # 頼みの語の中に入っているだけの読み（scar の car、street の tree、window の wind）は、頼んだ物ではない
        got = {"car": 0.6, "tree": 0.6, "wind": 0.6}
        self.assertEqual(sorted(tagger.inventory("1girl, scar, city street, window", got)), ["car", "tree", "wind"])


class Truncating:
    """答えを max_tokens の文字数で切る偽物（1 トークンが 1 文字という一番短い見積もり）。
    候補を全部「頼みの一部」と答える"""

    def __init__(self):
        self.max_tokens = None

    def ask(self, system, user, max_tokens=64, one_line=True):
        self.max_tokens = max_tokens
        return json.dumps(json.loads(user)["items"])[:max_tokens]


class InventoryJudgeFitsAllTest(unittest.TestCase):
    def test_answer_listing_every_candidate_is_not_cut(self):
        # 候補を全部渡すので、思考の模型が全部を頼みの一部と答えても、答えが途中で切れてはいけない。
        # 切れると判断できなかった扱いになり、頼みの一部の物（髪や目の属性など）まで崩れに数える
        cands = [f"thing number {i:02d}" for i in range(40)]
        model = Truncating()
        self.assertEqual(thinker.judge_inventory("1girl", cands, model=model), set(cands))


if __name__ == "__main__":
    unittest.main()
