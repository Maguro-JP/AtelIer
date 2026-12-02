"""表示の回転・リセット・左右反転・グリッド・拡大率の数字・操作の履歴・リボンの並び・赤ペンのマイクを、
メニュー、帯、右クリック、キーの本物の経路で押して確かめる"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402


def find(menu, text):
    for a in menu.actions():
        if a.text() == text:
            return a
        if a.menu() is not None:
            got = find(a.menu(), text)
            if got is not None:
                return got
    return None


class ViewToolsTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.show()
        self.w.activateWindow()
        figure((200, 200)).save(self.d / "a.png")
        self.w.edit_image(str(self.d / "a.png"))
        self.c = self.w.canvas
        self.qapp.processEvents()

    def tearDown(self):
        self.w.dirty = False
        self.w.close()
        self.tmp.cleanup()

    def menu_bar(self, text):
        for m in self.w.menuBar().actions():
            if m.menu() is not None:
                a = find(m.menu(), text)
                if a is not None:
                    return a
        self.fail(text)

    def test_view_menu_rotate_flip_reset(self):
        self.menu_bar("右に回す").trigger()
        self.assertAlmostEqual(self.c.angle, 15)
        self.assertEqual(self.w.angle_slider.value(), 15)   # 帯のつまみも合う
        self.menu_bar("左右反転で表示").trigger()
        self.assertTrue(self.c.flipped)
        self.assertTrue(self.w.shared["flip_view"].isChecked())
        self.assertLess(self.c.transform().determinant(), 0)
        self.c.set_zoom(3.0)
        self.menu_bar("表示をリセット").trigger()
        self.assertEqual((self.c.angle, self.c.flipped), (0.0, False))
        t = self.c.transform()
        self.assertAlmostEqual(t.m12(), 0)
        self.assertGreater(t.m11(), 0)
        self.assertTrue(self.c.auto_fit)   # 全体表示に戻る

    def test_rotation_is_clockwise_on_screen_even_when_flipped(self):
        def screen_dir():
            mid = self.c.mapToScene(self.c.viewport().rect().center())
            a = self.c.mapFromScene(mid)
            b = self.c.mapFromScene(mid + QPointF(50, 0))
            return b.x() - a.x(), b.y() - a.y()
        self.c.set_angle(90)
        dx, dy = screen_dir()
        self.assertGreater(dy, 20)   # 右にあった所が下へ（右回り）
        self.c.reset_view()
        self.c.flip_view()
        self.assertLess(screen_dir()[0], -20)   # 反転で右が左に見える
        self.c.set_angle(90)
        self.assertLess(screen_dir()[1], -20)   # 左に見えていた所が上へ（見た目でも右回り）

    def test_angle_slider_and_keys(self):
        self.w.angle_slider.setValue(-30)
        self.assertAlmostEqual(self.c.angle, -30)
        self.c.setFocus()
        QTest.keyClick(self.w, Qt.Key_Backslash, Qt.ControlModifier)   # 回転を戻す
        self.assertAlmostEqual(self.c.angle, 0)
        self.w.shared["rotate_reset"].trigger()
        self.c.set_angle(190)
        self.assertAlmostEqual(self.c.angle, -170)   # -180〜180 にそろえる

    def test_r_drag_rotates_and_r_tap_is_blur(self):
        vp = self.c.viewport()
        center = vp.rect().center()
        self.c.setFocus()
        undo = len(self.c.undo_stack)
        QTest.keyPress(self.c, Qt.Key_R)
        QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, center + QPoint(80, 0))
        QTest.mouseMove(vp, center + QPoint(0, 80))
        QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, center + QPoint(0, 80))
        QTest.keyRelease(self.c, Qt.Key_R)
        self.assertAlmostEqual(self.c.angle, 90, delta=2)
        self.assertNotEqual(self.c.tool, "blur")   # ドラッグしたときはぼかしに持ち替えない
        self.assertEqual(len(self.c.undo_stack), undo)   # 回しただけで絵に線を引かない
        QTest.keyClick(self.c, Qt.Key_R)
        self.assertEqual(self.c.tool, "blur")

    def test_context_menu_and_ribbon_have_view_items(self):
        m = self.w.build_canvas_menu()
        for text in ("表示をリセット", "左右反転で表示", "右に回す", "グリッド"):
            self.assertIsNotNone(find(m, text), text)
        find(m, "右に回す").trigger()
        self.assertAlmostEqual(self.c.angle, 15)
        find(m, "表示をリセット").trigger()
        self.assertAlmostEqual(self.c.angle, 0)
        from PySide6.QtWidgets import QToolButton
        # 同じ系統の物は 1 つのボタンの▼の中にまとめた（atelier/ui/ribbon.py の Family）。ボタンの物と▼の中の物を合わせて見る
        acts = {b.defaultAction() for b in self.w.ribbon.findChildren(QToolButton) if b.defaultAction()}
        acts |= {a for b in self.w.ribbon.findChildren(QToolButton) if b.menu() for a in b.menu().actions()}
        texts = {a.text() for a in acts}
        for text in ("表示をリセット", "左右反転で表示", "角度を指定…", "グリッド", "操作の履歴…"):
            self.assertIn(text, texts)
        bottom = {a.text() for a in self.w.bottom_bar.actions()}
        for text in ("角度", "表示をリセット", "拡大率の数字", "左右反転で表示"):
            self.assertIn(text, bottom)

    def test_grid_draws_and_is_not_saved(self):
        before = self.c.flatten()
        self.menu_bar("グリッド").trigger()
        self.assertTrue(self.c.grid)
        self.assertTrue(self.w.shared["grid"].isChecked())
        self.w.grab()   # 描かせても落ちない
        self.assertEqual(self.c.flatten(), before)   # 保存する絵には入らない
        QTest.keyClick(self.w, Qt.Key_Apostrophe, Qt.ControlModifier)
        self.assertFalse(self.c.grid)

    def test_zoom_box_and_zoom_keys(self):
        self.w.zoom_box.setValue(250)
        self.assertAlmostEqual(self.c.zoom(), 2.5, places=2)
        self.w.shared["zoom_in"].trigger()
        self.assertEqual(self.w.zoom_box.value(), round(self.c.zoom() * 100))
        self.assertAlmostEqual(self.c.zoom(), 2.5 * 1.25, places=2)

    def test_brush_bracket_keys(self):
        self.c.setFocus()
        size = self.c.size
        QTest.keyClick(self.c, Qt.Key_BracketRight)
        self.assertGreater(self.c.size, size)
        QTest.keyClick(self.c, Qt.Key_BracketLeft)
        QTest.keyClick(self.c, Qt.Key_BracketLeft)
        self.assertLess(self.c.size, size + 1)

    def test_op_history_window(self):
        dock = self.w.panels["history"][0]
        dock.hide()
        self.menu_bar("操作の履歴…").trigger()
        self.assertTrue(dock.isVisible())
        self.assertIs(self.w.activity.tabs.currentWidget(), self.w.activity.ops)

    def test_ribbon_order_dialog_and_saved(self):
        r = self.w.ribbon
        names = [r.tabText(k) for k in range(r.count())]
        self.menu_bar("リボンの並びを変える…")   # メニューにある
        from atelier.ui.ribbon import OrderDialog
        dlg = OrderDialog(r, self.w)
        dlg.list.setCurrentRow(len(names) - 1)
        for _ in range(len(names)):
            dlg.up.click()
        self.assertEqual(dlg.names()[0], names[-1])
        dlg.buttons.button(dlg.buttons.StandardButton.Ok).click()
        self.assertEqual(r.tabText(0), names[-1])
        saved = str(self.w.layout_store.value("ribbon/order")).split("\t")
        self.assertEqual(saved[0], names[-1])
        # 次に開いた窓でも同じ並び
        from atelier.app.main_window import Window
        w2 = Window(Studio(FakeWords(), FakePainter(), self.d))
        try:
            self.assertEqual(w2.ribbon.tabText(0), names[-1])
        finally:
            r.tabBar().moveTab(0, len(names) - 1)   # 並びを元に戻して、ほかの試験に残さない
            w2.dirty = False
            w2.close()
        self.assertEqual([r.tabText(k) for k in range(r.count())], names)

    def test_redpen_number_keeps_size_when_flipped_or_rotated(self):
        """左右反転・回転で見ても、赤ペンの番号の丸は同じ大きさに出て、見えている丸の所だけが当たる。
        前は拡大率を m11 から取っていたため、反転（m11 が負）と 90 度（m11 が 0）で 0.05 に切り上げられ、
        丸が 10 倍になって絵を覆い、離れた所にカーソルを置いても指示の札が出ていた"""
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QGraphicsSceneHoverEvent
        pen = self.c.redpen
        # 1 点だけの印にして、測る赤を番号の丸にほぼ限る（長い線は斜めにすると縁のぼけで数が変わる）
        pen.begin(QPointF(120, 120))
        pen.end()
        self.c.set_zoom(0.5)

        def red():
            """画面に出た不透明の赤（番号の丸と印の点）の画素の数と、外接矩形の幅と高さ（小さい順）"""
            self.c.centerOn(100, 100)
            self.qapp.processEvents()
            img = self.c.viewport().grab().toImage().convertToFormat(QImage.Format_ARGB32)
            xs, ys = [], []
            for y in range(img.height()):
                for x in range(img.width()):
                    col = img.pixelColor(x, y)
                    if col.red() > 240 and col.green() < 60 and col.blue() < 60:
                        xs.append(x)
                        ys.append(y)
            self.assertTrue(xs)
            return len(xs), sorted((max(xs) - min(xs), max(ys) - min(ys)))

        def hover(pos):
            e = QGraphicsSceneHoverEvent(QEvent.GraphicsSceneHoverMove)
            e.setPos(pos)
            pen.hoverMoveEvent(e)
            return pen.focus

        start = pen.marks[0][0]
        r = 13 / self.c.zoom()   # 番号の丸の半径（絵の画素）
        circle = start + QPointF(-r, -r)
        far = start + QPointF(-200, -200)   # 丸の中心から画面で 120 画素ほど離れた所
        count, dims = red()
        self.assertEqual((hover(circle), hover(far)), (1, 0))
        self.c.flip_view(True)
        self.assertLess(self.c.transform().m11(), 0)
        got, got_dims = red()
        self.assertLess(abs(got - count), count * 0.15, "反転で番号の丸の大きさが変わった")
        for a, b in zip(got_dims, dims):
            self.assertLessEqual(abs(a - b), 3)
        self.assertEqual((hover(circle), hover(far)), (1, 0))   # 見えている丸だけが当たる
        self.c.flip_view(False)
        for angle in (45, 90):
            self.c.set_angle(angle)
            got, got_dims = red()
            self.assertLess(abs(got - count), count * 0.15, f"{angle} 度で番号の丸の大きさが変わった")
            if angle == 90:
                for a, b in zip(got_dims, dims):
                    self.assertLessEqual(abs(a - b), 3)
            self.assertEqual((hover(circle), hover(far)), (1, 0))

    def test_redpen_note_has_mic(self):
        pen = self.c.redpen
        pen.begin(QPointF(10, 10))
        pen.add(QPointF(40, 40))
        pen.end()
        self.w.edit_note(1)
        self.assertTrue(self.w.note_box.isVisible())
        self.assertTrue(self.w.note_mic.isVisible())
        self.assertTrue(self.w.note_mic.toolTip())

        class Fake:
            def start(self):
                pass

            def stop(self):
                return b""

            def transcribe(self, audio):
                return "笑顔に"
        mic = self.w.note_mic
        mic.kind, mic.listener = "whisper", Fake()
        mic.click()
        mic.click()
        for _ in range(50):
            self.qapp.processEvents()
            if self.w.note_edit.text():
                break
            QTest.qWait(20)
        self.assertEqual(self.w.note_edit.text(), "笑顔に")
        QTest.keyClick(self.w.note_edit, Qt.Key_Return)
        self.assertEqual(pen.texts[0], "笑顔に")
        self.assertFalse(self.w.note_box.isVisible())


if __name__ == "__main__":
    unittest.main()
