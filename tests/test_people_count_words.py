"""頼みの人数と性別の語を、頼んだ通りのタグにするか（atelier/words/japanese_terms.py の _count）。

性別を言わない人数（二人の騎士）に 1girl と 1boy の組を足して人数を落とすこと、
服や見た目を言う語の「男」「女」の字（男装、女装）を人の性別に数えて頼んでいない人を足すことを止める。
人数は検品（sanity.asked_people）が読む形で残るかも見る。
"""
import unittest

from atelier.qc.sanity import asked_people
from atelier.words.japanese_terms import tags_from


class PeopleWithoutGenderTest(unittest.TestCase):
    """性別を言わない人数は、性別を足さずに人数だけを残す"""

    def test_two_knights_keep_two_and_add_no_gender(self):
        tags = tags_from("二人の騎士")
        self.assertNotIn("1girl", tags)
        self.assertNotIn("1boy", tags)
        self.assertIn("knight", tags)
        self.assertEqual(asked_people(", ".join(tags)), 2)

    def test_three_and_four_keep_their_number(self):
        for text, n, thing in (("三人の魔法使い", 3, "mage"), ("四人のメイド", 4, "maid")):
            with self.subTest(text=text):
                tags = tags_from(text)
                self.assertNotIn("1girl", tags)
                self.assertNotIn("1boy", tags)
                self.assertIn(thing, tags)
                self.assertEqual(asked_people(", ".join(tags)), n)

    def test_whole_request_through_words(self):
        """言葉の模型が無い利用者の経路（Words.to_prompt）でも、性別を足さず人数を残す"""
        from pathlib import Path

        from atelier.ai.engine import Words
        out = Words(Path("")).to_prompt("二人の騎士が城の前に立っている")
        parts = out.split(", ")
        self.assertNotIn("1girl", parts)
        self.assertNotIn("1boy", parts)
        self.assertEqual(asked_people(out), 2)
        for t in ("knight", "castle", "standing"):
            self.assertIn(t, parts)

    def test_gender_from_picked_tag_is_kept(self):
        """表の性別の語に無くても、利用者が辞書で 1girl を付けた語なら、それを性別にして人数と合わせる（性別を消さない）"""
        from unittest import mock
        with mock.patch("atelier.words.japanese_terms.user_terms", return_value={"娘": "1girl"}):
            self.assertEqual(tags_from("二人の娘"), ["2girls"])


class PeopleWithoutGenderCheckedAsPeopleTest(unittest.TestCase):
    """性別を言わない人数のタグ（2others）でも、検品が人の絵として見る（前の 1girl, 1boy と同じく手・顔の検品を回す）"""

    TEXT = "二人の騎士が城の前に立っている"

    def prompt(self):
        from pathlib import Path

        from atelier.ai.engine import Words
        return Words(Path("")).to_prompt(self.TEXT)

    def test_subject_kind_is_person(self):
        """人の語が無いと読むと、城の語で建物の絵として検品し、手・顔を見なかった"""
        from atelier.qc import subject_check
        self.assertEqual(subject_check.kind(self.prompt()), "person")

    def test_phase_subject_is_person_even_if_tagger_reads_no_person(self):
        """絵から人が読めなかった回も、頼みの言葉で人の絵と決める（物の絵にすると手の検品を飛ばした）"""
        from atelier.ai import phases
        self.assertEqual(phases.subject_kind(self.prompt(), {"readable": True, "read": {"castle": 0.9}}), "person")

    def test_no_person_is_checked(self):
        """人を頼んだのに人が描かれていない絵を見逃さない"""
        from atelier.ai import director
        self.assertEqual(director.no_person(self.prompt(), {"readable": True, "read": {"castle": 0.9}}),
                         ["人を頼んだのに人がいない"])

    def test_sentence_models_get_the_number(self):
        """文で頼む模型（FLUX など）には、タグの 2others ではなく、人数の分かる言葉で渡す"""
        from pathlib import Path

        from atelier.ai.engine import Words
        out = Words(Path("")).to_prompt(self.TEXT, tags=False)
        self.assertIn("two people", out)
        self.assertNotIn("2others", out)
        self.assertNotIn("a woman", out)
        self.assertNotIn("a man", out)


class SexWordInClothesTest(unittest.TestCase):
    """服や見た目を言う語の「男」「女」は、人の性別に数えない"""

    def test_girl_dressed_as_boy_is_one_girl(self):
        for text in ("男装の少女", "男装した女の子"):
            with self.subTest(text=text):
                tags = tags_from(text)
                self.assertIn("1girl", tags)
                self.assertNotIn("1boy", tags)
                self.assertEqual(asked_people(", ".join(tags)), 1)

    def test_boy_dressed_as_girl_is_one_boy(self):
        tags = tags_from("女装の少年")
        self.assertIn("1boy", tags)
        self.assertNotIn("1girl", tags)

    def test_two_girls_dressed_as_boys(self):
        self.assertEqual(tags_from("男装した二人の少女"), ["2girls"])


class CountsThatWereRightTest(unittest.TestCase):
    """前から正しく出ていた人数の頼みは変えない"""

    def test_unchanged(self):
        for text, want in (("二人の女性", ["2girls"]), ("二人の少年", ["2boys"]), ("三人の女性", ["3girls"]),
                           ("女性と男性", ["1girl", "1boy"]), ("少女と少年", ["1girl", "1boy"]),
                           ("二人の女騎士", ["2girls", "knight"]), ("二人の男女", ["1girl", "1boy"]),
                           ("魔女と少年", ["1girl", "1boy", "witch"]), ("女騎士", ["1girl", "knight"])):
            with self.subTest(text=text):
                self.assertEqual(tags_from(text), want)


if __name__ == "__main__":
    unittest.main()
