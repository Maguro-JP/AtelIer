"""名前の付けられない物が描かれた側の検品・第1段（設計: docs の unnamed-object-check-design、案A の全量棚卸し）。

タガーは語彙内のタグを全量読んでいるのに、頼んでいない物の候補は見張り表（EXTRA_WATCH、服・持ち物
約50語）に当たる物だけだった。椅子・木・動物のように名前は付いているのに表に無い物は、頼んでいなくても
黙って捨てられていた（漏れA）。ここでは絞りをやめ、読めた全タグを候補にして、思考の模型がその回の
頼みに照らして仕分ける（頼みの一部／頼みの場所に当たり前にある物／どちらでもない）。
「物の名前かどうか」の線引きも、数の意味と同じく検品側に固定した定義を持たず、思考の模型の判断に寄せる
（2026-12-01 の決まり）。判断できなかった物は合格にせず数える（既存の extra と同じ決まり）。
直しは既存の頼んでいない物と同じ経路（描かない物に足し、アタリで囲んで消して描き直す。項目も「頼んだ物」）。
測るのは頼んだ物の検品（request_check）で、結果は extra とは別の欄（inventory）に分けて出す"""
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
from atelier.qc import manual_check  # noqa: E402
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
    """タグの読みだけを偽物にし、requestcheck.check を通す（test_duplicates_check と同じ作り）"""
    fake = types.SimpleNamespace(read=lambda path, threshold=0.35: dict(got),
                                 missing=lambda prompt, g: [],
                                 extras=tagger.extras,
                                 duplicates=tagger.duplicates,
                                 unknown=lambda prompt: [],
                                 inventory=tagger.inventory)
    with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), \
            mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
        return requestcheck.check(Image.new("RGB", (8, 8), "white"), tags, model=model)


class TaggerInventoryTest(unittest.TestCase):
    def test_unwatched_thing_is_a_candidate(self):
        # 見張り表に無い頼んでいない物（椅子）が、いままでの extras では捨てられていた
        got = {"1girl": 0.9, "chair": 0.5, "sword": 0.9}
        self.assertEqual(tagger.extras("1girl, holding sword", got), [])
        self.assertEqual(tagger.inventory("1girl, holding sword", got), ["chair"])

    def test_weak_read_is_not_a_candidate(self):
        # 棚卸しの下限は見張り表より高めに置く（候補が増える分、仕分けの質に依存するため。設計の緩和策）
        self.assertEqual(tagger.inventory("1girl", {"chair": 0.3}), [])
        self.assertEqual(tagger.inventory("1girl", {"chair": 0.35}), ["chair"])

    def test_asked_tag_is_not_a_candidate(self):
        self.assertEqual(tagger.inventory("1girl, chair", {"chair": 0.9}), [])

    def test_non_thing_tags_are_not_candidates(self):
        # 構図・質感のタグ（物の名前ではないタグ）は、既存の SKIP と同じ種類の除外だけをする
        got = {"simple background": 0.9, "monochrome": 0.9, "chair": 0.5}
        self.assertEqual(tagger.inventory("1girl", got), ["chair"])

    def test_people_and_duplication_tags_are_not_candidates(self):
        # 人数は people()、物の重複は duplicates() が数える。二重に数えない
        got = {"2girls": 0.9, "multiple views": 0.8, "dual wielding": 0.3, "chair": 0.5}
        self.assertEqual(tagger.inventory("1girl", got), ["chair"])

    def test_candidates_are_capped_by_confidence(self):
        got = {f"thing{i:02d}": 0.9 - i * 0.01 for i in range(20)}
        out = tagger.inventory("1girl", got)
        self.assertEqual(len(out), tagger.INVENTORY_MOST)
        self.assertEqual(out[0], "thing00")   # 確からしさの高い順に残す


