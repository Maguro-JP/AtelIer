"""頼みの言葉と禁止ワードが、どの描く流れでも模型に届くか、届かない語を黙って捨てずに知らせるか。

利用者の決まり: 頼みを正確に模型へ渡し、消さない（CLAUDE.md「ユーザーの決めたこと」）。いきなりワードに出来ないなら翻訳してからワードにする
（docs/reports/user-requests.md の F27）。訳せない語は黙って捨てずに利用者に出す。
速い流れ（Studio._draw）と Pro（_draw_phases）だけがこれを満たしていて、精度の流れ（おまかせ・お気に入り・プリセット・細かい頼み）、
2 段の流れ、禁止ワードの欄では、語が黙って落ちていた。ここでは本物の Studio・Omakase・Words・AI の欄の avoid_words を通し、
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

    def paint(self, prompt, seed, size=None, **kw):
        self.calls.append((prompt, self.avoid))
        return Image.new("RGB", size or (64, 64), (200, 200, 200))

    def redraw(self, prompt, seed, image, mask, strength=0.5, **kw):
        self.calls.append((prompt, self.avoid))
        return image


class EyepatchWords:
    """言葉の模型の無い Words の代わり。「眼帯」だけが英語にならない"""
    negative, english = [], ""

    def __init__(self):
        self.untranslated = []

    def ready(self):
        return False

    def to_prompt(self, text, tags=True):
        self.untranslated = ["眼帯"] if "眼帯" in text else []
        return "1girl, smile" if tags else "A girl smiling."


class LlmWords(engine.Words):
    """言葉の模型が入っている Words（訳す所だけ偽物）。表で読めない語は 1 語ずつ ASK_WORD で訳す本物の経路を通る"""
    WORD = {"眼帯": "eyepatch", "ウサギのぬいぐるみ": "stuffed bunny"}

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
            enter(mock.patch.object(omakase, "_default_check", lambda image, prompt: OK))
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


class LostWordsTest(Base):
    """模型に伝わらない頼みの言葉を、どの流れでも知らせ、前の回の言葉を今の絵の物として出さない"""

    def test_precise_flow_tells_lost_words_each_round(self):
        st = self.studio(EyepatchWords())
        st.last_lost = ["前の回の言葉"]   # 前の回（速い流れ）で伝わらなかった言葉
        self.draw(st, "眼帯の少女、笑顔", meta={"preset": "キャラデザ"})
        self.assertTrue(any("段取り" in s for s in self.said), "精度の流れ（omakase）を通っていない")
        self.assertTrue(self.told("眼帯"), self.said)
        self.assertEqual(st.last_lost, ["眼帯"])   # 窓は last_lost を今の絵の「模型に伝わらなかった言葉」として出す
        # 次の回は、伝わらない言葉が無ければ空に戻る（前の回の「眼帯」を次の絵の物として出さない）
        self.said.clear()
        self.draw(st, "少女、笑顔", meta={"preset": "キャラデザ"})
        self.assertEqual(st.last_lost, [])
        self.assertFalse([s for s in self.said if "模型に伝わらない言葉" in s])

    def test_two_stage_flow_tells_lost_words(self):
        st = self.studio(EyepatchWords())
        st.way = "two"   # 「構図と仕上げを分けて描く」を選んだ速い流れ
        st.last_lost = ["前の回の言葉"]
        comp = SimpleNamespace(name="構図", repo="c/compose")
        render = SimpleNamespace(name="仕上げ", repo="r/render")
        self.draw(st, "眼帯の少女、笑顔", two=(comp, render))
        self.assertTrue(any("2 段で描きます" in s for s in self.said), "2 段の流れを通っていない")
        self.assertTrue(self.told("眼帯"), self.said)
        self.assertEqual(st.last_lost, ["眼帯"])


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

    @staticmethod
    def panel_words(text):
        from atelier.panels.ai_panel import AiPanel
        return AiPanel.avoid_words(SimpleNamespace(negative=SimpleNamespace(text=lambda: text)))

    def test_panel_keeps_words_the_table_cannot_read(self):
        self.assertEqual(self.panel_words("眼帯、帽子"), ["眼帯", "hat"])
        # 表で一部しか読めない語は、書いたまま描く処理へ渡す（前は hat だけになり、眼帯が黙って消えた）
        self.assertEqual(self.panel_words("眼帯の帽子"), ["眼帯の帽子"])

    def test_unread_avoid_word_is_told_without_language_model(self):
        avoid = ", ".join(self.panel_words("眼帯、帽子"))   # 窓の _apply_avoid が painter.avoid に入れる形
        st = self.studio(engine.Words(Path("")), avoid=avoid)
        self.draw(st, "女の子、笑顔")   # 速い流れ
        self.assertTrue([s for s in self.said if "禁止ワード" in s and "眼帯" in s], self.said)
        self.assertIn("眼帯", st.last_lost)
        sent = engine.negative_for(None, st.painter.calls[0][1])
        self.assertIn("hat", sent)   # 表で読めた語は届く

    def test_unread_avoid_word_is_translated_by_language_model(self):
        avoid = ", ".join(self.panel_words("眼帯、帽子、ウサギのぬいぐるみ"))
        st = self.studio(LlmWords(Path("")), avoid=avoid)
        self.draw(st, "女の子、笑顔", meta={"preset": "キャラデザ"})   # 精度の流れ
        self.assertTrue(any("段取り" in s for s in self.said), "精度の流れ（omakase）を通っていない")
        painted = [avoid for _prompt, avoid in st.painter.calls]
        self.assertTrue(painted, "描いていない")
        for got in painted:
            sent = [t.strip() for t in engine.negative_for(None, got).split(",")]
            self.assertIn("eyepatch", sent)
            self.assertIn("hat", sent)
            self.assertIn("stuffed bunny", sent)   # 書いた区切りのまま訳す（1 語ずつだと rabbit になり、描かない物が変わる）
        self.assertEqual(st.last_lost, [])
        self.assertFalse([s for s in self.said if "伝わらない" in s], self.said)


if __name__ == "__main__":
    unittest.main()
