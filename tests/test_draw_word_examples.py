"""描くワードの欄の下に出す初めの例は、描画の模型へ渡す絵の言葉だけにする。

チャットは言語の模型への指示、描くワードは描画の模型への設定で、別の物として扱う（CLAUDE.md「ユーザーの決めたこと」）。
操作の頼み（「レイヤーを足して」など）はチャットで受ける。描くワードの例に操作の言葉が並ぶと、
初めて使う人がその札を押して「描く」を押したとき、絵は描かれずにレイヤーが足され、描くワードの欄の使い方を取り違える。
この試験は、履歴も登録も無い窓で例の札を 1 つずつ押して「描く」を押し、どれも絵を描く頼みとして受けることを見る。
"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from atelier.ai.engine import Studio
from tests.test_draw import FakePainter, FakeWords, sweep_windows


class DrawWordExamplesTest(unittest.TestCase):
    def setUp(self):
        sweep_windows()

    def test_every_example_chip_is_drawn_not_run_as_an_operation(self):
        from PySide6.QtWidgets import QApplication
        from atelier.app.main_window import Window
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as d:
            w = Window(Studio(FakeWords(), FakePainter(), Path(d)))
            w.settings.store.remove(w.PROMPT_KEY)
            w.settings.store.remove(w.FAV_KEY)
            w._load_prompts()
            chips = [w.tips.itemAt(i).widget() for i in range(w.tips.count()) if w.tips.itemAt(i).widget()]
            self.assertEqual([c.property("prompt") for c in chips], list(w.EXAMPLES))   # 履歴も登録も無いときは例を出す
            self.assertTrue(chips)
            drawn = []
            # 描く仕事そのもの（裏の糸で描く）は tests/test_draw.py が見る。ここは、押した例が描く入口に届くかだけを見る
            with mock.patch.object(Window, "_draw_now", lambda self, text: drawn.append(text)):
                for chip in chips:
                    text = chip.property("prompt")
                    with self.subTest(example=text):
                        chip.click()
                        self.assertEqual(w.entry.text(), text)              # 押すと描くワードの欄に入る
                        layers = len(w.canvas.layers)
                        w.send()
                        app.processEvents()
                        self.assertEqual(drawn[-1:], [text])                # 「描く」で絵を描く頼みとして受ける
                        self.assertEqual(len(w.canvas.layers), layers)     # 操作として受けてレイヤーを足したりしない
            w.close()


if __name__ == "__main__":
    unittest.main()
