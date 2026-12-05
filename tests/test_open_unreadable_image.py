"""読めない絵（壊れた画像・Qt の読み込みの上限を超える大きな画像）を開いても、今の絵を 0×0 のキャンバスで置き換えない。
前は確かめずに置き換え、元に戻すの履歴も消していたので、何も出ない画面だけが残り、前の絵に戻れなかった。
開けなかったことは知らせで出し、前の絵・元に戻す・作業の状態はそのまま残す。"""
import os
import tempfile
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
# 窓が書く設定・記録を利用者の置き場に書かない（このファイルは 1 つの処理で流す）
os.environ.setdefault("ATELIER_HOME", tempfile.mkdtemp(prefix="atelier-test-home-"))
os.environ.setdefault("LLM_HOME", tempfile.mkdtemp(prefix="atelier-test-llm-"))


def _png(path: Path, w: int, h: int):
    from PySide6.QtGui import QColor, QImage
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor("white"))
    assert img.save(str(path))


class CanvasShowImageTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from atelier.paint.canvas import Canvas
        self.canvas = Canvas()
        self.canvas.new_canvas(64, 48)
        self.canvas.draw_stroke([(5, 5), (60, 40)], color="#e02030", size=5)

    def test_broken_image_does_not_replace_canvas(self):
        before = self.canvas.flatten()
        with TemporaryDirectory() as d:
            broken = Path(d) / "broken.png"
            broken.write_bytes(b"\x89PNG\r\n\x1a\nnot a picture")
            with self.assertRaises(ValueError):
                self.canvas.show_image(str(broken))
        self.assertEqual(self.canvas.size_px(), (64, 48))
        self.assertEqual(len(self.canvas.undo_stack), 1)   # 描いた線を元に戻せる
        self.assertEqual(self.canvas.flatten(), before)


class WindowOpenUnreadableTest(unittest.TestCase):
    def setUp(self):
        from tempfile import mkdtemp, mktemp
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        self.app = QApplication.instance() or QApplication([])
        self.dir = Path(mkdtemp())
        self.w = Window(Studio(FakeWords(), FakePainter(), self.dir))
        self.w.layout_store = QSettings(mktemp(suffix=".ini"), QSettings.IniFormat)
        self.w.layout_store.setValue("feature_tours", 0)
        self.good = self.dir / "good.png"
        _png(self.good, 320, 240)
        self.w.open_path(str(self.good))
        self.assertEqual(self.w.canvas.size_px(), (320, 240))
        self.blank = self.w.canvas.flatten()
        self.w.canvas.draw_stroke([(10, 10), (300, 200)], color="#e02030", size=6)
        self.drawn = self.w.canvas.flatten()
        self.assertNotEqual(self.drawn, self.blank)

    def tearDown(self):
        from tests.test_draw import wait_bg
        wait_bg(self.app, self.w)
        self.w.dirty = False
        self.w.close()

    def _open_and_check(self, path: Path):
        keep = (self.w.work_key, self.w.inspect_prompt, self.w.source_path, self.w.dirty)
        undo_before = len(self.w.canvas.undo_stack)   # 開いた絵（B-006 で前の絵を 1 手積む）と描いた線の分
        with mock.patch.object(self.w, "notify") as told:
            self.w.open_path(str(path))
        self.assertEqual(self.w.canvas.size_px(), (320, 240))
        self.assertEqual(self.w.canvas.flatten(), self.drawn)              # 前の絵がそのまま残る
        self.assertEqual(len(self.w.canvas.undo_stack), undo_before)      # 元に戻すの履歴を消さず、増やしもしない
        self.assertEqual((self.w.work_key, self.w.inspect_prompt, self.w.source_path, self.w.dirty), keep)
        self.assertEqual(told.call_count, 1)                               # 開けなかったことを知らせる
        self.assertEqual(told.call_args.args[1], "error")
        self.assertIn(str(path), told.call_args.args[2])
        self.w.canvas.undo()                                               # 描いた線の前に戻れる
        self.assertEqual(self.w.canvas.flatten(), self.blank)

    def test_broken_png(self):
        broken = self.dir / "broken.png"
        broken.write_bytes(b"\x89PNG\r\n\x1a\nnot a picture")
        self._open_and_check(broken)

    def test_text_with_image_extension(self):
        fake = self.dir / "fake.jpg"
        fake.write_text("hello")
        self._open_and_check(fake)

    def test_image_over_allocation_limit(self):
        """Qt は上限（既定 256MB）を超える絵を読まずに null を返す。上限を 1MB にして 1024×1024（4MB）で同じ道を通す"""
        from PySide6.QtGui import QImageReader
        big = self.dir / "big.png"
        _png(big, 1024, 1024)
        limit = QImageReader.allocationLimit()
        QImageReader.setAllocationLimit(1)
        try:
            self._open_and_check(big)
        finally:
            QImageReader.setAllocationLimit(limit)


if __name__ == "__main__":
    unittest.main()
