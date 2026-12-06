"""頼みの打ち消しの言い回し（「帽子のない」「眼鏡をかけていない」）を、描かない物として読む試験。

打ち消しを読まずに物の語だけ拾うと、頼みと逆にその物が描かれる。「なし」「かぶらない」のほかに、
語のすぐ後ろに「の」「が」「は」を挟む言い方と、「〜ていない」の言い方も、描く言葉に入れず描かない物に回すことを確かめる。
言葉の模型が無い表の道と、言葉の模型が物を書かずに答えた道（表で拾った語を足し直す merge）の両方を通す。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.words import japanese_terms as jaterms  # noqa: E402

# 打ち消した頼みと、描かない物に回るべきタグ
NEGATED = {
    "帽子のない少女": "hat",
    "帽子がない少女": "hat",
    "帽子をかぶっていない少女": "hat",
    "帽子は被っていない少女": "hat",
    "眼鏡をかけていない女性": "glasses",
    "メガネのない女の子": "glasses",
    # 前から読めていた言い方（直しで読めなくならないことを見る）
    "帽子なしの少女": "hat",
    "帽子をかぶらない少女": "hat",
    "眼鏡をかけない女性": "glasses",
}
# 打ち消していない頼み。物は描く言葉に入り、描かない物には入らない（打ち消しの読みを広げすぎていないことを見る）
DRAWN = {
    "帽子の少女": "hat",
    "帽子をかぶっている少女": "hat",
    "眼鏡をかけている女性": "glasses",
    "眼鏡をかけた女性": "glasses",
}


class Home:
    """利用者のデータの置き場を一時の所にする（本物の辞書に触れない）"""

    def __enter__(self):
        self.d = TemporaryDirectory()
        self.p = mock.patch.dict(os.environ, {"ATELIER_HOME": self.d.name})
        self.p.start()
        return Path(self.d.name)

    def __exit__(self, *a):
        self.p.stop()
        self.d.cleanup()


class NegationPhrasesTest(unittest.TestCase):
    def test_negated_object_goes_to_negatives(self):
        with Home():
            for text, tag in NEGATED.items():
                with self.subTest(text=text):
                    self.assertNotIn(tag, jaterms.tags_from(text))
                    self.assertIn(tag, jaterms.negatives(text))
                    self.assertIn("1girl", jaterms.tags_from(text))   # 打ち消しの読みで人の語を食わない
                    self.assertEqual(jaterms.leftover(text), [])

    def test_plain_object_is_still_drawn(self):
        with Home():
            for text, tag in DRAWN.items():
                with self.subTest(text=text):
                    self.assertIn(tag, jaterms.tags_from(text))
                    self.assertNotIn(tag, jaterms.negatives(text))

    def test_align_marks_negated_word(self):
        with Home():
            rows = jaterms.align("眼鏡をかけていない女性")
            kinds = {r["word"]: r["kind"] for r in rows}
            self.assertEqual(kinds.get("眼鏡をかけていない"), "neg")


class NegationPromptTest(unittest.TestCase):
    """模型に渡る言葉の経路（engine.Words.to_prompt）でも、打ち消した物を描く言葉に入れない"""

    def test_without_words_model(self):
        from atelier.ai.engine import Words
        with Home():
            w = Words(Path(""))
            self.assertFalse(w.ready())
            for text, tag in NEGATED.items():
                with self.subTest(text=text):
                    out = [t.strip() for t in w.to_prompt(text).split(",")]
                    self.assertNotIn(tag, out)
                    self.assertIn(tag, w.negative)

    def test_words_model_that_omits_object(self):
        # 言葉の模型が物を書かずに答えても、表で拾った語を足し直す所（merge）で打ち消した物を戻さない
        from atelier.ai.engine import ASK, ASK_EN_TAGS, ASK_SENTENCE, Words

        class Fake(Words):
            def __init__(self):
                super().__init__(Path(""))

            def ready(self):
                return True

            def ask(self, system, text, max_tokens=64, one_line=True):
                if system == ASK_SENTENCE:
                    return "A girl."
                if system in (ASK_EN_TAGS, ASK):
                    return "1girl, solo"
                return "none"

        with Home():
            w = Fake()
            for text in ("帽子のない少女", "帽子をかぶっていない少女"):
                with self.subTest(text=text):
                    out = [t.strip() for t in w.to_prompt(text).split(",")]
                    self.assertNotIn("hat", out)
                    self.assertIn("hat", w.negative)


if __name__ == "__main__":
    unittest.main()
