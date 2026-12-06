"""「風」の読み取りの試験。

「水彩風」「アニメ風」「和風」の「〜風」は画風を頼む言い方で、吹く風ではない。表の「風」(wind) を語の中から拾うと、
頼んでいない wind が描く言葉に入った（言葉の模型が無いときはそのまま、あるときも表の語として足された）。
吹く風を頼んだ文（風の強い丘、北風、そよ風）では、今までどおり wind を渡す。
"""
import os
import re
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

    def test_kana_before_style_suffix_is_not_wind(self):
        # 仮名で終わる語に付いた「〜風」も画風を頼む言い方（手描き風、ゆるふわ風）。前が仮名だからといって吹く風にしない
        for text in ("手描き風の少女", "手書き風のイラスト", "落書き風の少女", "ゆるふわ風の少女", "ほのぼの風の絵",
                     "らくがき風の猫", "ぬいぐるみ風の犬", "まんが風の少女", "ふんわり風のイラスト", "きらきら風の背景",
                     "魔法使い風の少女", "弓使い風の少年", "見習い風の少女"):
            self.assertNotIn("wind", jaterms.tags_from(text), text)

    def test_such_a_way_is_not_wind(self):
        # 「こんな風に」「そういう風に」は やり方 を指す言い回しで、吹く風ではない
        for text in ("こんな風に描いて", "そんな風にして", "どんな風に描く", "そういう風に描いて", "同じ風に描いて"):
            self.assertNotIn("wind", jaterms.tags_from(text), text)
        self.assertIn("wind", jaterms.tags_from("こんな風の日の少女"))   # こんな風（が吹く）の日
        self.assertEqual(jaterms.leftover("同じ風に描いて"), ["同じ"])   # 「同じ風」という語にして 1 語ずつの訳に回さない

    def test_wind_words_from_before_are_still_read(self):
        # 直す前から wind を渡していた吹く風の言い方。画風の語と取り違えて、伝わっていた wind を落とさない
        for text in ("雨風の中の少女", "風雨の中の少女", "朝風の中の少女", "夕風の少女", "風吹く丘の少女", "台風の街", "大型台風の街",
                     "潮風に吹かれる少女", "夜風に揺れる髪", "夏風の少女", "強風の中の少女", "暴風雨の中の少女", "つむじ風", "花鳥風月の絵",
                     "追い風を受けて走る少女", "向かい風の中を歩く少女", "風が吹く草原", "冷たい風", "爽やかな風の吹く丘",
                     "吹き抜ける風", "乾いた風", "春の風", "雨と風", "雨や風", "風を受ける少女", "風で揺れるスカート", "少女、風、草原",
                     "風上に立つ少女", "風のように走る少女", "丘に立って風を待つ少女", "ひらひら風に舞う桜", "ゆっくり風が吹く草原",
                     "桜風に舞う", "スカートが風になびく少女", "下から風", "red scarf 風になびく髪", "風"):
            self.assertIn("wind", jaterms.tags_from(text), text)
        self.assertEqual(jaterms.negatives("風なしの草原"), ["wind"])   # 打ち消しも今までどおり読む

    def test_place_and_time_before_style_suffix_is_not_wind(self):
        # 「海風」「春風」「朝風」は吹く風でも、前に漢字が続く「深海風」「青春風」「王朝風」は画風の言い方
        for text in ("深海風のイラスト", "青春風のイラスト", "関西風の街", "王朝風の衣装", "七夕風の飾り", "舞台風の背景"):
            self.assertNotIn("wind", jaterms.tags_from(text), text)

    def test_other_style_wordings_are_not_wind(self):
        # 「画風」「作風」という語そのもの、英数字と間を空けて書く「3D 風」、画風の語の後ろの「吹き出し」「舞妓」
        for text in ("画風を水彩にして", "登録した作風", "3D 風の少女", "RPG 風の勇者", "漫画風に吹き出しを描いて", "和風に舞妓を描いて",
                     "アニメ風に髪をなびかせる少女"):
            self.assertNotIn("wind", jaterms.tags_from(text), text)
            self.assertNotIn("風", jaterms.leftover(text), text)

    def test_table_word_before_style_suffix_leaves_no_lone_wind(self):
        # 前の語を表で拾った「〜風」（メイド風）は、前の語のタグをそのまま渡し、「風」1 字を読めなかった語に残さない。
        # 残すと、言葉の模型が「風」1 字を wind と訳して描く言葉に足し、辞書にも覚えた
        cases = {"メイド風の少女": "maid", "魔女風の少女": "witch", "アイドル風の少女": "idol", "制服風の服": "school uniform",
                 "ドレス風の水着": "dress", "忍者風の少年": "ninja"}
        for text, tag in cases.items():
            tags = jaterms.tags_from(text)
            self.assertIn(tag, tags, text)
            self.assertNotIn("wind", tags, text)
            self.assertNotIn("風", jaterms.leftover(text), text)
        for text in ("3D風の少女", "ほのぼの風の絵", "こんな風に描いて"):
            self.assertNotIn("風", jaterms.leftover(text), text)
        # 仮名 1 字の切れ端と「風」だけの語（き風）も作らない。読めなかった語は直す前と同じ（手）
        self.assertEqual(jaterms.leftover("手描き風の少女"), ["手"])
        rows = {r["word"]: r["kind"] for r in jaterms.align("メイド風の少女")}
        self.assertEqual(rows, {"メイド": "draw", "風": "quiet", "少女": "draw"})

    def test_other_words_starting_with_wind_kanji_are_not_wind(self):
        # 「風」で始まる別の語は、頼みの頭や助詞の後ろにあっても吹く風にしない。読めなかった語には 1 語のまま出し、
        # 「風」1 字だけを 1 語ずつの訳に回さない（風船は、後ろの字を表で拾うので「風」だけが残った）
        for text in ("風船を持つ少女", "赤い風船と少女", "風車のある丘", "和風水着の少女"):
            self.assertNotIn("wind", jaterms.tags_from(text), text)
            self.assertNotIn("風", jaterms.leftover(text), text)
        for text, word in {"お風呂に入る少女": "お風呂", "風鈴のある縁側": "風鈴", "夜の風景": "風景", "風景の絵": "風景"}.items():
            self.assertNotIn("wind", jaterms.tags_from(text), text)
            self.assertIn(word, jaterms.leftover(text), text)
        # 「〜風」の後ろに続く語は、今までどおり拾う（風水・風体と読んで、水着・体操服を落とさない）
        self.assertIn("swimsuit", jaterms.tags_from("和風水着の少女"))
        self.assertEqual(jaterms.tags_from("学校風体操服の少女"), ["school", "gym uniform", "1girl"])
        self.assertEqual(jaterms.tags_from("和風水色の髪の少女"), ["light blue hair", "1girl"])

    def test_dictionary_entry_for_wind_is_not_used_inside_other_words(self):
        # 辞書（利用者の読み・言葉の模型の訳）は表より先に引く。辞書に「風」があっても、ほかの語の中の字には当てない
        from atelier.words import dictionary as worddict
        worddict.set_term("風", "wind", source="llm")
        self.assertEqual(jaterms.user_terms().get("風"), "wind")
        for text in ("水彩風の少女", "アニメ風の少女", "和風の部屋", "メイド風の少女", "風景の絵"):
            self.assertNotIn("wind", jaterms.tags_from(text), text)
        self.assertIn("wind", jaterms.tags_from("風の強い丘"))
        # 利用者が「水彩風」に付けた読みは、今までどおり表より先に引く
        worddict.set_term("水彩風", "watercolor")
        self.assertEqual(jaterms.tags_from("水彩風の少女"), ["watercolor", "1girl"])


