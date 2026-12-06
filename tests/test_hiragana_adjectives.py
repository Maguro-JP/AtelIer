"""ひらがなの形容詞（かわいい、かっこいい、ちいさい、やさしい）を、切らずに 1 語として読めなかった語に出す試験。

読めなかった語を探す所は、つなぎの字（い・し・っ・な）で語を切り、2 字未満のかなを捨てていた。そのため形容詞が黙って落ちるか、
「かわいい」が「かわ」のような切れ端になった。切れ端は言葉の模型に 1 語として訳させ、利用者の辞書に覚えるので、
以後「かわいい」を含む頼みには毎回その訳が先に当たった。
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


class HiraganaAdjectiveTest(unittest.TestCase):
    def test_adjective_is_not_dropped(self):
        with Home():
            for text, word, tag in (("かっこいい騎士", "かっこいい", "knight"), ("ちいさい猫", "ちいさい", "cat"),
                                    ("やさしい女性", "やさしい", "1girl"), ("あたたかい部屋", "あたたかい", "room")):
                with self.subTest(text=text):
                    self.assertEqual(jaterms.leftover(text), [word])
                    self.assertIn(tag, jaterms.tags_from(text))   # 後ろの語は今までどおり拾う
                    self.assertEqual(jaterms.coverage(text), (2, 1))

    def test_adjective_is_not_cut(self):
        with Home():
            for text, word in (("かわいい猫", "かわいい"), ("おおきい犬", "おおきい"), ("うつくしい少女", "うつくしい"),
                               ("猫がかわいい", "かわいい"), ("黒髪のやさしい女性", "やさしい"), ("かわいく笑う少女", "かわいく"),
                               ("かわいくて小さい猫", "かわいく"), ("白くてかわいい猫", "かわいい"), ("きれいな女性", "きれい"),
                               ("猫かわいい", "かわいい"), ("かわいい猫を描いてください", "かわいい"), ("かわいくしてください", "かわいく"),
                               ("かわいくない猫", "かわいくない"), ("猫にはかわいい", "かわいい"), ("猫がはずかしい", "はずかしい"),
                               ("てをおおきく", "おおきく")):
                with self.subTest(text=text):
                    self.assertIn(word, jaterms.leftover(text))
                    self.assertNotIn("かわ", jaterms.leftover(text))
            self.assertEqual(jaterms.leftover("かわいくてやさしい少女"), ["かわいく", "やさしい"])   # 続けた形容詞も 1 語ずつ
            rows = [(r["word"], r["kind"]) for r in jaterms.align("かわいい猫")]
            self.assertEqual(rows, [("かわいい", "lost"), ("猫", "draw")])

    def test_inflection_is_not_a_word(self):
        """語の後ろに付いた送り仮名や打ち消し（走りたい、着ていない）は、形容詞の形でも語にしない"""
        with Home():
            for text in ("少女が走りたい", "本を読みたい少女", "セーターを着ていない少女", "傘をさした女の子", "茶髪の女性が雨の中で傘をさしている",
                         "猫にしてください", "猫を描いてほしいです", "猫ではなく犬"):
                with self.subTest(text=text):
                    self.assertEqual(jaterms.leftover(text), [])
            self.assertNotIn("さしい", jaterms.leftover("少しやさしい顔"))   # 形容詞の始まりの「や」で切らない
            self.assertNotIn("りがしきい", jaterms.leftover("広がりがしきい値を超える"))   # 送り仮名の「が」を助詞と読まない
            left = jaterms.leftover("恥ずかしい少女")   # 拾えなかった漢字と送り仮名を切り離さない
            self.assertNotIn("恥", left)
            self.assertNotIn("ずかしい", left)
            # 直しの指示で拾った語（足）の後ろの送り仮名も語にしない
            self.assertEqual(jaterms.fix_tags("指が足りないので直して")[1], [])
            self.assertEqual(jaterms.fix_tags("目をかわいくして")[1], ["かわいく"])

    def test_language_model_learns_whole_word(self):
        """言葉の模型には切れ端ではなく形容詞の全体を訳させ、辞書にもその語で覚える"""
        from atelier.words import dictionary as worddict
        from atelier.ai.engine import ASK_WORD, Words

        class Fake(Words):
            def __init__(self):
                self.words = []

            def ready(self):
                return True

            def ask(self, system, text, max_tokens=64, one_line=True):
                if system == ASK_WORD:
                    self.words.append(text)
                    return {"かわいい": "cute"}.get(text, "river")
                return "cat"
        with Home():
            w = Fake()
            out = w.to_prompt("かわいい猫")
            self.assertEqual(w.words, ["かわいい"])
            self.assertIn("cute", out)
            self.assertNotIn("river", out)
            terms = worddict.terms()
            self.assertEqual(terms.get("かわいい"), "cute")
            self.assertNotIn("かわ", terms)
            self.assertEqual(jaterms.tags_from("かわいいドレス"), ["cute", "dress"])   # 覚えた語が次の頼みで正しく当たる


if __name__ == "__main__":
    unittest.main()
