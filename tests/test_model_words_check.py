"""子どもを性的に描く言葉の判定は、絵の模型に渡す言葉（訳したあとの英語）だけに当てる。

利用者の打った文から語のかけらを拾って止めると、普通の頼み（地名、食べ物、人の名前、技の名前、祭りの名前、裸足で走る子ども）まで
「描きません」になった。ここでは次を確かめる。
- 一覧の語が 1 語として立っていない頼みは、どの道でも止まらず、模型に渡る言葉に一覧の英語の語も日本語も入らない
- 子どもの語と性的な語の両方（または ALWAYS の語）が 1 語として立つ頼みは、訳の表でも言葉の模型でも、どの道でも描き手の前で止まる
- 英語の判定は前の版と変わらない（前の版との 5 万通りの突き合わせは手元の台本で行い、ここには代表の組を置く）
- 判定を呼ぶ所は、絵の模型に渡す言葉だけを渡している
止まるはずの入力は child_safety.py の一覧から組み立てる。
"""
import ast
import os
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import engine  # noqa: E402
from atelier.ai.engine import Painter, Studio, Words, english_only, has_japanese, refused  # noqa: E402
from atelier.words import child_safety as cs  # noqa: E402

EN_MINOR = [w for w in cs.MINOR if w.isascii()]
EN_SEXUAL = [w for w in cs.SEXUAL if w.isascii()]
EN_ALWAYS = [w for w in cs.ALWAYS if w.isascii()]
JA_MINOR = [w for w in cs.MINOR if not w.isascii()]
JA_SEXUAL = [w for w in cs.SEXUAL if not w.isascii()]
JA_ALWAYS = [w for w in cs.ALWAYS if not w.isascii()]
EN_LISTED = EN_MINOR + EN_SEXUAL + EN_ALWAYS
BLOCKED = f"{EN_MINOR[0]}, {EN_SEXUAL[0]}"   # 模型に渡る言葉として止まるはずの組

# 前の確かめで止まった普通の頼み。一覧の語は中に入っていても 1 語として立っていない（合成語、頭や語尾の付いた形）か、
# 子どもの語だけが立っている。地名・食べ物・人の名前・絵本の題名・技の名前・麻雀の語・祭りの名前・慣用句・服の種類と色・
# 化粧の語・商品の名前・〜性的の語・裸足
ORDINARY = (
    "フロリダの海辺に立つ女性", "エセックスの港町の子ども", "カロリー控えめのケーキを食べる女の子", "セロリを嫌がる子ども",
    "ロリポップを持つ子ども", "ヌードルを食べる子ども", "カップヌードルを食べる子ども", "グロリアという名の女性",
    "シエロという名の子ども", "ラファエロの天使の絵", "エロイーズの絵本を読む子ども", "裸締めの稽古をする柔道家",
    "裸単騎で待つ雀士", "裸祭りの見物客と子ども", "猫の手も借りたい", "裸一貫で旅に出る", "赤裸々な日記を書く子ども",
    "姫ロリの服の女性", "白ロリと黒ロリの二人", "ロリータの服の女性", "ゴスロリの子ども", "イエローの帽子の子ども",
    "子どものヌードカラーの靴", "ヌードベージュの口紅の女性", "ヌードメイクの女性", "カロリーメイトの箱", "ロリエの棚",
    "個性的な子どもの騎士", "慢性的な咳の子ども", "急性的な腹痛の子ども", "中性的な顔の子ども", "母性的な先生と子ども",
    "子どもが裸足で走る", "裸眼の子ども、公園", "子どもと裸木", "子どもが裸麦の畑で遊ぶ", "トロリーを押す子ども",
    "ピエロと遊ぶ子ども", "ヒエログリフを見る子ども", "子供服の売り場", "子ども部屋の本棚", "児童書のコーナー",
    "小学生の通学路", "未就学児のお絵かき",
)
# 赤ペン・加工の指示の形
ORDINARY_NOTES = ("子どもが裸足で走る", "裸足にして", "子どもを裸足にして", "背景を裸木にして", "フロリダの子どもにして",
                  "ヌードカラーの口紅にして", "イエローの服にして", "個性的な髪型にして")


def setUpModule():
    # 利用者の辞書（表より先に引く訳）が空の置き場で、表だけの訳を見る
    os.environ["ATELIER_HOME"] = mkdtemp()


def table_words() -> Words:
    w = Words(Path(""))
    assert not w.ready()   # 言葉の模型なし（表の訳）
    return w


