"""AI の補完の指示（atelier/ai/thinker.complement）が、決まった表から頼んでいない物と好みの語を足さないことを確かめる。

利用者の決まりでは、思考の模型は間違いの直しだけを考え、利用者の指示とは別の補完の指示として渡す。
頼みに書いてある物を変えず、頼みに無い好みを足さない。頼んでいない言葉（場所・ポーズ・髪・構図・光など）を勝手に足さない。
前は、思考の模型が答えると、決まった表の語（神社なら torii・stone path・lanterns、目なら detailed eyes など）を
必ず先頭に足し、照らし合わせもこの表の語を「許す語」として通していた"""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai import thinker  # noqa: E402

# 表に載っていて、頼みには無い物や好みの語。補完に出てはいけない
TABLE_OBJECTS = ("torii", "stone path", "lanterns", "desks", "chalkboard", "windows", "school building",
                 "trees", "grass", "waves", "horizon", "sand", "railway tracks", "wet ground", "puddles")
QUALITY = ("detailed eyes", "fine details", "clean coloring", "neat hair strands", "clean clothing folds", "symmetrical eyes")
PLACES = ["1girl, shrine, rain", "1girl, solo, classroom", "1boy, park", "1girl, beach, sea", "train station, scenery, no humans"]


class Reply:
    def __init__(self, words, area="background"):
        self.text = json.dumps({"area": area, "how": "erase_redraw", "words": words, "strength": 0.5})

    def ask(self, system, text, max_tokens=64, one_line=True):
        return self.text


class ComplementNoTableWordsTest(unittest.TestCase):
    def test_background_fix_adds_no_unasked_place_objects(self):
        """背景の直しで思考の模型が頼みの語だけを答えたら、補完も頼みの語だけ。描く模型に渡る言葉は頼みのまま"""
        for p in PLACES:
            asked = thinker._tags(p)
            hint = thinker.complement(p, "仕上げ", "背景", ["背景が違う"], model=Reply(", ".join(asked)))
            self.assertTrue(set(thinker._tags(hint["words"])) <= set(asked), (p, hint["words"]))
            self.assertEqual(thinker.merge(p, hint["words"]), p)

    def test_unasked_place_objects_from_the_thinker_are_dropped(self):
        """思考の模型が場所に当たり前にある物（頼んでいない物）を答えても、補完には入れない"""
        hint = thinker.complement("1girl, shrine, rain", "仕上げ", "背景", ["背景が違う"],
                                  model=Reply("torii, stone path, lanterns, shrine"))
        self.assertEqual(thinker._tags(hint["words"]), ["shrine"])
        for w in TABLE_OBJECTS:
            self.assertNotIn(w, thinker._tags(hint["words"]))
        keep, drop = thinker.check_words(", ".join(TABLE_OBJECTS), "1girl, shrine, classroom, park, beach, station, rain")
        self.assertEqual(keep, [])
        self.assertEqual(len(drop), len(TABLE_OBJECTS))

    def test_part_fixes_add_no_quality_words(self):
        """部位の直しに、決まった表の好みの語（質のタグに近い語）を足さない。思考の模型が答えても通さない"""
        cases = [("目の光", []), ("ディテール", []), ("塗り残し", []), ("色の差", []), ("顔", [([0, 0, 4, 4], "face")]),
                 ("頼んだ物", []), ("手", [([0, 0, 4, 4], "hand")])]
        for item, regions in cases:
            hint = thinker.complement("1girl, solo", "仕上げ", item, ["崩れ"], [], regions, model=Reply("1girl", "regions"))
            for w in QUALITY:
                self.assertNotIn(w, thinker._tags(hint["words"]), item)
            hint = thinker.complement("1girl, solo", "仕上げ", item, ["崩れ"], [], regions,
                                      model=Reply(", ".join(QUALITY), "regions"))
            self.assertEqual(hint["words"], "", item)

    def test_only_corrections_tied_to_the_flaw_pass(self):
        """形を正す語は、その語が直す崩れの直しにだけ通す（手の崩れには通し、背景の直しには通さない）"""
        bg = thinker.complement("1girl, solo, sky", "仕上げ", "背景", ["背景が違う"], model=Reply("five fingers, sky"))
        self.assertEqual(thinker._tags(bg["words"]), ["sky"])
        hand = thinker.complement("1girl, solo", "線画", "手", ["手の指が6本ある"], [], [([0, 0, 4, 4], "hand")],
                                  model=Reply("five fingers, correct hand", "regions"))
        self.assertEqual(thinker._tags(hand["words"]), ["five fingers", "correct hand"])


if __name__ == "__main__":
    unittest.main()
