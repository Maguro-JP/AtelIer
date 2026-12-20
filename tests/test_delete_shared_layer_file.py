"""複製したレイヤーは元と同じ画像ファイルを指す。どちらか片方だけを消しても、残ったレイヤーが使うファイルを
ごみ箱へ移す合図（layer_deleted）を出さず、最後の 1 枚を消したときにだけ出すことを確かめる（B-397）"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.paint.canvas import Canvas, Layer, blank  # noqa: E402


class DeleteSharedLayerFileTest(unittest.TestCase):
    def setUp(self):
        self.qapp = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        self.png = str(Path(self.tmp.name) / "result.png")
        img = QImage(40, 30, QImage.Format_ARGB32_Premultiplied)
        img.fill(QColor(200, 30, 30))
        img.save(self.png)
        self.c = Canvas()
        self.c.layers = [Layer("背景", blank(40, 30))]
        self.c.current = 0
        self.c.rebuild()
        self.c.place_result(self.png, "透過")
        self.assertEqual(self.c.layers[self.c.current].path, self.png)
        self.sent = []
        self.c.layer_deleted.connect(self.sent.append)

    def tearDown(self):
        self.tmp.cleanup()

    def _dup(self):
        self.c.duplicate_layer()
        self.assertEqual([x.path for x in self.c.layers].count(self.png), 2)

    def test_delete_copy_keeps_file(self):
        self._dup()
        self.c.delete_layer()   # 選ばれているコピーを消す
        self.assertEqual(self.sent, [])
        self.c.current = [x.path for x in self.c.layers].index(self.png)
        self.c.delete_layer()   # 最後の 1 枚を消したら、ごみ箱へ移す
        self.assertEqual(self.sent, [self.png])

    def test_delete_original_first_keeps_file(self):
        self._dup()
        self.c.current = [x.path for x in self.c.layers].index(self.png)   # 下にある元のレイヤー
        self.c.delete_layer()
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