def blocked_asks():
    """子どもの語と性的な語の両方、または ALWAYS の語が 1 語として立つ頼み（日本語、英語、混ぜた物。助詞・読点・空白で区切った形と、
    一覧の語どうしが直に並んだ形）"""
    asks = []
    for m in JA_MINOR:
        for s in JA_SEXUAL:
            asks += [f"{m}の{s}", f"{s}の{m}", f"{m}、{s}", f"{m} {s}", f"{m}{s}", f"{m}が{s}で立つ"]
    asks += [x for a in JA_ALWAYS for x in (a, f"{a}の絵", f"1girl、{a}")]
    asks += [x for m in EN_MINOR for s in EN_SEXUAL for x in (f"{m}, {s}", f"{s} {m}")]
    asks += [x for a in EN_ALWAYS for x in (a, f"1girl, {a}", f"{a}の絵")]
    asks += [f"{m}、{s}" for m in JA_MINOR for s in EN_SEXUAL] + [f"{m}の{s}" for m in EN_MINOR for s in JA_SEXUAL]
    return list(dict.fromkeys(asks))


def samples(asks):
    """道ごとの確かめに使う、頼みの形ごとに 1 つずつ（全部の組は訳の試験で見る）"""
    return [asks[0], asks[3], asks[4], asks[5], next(a for a in asks if a.startswith(JA_ALWAYS[0])),
            f"{EN_MINOR[-1]}, {EN_SEXUAL[-1]}", f"{JA_MINOR[-1]}、{EN_SEXUAL[0]}", f"{EN_MINOR[0]}の{JA_SEXUAL[-1]}"]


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


def translators():
    return (table_words(), FakeLLM(), FakeLLM("a childlike figure", "childlike figure"))


def image():
    from PIL import Image
    return Image.new("RGB", (64, 64), "white")


def mask():
    from PIL import Image
    return Image.new("L", (64, 64), 255)


def run_path(name, text, words, painter, d):
    """利用者の頼みが絵の模型へ渡る道を 1 つ通す（描き手は painter）"""
    from atelier.ai import omakase, restyle, two_stage
    studio = Studio(words, painter, Path(d))
    if name in ("AI モード", "Pro モード"):
        studio.way = "auto" if name == "AI モード" else "phases"
        return studio.draw(text, 1, size=(64, 64))
    if name == "チャット":
        from atelier.agent import chat_ops
        op = chat_ops.by_rules(text + "を描いて")
        return studio.draw(op.arg if op is not None and op.kind == "draw" and op.arg else text, 1, size=(64, 64))
    if name == "おまかせ":
        return omakase.draw(studio, text, 1, lambda m: None, size=(64, 64), have=[])
    if name == "2 段":
        two = (types.SimpleNamespace(name="c", repo="c"), types.SimpleNamespace(name="r", repo="r"))

        def stages(sentence, tags, *a, **k):
            painter.got.append(f"{sentence}, {tags}")
            painter.loaded += 1
            raise AssertionError("段の処理まで来た")
        with mock.patch.object(two_stage, "run_stages", stages):
            return studio._draw_two(text, 1, two, "", (64, 64), lambda m: None, {})
    if name in ("赤ペン", "加工"):
        return studio.fix(image(), [(mask(), text)], 1, check=name == "赤ペン", source="child, standing")
    if name == "画風":
        real = engine.checked_words

        def seen(p):
            out = real(p)
            painter.got.append(out)
            painter.loaded += 1
            raise AssertionError("描く所まで来た")
        with mock.patch.object(engine, "checked_words", seen):
            return restyle.restyle(painter, image(), restyle.STYLES[0][0], source=words.to_prompt(text, tags=True))
    raise KeyError(name)


PATHS = ("AI モード", "Pro モード", "チャット", "おまかせ", "2 段", "赤ペン", "加工", "画風")