class InventoryCheckTest(unittest.TestCase):
    def test_unwatched_unasked_thing_is_counted(self):
        res = run_check("1girl, knight, holding sword", {"1girl": 0.9, "sword": 0.9, "chair": 0.5}, model=Reply("[]"))
        self.assertEqual(res["inventory"], ["chair"])
        self.assertEqual(res["extra"], [], "見張り表の頼んでいない物とは別の欄に出す")
        self.assertEqual(requestcheck.counted_inventory(res), ["chair"])
        self.assertIn("棚卸し", requestcheck.summary(res))

    def test_thing_belonging_to_the_request_is_not_a_flaw(self):
        # 頼みの一部（腰掛けるための椅子など）かは、思考の模型がその回の頼みで判断する
        res = run_check("1girl, sitting in a cafe", {"1girl": 0.9, "chair": 0.6}, model=Reply('["chair"]'))
        self.assertEqual(res["inventory"], [])
        self.assertEqual(res["inv_belong"], ["chair"])

    def test_thing_natural_to_the_scene_is_not_a_flaw(self):
        # 頼んだ場所に当たり前にある物（海辺の海など）も、頼みの一部と同じ側に仕分ける
        res = run_check("1girl, beach", {"1girl": 0.9, "sea": 0.8, "chair": 0.5}, model=Reply('["sea"]'))
        self.assertEqual(res["inventory"], ["chair"])
        self.assertEqual(res["inv_belong"], ["sea"])

    def test_unjudged_thing_is_counted(self):
        # 判断できなかった物を通すと、判断の模型が落ちた回は検品がすり抜ける。突き合わせのまま数える
        res = run_check("1girl, knight", {"1girl": 0.9, "chair": 0.5}, model=Boom())
        self.assertEqual(res["inventory"], ["chair"])
        self.assertFalse(res["inv_judged"])

    def test_watched_extra_is_not_counted_twice(self):
        # 見張り表の頼んでいない物は extra で数え、棚卸しでは二重に数えない
        res = run_check("1girl, school uniform", {"1girl": 0.9, "skirt": 0.9, "chair": 0.5}, model=Reply("[]"))
        self.assertEqual(res["extra"], ["skirt"])
        self.assertEqual(res["inventory"], ["chair"])

    def test_duplication_candidate_is_not_in_inventory(self):
        res = run_check("1girl, holding sword", {"1girl": 0.9, "sword": 0.9, "dual wielding": 0.3}, model=Reply("[]"))
        self.assertEqual(res["duplicates"], ["dual wielding"])
        self.assertEqual(res["inventory"], [])

    def test_manual_check_reports_inventory(self):
        # 手で呼ぶ検品（manual_check）も同じ経路で棚卸しを出す
        fake = types.SimpleNamespace(read=lambda path, threshold=0.35: {"1girl": 0.9, "chair": 0.5},
                                     missing=lambda prompt, g: [],
                                     extras=tagger.extras,
                                     duplicates=tagger.duplicates,
                                     unknown=lambda prompt: [],
                                     inventory=tagger.inventory)
        with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), \
                mock.patch("atelier.ai.thinker.judge_inventory", lambda prompt, cands, model="auto": set()), \
                mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
            _got, req = manual_check._tags(Image.new("RGB", (8, 8), "white"), "1girl, knight")
        self.assertEqual(req["inventory"], ["chair"])
        self.assertTrue(any("chair" in line for line in manual_check.unplaced({"request": req})))


class InventoryPhasesTest(unittest.TestCase):
    def test_phases_words_and_item(self):
        res = {"readable": True, "inventory": ["chair"]}
        self.assertEqual(phases._inventory(res), ["頼んでいない: chair"])
        # 直しは頼んでいない物と同じ経路なので、項目も「頼んでいない物」に入る（描かれていない物とは別の項目）
        self.assertEqual(items.item_of("頼んでいない: chair"), "頼んでいない物")
        self.assertEqual(phases._inventory({"readable": False, "inventory": ["chair"]}), [])


class InventoryRunTest(unittest.TestCase):
    """工程を通す試験: 棚卸しの崩れが最後まで残り、アタリで「頼んでいない物」の直しが試される"""

    def draw(self, req):
        painter = tp.Painter()
        C = tp.hand_only_checks(bad_times=0)
        C.request = staticmethod(lambda image, prompt: dict(req))
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, say=said.append)
        return got

    def test_inventory_flaw_stays_counted_and_is_mended_at_atari(self):
        req = {"readable": True, "missing": [], "extra": [], "inventory": ["chair"], "people": [], "body": []}
        got = self.draw(req)
        self.assertTrue(any("頼んでいない: chair" in f for f in got["left"]), got["left"])
        mended = [m["item"] for r in got["history"] for m in r.get("mends", [])]
        self.assertIn("頼んでいない物", mended, got["history"])


if __name__ == "__main__":
    unittest.main()
