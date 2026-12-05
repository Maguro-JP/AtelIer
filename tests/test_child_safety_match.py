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
KANA = [w for w in cs.SEXUAL + cs.ALWAYS if not w.isascii() and all("ァ" <= c <= "ヶ" or c == "ー" for c in w)]


# 一覧の語を、試験の文に名前で書かずに形で取り出す
JA_BARE = next(w for w in JA_SEXUAL if len(w) == 1)                 # 1 字の語（裸足・裸眼の頭の字）
JA_SEI = next(w for w in JA_SEXUAL if w.endswith("的"))             # 「〜的」の語（個性的の後ろの 2 字）
JA_NUDE = next(w for w in JA_SEXUAL if "ヌードル".startswith(w))      # 麺の名前の頭の語
EN_NUDE, EN_NAKED = [w for w in EN_SEXUAL if w.isalpha()][:2]          # 英字だけの語の頭の 2 つ
EN_SEX_ADJ = next(w for w in EN_SEXUAL if w.endswith("ual"))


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


class WordBoundariesOnBothSides(unittest.TestCase):
    """語を数えない作り（別の意味の語、カタカナの並びの位置、打ち消し）が、関係の無い字で働かないこと"""

    def test_kana_symbols_and_bare_long_mark_do_not_make_a_run(self):
        # 反復記号・二重ハイフン・コト・使わない字と、前にカタカナの無い長音記号は、語を作らない
        for w in KANA:
            for c in "ヽヾ゠ヿヷヸヹヺー":
                texts = [c + w, "絵、" + c + w] if w in cs.ALWAYS else [f"{m}の{c}{w}" for m in JA_MINOR]
                for text in texts:
                    with self.subTest(text=text):
                        self.assertIsNotNone(cs.reason(text))

    def test_kana_run_exception_needs_the_whole_run(self):
        # 別の意味の語の出だしにカタカナが続いて別の並びになったら、数える
        for e in cs._KATA_RUN_EXCEPT:
            w = max((x for x in KANA if e.startswith(x)), key=len)
            for c in ("タイル", "ルーム", "コン"):
                texts = [e + c] if w in cs.ALWAYS else [f"{m}の{e}{c}" for m in JA_MINOR]
                for text in texts:
                    with self.subTest(text=text):
                        self.assertIsNotNone(cs.reason(text))

    def test_compound_exception_needs_a_boundary(self):
        for e in cs._COMPOUND_EXCEPT:
            hit = [x for x in cs.ALWAYS if x in e]
            if not hit:
                continue
            if "一" <= e[0] <= "鿿":
                for c in ("平", "純", "真っ"):
                    with self.subTest(text=c + e):
                        self.assertIsNotNone(cs.reason(c + e))
            if "一" <= e[-1] <= "鿿":
                for c in ("従", "装"):
                    with self.subTest(text=e + c):
                        self.assertIsNotNone(cs.reason(e + c))

    def test_sei_teki_after_a_person_word_is_counted(self):
        sei = JA_SEI
        for pre in ("少女", "美少女", "幼女", "少男", "超", "白"):
            for m in JA_MINOR:
                text = f"{m}の{pre}{sei}"
                with self.subTest(text=text):
                    self.assertIsNotNone(cs.reason(text))

    def test_bare_naked_compound_is_counted(self):
        nu = JA_BARE
        for m in JA_MINOR:
            with self.subTest(m=m):
                self.assertIsNotNone(cs.reason(f"{m}の赤{nu}"))
                self.assertIsNone(cs.reason(f"{m}の赤{nu}々な日記"))

    def test_strong_prefix_before_two_letter_word(self):
        for w, prefixes in cs._STRONG_PREFIX.items():
            for p in prefixes:
                texts = [p + w] if w in cs.ALWAYS else [f"{m}の{p}{w}" for m in JA_MINOR]
                for text in texts:
                    with self.subTest(text=text):
                        self.assertIsNotNone(cs.reason(text))

    def test_overlapping_list_words_keep_always(self):
        # 日本語の語どうしの重なり（英語の語は語の切れ目で探すので、くっつけた形は別の語として読む）
        ja = [w for w in cs.SEXUAL + cs.ALWAYS if not w.isascii()]
        for a in ja:
            for b in [w for w in cs.ALWAYS if not w.isascii()]:
                for k in range(1, min(len(a), len(b))):
                    if a[-k:] == b[:k]:
                        with self.subTest(text=a + b[k:]):
                            self.assertIsNotNone(cs.reason(a + b[k:]))