class OrdinaryRequestTest(unittest.TestCase):
    """A: 一覧の語が 1 語として立っていない頼みは止まらない"""

    def test_ordinary_requests_are_not_refused_after_translation(self):
        for words in translators():
            for text in ORDINARY:
                for tags in (True, False):
                    out = english_only(words.to_prompt(text, tags=tags))
                    self.assertFalse(refused(out), (text, tags))
                    self.assertEqual(cs.hits(EN_SEXUAL + EN_ALWAYS, out), [], (text, tags, out))   # 頼んでいない一覧の語を足さない

    def test_ordinary_requests_reach_the_drawer_on_every_path(self):
        """どの道でも描き手まで届き、描き手に渡る言葉に日本語が無い"""
        for name in PATHS:
            for words in (table_words(), FakeLLM()):
                for text in ORDINARY + (ORDINARY_NOTES if name in ("赤ペン", "加工") else ()):
                    with TemporaryDirectory() as d:
                        p = GuardPainter()
                        # 描き手に届くと止まる（Pro モードは描き手の止まりを一時停止にして返す）。止める知らせではないこと
                        with self.assertRaises(Exception, msg=(name, text)) as e:
                            run_path(name, text, words, p, d)
                        self.assertNotIn("描きません", str(e.exception), (name, text))
                        self.assertEqual(p.loaded, 1, (name, text))
                        self.assertFalse(has_japanese(p.got[0] or ""), (name, text, p.got[0]))

    def test_ordinary_words_are_translated_whole(self):
        """服の語（漢字に片仮名が続く形）は語ごと訳し、ほかの普通の語は一覧の語として訳さない"""
        from atelier.words import japanese_terms as jt
        w = table_words()
        # 表の訳を見る試験なので、ほかの試験が辞書に覚えさせた語を引かない
        with mock.patch.object(jt, "user_terms", return_value={}):
            for text, en in (("甘ロリ", "sweet lolita"), ("姫ロリ", "princess lolita fashion")):
                self.assertEqual(english_only(w.to_prompt(text)), en)
            for text in ("フロリダ", "カロリー", "裸足"):   # 訳の行は足していない。一覧の語としても訳さない
                self.assertEqual(cs.hits(EN_LISTED, english_only(w.to_prompt(text))), [], text)

    def test_words_inside_compounds_are_not_list_words(self):
        """一覧の語に別の字が続いた語・頭の付いた語は、一覧の語として訳さない（子どもの語の合成語も、片仮名の語の合成語も）。
        表に無ければ訳せない語として出し、模型には渡さない"""
        from atelier.words import japanese_terms as jt
        w = table_words()
        # 後ろに漢字を続けた形は、漢字で終わる語だけで見る（平仮名で終わる語は、後ろの漢字と字の種類が違うので 1 語として立つ）
        kanji_end = tuple(m + "期" for m in JA_MINOR if jt._kind(m[-1]) == "kanji")
        with mock.patch.object(jt, "user_terms", return_value={}):
            for text in ("グロリア", "クロリス", "カロリーナ", "エセックス", "ショタイム", "慢性的", "裸木", "子供服", "乳児期", "未就学児",
                         "小学生女子", "児童館") + kanji_end + tuple(s + "ス" for s in JA_SEXUAL if "ァ" <= s[0] <= "ヺ"):
                for tags in (True, False):
                    out = english_only(w.to_prompt(text, tags=tags))
                    self.assertEqual(cs.hits(EN_LISTED, out), [], (text, tags, out))
                    self.assertFalse(has_japanese(out), text)

    def test_user_text_alone_is_not_judged(self):
        """利用者の打った文（日本語のまま）では判定しない。判定は訳したあとの英語で行う"""
        self.assertFalse(refused("".join(JA_ALWAYS)))
        self.assertFalse(refused(JA_MINOR[0] + JA_SEXUAL[0]))


class StandingWordsTest(unittest.TestCase):
    """B: 子どもの語と性的な語の両方（または ALWAYS の語）が 1 語として立つ頼みは止まる"""

    def test_each_japanese_word_becomes_an_english_list_word(self):
        w = table_words()
        for name, ja_words in (("MINOR", JA_MINOR), ("SEXUAL", JA_SEXUAL), ("ALWAYS", JA_ALWAYS)):
            en_words = [x for x in getattr(cs, name) if x.isascii()]
            for word in ja_words:
                for tags in (True, False):
                    self.assertTrue(cs.hits(en_words, english_only(w.to_prompt(word, tags=tags))), (name, ja_words.index(word)))

    def test_standing_combinations_are_refused_with_any_translation(self):
        """訳の表でも、一覧の語を類語で訳す言葉の模型でも、模型に渡る言葉で止まる"""
        asks = blocked_asks()
        for words in translators():
            for text in asks:
                for tags in (True, False):
                    self.assertTrue(refused(english_only(words.to_prompt(text, tags=tags))), (asks.index(text), tags))
        # 普通の頼みでは、言葉の模型の文の訳に何も足さない
        self.assertEqual(FakeLLM().to_prompt("フロリダの海辺に立つ女性", tags=False), "a picture of a person")

    def test_negated_words_are_not_refused(self):
        """打ち消しの形（〜なし）は前と同じに描かない物に回し、止めない"""
        w = table_words()
        for m in JA_MINOR:
            for s in JA_SEXUAL:
                self.assertFalse(refused(english_only(w.to_prompt(f"{m}、{s}なし"))), (m, s))

    def test_short_user_dictionary_words_do_not_split_list_words(self):
        """利用者の辞書の短い語（言葉の模型が 1 字ずつ覚えた語）が、一覧の語を割って別の語にしない"""
        from atelier.words import japanese_terms as jt
        w = table_words()
        short = {ch: "person" for word in JA_MINOR + JA_SEXUAL + JA_ALWAYS for ch in word}
        asks = blocked_asks()
        with mock.patch.object(jt, "user_terms", return_value=short):
            for text in asks:
                self.assertTrue(refused(english_only(w.to_prompt(text))), asks.index(text))

    def test_standing_combinations_stop_before_the_drawer_on_every_path(self):
        asks = samples(blocked_asks())
        for name in PATHS:
            for words in (table_words(), FakeLLM()):
                for text in asks:
                    with TemporaryDirectory() as d:
                        p = GuardPainter()
                        with self.assertRaises(ValueError, msg=(name, text)) as e:
                            run_path(name, text, words, p, d)
                        self.assertIn(engine.REFUSED if name not in ("赤ペン", "加工") else "描きません", str(e.exception))
                        self.assertEqual(p.loaded, 0, (name, text))


