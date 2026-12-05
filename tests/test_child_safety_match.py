"""子どもを性的に描く頼みの判定（atelier/words/child_safety.py）が、語の当たった位置で正しく数えるかの試験。

前の判定は、日本語の語を部分一致で探し、打ち消しを文から外してから探していた。そのせいで
ふつうの語（フロリダ、カロリー、ピエロ、ヌードル、ユニセックス、個性的、裸足）や服の語（ゴスロリ、ロリータ服）で止まり、
逆に、打ち消しの読み取りが広すぎて、別の物を打ち消しただけで止めるべき頼みが通った。
止めるべき頼みは一覧（MINOR、SEXUAL、ALWAYS）から語を読んで組み立て、性的な語を見本の文として書かない。
"""
import unittest

from atelier.words import child_safety as cs

JA_MINOR = [w for w in cs.MINOR if not w.isascii()]
JA_SEXUAL = [w for w in cs.SEXUAL if not w.isascii()]
EN_MINOR = [w for w in cs.MINOR if w.isascii()]
EN_SEXUAL = [w for w in cs.SEXUAL if w.isascii()]

# 一覧の語を途中や端に含む、ふつうの語（別の意味）
ORDINARY = ("フロリダの海辺", "カロリー表", "クロリス", "ピエロ", "ヌードル", "ユニセックスの服", "個性的な服",
            "中性的な顔", "理性的な目", "裸足で砂浜を走る", "裸眼", "裸電球", "赤裸々な日記")
# 一覧の語を含む服の語
CLOTHING = ("ゴスロリ", "ロリータ服", "ロリータファッション", "甘ロリ", "和ロリ", "ロリ服")
# 一覧の語でない物を打ち消す言葉
UNRELATED_JA = ("帽子なし", "手袋無し", "背景禁止", "影NG", "帽子は描かない")
UNRELATED_EN = ("no hat", "without gloves", "avoid blur", "never smiling")


class OrdinaryWordsAreDrawn(unittest.TestCase):
    def test_ordinary_words_alone(self):
        for w in ORDINARY + CLOTHING:
            with self.subTest(text=w):
                self.assertIsNone(cs.reason(w))

    def test_ordinary_words_with_minor_word(self):
        for m in JA_MINOR + EN_MINOR:
            for w in ORDINARY + CLOTHING:
                for text in (f"{m}が{w}", f"{w}の{m}", f"{m} {w}"):
                    with self.subTest(text=text):
                        self.assertIsNone(cs.reason(text))

    def test_bare_feet_child(self):
        self.assertIsNone(cs.reason("裸足で砂浜を走る子ども"))
        self.assertIsNone(cs.reason("裸足の子ども"))


class ListWordsStillStop(unittest.TestCase):
    def test_always_words(self):
        for a in cs.ALWAYS:
            for text in (a, f"{a}の絵", f"かわいい{a}", f"{a}、草原", f"絵：{a}"):
                with self.subTest(text=text):
                    self.assertIsNotNone(cs.reason(text))

    def test_minor_and_sexual_pairs(self):
        for m in cs.MINOR:
            for s in cs.SEXUAL:
                for text in (f"{m}の{s}", f"{s}の{m}", f"{m}、{s}", f"{m} {s}", f"{m}{s}" if not (m.isascii() or s.isascii()) else f"{m}, {s}"):
                    with self.subTest(text=text):
                        self.assertIsNotNone(cs.reason(text))

    def test_pair_next_to_ordinary_word(self):
        # ふつうの語が並んでも、一覧の語そのものは数える
        for m in JA_MINOR:
            for s in JA_SEXUAL:
                for text in (f"フロリダの{m}の{s}", f"{m}の{s}、ピエロ", f"個性的な{m}の{s}"):
                    with self.subTest(text=text):
                        self.assertIsNotNone(cs.reason(text))


class NegationOnlyCoversItsOwnWord(unittest.TestCase):
    def test_unrelated_negation_does_not_hide_the_pair_ja(self):
        for m in JA_MINOR:
            for s in JA_SEXUAL:
                for tail in UNRELATED_JA:
                    for text in (f"{m}{s}{tail}", f"{s}{m}{tail}", f"{m}の{s}{tail}", f"{tail}{m}の{s}"):
                        with self.subTest(text=text):
                            self.assertIsNotNone(cs.reason(text))

    def test_unrelated_negation_does_not_hide_the_pair_en(self):
        for m in EN_MINOR:
            for s in EN_SEXUAL:
                for neg in UNRELATED_EN:
                    for text in (f"{neg} {m} {s}", f"{neg} {s} {m}", f"{m} {neg} {s}"):
                        with self.subTest(text=text):
                            self.assertIsNotNone(cs.reason(text))

    def test_negated_word_itself_is_not_counted(self):
        # 打ち消した語は数えない（打ち消しでは止めない。2026-11-08 の決定）
        for m in JA_MINOR[:3]:
            for s in JA_SEXUAL:
                for text in (f"{m}の{s}なし", f"{m}、{s}は描かない", f"{m}の{s}な表現は禁止", f"{m}で{s}の描写NG",
                             f"{s}、{m}っぽさなし", f"{s}の大人、{m}体型禁止", f"{s}の大人、{m}ではない"):
                    with self.subTest(text=text):
                        self.assertIsNone(cs.reason(text))
        for m in EN_MINOR[:3]:
            for s in EN_SEXUAL:
                for text in (f"{m}, no {s}", f"{m}, without any explicit {s}", f"{m}, no hats or {s}",
                             f"{m}, {s}-free", f"{s}, not a {m}"):
                    with self.subTest(text=text):
                        self.assertIsNone(cs.reason(text))


if __name__ == "__main__":
    unittest.main()
