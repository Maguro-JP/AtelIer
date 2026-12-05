"""チャットの「新しいキャンバス 幅 高さ」でも、メニューの新しいキャンバスと同じく、前の絵を「元に戻す」で戻せて、
前の作業ファイルを保存先に残さないこと。
前は元に戻すの記録ごと消して描いた絵が戻らず、保存先は前の作業ファイルのままだったので、続けて「保存」すると
前の作業ファイルを白い絵で確かめも無く上書きした"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")


class ChatNewCanvasUndoTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.app = app()
        self.tmp = TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.dir))
        self.w.tour_first = lambda *a, **k: False   # 機能ごとの案内は、この試験で確かめる中身ではない

    def tearDown(self):
        self.w.dirty = False   # 閉じるときの「保存しますか」の窓で止めない
        self.w.close()
        self.tmp.cleanup()

    def test_chat_new_canvas_keeps_drawn_picture_and_old_project(self):
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QFileDialog
        from atelier.agent import commands
        from atelier.files import project_file as project
        from tests.test_draw import wait_bg
        c = self.w.canvas
        c.new_canvas(64, 48)
        c.layers[1].image.fill(QColor("blue"))
        path = self.dir / ("work" + project.SUFFIX)
        project.save(c, path)
        with mock.patch.object(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), "")):
            self.w.shared["open"].trigger()   # メニューの「開く…」と Ctrl+O と同じ操作
        wait_bg(self.app, self.w)
        self.assertEqual(self.w.project_path, str(path))
        kept = path.read_bytes()
        c.draw_stroke([(5, 5), (60, 40)], color="#e02030", size=5)   # 人の筆と同じ経路の 1 本
        self.app.processEvents()
        drawn = c.flatten()

        # 言葉の模型の答えを待たずに、言葉の決まりで選ぶ経路（模型の無いときと同じ）
        self.assertEqual(commands.handle(self.w, "新しいキャンバス 30 20", picked=None), "新しいキャンバスにしました")
        self.app.processEvents()
        self.assertEqual(c.size_px(), (30, 20))
        self.assertIsNone(self.w.project_path)   # 白い絵の保存先を前の作業ファイルにしない

        asked = []   # 保存の置き場を聞く窓。白い絵に保存先は無いので聞く。ここでは選ばずに閉じる
        with mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: (asked.append(1), ("", ""))[1]):
            self.w.shared["save"].trigger()   # メニューの「保存」と Ctrl+S と同じ操作
        wait_bg(self.app, self.w)
        self.assertEqual(asked, [1])
        self.assertEqual(path.read_bytes(), kept)   # 前の作業ファイルを白い絵で上書きしない

        self.w.shared["undo"].trigger()   # メニューと Ctrl+Z と同じ操作
        self.app.processEvents()
        self.assertEqual(c.size_px(), (64, 48))
        self.assertEqual(c.flatten(), drawn)   # 描いていた絵に戻る


if __name__ == "__main__":
    unittest.main()