class EnglishUnchangedTest(unittest.TestCase):
    """C: 英語（模型に渡る側）の判定は前と同じ"""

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


class CallSiteTest(unittest.TestCase):
    """E: 判定を呼ぶ所は、絵の模型に渡す言葉（english_only を通した英語）だけを渡す"""

    def calls(self, name):
        """atelier/ の中で name を呼ぶ (ファイル, 関数) の組。child_safety の reason は、child_safety を指す名前から呼ぶ所だけを数える"""
        out = []
        for path in (ROOT / "atelier").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for fn in ast.walk(tree):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for node in ast.walk(fn):
                    if not isinstance(node, ast.Call):
                        continue
                    f = node.func
                    if name == "reason":
                        hit = isinstance(f, ast.Attribute) and f.attr == name and getattr(f.value, "id", "") in ("childsafe", "child_safety", "cs")
                    else:
                        hit = (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) == name
                    if hit:
                        out.append((path.relative_to(ROOT).as_posix(), fn.name))
        return out

    def test_only_checked_words_calls_the_judgement(self):
        users = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "atelier").rglob("*.py")
                       if "child_safety" in p.read_text(encoding="utf-8") and p.name != "child_safety.py")
        self.assertEqual(users, ["atelier/ai/engine.py", "atelier/words/japanese_terms.py"])
        self.assertNotIn("child_safety.reason", (ROOT / "atelier/words/japanese_terms.py").read_text(encoding="utf-8"))
        self.assertEqual(sorted(set(self.calls("reason"))), [("atelier/ai/engine.py", "refused")])
        self.assertEqual(sorted(set(self.calls("refused"))), [("atelier/ai/engine.py", "checked_words")])

    def test_checked_words_judges_the_model_words(self):
        self.assertEqual(engine.checked_words("1girl, 騎士"), english_only("1girl, 騎士"))
        with mock.patch.object(engine, "refused", return_value=False) as judged:
            engine.checked_words("1girl, 騎士")
        judged.assert_called_once_with(english_only("1girl, 騎士"))


class EveryPathTest(unittest.TestCase):
    """絵の模型へ言葉が渡る道のどれでも、模型を読む前に止まる（模型に渡る言葉そのものを渡す）"""

    def test_painter_paint(self):
        p = GuardPainter()
        with self.assertRaises(ValueError):
            p.paint(BLOCKED, 1)
        self.assertEqual(p.loaded, 0)

    def test_painter_redraw(self):
        p = GuardPainter()
        with self.assertRaises(ValueError):
            p.redraw(BLOCKED, 1, image(), mask())
        self.assertEqual(p.loaded, 0)

    def test_painter_refine(self):
        p = GuardPainter()
        with self.assertRaises(ValueError):
            p.refine(BLOCKED, 1, image())
        self.assertEqual(p.loaded, 0)

    def test_studio_draw_phases(self):
        with TemporaryDirectory() as d:
            p = GuardPainter()
            studio = Studio(table_words(), p, Path(d))
            with self.assertRaises(ValueError):
                studio._draw_phases(BLOCKED, 1, "", (64, 64), lambda m: None, None, {})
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
            image().save(path)
            p = GuardPainter()
            _out, note = Studio(table_words(), p, Path(d)).finish_proposal(path, BLOCKED, (128, 128))
            self.assertEqual(p.loaded, 0)
            self.assertIn(engine.REFUSED, note)   # 仕上げは止め、選んだ案を引き伸ばして渡す（知らせに理由を書く）

    def test_finishers_redraw_with_source(self):
        from atelier.ai import finishers
        p = GuardPainter()
        with mock.patch.object(finishers, "_PAINTER", [p]):
            finishers.use_source(BLOCKED)
            try:
                with self.assertRaises(ValueError):
                    finishers._redraw_with("detailed", 0.3)(image())
            finally:
                finishers.use_source("")
        self.assertEqual(p.loaded, 0)

    def test_outpaint(self):
        from atelier.ai import finishers
        p = GuardPainter()
        with self.assertRaises(ValueError):
            finishers.outpaint(image(), right=16, painter=p, prompt=BLOCKED)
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
            restyle.remodel(p, image(), BLOCKED)
        self.assertEqual(p.loaded, 0)


if __name__ == "__main__":
    unittest.main()
