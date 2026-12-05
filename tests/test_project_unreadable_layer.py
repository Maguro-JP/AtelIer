"""作業ファイルのレイヤーの絵を読めないときは、開くのを止めて知らせ、元の作業ファイルを上書きしない。

Qt は大きすぎる絵（既定で 256MB を超える絵）を読まずに null を返す。前は null のレイヤーのまま 0×0 のキャンバスにし、
保存先をそのファイルにしたので、続けて保存すると空の PNG で元の作業ファイルを上書きして絵を失っていた。
試験では読める大きさの上限（QImageReader.setAllocationLimit）を 1MB に下げ、1024×1024 のレイヤーで同じ道を通す。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from atelier.files import project_file  # noqa: E402


class UnreadableLayerTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtGui import QImageReader
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        self._limit = QImageReader.allocationLimit()
        self.addCleanup(QImageReader.setAllocationLimit, self._limit)   # ほかの試験の読み込みに上限を残さない

    def _big_project(self, path: Path):
        """1024×1024 のレイヤー（1 枚 4MB）を持つ作業ファイルを書く。上限を下げる前に書く"""
        from atelier.paint.canvas import Canvas
        c = Canvas()
        c.new_canvas(1024, 1024)
        c.draw_stroke([(10, 10), (1000, 1000)], color="#2040e0", size=9)
        project_file.save(c, path)

    def test_read_refuses_layer_over_allocation_limit(self):
        from PySide6.QtGui import QImageReader
        with TemporaryDirectory() as d:
            path = Path(d) / ("big" + project_file.SUFFIX)
            self._big_project(path)
            self.assertEqual(len(project_file.read(path)[1]), 2)   # 上限の内なら読める
            QImageReader.setAllocationLimit(1)
            with self.assertRaises(ValueError):
                project_file.read(path)

    def test_read_refuses_empty_layer_png(self):
        """前の版が空の PNG で上書きしてしまった作業ファイルも、0×0 のキャンバスにせずに止める"""
        import zipfile
        with TemporaryDirectory() as d:
            path = Path(d) / ("empty" + project_file.SUFFIX)
            self._big_project(path)
            with zipfile.ZipFile(path) as z:
                manifest = z.read("manifest.json")
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("layers/000.png", b"")
                z.writestr("layers/001.png", b"")
                z.writestr("manifest.json", manifest)
            with self.assertRaises(ValueError):
                project_file.read(path)

    def test_window_keeps_canvas_and_file_when_layer_unreadable(self):
        """窓で開くと「開けませんでした」を出し、今のキャンバスと保存先をそのままにする。
        続けて保存（Ctrl+S の先）しても、読めなかった作業ファイルは 1 バイトも変わらない"""
        from PySide6.QtGui import QImageReader
        from PySide6.QtWidgets import QApplication
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.paint.canvas import Canvas
        from tests.test_draw import FakePainter, FakeWords, wait_bg
        qapp = QApplication.instance()
        with TemporaryDirectory() as d:
            big = Path(d) / ("big" + project_file.SUFFIX)
            self._big_project(big)
            before = big.read_bytes()
            small = Canvas()
            small.new_canvas(64, 48)
            small.draw_stroke([(5, 5), (60, 40)], color="#e02030", size=5)
            good = Path(d) / ("good" + project_file.SUFFIX)
            project_file.save(small, good)
            w = Window(Studio(FakeWords(), FakePainter(), Path(d)))
            try:
                w.open_path(str(good))
                wait_bg(qapp, w)
                self.assertEqual(w.project_path, str(good))
                pic = w.canvas.flatten()
                QImageReader.setAllocationLimit(1)
                with mock.patch.object(w, "notify") as notify:
                    w.open_path(str(big))
                    wait_bg(qapp, w)
                self.assertTrue(any(c.args and c.args[0] == "開けませんでした" for c in notify.call_args_list),
                                notify.call_args_list)
                self.assertEqual(w.canvas.size_px(), (64, 48))   # 0×0 のキャンバスにしない
                self.assertEqual(w.canvas.flatten(), pic)
                self.assertEqual(w.project_path, str(good))     # 読めなかったファイルを保存先にしない
                QImageReader.setAllocationLimit(self._limit)
                self.assertTrue(w.save_project(wait=True))
                self.assertEqual(big.read_bytes(), before)       # 元の作業ファイルを上書きしない
            finally:
                w.dirty = False
                w.closing_checked = True
                w.close()


if __name__ == "__main__":
    unittest.main()
