"""「〜を描いて」の題材に操作の言葉が語の一部として入っていても、操作にせずに描く試験。

「ペンギンを描いて」の「ペン」、「四角い箱を描いて」の「四角」、「ツアーガイドを描いて」の「ツアー」、
「回転木馬を描いて」の「回転」、「文字盤を描いて」の「文字」で道具や表示が替わり、絵が描かれなかった。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

# (頼み, 絵の模型に渡る題材)
DRAWINGS = [
    ("ペンギンを描いて", "ペンギン"),
    ("四角い箱を描いて", "四角い箱"),
    ("ツアーガイドを描いて", "ツアーガイド"),
    ("回転木馬を描いて", "回転木馬"),
    ("文字盤を描いて", "文字盤"),
]


class LooksLikeCommandTest(unittest.TestCase):
    def test_drawing_subjects_are_not_commands(self):
        from atelier.agent.commands import looks_like_command
        for text, _body in DRAWINGS:
            with self.subTest(text=text):
                self.assertFalse(looks_like_command(text))

    def test_command_words_with_draw_verb_still_work(self):
        """操作の言葉そのものを頼む文は、今までどおり操作にする（描く語を含む操作の言葉も）"""
        from atelier.agent.commands import by_words, looks_like_command
        for text, name in (("ペンにして", "pen"), ("四角にして", "rect"), ("多角形を描いて", "polyshape"),
                           ("新規で描いて", "mode_new"), ("もう一度描いて", "draw_again")):
            with self.subTest(text=text):
                self.assertTrue(looks_like_command(text))
                self.assertEqual(by_words(text)[0].name, name)


class ChatDrawsTest(unittest.TestCase):
    """窓のチャットから送ったとき、道具も表示も替えずに、題材だけで描く"""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()

    def tearDown(self):
        from tests.test_draw import sweep_windows
        sweep_windows()
        self.tmp.cleanup()

    def _window(self, words):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter
        w = Window(Studio(words, FakePainter(), Path(self.tmp.name)))
        sent, tools, said = [], [], []
        w.send = lambda once=None: sent.append(once)
        for key, act in w.tool_actions.items():
            act.triggered.connect(lambda *_a, k=key: tools.append(k))
        add = w.chat.add
        w.chat.add = lambda who, text, *a, **k: (said.append((who, text)), add(who, text, *a, **k))[1]
        return w, sent, tools, said

    def _check(self, words):
        from atelier.agent.commands import COMMANDS
        says = {c.say for c in COMMANDS}
        for text, body in DRAWINGS:
            with self.subTest(text=text):
                w, sent, tools, said = self._window(words)
                w.start_tour = lambda *a, **k: self.fail(f"案内の幕が出た: {text}")
                angle = w.canvas.angle
                w.chat_send(text)
                end = time.time() + 20
                while time.time() < end and (getattr(w, "asking", False) or not sent):
                    self.app.processEvents()
                    time.sleep(0.01)
                self.assertEqual(sent, [body])
                self.assertEqual(tools, [])
                self.assertFalse([t for who, t in said if who == "ai" and t in says])
                self.assertEqual(w.canvas.angle, angle)   # 「回転木馬」で表示を回さない

    def test_without_words_model(self):
        from tests.test_draw import FakeWords

        class NoWords(FakeWords):
            def ready(self):
                return False
        self._check(NoWords())

    def test_words_model_answers_draw(self):
        from tests.test_draw import FakeWords

        class DrawWords(FakeWords):
            def ask(self, system, text, max_tokens=48, one_line=False):
                return '{"op": "draw", "arg": ""}'
        self._check(DrawWords())


if __name__ == "__main__":
    unittest.main()
