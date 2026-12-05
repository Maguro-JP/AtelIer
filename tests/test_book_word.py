"""「本」の読み取りの試験。

表の「本」(book) は 1 字なので、「日本刀」「日本の着物」「一本の木」「本物」の中からも拾い、頼んでいない book を
描く言葉に足していた（言葉の模型が無いときはそのまま、あるときも表の語として後ろに足された）。
本を頼んだ文（本を読む少女、絵本、本棚）では、今までどおり book を渡す。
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


class BookWordTest(unittest.TestCase):
    def setUp(self):
        # 利用者のデータの置き場を一時の所にする（本物の辞書の語で結果が変わらないように）
        self.d = TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        p = mock.patch.dict(os.environ, {"ATELIER_HOME": self.d.name})
        p.start()
        self.addCleanup(p.stop)

    def test_japan_is_not_book(self):
        cases = {"日本刀を持つ侍": ["katana", "holding", "samurai"], "日本の着物の女性": ["kimono"],
                 "日本人の女性": [], "日本の城": ["castle"]}
        for text, want in cases.items():
            tags = jaterms.tags_from(text)
            self.assertNotIn("book", tags, text)
            for t in want:
                self.assertIn(t, tags, text)

    def test_counter_is_not_book(self):
        # 「一本」「2本」「何本」は数え方で、本ではない
        cases = {"一本の木": [], "二本の角の悪魔": ["horns", "demon"], "2本の剣を持つ騎士": ["sword", "knight"],
                 "３本の傘": ["umbrella"], "何本もの花": ["flower"]}
        for text, want in cases.items():
            tags = jaterms.tags_from(text)
            self.assertNotIn("book", tags, text)
            for t in want:
                self.assertIn(t, tags, text)

    def test_other_words_with_book_kanji_are_not_book(self):
        for text in ("本物の剣を持つ騎士", "本気の顔の少女", "本当に笑顔の少女", "基本のポーズの少女"):
            self.assertNotIn("book", jaterms.tags_from(text), text)

    def test_book_is_still_read(self):
        for text in ("本を読む少女", "図書館で本を読む", "本と花を持つ少女", "絵本を読む少女", "本棚の前の少女",
                     "古本屋の少女", "本、カップ、花", "たくさんの本"):
            self.assertIn("book", jaterms.tags_from(text), text)

    def test_japan_is_shown_as_unread(self):
        # 拾わなかった「日本」は黙って落とさず、読めなかった語として画面と 1 語ずつの訳に回す
        self.assertIn("日本", jaterms.leftover("日本刀を持つ侍"))
        rows = {r["word"]: r for r in jaterms.align("日本の着物の女性")}
        self.assertEqual(rows["日本"]["kind"], "lost")
        self.assertEqual(rows["着物"]["tags"], ["kimono"])

    def test_fix_instruction_counter_is_not_book(self):
        # 直しの指示の経路でも、指以外の「2本」を book と読まない
        tags, _lost = jaterms.fix_tags("剣を2本にして")
        self.assertNotIn("book", tags)
        self.assertIn("sword", tags)

    def test_prompt_without_language_model_has_no_book(self):
        from atelier.ai.engine import Words
        w = Words(Path(""))
        for text in ("日本刀を持つ侍", "日本の着物の女性", "一本の木"):
            out = [t.strip() for t in w.to_prompt(text).split(",")]
            self.assertNotIn("book", out, text)
            self.assertNotIn("book", w.to_prompt(text, tags=False), text)
        self.assertIn("book", [t.strip() for t in w.to_prompt("本を読む少女").split(",")])

    def test_prompt_with_language_model_adds_no_book(self):
        # 言葉の模型が正しく訳しても、表で拾った語を足す merge が book を後ろに足していた
        from atelier.ai.engine import ASK_EN_TAGS, ASK_SENTENCE, Words

        class Fake(Words):
            def __init__(self):
                pass

            def ready(self):
                return True

            def ask(self, system, text, max_tokens=64, one_line=True):
                if system == ASK_SENTENCE:
                    return "A samurai holding a katana."
                if system == ASK_EN_TAGS:
                    return "samurai, holding, katana"
                return "none"   # 1 語ずつの訳は訳せなかった扱い（辞書に覚えさせない）

        out = [t.strip() for t in Fake().to_prompt("日本刀を持つ侍").split(",")]
        self.assertNotIn("book", out)
        self.assertIn("katana", out)


if __name__ == "__main__":
    unittest.main()
