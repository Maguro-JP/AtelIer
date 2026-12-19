"""ライブラリーの一覧は、ホイールの 1 目盛りでちょうど 1 段動き、止まった所ではいつも一番上の行の上端が一覧の上端にそろう。

Qt の既定のままだと、1 目盛りで 3 行分（しかも行の高さより 1〜2 画素短い量）動き、
見たい絵を飛ばし、回すたびに少しずつ上端がずれていった。
"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QIcon, QPixmap, QWheelEvent
from PySide6.QtWidgets import QApplication, QListWidgetItem

from atelier.panels.library_panel import _grid

app = QApplication.instance() or QApplication([])


class LibraryScrollTest(unittest.TestCase):
    def setUp(self):
        self.v = _grid()
        self.v.resize(330, 600)
        pm = QPixmap(88, 120)
        pm.fill(Qt.gray)
        for i in range(90):
            self.v.addItem(QListWidgetItem(QIcon(pm), "未完成" if i % 3 == 0 else ""))
        self.v.show()
        app.processEvents()
        self.sb = self.v.verticalScrollBar()

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        app.processEvents()

    def pitch(self) -> int:
        ys = sorted({self.v.visualItemRect(self.v.item(i)).y() + self.sb.value() for i in range(self.v.count())})
        return ys[1] - ys[0]

    def top_row(self) -> int:
        """一番上に見えている行の番号。上端がそろっていなければ落とす"""
        top = self.v.visualItemRect(self.v.item(self.v.indexAt(QPoint(5, 5)).row()))
        self.assertEqual(top.y(), 0, f"一番上の行の上端が一覧の上端からずれている（{top.y()} 画素）")
        return self.sb.value() // self.pitch()

    def wheel(self, delta: int, pixel: int = 0):
        pos = QPointF(50, 50)
        e = QWheelEvent(pos, QPointF(self.v.viewport().mapToGlobal(QPoint(50, 50))), QPoint(0, pixel), QPoint(0, delta),
                        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        QApplication.sendEvent(self.v.viewport(), e)
        app.processEvents()

    def test_one_notch_moves_one_row(self):
        self.assertEqual(self.top_row(), 0)
        self.wheel(-120)
        self.assertEqual(self.top_row(), 1)
        self.wheel(-120)
        self.assertEqual(self.top_row(), 2)
        self.wheel(120)
        self.assertEqual(self.top_row(), 1)

    def test_three_notches_move_three_rows(self):
        self.wheel(-360)
        self.assertEqual(self.top_row(), 3)
        for _ in range(3):
            self.wheel(-120)
        self.assertEqual(self.top_row(), 6)
        self.wheel(360)
        self.assertEqual(self.top_row(), 3)

    def test_many_notches_do_not_drift(self):
        for n in range(1, 13):
            self.wheel(-120)
            self.assertEqual(self.top_row(), n)

    def test_fine_wheel_is_gathered_into_rows(self):
        # トラックパッドや細かい目盛りのホイールは、1 目盛り分たまるまで動かず、たまったら 1 段だけ動く
        for _ in range(3):
            self.wheel(-30, pixel=-8)
            self.assertEqual(self.top_row(), 0)
        self.wheel(-30, pixel=-8)
        self.assertEqual(self.top_row(), 1)

    def test_scrollbar_drag_and_resize_snap_to_rows(self):
        self.sb.setSliderDown(True)
        self.sb.setSliderPosition(self.pitch() * 4 + 37)
        self.sb.setSliderDown(False)
        app.processEvents()
        self.top_row()
        self.wheel(-120)
        self.top_row()
        self.v.resize(260, 450)
        app.processEvents()
        self.top_row()
        self.v.setGridSize(QSize(130, 190))
        self.v.setIconSize(QSize(118, 160))
        app.processEvents()
        self.top_row()
        self.wheel(-120)
        self.top_row()

    def test_last_row_also_aligns(self):
        self.sb.setValue(self.sb.maximum())
        app.processEvents()
        self.top_row()


if __name__ == "__main__":
    unittest.main()