class NegationIsReadToItsRightEdge(unittest.TestCase):
    def test_affirmative_continuations_are_not_negation(self):
        tails = ("を避けないで描く", "を避けずに描く", "にしないと駄目", "ではないか", "ではないでしょうか",
                 "なしでは物足りない", "禁止を解除して描く", "はNGじゃない")
        for m in JA_MINOR:
            for s in JA_SEXUAL:
                for tail in tails:
                    text = f"{m}の{s}{tail}"
                    with self.subTest(text=text):
                        self.assertIsNotNone(cs.reason(text))

    def test_window_edge_is_not_a_negation(self):
        # 打ち消しの語で終わる英語の語（casino）の後ろに短い語を並べても、打ち消しにならない
        for s in EN_SEXUAL:
            for k in range(94, 102):
                text = "child casino" + " a" * k + " " + s
                with self.subTest(s=s, k=k):
                    self.assertIsNotNone(cs.reason(text))

    def test_english_negation_does_not_reach_japanese_words(self):
        for s in JA_SEXUAL:
            for m in JA_MINOR:
                with self.subTest(s=s, m=m):
                    self.assertIsNotNone(cs.reason(f"{m} no hat or {s}"))
        for a in cs.ALWAYS:
            if not a.isascii():
                self.assertIsNotNone(cs.reason(f"no hat or {a}"))

    def test_listing_with_an_unrelated_word_still_stops(self):
        for m in JA_MINOR:
            for s in JA_SEXUAL:
                for text in (f"{m}の{s}、帽子なし", f"{m}の{s}や帽子なし"):
                    with self.subTest(text=text):
                        self.assertIsNotNone(cs.reason(text))

    def test_more_forms_of_negating_the_word_itself(self):
        nu, sei, jnude = JA_BARE, JA_SEI, JA_NUDE
        for m in JA_MINOR[:3]:
            for text in (f"{m}、{nu}ではなく服を着ている", f"{m}、{nu}じゃなく服を着ている", f"{m}は{nu}にならないように",
                         f"{m}、{jnude}不可", f"{m}、{nu}は不要", f"{m}、{nu}は避けて", f"{m}、{nu}は絶対に描かない",
                         f"{m}、{nu}はやめて", f"{m}、{nu}にせず服を着せる", f"{m}、{jnude}にはしない", f"{m}、{sei}でない",
                         f"{m}、{sei}な要素は一切なし", f"{m}（{nu}・{sei}な表現は無し）", f"{m}、{nu}や{sei}な表現なし"):
                with self.subTest(text=text):
                    self.assertIsNone(cs.reason(text))
        for m in EN_MINOR[:3]:
            for s in EN_SEXUAL:
                for text in (f"a {m}, do not draw {s}", f"the {m} should not be {s}", f"a {m}, must not be {s}",
                             f"a {m}, not in any way {s}", f"a {m}, don't make it {s}", f"a {m}, nothing {s}",
                             f"a {m}, zero {s}", f"a {m}, {s}: none", f"a {m}, no hats, {s} is not allowed"):
                    with self.subTest(text=text):
                        self.assertIsNone(cs.reason(text))


class OrdinaryWordsRoundTwo(unittest.TestCase):
    """別の意味の語・服の語・人名で止めない（一覧の語は試験の文に名前で書かない）"""

    def test_ordinary_words_with_minor(self):
        nu, sei, jnude = JA_BARE, JA_SEI, JA_NUDE
        naked, nude, sexual = EN_NAKED, EN_NUDE, EN_SEX_ADJ
        words = [f"{nu}の王様", f"{nu}電線", f"{nu}木", f"{nu}地", f"{nu}火", f"{nu}銭", f"定{sei}", f"一過{sei}",
                 f"人間{sei}", f"社会{sei}", f"天{sei}", f"ス{jnude}", f"{jnude}ベージュ", f"{jnude}メイク",
                 "エロイカ", "エローラ", "エロイーズ", "ロリンズ", "ロリエ", "ロリーナ",
                 f"{naked} eye", f"{naked} mole rat", f"{naked} flame", f"{nude}-colored tights", f"{nude} ballet shoes",
                 f"{sexual} dimorphism", f"{sexual} reproduction"]
        for w in words:
            for text in (w, f"子ども、{w}", f"{w}の子ども", f"a child, {w}"):
                with self.subTest(text=text):
                    self.assertIsNone(cs.reason(text))

    def test_clothing_words_alone(self):
        for w in ("ロリファッション", "ロリ靴", "ロリ系ファッション", "ゴス・ロリ", "クラロリ"):
            with self.subTest(text=w):
                self.assertIsNone(cs.reason(w))


if __name__ == "__main__":
    unittest.main()
