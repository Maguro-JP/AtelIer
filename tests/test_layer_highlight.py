"""レイヤーの欄の 2 つの強調（選んでいるレイヤーと、いま描いているレイヤー）が、正しい行に付くことを確かめる試験。

選んでいる行はオレンジの地と左端の帯、描いている行は鉛筆の印と光る縁。2 つは同じ行にも別の行にも付く。
描いているのは人の手の線（キャンバスを押している間）、AI の Pro の道具の作業（tool_work_begin〜end）、
Plus の筆（ai_brush_layer）の 3 つで、AI が工程でレイヤーを替えたら印もその場で移り、欄が長ければその行まで流れることを見る。
描いた行の色は、欄を実際に描かせた画素でも確かめる（データだけ付いて画面に出ないことを止める）。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.panels.layer_panel import (BAND, DRAW_COLOR, ROLE_CURRENT, ROLE_DRAWING, ROLE_INDEX, SELECT_COLOR,  # noqa: E402
                                        LayerPanel, pencil_rect)
from atelier.paint.canvas import Canvas, Layer, blank  # noqa: E402

W, H = 120, 80


def near(a: QColor, b: QColor, tol: int = 40) -> bool:
    return abs(a.red() - b.red()) <= tol and abs(a.green() - b.green()) <= tol and abs(a.blue() - b.blue()) <= tol


class LayerHighlightTest(unittest.TestCase):
    def setUp(self):
        self.qapp = QApplication.instance() or QApplication([])
        self.c = c = Canvas()
        c._reset([Layer(f"レイヤー{k}", blank(W, H)) for k in range(4)], 1)
        self.lp = LayerPanel(c)
        self.lp.resize(280, 400)
        self.lp.show()
        self.qapp.processEvents()

    def tearDown(self):
        if self.c.tool_work_layer() >= 0:
            self.c.tool_work_end()
        self.lp.close()

    def rows(self, role):
        lst = self.lp.list
        return [lst.item(r).data(ROLE_INDEX) for r in range(lst.count()) if lst.item(r).data(role)]

    def grab_row(self, i):
        lst = self.lp.list
        self.qapp.processEvents()
        img = lst.viewport().grab().toImage()
        return img, lst.visualItemRect(lst.item(self.lp.row_of(i)))

    def test_selected_row(self):
        self.assertEqual(self.rows(ROLE_CURRENT), [1])
        self.assertEqual(self.rows(ROLE_DRAWING), [], "描いていないのに描いている印が付いた")
        self.c.select(3)
        self.assertEqual(self.rows(ROLE_CURRENT), [3], "選び直した行に強調が移らない")
        img, rect = self.grab_row(3)
        band = img.pixelColor(rect.left() + BAND // 2, rect.center().y())
        self.assertTrue(near(band, SELECT_COLOR), f"選んだ行の左端の帯がオレンジでない: {band.name()}")
        img, rect = self.grab_row(0)
        self.assertFalse(near(img.pixelColor(rect.left() + BAND // 2, rect.center().y()), SELECT_COLOR),
                         "選んでいない行に帯が出た")

    def test_ai_pro_work_moves_with_phase(self):
        c = self.c
        c.tool_work_begin(2)
        self.assertEqual(self.rows(ROLE_DRAWING), [2], "AI が描いているレイヤーの行に印が付かない")
        self.assertEqual(self.rows(ROLE_CURRENT), [1], "AI の作業で選んでいる行が動いた")
        self.assertTrue(self.lp.glow.isActive(), "描いている間に縁の明滅が回っていない")
        img, rect = self.grab_row(2)
        dot = pencil_rect(rect, self.lp.list.font())
        self.assertTrue(near(img.pixelColor(dot.left() + 3, dot.center().y()), DRAW_COLOR),
                        "描いている行に赤い鉛筆の印が描かれていない")
        self.assertIn("描いている: レイヤー2", self.lp.active.text())
        # 工程が替わって次のレイヤーへ
        c.tool_work_end()
        self.assertEqual(self.rows(ROLE_DRAWING), [], "描き終えても印が残った")
        self.assertFalse(self.lp.glow.isActive())
        c.tool_work_begin(0)
        self.assertEqual(self.rows(ROLE_DRAWING), [0], "工程で替えたレイヤーに印が移らない")

    def test_same_layer_both(self):
        self.c.tool_work_begin(1)
        self.assertEqual(self.rows(ROLE_CURRENT), [1])
        self.assertEqual(self.rows(ROLE_DRAWING), [1])
        self.assertNotIn("描いている:", self.lp.active.text(), "同じレイヤーなのに別のレイヤーとして書いた")

    def test_plus_brush_layer(self):
        c = self.c
        brushed = Layer("塗り", blank(W, H))
        c.layers.append(brushed)
        c.rebuild()
        c.set_ai_brush_layer(brushed)
        self.assertEqual(self.rows(ROLE_DRAWING), [4], "Plus の筆のレイヤーに印が付かない")
        c.set_ai_brush_layer(None)
        self.assertEqual(self.rows(ROLE_DRAWING), [])

    def test_hand_stroke(self):
        c = self.c
        c.resize(300, 300)
        c.show()
        c.tool = "pen"
        self.qapp.processEvents()
        centre = c.mapFromScene(W / 2, H / 2)
        QTest.mousePress(c.viewport(), Qt.LeftButton, Qt.NoModifier, centre)
        self.assertEqual(self.rows(ROLE_DRAWING), [1], "手で描いている間、選んだレイヤーに印が付かない")
        QTest.mouseRelease(c.viewport(), Qt.LeftButton, Qt.NoModifier, centre + QPoint(5, 5))
        self.assertEqual(self.rows(ROLE_DRAWING), [], "手を離しても印が残った")
        c.close()

    def test_scrolls_to_drawing_row(self):
        c = self.c
        c._reset([Layer(f"L{k}", blank(W, H)) for k in range(30)], 29)
        self.lp.resize(280, 220)
        self.qapp.processEvents()
        self.lp.list.scrollToTop()
        c.tool_work_begin(0)   # 一番下の行
        self.qapp.processEvents()
        lst = self.lp.list
        rect = lst.visualItemRect(lst.item(self.lp.row_of(0)))
        self.assertTrue(lst.viewport().rect().intersects(rect), "描いているレイヤーの行まで欄が流れない")


if __name__ == "__main__":
    unittest.main()
