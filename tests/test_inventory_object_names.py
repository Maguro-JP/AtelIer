"""物の名前ではないタグ（SKIP の構図・光・画風の語）を外すとき、その語を含む物の名前を捨てない（decisions の
2026-12-02「頼んでいない物は、読めた物は全部、崩れとして数える」）。

SKIP の語が名前の飾りに付いているだけの物（body armor の body、sheet music の sheet、light machine gun の light）、
語彙が括弧で物と分けている名前（painting (object)、palette (object)）、SKIP の語に名前が付いた複合語（sketchbook の book、語尾の変化を挟んだ anglerfish の fish）は
物の名前なので、頼んでいなければ候補に残す。括弧が描き方を指す名前（painting (medium)、hatching (texture)）と、
飾りの後ろが名前にならない光・画風の言い方（light rays、traditional media）は、今までどおり外す。

前は部分一致で全部外れていたので、候補に戻した物の名前の一部（頼んだ smile を淡く描いた light smile の smile、
頼んだ bodysuit を黒く描いた black bodysuit の bodysuit）を頼んでいれば、頼んだ物が描けているとみる
（描けている物を「頼んでいない」と言わない、2026-12-01）。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))

import tagger  # noqa: E402  tools/gen/tagger.py

# どれも本物の wd-vit-tagger-v3 の selected_tags.csv にある名前
OBJECTS = ("painting (object)", "palette (object)", "sketchbook", "body armor", "light machine gun", "sheet music",
           "martial arts belt", "lightning bolt hair ornament", "anglerfish")
NOT_THINGS = ("painting (medium)", "hatching (texture)", "traditional media", "light rays", "light particles",
              "upper body", "looking at viewer", "sunlight", "backlighting", "screentones", "retro artstyle")
VOCAB = OBJECTS + NOT_THINGS + ("book", "armor", "machine gun", "gun", "music", "belt", "hair ornament", "bolt", "ornament",
                                "smile", "light smile", "bodysuit", "black bodysuit", "sun", "chair", "fish")


class WithVocabulary(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(tagger, "_lexicon", lambda: tagger._lexicon_of(VOCAB))
        patch.start()
        self.addCleanup(patch.stop)


class ObjectNamesWithSkipWordsTest(WithVocabulary):
    def test_object_names_with_skip_words_are_candidates(self):
        got = {t: 0.6 for t in OBJECTS}
        self.assertEqual(sorted(tagger.inventory("1girl", got)), sorted(OBJECTS))

    def test_non_thing_tags_are_still_left_out(self):
        got = {**{t: 0.9 for t in NOT_THINGS}, "chair": 0.5}
        self.assertEqual(tagger.inventory("1girl", got), ["chair"])


class AskedPartOfObjectNameTest(WithVocabulary):
    def test_object_name_whose_asked_part_is_drawn_is_not_a_candidate(self):
        for prompt, t in (("1girl, painting", "painting (object)"), ("1girl, hair ornament", "lightning bolt hair ornament"),
                          ("1girl, armor", "body armor"), ("1girl, smile", "light smile"),
                          ("1girl, bodysuit", "black bodysuit")):
            with self.subTest(tag=t):
                self.assertEqual(tagger.inventory(prompt, {t: 0.9}), [])


if __name__ == "__main__":
    unittest.main()
