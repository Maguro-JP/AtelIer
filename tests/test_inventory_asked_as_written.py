"""頼んだとおりに描けている物を、棚卸し（tools/gen/tagger.inventory）が「頼んでいない」と数えない（F43、
decisions の 2026-12-01「描けている物を頼んでいないと言わない」）。

棚卸しは読めた物を全部数える（2026-12-02）。ただし、頼みに書いたタグそのものや、その複数形まで候補に入れると、
思考の模型が判断できない回に、描けている物を「頼んでいない」として直しに回す。前の部分一致で外れていた次の形は、
語の作りで見るようになっても外れたままでなければならない。
- タグの名前そのものに括弧や句点が入る物（bow (weapon)、orange (fruit)、monkey d. luffy）と、記号だけの名前（:d、^ ^）。
  AtelIer の訳の表は「弓」を bow (weapon) に訳すので、日本語の頼みから来る頼みにも入る。
- 単数のタグを複数形で頼んだ物（cookies の cookie、buses の bus、tomatoes の tomato、bikinis の bikini）。
"""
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
from atelier.qc import request_check as requestcheck  # noqa: E402

# どれも本物の wd-vit-tagger-v3 の selected_tags.csv にある名前（下線は空白にしてある。読めたタグと同じ書き方）
AS_WRITTEN = ("bow (weapon)", "holding bow (weapon)", "orange (fruit)", "keyboard (computer)", "egg (food)",
              "star (symbol)", "artoria pendragon (fate)", "monkey d. luffy", ":d", "^ ^", "> <")
SINGULAR = ("cookie", "zombie", "bikini", "bus", "tomato", "potato", "flower", "book", "chair")
VOCAB = AS_WRITTEN + SINGULAR + ("holding", "cat", "cat ears", "sun", "sunflower", "sword", "holding sword")


class WithVocabulary(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(tagger, "_lexicon", lambda: tagger._lexicon_of(VOCAB))
        patch.start()
        self.addCleanup(patch.stop)


class Boom:
    """思考の模型が落ちる回（判断できないので、棚卸しは突き合わせのまま数える）"""

    def ask(self, system, user, **kw):
        raise RuntimeError("模型が落ちた")


def run_check(tags, got):
    fake = types.SimpleNamespace(read=lambda path, threshold=0.35: dict(got),
                                 missing=lambda prompt, g: [],
                                 extras=tagger.extras,
                                 duplicates=tagger.duplicates,
                                 unknown=lambda prompt: [],
                                 inventory=tagger.inventory,
                                 inventory_in_request=tagger.inventory_in_request)
    with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), \
            mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
        return requestcheck.check(Image.new("RGB", (8, 8), "white"), tags, model=Boom())


class AskedAsWrittenTest(WithVocabulary):
    def test_tag_requested_as_written_is_not_a_candidate(self):
        for t in AS_WRITTEN:
            with self.subTest(tag=t):
                self.assertEqual(tagger.inventory(f"1girl, {t}", {t: 0.9}), [])
                self.assertEqual(tagger.inventory(f"1girl, {t.replace(' ', '_')}", {t: 0.9}), [], "下線で書いた頼み")

    def test_tag_inside_a_longer_request_phrase_is_not_a_candidate(self):
        got = {"bow (weapon)": 0.9, "holding bow (weapon)": 0.8}
        self.assertEqual(tagger.inventory("1girl, holding bow (weapon)", got), [])
        self.assertEqual(tagger.inventory("1girl, monkey d. luffy, smiling", {"monkey d. luffy": 0.9}), [])

    def test_translated_japanese_request_does_not_make_the_bow_unasked(self):
        from atelier.words.japanese_terms import tags_from
        prompt = ", ".join(tags_from("弓を持った女の子"))
        self.assertEqual(tagger.inventory(prompt, {"bow (weapon)": 0.9}), [])

    def test_check_path_does_not_report_the_asked_bow_as_unasked(self):
        # 思考の模型が落ちる回に、本物の check から棚卸しの崩れの言葉（phases._inventory）まで流す。
        # 頼んでいない椅子も読ませ、判断の模型が呼ばれて落ちる回にする
        from atelier.ai import phases
        res = run_check("1girl, holding bow (weapon)",
                        {"1girl": 0.99, "bow (weapon)": 0.9, "holding bow (weapon)": 0.8, "chair": 0.5})
        self.assertFalse(res["inv_judged"])
        self.assertEqual(phases._inventory(res), ["頼んでいない: chair"])


class AskedInPluralTest(WithVocabulary):
    def test_singular_tag_requested_in_plural_is_not_a_candidate(self):
        for plural, singular in (("cookies", "cookie"), ("zombies", "zombie"), ("bikinis", "bikini"), ("buses", "bus"),
                                 ("tomatoes", "tomato"), ("potatoes", "potato"), ("flowers", "flower"), ("books", "book"),
                                 ("chairs", "chair")):
            with self.subTest(plural=plural):
                self.assertEqual(tagger.inventory(f"1girl, {plural}", {singular: 0.9}), [])
                self.assertEqual(tagger.inventory(f"1girl, holding {plural}", {singular: 0.9}), [])

    def test_read_word_cut_out_of_an_asked_word_is_left_to_the_thinker(self):
        # 複数形の語尾を見るのは s と es だけ。語の中にたまたま入った読み（busy の bus）は頼んだ物そのものとは決まらないので、
        # 突き合わせでは数えず、思考の模型に決めさせる
        self.assertEqual(tagger.inventory("1girl, busy street", {"bus": 0.6}), [])
        self.assertEqual(tagger.inventory_in_request("1girl, busy street", {"bus": 0.6}), ["bus"])
        self.assertEqual(tagger.inventory_in_request("1girl, buses", {"bus": 0.6}), [], "複数形の頼みは頼んだ物そのもの")


if __name__ == "__main__":
    unittest.main()
