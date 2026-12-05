"""作業ファイル（.atelier）を「開く」（Ctrl+O）で開いても、前に描いていた保存していない絵が「元に戻す」で戻ること。
前は開くと元に戻すの記録ごと消え、確かめの窓も出ないまま描いた絵が捨てられた。開いたあとは保存していない扱いも外れるので、
閉じるときにも聞かれず、描いた絵がどこにも残らなかった。
赤ペンの印も絵と一緒に替わる。戻したときに、開いた作業ファイルの印が前の絵の上に残らず、前の絵の印に戻ること"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")


class OpenProjectUndoTest(unittest.TestCase):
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

    def mark(self, x: int, y: int, note: str):
        """赤ペンの印を 1 つ足して指示を書く（四角の印。利用者が囲んで書くのと同じ中身）"""
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        path = QPainterPath()
        path.addRect(QRectF(x, y, 12, 10))
        pen = self.w.canvas.redpen
        pen.set_text(pen.add_shape(path), note)

    def make_project(self, size: tuple[int, int]) -> Path:
        """青い絵に「目を直す」の印を付けた作業ファイルを作る"""
        from PySide6.QtGui import QColor
        from atelier.files import project_file as project
        c = self.w.canvas
        c.new_canvas(*size)
        c.layers[1].image.fill(QColor("blue"))
        self.mark(2, 2, "目を直す")
        path = self.dir / ("work" + project.SUFFIX)
        project.save(c, path)
        return path

    def draw_unsaved(self):
        """作業ファイルとは別に、保存していない絵を描いて印を付ける"""
        c = self.w.canvas
        c.new_canvas(64, 48)
        self.w.dirty = False
        c.draw_stroke([(5, 5), (60, 40)], color="#e02030", size=5)   # 人の筆と同じ経路の 1 本
        self.mark(30, 20, "髪を直す")
        self.app.processEvents()
        self.assertTrue(self.w.dirty)
        return c.flatten()

    def open_and_check_back(self, project_size: tuple[int, int]):
        from PySide6.QtWidgets import QFileDialog
        from tests.test_draw import wait_bg
        path = self.make_project(project_size)
        drawn = self.draw_unsaved()
        c = self.w.canvas
        with mock.patch.object(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), "")):
            self.w.shared["open"].trigger()   # メニューの「開く…」と Ctrl+O と同じ操作
        wait_bg(self.app, self.w)   # 読むのは裏の糸
        self.assertEqual(c.size_px(), project_size)
        self.assertEqual(c.flatten().pixelColor(1, 1).name(), "#0000ff")
        self.assertEqual(c.redpen.texts, ["目を直す"])
        self.assertEqual(self.w.project_path, str(path))
        self.assertFalse(self.w.dirty)   # 開いたばかりの作業ファイルは保存したのと同じ

        self.w.shared["undo"].trigger()   # メニューと Ctrl+Z と同じ操作
        self.app.processEvents()
        self.assertEqual(c.size_px(), (64, 48))
        self.assertEqual(c.flatten(), drawn)            # 描いていた絵に戻る
        self.assertEqual(c.redpen.texts, ["髪を直す"])   # 開いた作業ファイルの印を前の絵の上に残さない
        self.assertTrue(self.w.dirty)                   # 戻した絵は保存していないので、閉じるときに聞かれる

        self.w.shared["redo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), project_size)
        self.assertEqual(c.flatten().pixelColor(1, 1).name(), "#0000ff")
        self.assertEqual(c.redpen.texts, ["目を直す"])   # やり直すで開いた作業ファイルの印も戻る

    def test_open_project_keeps_drawn_picture_in_undo(self):
        self.open_and_check_back((30, 20))

    def test_open_same_size_project_swaps_marks_on_undo(self):
        """同じ大きさの絵では、大きさが替わったことで印が消えることも無いので、印の入れ替えを確かめられる"""
        self.open_and_check_back((64, 48))


if __name__ == "__main__":
    unittest.main()
