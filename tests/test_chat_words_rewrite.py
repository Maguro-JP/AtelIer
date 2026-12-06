"""チャットの「描くワードをシンプルにして」を、描くワードの置き換えにしない試験。
「描くワードを X にして」の X が「」で括られていなければ、X の 1 語に置き換える頼みではなく、今の描くワードを X に直す頼み
（シンプルに・英語に・短めに）。前は描くワードを X の 1 語に置き換え、欄の元に戻すの履歴も消えて、元の描くワードが戻らなかった。
直す頼みは言葉の模型に全文を直させ（模型が無ければ変えずに 1 行で返す）、言葉の決まりに回して配置の「シンプル」にもしない。
「描くワードを「猫」にして描いて」は、描くワードを変えたあと、その描くワードで描くところまでする（前は変えるだけで描かなかった）。
窓は offscreen で作り、送るのは本物と同じ chat_send、描くのは偽の描き手、言葉の模型は偽の物"""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.words import chat_words as chatwords  # noqa: E402
from tests.test_autosel import WindowBase  # noqa: E402
from tests.test_chatbrain import StreamWords  # noqa: E402

CUR = "猫耳の少女、赤いマフラー、雪の降る街"
MANNERS = (("描くワードをシンプルにして", "シンプル"), ("描くワードを英語にして", "英語"),
           ("描くワードを短めにして", "短め"), ("描くワードを自然な日本語にして", "自然な日本語"))


class ParseTest(unittest.TestCase):
    def test_manner_is_not_replacement(self):
        for text, how in MANNERS:
            self.assertIsNone(chatwords.parse(text, CUR), f"「{text}」で描くワードを置き換えた")
            self.assertEqual(chatwords.rewrite_asked(text), how)

    def test_quoted_and_replace_verbs_still_replace(self):
        self.assertEqual(chatwords.parse("描くワードを「猫」にして", CUR)[0], "猫")
        self.assertEqual(chatwords.parse("描くワードを猫に変えて", CUR)[0], "猫")
        self.assertEqual(chatwords.parse("描くワードを空にして", CUR)[0], "")
        for text in ("描くワードを「猫」にして", "描くワードを猫に変えて", "描くワードを空にして", "髪を長くして"):
            self.assertIsNone(chatwords.rewrite_asked(text), text)

    def test_then_draw(self):
        self.assertEqual(chatwords.parse("描くワードを「猫」にして描いて", CUR)[0], "猫")
        self.assertTrue(chatwords.then_draw("描くワードを「猫」にして描いて"))
        self.assertTrue(chatwords.then_draw("描くワードを猫に変えてから描いて"))
        self.assertTrue(chatwords.then_draw("描くワードに帽子を足して描いてください"))
        self.assertFalse(chatwords.then_draw("描くワードを猫に変えて"))
        self.assertFalse(chatwords.then_draw("描くワードを空にして描いて"))
        self.assertFalse(chatwords.then_draw("猫を描いて"))


class WindowTest(WindowBase):
    def setUp(self):
        import types
        from atelier.app.window import ai_drawing
        # 描き手は偽物なので、描く部品（diffusers, torch）が入っていない機械でも描く道を通す（tests/test_chatplan.py と同じ手当て）。
        # 手当てが無いと、偽物の描き手に聞く前に「描く部品が読めません」で止まり、描いたかを確かめられない
        real = ai_drawing.check

        def with_parts(painter=None, words=None):
            stubs = {n: types.ModuleType(n) for n in ("diffusers", "torch") if n not in sys.modules}
            with mock.patch.dict(sys.modules, stubs):
                return real(painter, words)
        patcher = mock.patch.object(ai_drawing, "check", with_parts)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def chat(self, text):
        self.w.chat_send(text)
        end = time.time() + 30
        while getattr(self.w, "asking", False) and time.time() < end:
            self.qapp.processEvents()
        self.wait(self.w)

    def pump(self, until, sec=15):
        end = time.time() + sec
        while time.time() < end and not until():
            self.qapp.processEvents()
            time.sleep(0.02)

    def test_manner_keeps_words_without_language_model(self):
        w = self.w
        w.entry.setText(CUR)
        n = len(w.studio.painter.calls)
        for text, _how in MANNERS:
            with mock.patch.object(w, "apply_layout") as layout:
                self.chat(text)
            self.assertEqual(w.entry.text(), CUR, f"「{text}」で描くワードが変わった")
            layout.assert_not_called()   # 「シンプル」を配置の操作と読まない
            self.assertIn("変えていません", w.chat.bubbles()[-1].text)
        self.assertEqual(len(w.studio.painter.calls), n, "直す頼みで描いた")

    def test_manner_asks_language_model_for_whole_words(self):
        w = self.w
        w.entry.setText(CUR)
        rewritten = "猫耳の少女、雪の街"
        words = w.studio.words = StreamWords([f"短くしました。\n操作: 描くワード {rewritten}"])
        with mock.patch.object(w, "apply_layout") as layout:
            w.chat_send("描くワードをシンプルにして")
            self.assertNotEqual(w.entry.text(), "シンプル", "描くワードを「シンプル」の 1 語に置き換えた")
            self.pump(lambda: w.entry.text() == rewritten)
        self.assertTrue(words.seen, "言葉の模型に聞いていない")
        self.assertEqual(w.entry.text(), rewritten, "言葉の模型が直した全文が描くワードに入っていない")
        layout.assert_not_called()

    def test_set_then_draw(self):
        w = self.w
        w.entry.setText(CUR)
        painter = w.studio.painter
        painter.calls.clear()
        with mock.patch.object(w, "_keep_original", lambda text: text):
            self.chat("描くワードを「猫」にして描いて")
        self.assertEqual(w.entry.text(), "猫")
        self.assertTrue(painter.calls, "描くワードを変えただけで描いていない")
        self.assertTrue(any("今の描くワード「猫」で描きます" in b.text for b in w.chat.bubbles()))


if __name__ == "__main__":
    unittest.main()
