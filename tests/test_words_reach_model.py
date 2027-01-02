"""頼みの言葉と禁止ワードが、どの描く流れでも模型に届くか、届かない語を黙って捨てずに知らせるか。

利用者の決まり: 頼みを正確に模型へ渡し、消さない（CLAUDE.md「ユーザーの決めたこと」）。いきなりワードに出来ないなら翻訳してからワードにする
（docs/reports/user-requests.md の F27）。訳せない語は黙って捨てずに利用者に出す。
速い流れ（Studio._draw）と Pro（_draw_phases）だけがこれを満たしていて、精度の流れ（おまかせ・お気に入り・プリセット・細かい頼み）、
2 段の流れ、禁止ワードの欄では、語が黙って落ちていた。禁止ワードは、描く以外の経路（赤ペン・ちびキャラ・案の仕上げ・加工・
綺麗にする・広げる・ロゴ）も読む。ここでは本物の Studio・Omakase・Words・AI の欄の avoid_words・窓を通し、
絵の模型（偽物）に渡った言葉と、画面に出る知らせ（on_status と studio.last_lost）を見る。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

from PIL import Image

from atelier.ai import engine, omakase
from atelier.models import catalog

# SD 系（タグで頼む・囲みを直せる）の模型。精度の流れはこの模型 1 つで描く（プリセットを選んだ AI モード）
MODEL = next(x for x in catalog.all_images() if catalog.family(x.family).tags and catalog.family(x.family).inpaint)
OK = {"readable": True, "bad": [], "regions": [], "detail": [], "notes": []}


class Painter:
    """絵の模型の偽物。描くたびに (描く言葉, その時の禁止ワード) を残す"""

    def __init__(self, avoid=""):
        self.model, self.avoid, self.stop, self.guidance, self.calls = MODEL.repo, avoid, False, 5.0, []

    def ready(self):
        return True

    def paint(self, prompt, seed, size=None, **kw):
        self.calls.append((prompt, self.avoid))
        return Image.new("RGB", size or (64, 64), (200, 200, 200))

    def redraw(self, prompt, seed, image, mask, strength=0.5, **kw):
        self.calls.append((prompt, self.avoid))
        return image

    def refine(self, prompt, seed, image, strength=0.5, **kw):
        self.calls.append((prompt, self.avoid))
        return image


class EyepatchWords:
    """言葉の模型の無い Words の代わり。「ヴェネチアンマスク」だけが英語にならない"""
    negative, english = [], ""

    def __init__(self):
        self.untranslated = []

    def ready(self):
        return False

    def to_prompt(self, text, tags=True):
        self.untranslated = ["ヴェネチアンマスク"] if "ヴェネチアンマスク" in text else []
        return "1girl, smile" if tags else "A girl smiling."


class LlmWords(engine.Words):
    """言葉の模型が入っている Words（訳す所だけ偽物）。表で読めない語は 1 語ずつ ASK_WORD で訳す本物の経路を通る"""
    WORD = {"ヴェネチアンマスク": "venetian mask", "ウサギのぬいぐるみ": "stuffed bunny", "眼鏡の男": "man with glasses"}

    def ready(self):
        return True

    def ask(self, system, text, max_tokens=64, one_line=True):
        if system == engine.ASK_WORD:
            return self.WORD.get(text, "")   # 知らない語は訳せない（空の答え）
        if system == engine.ASK_SENTENCE:
            return "A girl smiling."
        return "1girl, smile"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ATELIER_HOME": self.tmp.name})
        self.env.start()
        self.said = []

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def studio(self, words, avoid=""):
        out = Path(self.tmp.name) / "out"
        out.mkdir(exist_ok=True)
        st = engine.Studio(words=words, painter=Painter(avoid), out=out)
        st._inspect = lambda *a, **k: None
        return st

    def draw(self, st, text, meta=None, two=None):
        """本物の Studio.draw で描く。meta に preset があれば精度の流れ（omakase）、two があれば 2 段の流れ、無ければ速い流れ"""
        import contextlib
        from atelier.ai import two_stage as twostage
        with contextlib.ExitStack() as stack:
            enter = stack.enter_context
            enter(mock.patch("atelier.ai.choose.installed_images", return_value=[MODEL]))
            enter(mock.patch.object(omakase, "_default_check", lambda image, prompt, **kw: OK))
            enter(mock.patch.object(omakase, "AUTO_FINISH", ()))
            enter(mock.patch.object(engine.Studio, "_two_stage_models", lambda self, *a, **k: two))
            enter(mock.patch("atelier.qc.request_check.check", lambda img, p: {"readable": False}))
            enter(mock.patch("atelier.qc.sanity.check", lambda *a, **k: {"readable": False, "bad": [], "avoid": []}))
            enter(mock.patch("atelier.qc.sanity.summary", lambda *a, **k: ""))
            enter(mock.patch("atelier.ai.director.slack", lambda img: {"bad": []}))
            if two is not None:
                pic = Path(self.tmp.name) / "two.png"
                Image.new("RGB", (8, 8)).save(pic)

                def run_stages(sentence, tags, seed, c, r, size, keep, variant, say, stopped, negative=""):
                    self.two_sent = (sentence, tags, negative)
                    return pic
                enter(mock.patch.object(twostage, "run_stages", side_effect=run_stages))
                enter(mock.patch.object(twostage, "read_result", return_value={"passed": True, "bad": [], "missing": []}))
            return st.draw(text, 7, on_status=self.said.append, meta=meta)

    def told(self, word):
        return [s for s in self.said if "模型に伝わらない言葉" in s and word in s]

    @staticmethod
    def panel_words(text):
        """AI の欄の禁止ワードを、窓の _apply_avoid が painter.avoid に入れる形にする"""
        from atelier.panels.ai_panel import AiPanel
        return ", ".join(AiPanel.avoid_words(SimpleNamespace(negative=SimpleNamespace(text=lambda: text))))

    @staticmethod
    def sent(painter):
        """絵の模型に渡った禁止ワード（negative_prompt）を、描いた回ごとに区切りの並びで返す"""
        return [[t.strip() for t in engine.negative_for(None, avoid).split(",") if t.strip()] for _p, avoid in painter.calls]


class SentenceLostWords(EyepatchWords):
    """頼みの文（2 段の構図の模型に渡す英語の文）にだけ、訳しそこねた「ヴェネチアンマスク」が残る Words の代わり"""

    def to_prompt(self, text, tags=True):
        self.untranslated = [] if tags or "ヴェネチアンマスク" not in text else ["ヴェネチアンマスク"]
        return "1girl, smile" if tags else "A girl smiling."


class TagLostWords(EyepatchWords):
    """頼みのタグ（2 段の仕上げの模型に渡す英語のタグ）にだけ、訳しそこねた「ヴェネチアンマスク」が残る Words の代わり"""

    def to_prompt(self, text, tags=True):
        self.untranslated = ["ヴェネチアンマスク"] if tags and "ヴェネチアンマスク" in text else []
        return "1girl, smile" if tags else "A girl smiling."


class LostWordsTest(Base):
    """模型に伝わらない頼みの言葉を、どの流れでも知らせ、前の回の言葉を今の絵の物として出さない"""

    def test_precise_flow_tells_lost_words_each_round(self):
        st = self.studio(EyepatchWords())
        st.last_lost = ["前の回の言葉"]   # 前の回（速い流れ）で伝わらなかった言葉
        self.draw(st, "ヴェネチアンマスクの少女、笑顔", meta={"preset": "キャラデザ"})
        self.assertTrue(any("段取り" in s for s in self.said), "精度の流れ（omakase）を通っていない")
        self.assertTrue(self.told("ヴェネチアンマスク"), self.said)
        self.assertEqual(st.last_lost, ["ヴェネチアンマスク"])   # 窓は last_lost を今の絵の「模型に伝わらなかった言葉」として出す
        # 次の回は、伝わらない言葉が無ければ空に戻る（前の回の「ヴェネチアンマスク」を次の絵の物として出さない）
        self.said.clear()
        self.draw(st, "少女、笑顔", meta={"preset": "キャラデザ"})
        self.assertEqual(st.last_lost, [])
        self.assertFalse([s for s in self.said if "模型に伝わらない言葉" in s])

    def test_two_stage_flow_tells_lost_words(self):
        """2 段の流れは、構図の模型に渡す文と、仕上げの模型に渡すタグの両方を見る（片方でだけ伝わらない語も知らせる）"""
        for words in (EyepatchWords, SentenceLostWords, TagLostWords):
            with self.subTest(words.__name__):
                self.said.clear()
                st = self.studio(words())
                st.way = "two"   # 「構図と仕上げを分けて描く」を選んだ速い流れ
                st.last_lost = ["前の回の言葉"]
                comp = SimpleNamespace(name="構図", repo="c/compose")
                render = SimpleNamespace(name="仕上げ", repo="r/render")
                self.draw(st, "ヴェネチアンマスクの少女、笑顔", two=(comp, render))
                self.assertTrue(any("2 段で描きます" in s for s in self.said), "2 段の流れを通っていない")
                self.assertTrue(self.told("ヴェネチアンマスク"), self.said)
                # 文とタグの両方で伝わらない語も、知らせには 1 回だけ出す（「ヴェネチアンマスク、ヴェネチアンマスク」と同じ語を重ねない）
                self.assertEqual([s.count("ヴェネチアンマスク") for s in self.told("ヴェネチアンマスク")], [1], self.said)
                self.assertEqual(st.last_lost, ["ヴェネチアンマスク"])

    def test_precise_two_stage_tells_words_lost_in_sentence(self):
        """精度の流れの中の 2 段（構図の模型には文で頼む）でも、文で伝わらなかった語を知らせる"""
        st = self.studio(SentenceLostWords())
        st.image_auto = True   # おまかせ（精度の流れ）。2 段の部品があれば構図は 2 段で描く
        comp = SimpleNamespace(name="構図", repo="c/compose")
        render = SimpleNamespace(name="仕上げ", repo="r/render")
        self.draw(st, "ヴェネチアンマスクの少女、笑顔", two=(comp, render))
        self.assertTrue(any("構図（2 段）" in s for s in self.said), "精度の流れの 2 段を通っていない")
        self.assertTrue(self.told("ヴェネチアンマスク"), self.said)
        self.assertEqual(st.last_lost, ["ヴェネチアンマスク"])


class RequestNegationTest(Base):
    """頼みの打ち消し（帽子なし → hat）を、精度の流れでも描かない物として模型に渡す"""

    def test_precise_flow_passes_request_negation(self):
        st = self.studio(engine.Words(Path("")), avoid="lowres")   # 言葉の模型なし。禁止ワードに lowres
        self.draw(st, "帽子なしの女の子、笑顔", meta={"preset": "キャラデザ"})
        self.assertTrue(any("段取り" in s for s in self.said), "精度の流れ（omakase）を通っていない")
        self.assertEqual(st.words.negative, ["hat"])
        painted = [avoid for _prompt, avoid in st.painter.calls]
        self.assertTrue(painted, "描いていない")
        for avoid in painted:
            sent = engine.negative_for(None, avoid)
            self.assertIn("hat", sent)      # 頼みの打ち消し
            self.assertIn("lowres", sent)   # 禁止ワードも残る
        # 描き終えたら元に戻す（次の頼みに「帽子なし」の hat を持ち越さない）
        self.assertEqual(st.painter.avoid, "lowres")


class AvoidTranslateTest(Base):
    """禁止ワードの欄の日本語は、表に無ければ言葉の模型で訳してからワードにし、訳せない語は知らせる"""

    def test_panel_keeps_words_the_table_cannot_read(self):
        """AI の欄は、表で一部しか読めない語を表の訳に置き換えずに渡す（前は hat だけになり、ヴェネチアンマスクが黙って消えた）。
        書いたまま渡した語は、どの経路でも描く前に Studio.avoid_in_english が訳す（AvoidEveryPathTest が確かめる）"""
        self.assertEqual(self.panel_words("ヴェネチアンマスク、帽子"), "ヴェネチアンマスク, hat")
        self.assertEqual(self.panel_words("ヴェネチアンマスクの帽子"), "ヴェネチアンマスクの帽子")

    def test_unread_avoid_word_is_told_without_language_model(self):
        avoid = self.panel_words("ヴェネチアンマスク、帽子")
        st = self.studio(engine.Words(Path("")), avoid=avoid)
        self.draw(st, "女の子、笑顔")   # 速い流れ
        self.assertTrue([s for s in self.said if "禁止ワード" in s and "ヴェネチアンマスク" in s], self.said)
        self.assertIn("ヴェネチアンマスク", st.last_lost)
        sent = engine.negative_for(None, st.painter.calls[0][1])
        self.assertIn("hat", sent)   # 表で読めた語は届く

    def test_unread_avoid_word_is_translated_by_language_model(self):
        avoid = self.panel_words("ヴェネチアンマスク、帽子、ウサギのぬいぐるみ")
        st = self.studio(LlmWords(Path("")), avoid=avoid)
        self.draw(st, "女の子、笑顔", meta={"preset": "キャラデザ"})   # 精度の流れ
        self.assertTrue(any("段取り" in s for s in self.said), "精度の流れ（omakase）を通っていない")
        painted = [avoid for _prompt, avoid in st.painter.calls]
        self.assertTrue(painted, "描いていない")
        for got in painted:
            sent = [t.strip() for t in engine.negative_for(None, got).split(",")]
            self.assertIn("venetian mask", sent)
            self.assertIn("hat", sent)
            self.assertIn("stuffed bunny", sent)   # 書いた区切りのまま訳す（1 語ずつだと rabbit になり、描かない物が変わる）
        self.assertEqual(st.last_lost, [])
        self.assertFalse([s for s in self.said if "伝わらない" in s], self.said)

    def test_avoid_phrase_does_not_change_request_words(self):
        """禁止ワードの区切りを言葉の模型で訳しても、利用者の辞書に句のまま覚えない。
        覚えると辞書が表より先に引かれ、頼みの「眼鏡の男の子」が man with glasses（大人の男）になり、「子」が伝わらなくなった"""
        words = engine.Words(Path(""))
        before = words.to_prompt("眼鏡の男の子、笑顔")
        self.assertEqual(before, "glasses, 1boy, smile")
        avoid, lost = engine.avoid_english(LlmWords(Path("")), "眼鏡の男")
        self.assertEqual([t.strip() for t in avoid.split(",")], ["man with glasses", "glasses"])
        self.assertEqual(lost, [])
        self.assertEqual(words.to_prompt("眼鏡の男の子、笑顔"), before)
        self.assertEqual(words.untranslated, [])


class AvoidEveryRoundTest(Base):
    """訳せない禁止ワードは、最初の 1 回だけでなく、描く・直すの回ごとに知らせる。
    前は 1 回目に painter.avoid を表の訳（hat）で書き換えたので、同じ頼みの 2 枚目と、描いたあとの赤ペンでは「ヴェネチアンマスク」が
    painter.avoid から消え、知らせも last_lost も空になった（窓が禁止ワードを painter.avoid に入れ直すのは、頼み 1 回に 1 回だけ）"""

    def test_unread_avoid_word_is_told_on_every_draw_and_fix(self):
        st = self.studio(engine.Words(Path("")), avoid=self.panel_words("ヴェネチアンマスクの帽子"))   # 言葉の模型なし
        for name in ("1 枚目", "同じ頼みの 2 枚目"):
            with self.subTest(name):
                self.said.clear()
                st.painter.calls = []
                self.draw(st, "女の子、笑顔")
                self.assertTrue([s for s in self.said if "禁止ワード" in s and "伝わらない" in s and "ヴェネチアンマスク" in s], self.said)
                self.assertEqual(st.last_lost, ["ヴェネチアンマスク"])
                sent = self.sent(st.painter)
                self.assertTrue(sent, "描いていない")
                for got in sent:
                    self.assertEqual(got, ["hat"])   # 表で読めた語は届き、日本語は模型に渡らない
        self.said.clear()
        st.last_lost = []
        st.painter.calls = []
        mask = Image.new("L", (64, 64), 0)
        mask.paste(255, (8, 8, 40, 40))
        st.fix(Image.new("RGB", (64, 64), (200, 200, 200)), [(mask, "目を大きく")], 3, on_status=self.said.append)   # 描いたあとの赤ペン
        self.assertTrue([s for s in self.said if "禁止ワード" in s and "伝わらない" in s and "ヴェネチアンマスク" in s], self.said)
        self.assertEqual(st.last_lost, ["ヴェネチアンマスク"])
        sent = self.sent(st.painter)
        self.assertTrue(sent, "描き直していない")
        for got in sent:
            self.assertEqual(got, ["hat"])


class AskCounter(LlmWords):
    """言葉の模型に問い合わせた回数を数える"""
    asked = 0

    def ask(self, system, text, max_tokens=64, one_line=True):
        type(self).asked += 1
        return super().ask(system, text, max_tokens, one_line)


class AvoidEveryPathTest(Base):
    """禁止ワードは、描く以外の経路（赤ペン・ちびキャラ・加工・綺麗にする・広げる・案の仕上げ・ロゴ）でも、描く前に英語にし、
    訳せない語を知らせる。前はこれらの経路が painter.avoid をそのまま読んだので、AI の欄が書いたまま渡した「大きな帽子」は
    english_only で空になり、「文字入りのTシャツ」は英字の切れ端 T だけが渡った（前の版では hat・glasses・t-shirt が届いていた）"""
    TEXT = "大きな帽子、眼鏡の男、文字入りのTシャツ"
    TABLE = ["large hat", "glasses", "t-shirt"]   # 表と物の名前の辞書で読める語
    REST = ["文字入り"]        # 表で読めない語。言葉の模型が無ければ、知らせて last_lost に足す

    def assert_reached(self, painter, words=TABLE):
        sent = self.sent(painter)
        self.assertTrue(sent, "描いていない")
        for got in sent:
            self.assertEqual(got, list(words))   # 頼んでいない英字の切れ端（T）を足さない

    def assert_told(self, st, words=REST):
        for w in words:
            self.assertIn(w, st.last_lost)
            self.assertTrue([s for s in self.said if "禁止ワード" in s and "伝わらない" in s and w in s], self.said)

    @staticmethod
    def picture():
        return Image.new("RGB", (64, 64), (200, 200, 200))

    def test_red_pen_passes_table_words_and_tells_the_rest(self):
        st = self.studio(engine.Words(Path("")), avoid=self.panel_words(self.TEXT))
        mask = Image.new("L", (64, 64), 0)
        mask.paste(255, (8, 8, 40, 40))
        st.fix(self.picture(), [(mask, "目を大きく")], 3, on_status=self.said.append)
        self.assert_reached(st.painter)
        self.assert_told(st)

    def test_chibi_translates_with_language_model(self):
        st = self.studio(LlmWords(Path("")), avoid=self.panel_words("ヴェネチアンマスク、帽子、眼鏡の男"))
        full = Image.new("L", (64, 64), 255)
        st.fix(self.picture(), [(full, "chibi")], 3, on_status=self.said.append, style="chibi", check=False)
        self.assert_reached(st.painter, ["venetian mask", "hat", "man with glasses", "glasses"])
        self.assertEqual(st.last_lost, [])

    def test_proposal_finish_passes_translated_words(self):
        st = self.studio(engine.Words(Path("")), avoid=self.panel_words(self.TEXT))
        pic = Path(self.tmp.name) / "proposal.png"
        Image.new("RGB", (32, 32)).save(pic)
        st.finish_proposal(pic, "1girl, smile", (64, 64), on_status=self.said.append)
        self.assert_reached(st.painter)
        self.assert_told(st)

    def window(self, words):
        from PySide6.QtWidgets import QApplication
        from atelier.app.main_window import Window
        QApplication.instance() or QApplication([])
        st = self.studio(words)
        w = Window(st)
        self.addCleanup(w.close)
        w.settings.set("output_dir", str(Path(self.tmp.name) / "out"))
        src = Path(self.tmp.name) / "src.png"
        self.picture().save(src)
        w.edit_image(str(src))
        w.say = lambda text, who="AtelIer": self.said.append(text)
        return w, st

    def set_avoid(self, w, text):
        """AI の欄の禁止ワードを書き換える（窓は textChanged で _apply_avoid を呼び、painter.avoid に入れる）"""
        w.ai_panel.negative.setText("")
        w.ai_panel.negative.setText(text)
        self.assertEqual(w.studio.painter.avoid, self.panel_words(text))

    def wait(self, w):
        import time
        from PySide6.QtWidgets import QApplication
        end = time.time() + 30
        while w.thread is not None and time.time() < end:
            QApplication.processEvents()
            time.sleep(0.02)
        self.assertIsNone(w.thread, "裏の糸が終わらない")

    def test_window_finish_outpaint_and_logo_pass_translated_words(self):
        w, st = self.window(engine.Words(Path("")))
        w.on_status = lambda text: self.said.append(text)
        cases = [("加工（画面の糸）", lambda: w.finish_with("refine")),
                 ("加工（裏の糸）", lambda: w.finish_with("refine", background=True)),
                 ("広げる（画面の糸）", lambda: w.outpaint_canvas(16, 0, 16, 0)),
                 ("広げる（裏の糸）", lambda: w.outpaint_canvas(16, 0, 16, 0, background=True)),
                 ("ロゴ", lambda: w.logo_make("Atelier", "", ""))]
        for name, run in cases:
            with self.subTest(name):
                self.said.clear()
                st.last_lost = []
                st.painter.calls = []
                self.set_avoid(w, self.TEXT)
                with mock.patch("atelier.ai.logo_maker.export_logo", return_value=[]):
                    run()
                    self.wait(w)
                sent = self.sent(st.painter)
                self.assertTrue(sent, "描いていない")
                for got in sent:   # ロゴは自分の打ち消しを後ろに足すので、利用者の禁止ワードが前にそろっているかを見る
                    self.assertEqual(got[:3], self.TABLE)
                    self.assertNotIn("T", got)
                self.assert_told(st)

    def test_window_finish_tells_unread_words_every_time(self):
        """窓が禁止ワードを入れ直さないまま模型で描き直す加工を続けて掛けても、訳せない語を毎回知らせる"""
        w, st = self.window(engine.Words(Path("")))
        w.on_status = lambda text: self.said.append(text)
        self.set_avoid(w, self.TEXT)
        for name, background in (("1 回目（画面の糸）", False), ("2 回目（裏の糸）", True), ("3 回目（画面の糸）", False)):
            with self.subTest(name):
                self.said.clear()
                st.last_lost = []
                st.painter.calls = []
                w.finish_with("refine", background=background)
                self.wait(w)
                sent = self.sent(st.painter)
                self.assertTrue(sent, "描いていない")
                for got in sent:
                    self.assertEqual(got, self.TABLE)
                self.assert_told(st)

    def test_window_finish_without_model_leaves_avoid_alone(self):
        """絵の模型を使わない加工（清書・質感・塗りのむらを均す）は禁止ワードを読まないので、訳さず、知らせず、言葉の模型にも問い合わせない"""
        for words in (engine.Words(Path("")), AskCounter(Path(""))):
            w, st = self.window(words)
            w.on_status = lambda text: self.said.append(text)
            self.set_avoid(w, self.TEXT)
            for name in ("ink", "mat_metal", "clean"):
                for background in (False, True):
                    with self.subTest(words=type(words).__name__, name=name, background=background):
                        self.said.clear()
                        st.last_lost = []
                        st.painter.calls = []
                        AskCounter.asked = 0
                        w.finish_with(name, background=background)
                        self.wait(w)
                        self.assertEqual(st.painter.calls, [])   # 絵の模型を 1 回も呼んでいない加工
                        self.assertFalse([s for s in self.said if "伝わらない" in s], self.said)
                        self.assertEqual(st.last_lost, [])
                        self.assertEqual(AskCounter.asked, 0)
                        self.assertEqual(st.painter.avoid, self.panel_words(self.TEXT))   # 禁止ワードは書いたまま（次に模型で描くときに訳す）


if __name__ == "__main__":
    unittest.main()
