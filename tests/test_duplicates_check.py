"""物の重複の検品（台帳 #3）: 同じ物が頼んだ数より多く描かれたことを、頼んでいない物とは別に数える。

信号は既にある 2 つを使う。タグの複数形の読み（tools/gen/tagger.duplicates。物差しは tools/gen/qc.py の
held_items と同じ実測）と、部品があるときだけ文字で物を探す検出器の数え（tools/gen/pieces.count_extra）。
「その数が頼みの一部か」は思考の模型にその回の頼みで判断させる（検品側に固定の定義を持たない。
2026-12-01 の決まり）。判断できなかった物は数える（判断できなかったことは合格ではない）。
測るのは頼んだ物の検品（request_check）で、直すのはアタリ（持ち物・服の所の描き直し）。
線画以降は測るだけで直さず、残った崩れにする（形・数の項目の既存の扱い）"""
import os
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))

from PIL import Image  # noqa: E402

import tagger  # noqa: E402  tools/gen/tagger.py
from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.qc import request_check as requestcheck  # noqa: E402
from tests import test_phases as tp  # noqa: E402


class Reply:
    """思考の模型の偽物。ask が決まった答えを返す（test_request_belong と同じ形）"""

    def __init__(self, text):
        self.text = text

    def ask(self, system, user, **kw):
        return self.text


class Boom:
    def ask(self, system, user, **kw):
        raise RuntimeError("模型が落ちた")


def run_check(tags, got, model=None):
    """タグの読みだけを偽物にし、requestcheck.check を通す（test_request_belong と同じ作り）"""
    fake = types.SimpleNamespace(read=lambda path, threshold=0.35: dict(got),
                                 missing=lambda prompt, g: [],
                                 extras=tagger.extras,
                                 duplicates=tagger.duplicates)
    with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), \
            mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
        return requestcheck.check(Image.new("RGB", (8, 8), "white"), tags, model=model)


class TaggerDuplicatesTest(unittest.TestCase):
    def test_dual_wielding_read_as_duplication(self):
        # 剣を両手に 1 本ずつ描いた絵で dual wielding が 0.25〜0.3 で読めた（tools/gen/tagger.py の実測）
        self.assertEqual(tagger.duplicates("1girl, holding sword", {"dual wielding": 0.3, "sword": 0.9}), ["dual wielding"])
        self.assertEqual(tagger.duplicates("1girl, holding sword", {"dual wielding": 0.1, "sword": 0.9}), [])

    def test_multiple_things_need_a_stronger_read(self):
        self.assertEqual(tagger.duplicates("1girl, cup", {"multiple cups": 0.45, "cup": 0.9}), ["multiple cups"])
        self.assertEqual(tagger.duplicates("1girl, cup", {"multiple cups": 0.3, "cup": 0.9}), [])

    def test_asked_multiplicity_is_not_a_candidate(self):
        # 頼み自体が複数を頼んでいれば、複数形の読みは崩れの候補にしない（tools/gen/qc.py の held_items と同じ見方）
        self.assertEqual(tagger.duplicates("1girl, two swords", {"dual wielding": 0.3}), [])
        self.assertEqual(tagger.duplicates("1girl, multiple swords", {"multiple swords": 0.5}), [])


class DuplicatesCheckTest(unittest.TestCase):
    def test_dual_wielding_counted_as_duplication_not_extra(self):
        res = run_check("1girl, knight, holding sword", {"1girl": 0.9, "sword": 0.9, "dual wielding": 0.3}, model=Reply("[]"))
        self.assertEqual(res["duplicates"], ["dual wielding"])
        self.assertEqual(res["extra"], [], "重複は頼んでいない物とは別に数える（二重に数えない）")
        self.assertEqual(requestcheck.counted_duplicates(res), ["dual wielding"])
        self.assertEqual(res["duplicates_avoid"], ["dual wielding"], "タグの形の重複だけを描かない物に足せる")

    def test_judged_multiplicity_is_not_a_flaw(self):
        # 二刀流のように、数が頼みの一部なら崩れにしない。判断はその回の頼みに照らして思考の模型がする
        res = run_check("1girl, dual-wielding swordsman", {"sword": 0.9, "multiple swords": 0.5},
                        model=Reply('["multiple swords"]'))
        self.assertEqual(res["duplicates"], [])
        self.assertEqual(res["dup_belong"], ["multiple swords"])

    def test_unjudged_duplication_is_counted(self):
        # 判断できなかった物を通すと、判断の模型が落ちた回は検品がすり抜ける。突き合わせのまま数える
        res = run_check("1girl, holding sword", {"sword": 0.9, "multiple swords": 0.5}, model=Boom())
        self.assertEqual(res["duplicates"], ["multiple swords"])
        self.assertFalse(res["dup_judged"])

    def test_detector_reason_counted_but_not_an_avoid_word(self):
        # 検出器の数え（文章の理由）は崩れとして数えるが、描く模型への避け言葉にはしない
        reason = "bag が 2 か所に描かれている（頼んだのは 1 つ。別々の物か、1 つが途中で切れて分かれた）"
        with mock.patch.object(requestcheck, "_detector_duplicates", lambda path, tags: [reason]):
            res = run_check("1girl, bag", {"1girl": 0.9, "bag": 0.9}, model=Reply("[]"))
        self.assertEqual(res["duplicates"], [reason])
        self.assertEqual(res["duplicates_avoid"], [])

    def test_detector_absent_means_tag_signal_only(self):
        # 部品（検出器）が無ければタグの読みだけで見る。落ちた理由で検品全体を止めない
        self.assertEqual(requestcheck._detector_duplicates(str(ROOT / "tests" / "test_duplicates_check.py"), "1girl, bag"), [])

    def test_phases_words_and_items(self):
        res = run_check("1girl, knight, holding sword", {"1girl": 0.9, "sword": 0.9, "dual wielding": 0.3}, model=Reply("[]"))
        self.assertEqual(phases._duplicates(res), ["物の重複: dual wielding"])
        self.assertEqual(items.item_of("物の重複: dual wielding"), "物の重複")
        self.assertIn("物の重複", items.SHAPE_ITEMS)   # 線画以降は直さず残った崩れにする側
        self.assertIn("物の重複", items.PHASE_ITEMS[1])   # サムネイルで測る
        self.assertIn("物の重複", items.PHASE_ITEMS[2])   # アタリで測って直す


class DuplicatesRunTest(unittest.TestCase):
    """工程を通す試験: 重複が最後まで崩れとして残り、アタリで直しが試される"""

    def draw(self, req):
        painter = tp.Painter()
        C = tp.hand_only_checks(bad_times=0)
        C.request = staticmethod(lambda image, prompt: dict(req))
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, say=said.append)
        return got

    def test_duplication_stays_counted_and_is_mended_at_atari(self):
        req = {"readable": True, "missing": [], "extra": [], "duplicates": ["dual wielding"], "people": [], "body": []}
        got = self.draw(req)
        self.assertTrue(any("物の重複: dual wielding" in f for f in got["left"]), got["left"])
        mended = [m["item"] for r in got["history"] for m in r.get("mends", [])]
        self.assertIn("物の重複", mended, got["history"])


if __name__ == "__main__":
    unittest.main()
