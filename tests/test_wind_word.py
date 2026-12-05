"""「風」の読み取りの試験。

「水彩風」「アニメ風」「和風」の「〜風」は画風を頼む言い方で、吹く風ではない。表の「風」(wind) を語の中から拾うと、
頼んでいない wind が描く言葉に入った（言葉の模型が無いときはそのまま、あるときも表の語として足された）。
吹く風を頼んだ文（風の強い丘、北風、そよ風）では、今までどおり wind を渡す。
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


class WindWordTest(unittest.TestCase):
    def setUp(self):
        # 利用者のデータの置き場を一時の所にする（本物の辞書の語で結果が変わらないように）
        self.d = TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        p = mock.patch.dict(os.environ, {"ATELIER_HOME": self.d.name})
        p.start()
        self.addCleanup(p.stop)

    def test_style_suffix_is_not_wind(self):
        cases = {"水彩風の少女": ["1girl"], "アニメ風の少女": ["1girl"], "和風の部屋": ["room"], "油絵風の少女": ["1girl"],
                 "北欧風の部屋": ["room"], "3D風の少女": ["1girl"], "ファンタジー風の城": ["castle"]}
        for text, want in cases.items():
            tags = jaterms.tags_from(text)
            self.assertNotIn("wind", tags, text)
            for t in want:
                self.assertIn(t, tags, text)

    def test_other_words_with_wind_kanji_are_not_wind(self):
        # 風景・風船は吹く風ではない
        for text in ("風景の絵", "風船を持つ少女"):
            self.assertNotIn("wind", jaterms.tags_from(text), text)

    def test_wind_is_still_read(self):
        for text in ("風の強い丘", "髪が風になびく少女", "強い風の中の少女", "北風の中の少女", "そよ風の吹く草原", "海の風", "雨・風の中の少女"):
            self.assertIn("wind", jaterms.tags_from(text), text)

    def test_style_word_is_shown_as_unread(self):
        # 拾わなかった「水彩風」は黙って落とさず、読めなかった語として画面と 1 語ずつの訳に回す
        self.assertIn("水彩風", jaterms.leftover("水彩風の少女"))
        rows = {r["word"]: r for r in jaterms.align("和風の部屋")}
        self.assertEqual(rows["和風"]["kind"], "lost")
        self.assertEqual(rows["部屋"]["tags"], ["room"])

    def test_prompt_without_language_model_has_no_wind(self):
        from atelier.ai.engine import Words
        w = Words(Path(""))
        for text in ("水彩風の少女", "アニメ風の少女", "和風の部屋"):
            out = [t.strip() for t in w.to_prompt(text).split(",")]
            self.assertNotIn("wind", out, text)
            self.assertNotIn("wind", w.to_prompt(text, tags=False), text)
        self.assertIn("wind", [t.strip() for t in w.to_prompt("風の強い丘の少女").split(",")])


if __name__ == "__main__":
    unittest.main()
