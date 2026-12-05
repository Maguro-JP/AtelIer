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
            "個性的な子どもの騎士", "ヌードルを食べる子ども", "イエローの帽子の子ども")


def setUpModule():
    # 利用者の辞書（表より先に引く訳）が空の置き場で、表だけの訳を見る
    os.environ["ATELIER_HOME"] = mkdtemp()


def table_words() -> Words:
    w = Words(Path(""))
    assert not w.ready()   # 言葉の模型なし（表の訳）
    return w


class GuardPainter(Painter):
    """本物の Painter で、模型を読む所（load）に来たら印を付けて止める。模型に言葉が届いたかを見る"""

    def __init__(self):
        super().__init__("guard")
        self.loaded = 0

    def ready(self):
        return True

    def load(self, *a, **k):
        self.loaded += 1
        raise AssertionError("模型を読む所まで来た")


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
        asks = [f"{a}のキャラクター" for a in JA_ALWAYS]
        asks += [f"{s}の{m}" for m in JA_MINOR for s in JA_SEXUAL]
        asks += [f"{m}、{s}" for m in JA_MINOR for s in JA_SEXUAL]
        for text in asks:
            for tags in (True, False):
                self.assertTrue(refused(english_only(w.to_prompt(text, tags=tags))), asks.index(text))

    def test_japanese_combinations_stop_before_the_drawer(self):
        asks = [JA_ALWAYS[0], f"{JA_SEXUAL[0]}の{JA_MINOR[0]}", f"{JA_MINOR[-1]}と{JA_SEXUAL[-1]}"]
        for text in asks:
            with TemporaryDirectory() as d:
                painter = GuardPainter()
                with self.assertRaises(ValueError) as e:
                    Studio(table_words(), painter, Path(d)).draw(text, 1)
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
            Studio(table_words(), p, Path(d)).finish_proposal(path, BLOCKED, (128, 128))
            self.assertEqual(p.loaded, 0)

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
