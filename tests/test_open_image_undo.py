"""画像を開いても（「開く」の Ctrl+O、ライブラリーの作品のダブルクリック）、前に描いていた保存していない絵が
「元に戻す」で戻ること。前は開くと元に戻すの記録ごと消え、確かめの窓も出ないまま描いた絵が捨てられた。
開いたあとは保存していない扱いを外すので、戻せないと閉じるときにも聞かれず、描いた絵がどこにも残らなかった"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")


class OpenImageUndoTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtGui import QColor, QImage
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.app = app()
        self.tmp = TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.dir))
        self.w.tour_first = lambda *a, **k: False   # 機能ごとの案内は、この試験で確かめる中身ではない
        img = QImage(30, 20, QImage.Format_ARGB32)
        img.fill(QColor("blue"))
        self.png = self.dir / "work.png"
        img.save(str(self.png))
        c = self.w.canvas
        c.new_canvas(64, 48)
        self.w.dirty = False
        c.draw_stroke([(5, 5), (60, 40)], color="#e02030", size=5)   # 人の筆と同じ経路の 1 本
        self.app.processEvents()
        self.drawn = c.flatten()
        self.assertTrue(self.w.dirty)

    def tearDown(self):
        self.w.dirty = False   # 閉じるときの「保存しますか」の窓で止めない
        self.w.close()
        self.tmp.cleanup()

    def check_back(self):
        """開いた絵が出ていて、元に戻すで描いていた絵に戻り、やり直すで開いた絵にまた進めること"""
        from tests.test_draw import wait_bg
        c = self.w.canvas
        wait_bg(self.app, self.w)
        self.assertEqual(c.size_px(), (30, 20))
        self.assertEqual(c.flatten().pixelColor(5, 5).name(), "#0000ff")
        self.w.shared["undo"].trigger()   # メニューと Ctrl+Z と同じ操作
        self.app.processEvents()
        self.assertEqual(c.size_px(), (64, 48))
        self.assertEqual(c.flatten(), self.drawn)
        self.assertTrue(self.w.dirty)   # 戻した絵は保存していないので、閉じるときに聞かれる
        self.w.shared["redo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), (30, 20))
        self.assertEqual(c.flatten().pixelColor(5, 5).name(), "#0000ff")

    def test_open_action_keeps_drawn_picture_in_undo(self):
        from PySide6.QtWidgets import QFileDialog
        with mock.patch.object(QFileDialog, "getOpenFileName", lambda *a, **k: (str(self.png), "")):
            self.w.shared["open"].trigger()   # メニューの「開く…」と Ctrl+O と同じ操作
        self.check_back()

    def test_library_place_on_canvas_keeps_drawn_picture_in_undo(self):
        from PySide6.QtCore import Qt
        lp = self.w.library_panel
        self.w.library.add_work(str(self.png), {})
        lp.refresh()
        self.app.processEvents()
        item = next(lp.works.item(i) for i in range(lp.works.count())
                    if Path(str(lp.works.item(i).data(Qt.UserRole + 1))) == self.png)
        lp.place_item(item)   # 右クリックの「キャンバスに置く」と同じ（ダブルクリックは見る窓）
        self.check_back()


if __name__ == "__main__":
    unittest.main()
