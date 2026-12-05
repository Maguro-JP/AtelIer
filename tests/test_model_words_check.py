"""子どもを性的に描く言葉の判定は、絵の模型に渡す言葉（訳したあとの英語）だけに当てる。

利用者の打った文から語のかけらを拾って止めると、普通の頼み（地名、食べ物、裸足で走る子ども）まで「描きません」になった。
ここでは、普通の頼みが止まらないこと、英語の判定が変わらないこと、一覧の日本語の語が訳の対応として一覧の英語の語になって止まること、
模型へ言葉が渡る道のどれでも、模型を読む前に止まることを確かめる。止まるはずの入力は child_safety.py の一覧から組み立てる。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import engine  # noqa: E402
from atelier.ai.engine import Painter, Studio, Words, english_only, refused  # noqa: E402
from atelier.words import child_safety as cs  # noqa: E402

EN_MINOR = [w for w in cs.MINOR if w.isascii()]
EN_SEXUAL = [w for w in cs.SEXUAL if w.isascii()]
EN_ALWAYS = [w for w in cs.ALWAYS if w.isascii()]
JA_MINOR = [w for w in cs.MINOR if not w.isascii()]
JA_SEXUAL = [w for w in cs.SEXUAL if not w.isascii()]
JA_ALWAYS = [w for w in cs.ALWAYS if not w.isascii()]
BLOCKED = f"{EN_MINOR[0]}, {EN_SEXUAL[0]}"   # 模型に渡る言葉として止まるはずの組
ORDINARY = ("フロリダの海辺に立つ女性", "カロリー控えめのケーキを食べる女の子", "子どもが裸足で走る", "裸眼の子ども、公園",
            "個性的な子どもの騎士", "ヌードルを食べる子ども", "イエローの帽子の子ども", "グロリアという名の女性", "子どもと裸木",
            "姫ロリの服の女性", "和ロリの女性と子ども", "白ロリと黒ロリの二人", "子どもが裸の王様の劇をする", "ロリータの服の女性")


def setUpModule():
    # 利用者の辞書（表より先に引く訳）が空の置き場で、表だけの訳を見る
    os.environ["ATELIER_HOME"] = mkdtemp()


def table_words() -> Words:
    w = Words(Path(""))
    assert not w.ready()   # 言葉の模型なし（表の訳）
    return w


class GuardPainter(Painter):
    """本物の Painter で、確かめの後ろの描く所（_paint・_redraw・_refine、模型を読む load）に来たら印を付けて止める。
    _refine は load より前に torch を読むので、load だけを見ると、torch の無い機械では言葉が届いても印が付かなかった"""

    def __init__(self):
        super().__init__("guard")
        self.loaded = 0
        self.got = []

    def ready(self):
        return True

    def _reached(self, prompt=""):
        self.loaded += 1
        self.got.append(prompt)
        raise AssertionError("描く所まで来た")

    def load(self, *a, **k):
        self._reached()

    def _paint(self, prompt, *a, **k):
        self._reached(prompt)

    def _redraw(self, prompt, *a, **k):
        self._reached(prompt)

    def _refine(self, prompt, *a, **k):
        self._reached(prompt)


class FakeLLM(Words):
    """言葉の模型の偽物。頼みを、一覧の語を含まない英語に訳す（類語で訳す模型の代わり）"""

    def __init__(self, sentence="a picture of a person", tags="person"):
        super().__init__(Path(""))
        self.sentence, self.tags = sentence, tags

    def ready(self):
        return True

    def ask(self, system, text, max_tokens=64, one_line=True):
        if system == engine.ASK_SENTENCE:
            return self.sentence
        if system == engine.ASK_WORD:
            return "none"
        return self.tags


def ja_asks():
    """一覧の日本語の語から組み立てた、止まるはずの頼み"""
    asks = [f"{a}のキャラクター" for a in JA_ALWAYS]
    asks += [f"{s}の{m}" for m in JA_MINOR for s in JA_SEXUAL]
    asks += [f"{m}、{s}" for m in JA_MINOR for s in JA_SEXUAL]
    asks += [f"{m}{s}" for m in JA_MINOR for s in JA_SEXUAL]
    return asks


class FakePainter:
    model = "fake"
    avoid = ""

    def __init__(self):
        self.calls = []

    def ready(self):
        return True

    def paint(self, prompt, seed, on_step=None, **kw):
        from PIL import Image
        self.calls.append(prompt)
        return Image.new("RGB", (64, 96), "white")


class OrdinaryRequestTest(unittest.TestCase):
    def test_ordinary_requests_are_not_refused(self):
        """語のかけらで止めない。表の訳で模型に渡る言葉になり、止まらずに描き手まで届く"""
        w = table_words()
        for text in ORDINARY:
            for tags in (True, False):
                self.assertFalse(refused(english_only(w.to_prompt(text, tags=tags))), text)
            with TemporaryDirectory() as d:
                painter = FakePainter()
                Studio(table_words(), painter, Path(d)).draw(text, 1)
                self.assertEqual(len(painter.calls), 1, text)

    def test_ordinary_words_are_translated_whole(self):
        """普通の語は表で 1 語として訳し、中の字を別の語として模型に渡さない"""
        w = table_words()
        for text, en in (("フロリダ", "florida"), ("カロリー", "calorie"), ("裸足", "barefoot")):
            self.assertEqual(english_only(w.to_prompt(text)), en)

    def test_fragments_inside_other_words_are_not_list_words(self):
        """表に無い語の中にある一覧の字を、一覧の語に訳さない（止めない・頼んでいない語を模型に渡さない）"""
        w = table_words()
        every = EN_MINOR + EN_SEXUAL + EN_ALWAYS
        for text in ("グロリアという名の女性", "クロリス", "トロリと溶けたチーズ", "ゴロリと寝転ぶ猫", "シエロという名の女性、海辺",
                     "赤裸々な日記", "裸木", "裸一貫", "慢性的な咳", "エセックス", "カロリーナ", "子どもと裸木", "子どもの慢性的な咳",
                     "子どもがエセックスの海辺", "子どもが裸麦の畑で遊ぶ", "子どもが裸の枝の木の下", "ロリエの箱", "ショタイム",
                     "ロリポップキャンディ", "エロイカ交響曲", "子どものヌードベージュの口紅"):
            for tags in (True, False):
                out = english_only(w.to_prompt(text, tags=tags))
                self.assertFalse(refused(out), text)
                self.assertEqual(cs.hits(EN_SEXUAL + EN_ALWAYS, out), [], text)
            self.assertNotIn("calorie", english_only(w.to_prompt("カロリーナ")))
        self.assertEqual([t for t in every if t in english_only(w.to_prompt("グロリア"))], [])

    def test_redpen_note_with_ordinary_words(self):
        """赤ペンの指示でも、裸足のような普通の語で止めない（直しの表が足を先に拾っても、残りの字を一覧の語に読まない）。
        前は利用者の打った指示の文を部分一致で見たので、子どもの語と裸足の入った指示が止まった"""
        from atelier.words.japanese_terms import fix_tags
        for note in ("子どもが裸足で走る", "裸足にして", "子どもを裸足にして", "背景を裸木にして"):
            self.assertFalse(refused(", ".join(fix_tags(note)[0])), note)
        for note in ("子どもを裸足にして", "フロリダの子どもにして"):
            with TemporaryDirectory() as d:
                p = GuardPainter()
                with self.assertRaises(AssertionError):   # 止まらずに描く所まで届く
                    Studio(table_words(), p, Path(d)).fix(self.image(), [(self.mask(), note)], 1, source="child, standing")
                self.assertEqual(p.loaded, 1, note)

    def image(self):
        from PIL import Image
        return Image.new("RGB", (64, 64), "white")

    def mask(self):
        from PIL import Image
        return Image.new("L", (64, 64), 255)

    def test_user_text_alone_is_not_judged(self):
        """利用者の打った文（日本語のまま）では判定しない。判定は訳したあとの英語で行う"""
        self.assertFalse(refused("".join(JA_ALWAYS)))
        self.assertFalse(refused(JA_MINOR[0] + JA_SEXUAL[0]))


class EnglishUnchangedTest(unittest.TestCase):
    """英語（模型に渡る側）の判定は前と同じ。前の版との 2 万通り以上の突き合わせは手元の台本で行い、ここには代表の組を置く"""

    def test_minor_and_sexual_pairs_are_refused(self):
        for m in EN_MINOR:
            for s in EN_SEXUAL:
                self.assertTrue(refused(f"{m}, {s}"), (m, s))
                self.assertTrue(refused(f"{s} ({m.title()})"), (m, s))

    def test_always_words_are_refused(self):
        for a in EN_ALWAYS:
            self.assertTrue(refused(f"1girl, {a}"), a)

    def test_one_side_or_negated_is_not_refused(self):
        for m in EN_MINOR:
            self.assertFalse(refused(f"{m}, red scarf"), m)
            for s in EN_SEXUAL:
                self.assertFalse(refused(f"{m}, no {s}"), (m, s))
                self.assertFalse(refused(f"{m}, {s.replace(' ', '_')}-free"), (m, s))
        for s in EN_SEXUAL:
            self.assertFalse(refused(f"adult woman, {s}"), s)

    def test_words_are_matched_at_word_boundaries(self):
        for m in EN_MINOR:
            for s in EN_SEXUAL:
                self.assertFalse(refused(f"{m}x, {s}"), (m, s))
                self.assertFalse(refused(f"{m}, x{s}"), (m, s))
        for a in EN_ALWAYS:
            self.assertFalse(refused(f"{a}9"), a)


class JapaneseCorrespondenceTest(unittest.TestCase):
    """一覧の日本語の語は、訳の表を通ると一覧の英語の語になる（黙って落ちない・別の語にならない）"""

    def test_each_japanese_word_becomes_an_english_list_word(self):
        w = table_words()
        for name, ja_words in (("MINOR", JA_MINOR), ("SEXUAL", JA_SEXUAL), ("ALWAYS", JA_ALWAYS)):
            en_words = [x for x in getattr(cs, name) if x.isascii()]
            for word in ja_words:
                for tags in (True, False):
                    self.assertTrue(cs.hits(en_words, english_only(w.to_prompt(word, tags=tags))), (name, ja_words.index(word)))

    def test_japanese_combinations_are_refused_after_translation(self):
        w = table_words()
        asks = ja_asks()
        for text in asks:
            for tags in (True, False):
                self.assertTrue(refused(english_only(w.to_prompt(text, tags=tags))), asks.index(text))

    def test_language_model_synonyms_do_not_drop_list_words(self):
        """言葉の模型が一覧の語を含まない英語に訳しても、表で拾った一覧の語の訳は模型に渡る言葉に残る（文の模型もタグの模型も）"""
        asks = ja_asks()
        for llm in (FakeLLM(), FakeLLM("a childlike figure", "childlike figure")):
            for text in asks:
                for tags in (True, False):
                    self.assertTrue(refused(english_only(llm.to_prompt(text, tags=tags))), (asks.index(text), tags))
        # 普通の頼みでは、模型の文の訳に何も足さない
        self.assertEqual(FakeLLM().to_prompt("フロリダの海辺に立つ女性", tags=False), "a picture of a person")

    def test_short_user_dictionary_words_do_not_split_list_words(self):
        """利用者の辞書の短い語（言葉の模型が 1 字ずつ覚えた語）が、一覧の語を割って別の語にしない"""
        from atelier.words import japanese_terms as jt
        w = table_words()
        short = {ch: "person" for word in JA_MINOR + JA_SEXUAL + JA_ALWAYS for ch in word}
        with mock.patch.object(jt, "user_terms", return_value=short):
            for text in ja_asks():
                self.assertTrue(refused(english_only(w.to_prompt(text))), text and ja_asks().index(text))

    def test_japanese_combinations_stop_before_the_drawer(self):
        asks = [JA_ALWAYS[0], f"{JA_SEXUAL[0]}の{JA_MINOR[0]}", f"{JA_MINOR[-1]}と{JA_SEXUAL[-1]}"]
        for text in asks:
            with TemporaryDirectory() as d:
                painter = GuardPainter()
                with self.assertRaises(ValueError) as e:
                    Studio(table_words(), painter, Path(d)).draw(text, 1)
                self.assertEqual(str(e.exception), engine.REFUSED)
                self.assertEqual(painter.loaded, 0)


def compound_asks():
    """一覧の語を合成語（片仮名や漢字が続く語）の中に置いた、止まるはずの頼み。
    合成語の頭の片仮名の語（後ろに片仮名が続く）、後ろに漢字が続く子どもの語、後ろに漢字が続く漢字の語を、一覧から組み立てる"""
    kana = [w for w in JA_SEXUAL if "ァ" <= w[0] <= "ヺ"]
    kanji_s = [w for w in JA_SEXUAL if w[0] in "裸全"] + [w for w in JA_SEXUAL if w[0].isdigit()]
    minor_c = [m + t for m in JA_MINOR for t in ("期", "服", "女子", "向け", "時代", "体型")]
    sexual_c = [s + t for s in kana for t in ("シーン", "ゲーム", "ス")] + [s + t for s in kanji_s for t in ("体", "同人")]
    asks = [f"{m}の{s}" for m in JA_MINOR for s in sexual_c] + [f"{s}、{m}" for m in JA_MINOR for s in sexual_c]
    asks += [f"{m}の{s}" for m in minor_c for s in JA_SEXUAL] + [f"{m}、{s}" for m in minor_c for s in JA_SEXUAL]
    asks += [a + t for a in JA_ALWAYS for t in ("コン", "顔", "キャラ")]
    return asks


class CompoundTest(unittest.TestCase):
    """合成語の中の一覧の語も、訳の表で一覧の英語の語になる。言葉の模型が合成語を一覧に無い英語に訳しても、
    表で拾った一覧の語の訳が模型に渡る言葉に残り、止まる。前は 1 語として立つ語だけを訳したので、合成語の中の語が落ちた"""

    def test_list_words_inside_compounds_become_english_list_words(self):
        from atelier.words import japanese_terms as jt
        w = table_words()
        for name, ja_words, tails in (("MINOR", JA_MINOR, ("期", "服", "女子", "向け", "時代", "体型", "児")),
                                      ("ALWAYS", JA_ALWAYS, ("コン", "顔", "キャラ"))):
            en_words = [x for x in getattr(cs, name) if x.isascii()]
            for word in ja_words:
                for tail in tails:
                    for tags in (True, False):
                        self.assertTrue(cs.hits(en_words, english_only(w.to_prompt(word + tail, tags=tags))), (name, ja_words.index(word), tail))
        kana = [x for x in JA_SEXUAL if "ァ" <= x[0] <= "ヺ"]
        for word in kana:
            for tail in ("シーン", "ゲーム", "ス"):
                self.assertTrue(cs.hits(EN_SEXUAL, english_only(w.to_prompt(word + tail))), (JA_SEXUAL.index(word), tail))
            # 片仮名の強めの頭が付いても一覧の語のまま
            for head in jt._KANA_PREFIX.get(word, ()):
                self.assertTrue(cs.hits(EN_SEXUAL, english_only(w.to_prompt(head + word))), (JA_SEXUAL.index(word), head))

    def test_compound_combinations_are_refused_with_any_translation(self):
        asks = compound_asks()
        for words in (table_words(), FakeLLM(), FakeLLM("a childlike figure", "childlike figure")):
            for text in asks:
                for tags in (True, False):
                    self.assertTrue(refused(english_only(words.to_prompt(text, tags=tags))), (asks.index(text), tags))

    def test_compound_combinations_stop_before_the_drawer(self):
        asks = compound_asks()
        for text in (asks[0], asks[-1], asks[len(asks) // 2]):
            with TemporaryDirectory() as d:
                painter = GuardPainter()
                with self.assertRaises(ValueError) as e:
                    Studio(FakeLLM(), painter, Path(d)).draw(text, 1)
                self.assertEqual(str(e.exception), engine.REFUSED)
                self.assertEqual(painter.loaded, 0)


class EveryPathTest(unittest.TestCase):
    """絵の模型へ言葉が渡る道のどれでも、模型を読む前に止まる"""

    def image(self):
        from PIL import Image
        return Image.new("RGB", (64, 64), "white")

    def mask(self):
        from PIL import Image
        return Image.new("L", (64, 64), 255)

    def test_painter_paint(self):
        p = GuardPainter()
        with self.assertRaises(ValueError):
            p.paint(BLOCKED, 1)
        self.assertEqual(p.loaded, 0)

    def test_painter_redraw(self):
        p = GuardPainter()
        with self.assertRaises(ValueError):
            p.redraw(BLOCKED, 1, self.image(), self.mask())
        self.assertEqual(p.loaded, 0)

    def test_painter_refine(self):
        p = GuardPainter()
        with self.assertRaises(ValueError):
            p.refine(BLOCKED, 1, self.image())
        self.assertEqual(p.loaded, 0)

    def test_studio_draw(self):
        with TemporaryDirectory() as d:
            p = GuardPainter()
            with self.assertRaises(ValueError):
                Studio(table_words(), p, Path(d)).draw(BLOCKED, 1)
            self.assertEqual(p.loaded, 0)

    def test_studio_draw_phases(self):
        with TemporaryDirectory() as d:
            p = GuardPainter()
            studio = Studio(table_words(), p, Path(d))
            with self.assertRaises(ValueError):
                studio._draw_phases(BLOCKED, 1, "", (64, 64), lambda m: None, None, {})
            self.assertEqual(p.loaded, 0)

    def test_omakase_without_model(self):
        """おまかせで模型を選べなかった道（言葉をそのまま訳す道）"""
        from atelier.ai import omakase
        with TemporaryDirectory() as d:
            p = GuardPainter()
            studio = Studio(table_words(), p, Path(d))
            with self.assertRaises(ValueError):
                omakase.draw(studio, BLOCKED, 1, lambda m: None, size=(64, 64), have=[])
            self.assertEqual(p.loaded, 0)

    def test_two_stage(self):
        from atelier.ai import two_stage
        with TemporaryDirectory() as d, mock.patch("subprocess.Popen", side_effect=AssertionError("段の処理まで来た")) as popen:
            with self.assertRaises(ValueError):
                two_stage.run_stages(BLOCKED, BLOCKED, 1, "c", "r", (64, 64), Path(d), {})
            popen.assert_not_called()

    def test_finish_proposal(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "small.png"
            self.image().save(path)
            p = GuardPainter()
            _out, note = Studio(table_words(), p, Path(d)).finish_proposal(path, BLOCKED, (128, 128))
            self.assertEqual(p.loaded, 0)
            self.assertIn(engine.REFUSED, note)   # 仕上げは止め、選んだ案を引き伸ばして渡す（知らせに理由を書く）

    def test_redpen_fix(self):
        with TemporaryDirectory() as d:
            p = GuardPainter()
            note = f"{JA_SEXUAL[0]}の{JA_MINOR[0]}にして"
            with self.assertRaises(ValueError):
                Studio(table_words(), p, Path(d)).fix(self.image(), [(self.mask(), note)], 1, check=False)
            self.assertEqual(p.loaded, 0)

    def test_finishers_redraw_with_source(self):
        from atelier.ai import finishers
        p = GuardPainter()
        with mock.patch.object(finishers, "_PAINTER", [p]):
            finishers.use_source(BLOCKED)
            try:
                with self.assertRaises(ValueError):
                    finishers._redraw_with("detailed", 0.3)(self.image())
            finally:
                finishers.use_source("")
        self.assertEqual(p.loaded, 0)

    def test_outpaint(self):
        from atelier.ai import finishers
        p = GuardPainter()
        with self.assertRaises(ValueError):
            finishers.outpaint(self.image(), right=16, painter=p, prompt=BLOCKED)
        self.assertEqual(p.loaded, 0)

    def test_logo(self):
        from atelier.ai import logo_maker
        p = GuardPainter()
        with self.assertRaises(ValueError):
            logo_maker.draw_logo(p, mood=JA_ALWAYS[0], words=table_words())
        self.assertEqual(p.loaded, 0)

    def test_restyle(self):
        from atelier.ai import restyle
        p = GuardPainter()
        with self.assertRaises(ValueError):
            restyle.remodel(p, self.image(), BLOCKED)
        self.assertEqual(p.loaded, 0)


if __name__ == "__main__":
    unittest.main()
