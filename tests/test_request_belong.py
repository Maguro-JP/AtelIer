"""頼んでいない物のうち「頼んだ物の一部か」の判断は、検品側に固定した定義（制服にはスカートが含まれる等）で決めず、
思考の模型がその回の頼みに照らして判断する（利用者の指示、2026-12-01: 検品用を作って固定するからぶつかる）。

tagger の読みだけを偽物にし、requestcheck.check を通して確かめる。思考の模型は test_thinker と同じ形の偽物"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))
sys.modules.setdefault("onnxruntime", types.ModuleType("onnxruntime"))   # check() は部品の有無だけ見る

import tagger  # noqa: E402
from atelier.ai import thinker  # noqa: E402
from atelier.qc import request_check as requestcheck  # noqa: E402


class Reply:
    def __init__(self, text):
        self.text = text

    def ask(self, system, text, max_tokens=64, one_line=True):
        return self.text


class Boom:
    def ask(self, system, text, max_tokens=64, one_line=True):
        raise RuntimeError("模型が答えなかった")


GOT_UNIFORM = {"skirt": 0.9, "pleated skirt": 0.8, "jacket": 0.7, "school uniform": 0.9, "hat": 0.6}
UNIFORM = "1girl, solo, red scarf, school uniform"


def run_check(tags, got, model):
    fake = types.SimpleNamespace(read=lambda path, threshold=0.35: dict(got),
                                 missing=lambda prompt, read: [], extras=tagger.extras)
    from PIL import Image
    # 試験を流す仕組み（scripts/run_tests.py）は検品を切って流す（ATELIER_CHECK=off）。この試験は検品そのものを見るので外す
    with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
        return requestcheck.check(Image.new("RGB", (8, 8), "white"), tags, model=model)


class BelongJudgment(unittest.TestCase):
    def test_uniform_skirt_judged_part_of_request_is_not_a_flaw(self):
        # (a) 制服を頼み、思考の模型がスカート・上着をその一部と判断したら、頼んでいない物に数えない
        res = run_check(UNIFORM, GOT_UNIFORM, Reply('["skirt", "pleated skirt", "jacket"]'))
        self.assertTrue(res["readable"])
        self.assertEqual(res["extra"], ["hat"])
        from atelier.ai import phases
        # 崩れにならないので、スカートには直しの世代を使わない
        self.assertEqual(phases._extra(res), ["頼んでいない: hat"])

    def test_model_may_judge_skirt_not_part_of_this_request(self):
        # 固定した表では守られていた物も、模型がその回の頼みでは一部でないと判断すれば数える。判断は模型がする
        res = run_check(UNIFORM, GOT_UNIFORM, Reply('[]'))
        self.assertEqual(res["extra"], ["skirt", "pleated skirt", "jacket", "hat"])

    def test_unrequested_item_still_counted(self):
        # (b) 頼みに無い物は、模型が一部と判断しなければ今まで通り数える
        got = {"white shirt": 0.85, "open shirt": 0.7, "bikini": 0.9, "beach": 0.8}
        res = run_check("1girl, white bikini, beach", got, Reply('[]'))
        self.assertEqual(res["extra"], ["white shirt", "open shirt"])

    def test_no_judgment_falls_back_to_the_read_words(self):
        # 模型が答えられないときは、固定した定義で埋めず、読めた語と頼みの語の突き合わせのまま返す。
        # 突き合わせのまま「数える」のが戻し先（2026-12-01 の決まり）。判断できなかったことを理由に全部通すと、
        # 判断の模型が落ちた回は頼んでいない物が検品をすり抜ける（0.1.84〜0.1.85 の数え落としを戻した）
        res = run_check(UNIFORM, GOT_UNIFORM, Boom())
        self.assertEqual(res["extra"], ["skirt", "pleated skirt", "jacket", "hat"])
        self.assertFalse(res["judged"])
        self.assertEqual(requestcheck.counted_extras(res), ["skirt", "pleated skirt", "jacket", "hat"])
        from atelier.ai import phases
        self.assertEqual(phases._extra(res), ["頼んでいない: skirt", "頼んでいない: pleated skirt",
                                              "頼んでいない: jacket", "頼んでいない: hat"])

    def test_judged_extras_are_counted(self):
        res = run_check(UNIFORM, GOT_UNIFORM, Reply('["skirt", "pleated skirt", "jacket"]'))
        self.assertTrue(res["judged"])
        self.assertEqual(requestcheck.counted_extras(res), ["hat"])


class JudgeBelong(unittest.TestCase):
    def test_unusable_reply_is_no_judgment(self):
        self.assertIsNone(thinker.judge_belong(UNIFORM, ["skirt"], model=Reply("分かりません")))

    def test_only_candidates_can_be_judged(self):
        got = thinker.judge_belong(UNIFORM, ["skirt"], model=Reply('["skirt", "castle"]'))
        self.assertEqual(got, {"skirt"})

    def test_no_candidates_needs_no_model(self):
        self.assertEqual(thinker.judge_belong("1girl", [], model=Boom()), set())


if __name__ == "__main__":
    unittest.main()