class WindWordWithLanguageModelTest(unittest.TestCase):
    """言葉の模型がある経路。表で読めなかった語は 1 語ずつ訳して辞書に覚えるので、「風」1 字をそこへ回さない"""

    def setUp(self):
        self.d = TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        p = mock.patch.dict(os.environ, {"ATELIER_HOME": self.d.name})
        p.start()
        self.addCleanup(p.stop)
        from atelier.ai import engine
        self.words = engine.Words(Path(""))
        self.asked_words: list[str] = []
        sentences = {"メイド風の少女": "a girl dressed like a maid", "風船を持つ少女": "a girl holding a balloon",
                     "手描き風の少女": "a hand-drawn style girl", "アニメ風の少女": "an anime style girl",
                     "風の強い丘の少女": "a girl on a windy hill"}
        tags = {"a girl dressed like a maid": "maid, 1girl", "a girl holding a balloon": "1girl, holding balloon",
                "a hand-drawn style girl": "1girl, sketch", "an anime style girl": "anime style, 1girl",
                "a girl on a windy hill": "1girl, hill"}

        def ask(system, text, max_tokens=64, one_line=True):
            if system == engine.ASK_SENTENCE:
                return sentences[text]
            if system == engine.ASK_EN_TAGS:
                return tags[text]
            if system == engine.ASK_WORD:
                self.asked_words.append(text)
                # 「風」1 字や、仮名の切れ端と「風」だけの語を渡すと、模型は字のとおり wind と訳す（と見立てた偽の模型）
                return "wind" if re.fullmatch(r"[ぁ-ゖ]*風", text) else "none"
            raise AssertionError(system)
        for name, value in (("ready", lambda: True), ("ask", ask)):
            p = mock.patch.object(self.words, name, value)
            p.start()
            self.addCleanup(p.stop)

    def _tags(self, text: str) -> list[str]:
        return [t.strip() for t in self.words.to_prompt(text).split(",")]

    def test_lone_wind_is_not_sent_to_word_translation(self):
        from atelier.words import dictionary as worddict
        for text, want in (("メイド風の少女", "maid"), ("風船を持つ少女", "holding balloon"), ("手描き風の少女", "sketch")):
            out = self._tags(text)
            self.assertIn(want, out, text)
            self.assertNotIn("wind", out, text)
        self.assertEqual([w for w in self.asked_words if re.fullmatch(r"[ぁ-ゖ]*風", w)], [])
        self.assertNotIn("風", worddict.terms())
        self.assertNotIn("wind", worddict.terms().values())
        # 覚えた語のせいで、あとの頼みに wind が戻らない
        self.assertNotIn("wind", self._tags("アニメ風の少女"))
        self.assertNotIn("wind", jaterms.tags_from("和風の部屋"))
        self.assertNotIn("wind", jaterms.tags_from("水彩風の少女"))

    def test_wind_is_still_added_when_asked(self):
        # 言葉の模型のタグから風が抜けても、表で拾った wind を足す（今までどおり）
        self.assertIn("wind", self._tags("風の強い丘の少女"))


if __name__ == "__main__":
    unittest.main()
