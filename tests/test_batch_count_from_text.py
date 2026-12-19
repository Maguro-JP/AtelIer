"""頼みの文に書いた枚数で、確かめ・進み・描く枚数が揃うかの試験（#528）。
枚数の欄と文の枚数が違うとき、確かめと進みは欄の古い枚数を使い、描くのは文の枚数だった"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_uifix import shown  # noqa: E402
from tests.test_confirm import wait  # noqa: E402
from tests import model_parts  # noqa: E402


def setUpModule():
    model_parts.assume_installed()


class CountFromTextTest(unittest.TestCase):
    def _watch(self, w):
        """確かめの窓に出た文と、進みの欄が始めた枚数を控える。窓は出さずに「描く」を押した扱いにする"""
        from atelier.ui import confirm
        asked, sheets = [], []
        real_ask = confirm.ask
        confirm.ask = lambda _w, kind, title, text, buttons, *a, **k: (asked.append(text), buttons[0][0])[1]
        self.addCleanup(setattr, confirm, "ask", real_ask)
        real = w.activity.set_sheet
        w.activity.set_sheet = lambda i, n, *a, **k: (sheets.append(n), real(i, n, *a, **k))[1]
        return asked, sheets

    def test_text_count_asks_and_progress(self):
        """欄が 1 枚で「4 枚」と書いたら、4 枚として確かめ、進みも 4 枚で始め、4 枚描く"""
        with TemporaryDirectory() as d:
            w = shown(d)
            w.ai_panel.set_count(1)
            asked, sheets = self._watch(w)
            w.entry.setText("雪の城の前の騎士を4枚")
            w.button.click()
            wait(w)
            self.assertEqual(len(asked), 1)
            self.assertIn("4 枚", asked[0])
            self.assertEqual(sheets[0], 4)
            self.assertEqual(len(w.images), 4)

    def test_text_one_skips_batch_confirm(self):
        """欄が 4 枚で「1 枚」と書いたら、4 枚の確かめを出さずに 1 枚描く"""
        with TemporaryDirectory() as d:
            w = shown(d)
            w.ai_panel.set_count(4)
            asked, sheets = self._watch(w)
            w.entry.setText("雪の城の前の騎士を1枚")
            w.button.click()
            wait(w)
            self.assertEqual(asked, [])
            self.assertEqual(sheets[0], 1)
            self.assertEqual(len(w.images), 1)

    def test_twelve_not_read_as_two(self):
        """「12 枚」の末尾の 2 だけを読んで 2 枚にしない"""
        from atelier.app.window.ai_drawing import count_in_text
        self.assertIsNone(count_in_text("猫を12枚"))
        self.assertIsNone(count_in_text("猫を１４枚"))
        self.assertEqual(count_in_text("猫を4枚"), 4)
        self.assertEqual(count_in_text("猫を 二 枚"), 2)
        self.assertIsNone(count_in_text("猫"))


if __name__ == "__main__":
    unittest.main()
