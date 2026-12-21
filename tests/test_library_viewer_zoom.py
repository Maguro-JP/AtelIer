"""ライブラリーの見る窓は、一般の画像ビューアーと同じ操作で拡大・縮小・移動できる。

前は Ctrl を押したときしかホイールが効かず、倍率の中心が左上に飛び、ドラッグで動かせず、
拡大のたびに倍率ぶんの大きな絵を作り直していた（4096 角の 8 倍で 3 万画素角）。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QMouseEvent, QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.panels.image_viewer import ImageViewer  # noqa: E402


def app():
    return QApplication.instance() or QApplication([])


def coded(w: int, h: int) -> QImage:
    """画素の色が座標を表す絵（どの画素がカーソルの下にあるかを色で読む）"""
    img = QImage(w, h, QImage.Format_RGB32)
    for y in range(h):
        for x in range(w):
            img.setPixel(x, y, 0xFF000000 | (x << 16) | (y << 8) | 77)
    return img


def wheel(widget, pos: QPointF, delta: int = 120):
    g = widget.mapToGlobal(pos.toPoint())
    e = QWheelEvent(pos, QPointF(g), QPoint(0, 0), QPoint(0, delta), Qt.NoButton, Qt.NoModifier,
                    Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, e)


def mouse(widget, kind, pos: QPointF, button=Qt.LeftButton, buttons=None):
    g = QPointF(widget.mapToGlobal(pos.toPoint()))
    buttons = button if buttons is None else buttons
    QApplication.sendEvent(widget, QMouseEvent(kind, pos, g, button, buttons, Qt.NoModifier))


class ViewerZoom(unittest.TestCase):
    def setUp(self):
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        d = Path(self.tmp.name)
        self.a, self.b, self.c = (str(d / n) for n in ("a.png", "b.png", "c.png"))
        coded(200, 150).save(self.a)
        QImage(30, 20, QImage.Format_RGB32).save(self.b)
        QImage(40, 10, QImage.Format_RGB32).save(self.c)
        self.v = ImageViewer()
        self.v.resize(640, 560)
        self.v.show_paths([self.a, self.b, self.c], 0, None)
        QTest.qWaitForWindowExposed(self.v)
        self.qapp.processEvents()
        self.cv = self.v.canvas

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        self.qapp.processEvents()
        self.tmp.cleanup()

    def pixel_under(self, pos: QPointF):
        """面を実際に描いた絵から、pos の画素の色を読む（色が絵の座標を表す）"""
        shot = self.cv.grab().toImage()
        dpr = shot.devicePixelRatio()
        c = shot.pixelColor(int(pos.x() * dpr), int(pos.y() * dpr))
        return c.red(), c.green()

    def assertNear(self, got, want, msg):
        """描いた画素は、端数の倍率では Qt の補間しない描き方の丸めで、画素の境目の近くが隣の画素になる
        （0.2 画素未満）。カーソルの下の絵の座標は to_image で厳密に見て、描いた画素は隣までを許す"""
        self.assertLessEqual(max(abs(got[0] - want[0]), abs(got[1] - want[1])), 1, f"{msg}: {got} != {want}")

    def test_wheel_zooms_at_cursor_without_ctrl(self):
        self.assertTrue(self.v.fit)
        self.assertEqual(self.v.zoom, 1.0)   # 小さな絵は窓に合わせても 100% より大きくしない
        cursor = QPointF(self.cv.origin.x() + 63.5, self.cv.origin.y() + 41.5)
        before = self.pixel_under(cursor)
        self.assertEqual(before, (63, 41))
        for _ in range(5):
            wheel(self.cv, cursor, 120)
        self.assertGreater(self.v.zoom, 2.4, "Ctrl を押さないホイールで拡大しない")
        self.assertFalse(self.v.fit)
        self.assertNear(self.pixel_under(cursor), before, "拡大でカーソルの下の画素がずれた")
        ip = self.cv.to_image(cursor)
        self.assertAlmostEqual(ip.x(), 63.5, places=6)
        self.assertAlmostEqual(ip.y(), 41.5, places=6)
        self.assertEqual(self.v.zoom_label.text(), f"{round(self.v.zoom * 100)}%")
        for _ in range(3):
            wheel(self.cv, cursor, -120)
        self.assertNear(self.pixel_under(cursor), before, "縮小でカーソルの下の画素がずれた")
        self.assertAlmostEqual(self.cv.to_image(cursor).y(), 41.5, places=6)
        # タッチパッドの細かい量でも少しずつ効く
        z = self.v.zoom
        wheel(self.cv, cursor, 15)
        self.assertGreater(self.v.zoom, z)
        self.assertLess(self.v.zoom, z * 1.2)

    def test_drag_pans_with_left_middle_and_space(self):
        self.v.actual()
        for _ in range(4):
            self.v.zoom_in()
        self.assertGreater(self.v.zoom, 2.9)
        start = QPointF(self.cv.origin)
        p = QPointF(300, 250)
        for button in (Qt.LeftButton, Qt.MiddleButton):
            o = QPointF(self.cv.origin)
            mouse(self.cv, QEvent.MouseButtonPress, p, button)
            mouse(self.cv, QEvent.MouseMove, p + QPointF(-40, -25), Qt.NoButton, button)
            mouse(self.cv, QEvent.MouseButtonRelease, p + QPointF(-40, -25), button, Qt.NoButton)
            self.assertAlmostEqual(self.cv.origin.x() - o.x(), -40, msg=f"{button} のドラッグで動かない")
            self.assertAlmostEqual(self.cv.origin.y() - o.y(), -25)
        # スペースを押しながらのドラッグ
        QTest.keyPress(self.cv, Qt.Key_Space)
        self.assertTrue(self.cv.space)
        o = QPointF(self.cv.origin)
        mouse(self.cv, QEvent.MouseButtonPress, p)
        mouse(self.cv, QEvent.MouseMove, p + QPointF(30, 10), Qt.NoButton, Qt.LeftButton)
        mouse(self.cv, QEvent.MouseButtonRelease, p + QPointF(30, 10), Qt.LeftButton, Qt.NoButton)
        QTest.keyRelease(self.cv, Qt.Key_Space)
        self.assertAlmostEqual(self.cv.origin.x() - o.x(), 30)
        self.assertNotEqual(self.cv.origin, start)
        # 絵を窓の外へ見失わない
        mouse(self.cv, QEvent.MouseButtonPress, p)
        mouse(self.cv, QEvent.MouseMove, p + QPointF(5000, 5000), Qt.NoButton, Qt.LeftButton)
        mouse(self.cv, QEvent.MouseButtonRelease, p + QPointF(5000, 5000), Qt.LeftButton, Qt.NoButton)
        self.assertLessEqual(self.cv.origin.x(), self.cv.width() - 1)
        self.assertLessEqual(self.cv.origin.y(), self.cv.height() - 1)

    def test_double_click_and_keys_toggle_fit_and_actual(self):
        big = Path(self.tmp.name) / "big.png"
        coded(255, 255).scaled(1600, 1200).save(str(big))
        self.v.show_paths([str(big)], 0, None)
        self.qapp.processEvents()
        self.assertTrue(self.v.fit)
        fit = self.v.zoom
        self.assertLess(fit, 0.5)
        r = QPointF(self.cv.origin.x(), self.cv.origin.y())
        self.assertAlmostEqual(r.x() * 2 + 1600 * fit, self.cv.width(), delta=1, msg="合わせる表示が真ん中にない")
        at = QPointF(self.cv.width() / 2 + 37, self.cv.height() / 2 - 21)
        ip = self.cv.to_image(at)
        mouse(self.cv, QEvent.MouseButtonDblClick, at)
        self.assertEqual(self.v.zoom, 1.0, "ダブルクリックで 100% にならない")
        self.assertAlmostEqual(self.cv.to_image(at).x(), ip.x(), places=6)
        mouse(self.cv, QEvent.MouseButtonDblClick, at)
        self.assertTrue(self.v.fit, "もう一度のダブルクリックで窓に合わせる表示に戻らない")
        self.assertAlmostEqual(self.v.zoom, fit)
        # キー
        self.v.activateWindow()
        self.cv.setFocus()
        QTest.keyClick(self.cv, Qt.Key_1)
        self.assertEqual(self.v.zoom, 1.0, "1 キーで 100% にならない")
        QTest.keyClick(self.cv, Qt.Key_Plus)
        self.assertEqual(self.v.zoom, 1.5, "+ キーで拡大しない")
        QTest.keyClick(self.cv, Qt.Key_Minus)
        QTest.keyClick(self.cv, Qt.Key_Minus)
        self.assertEqual(self.v.zoom, 0.75, "- キーで縮小しない")
        QTest.keyClick(self.cv, Qt.Key_0)
        self.assertTrue(self.v.fit, "0 キーで窓に合わせない")
        # 窓の大きさを変えると、合わせる表示のまま付いてくる
        self.v.resize(400, 380)
        self.qapp.processEvents()
        self.assertTrue(self.v.fit)
        self.assertLess(self.v.zoom, fit)
        self.assertAlmostEqual(self.v.zoom, min(self.cv.width() / 1600, self.cv.height() / 1200), places=6)

    def test_arrow_keys_move_through_order_and_esc_closes(self):
        self.cv.setFocus()
        QTest.keyClick(self.cv, Qt.Key_Right)
        self.assertEqual(self.v.current(), self.b, "→ で次の絵へ移らない")
        self.assertEqual(self.v.image.size().width(), 30)
        self.assertTrue(self.v.fit, "次の絵が窓に合わせた表示で始まらない")
        QTest.keyClick(self.cv, Qt.Key_Right)
        self.assertEqual(self.v.current(), self.c)
        QTest.keyClick(self.cv, Qt.Key_Left)
        QTest.keyClick(self.cv, Qt.Key_Left)
        self.assertEqual(self.v.current(), self.a, "← で前の絵へ戻らない")
        QTest.keyClick(self.cv, Qt.Key_Escape)
        self.assertFalse(self.v.isVisible(), "Esc で閉じない")

    def test_native_pinch_zooms_at_point(self):
        from PySide6.QtGui import QNativeGestureEvent, QPointingDevice
        at = QPointF(self.cv.origin.x() + 120.5, self.cv.origin.y() + 70.5)
        z = self.v.zoom
        e = QNativeGestureEvent(Qt.ZoomNativeGesture, QPointingDevice.primaryPointingDevice(), 2, at, at,
                                QPointF(self.cv.mapToGlobal(at.toPoint())), 0.5, QPointF(0, 0))
        QApplication.sendEvent(self.cv, e)
        self.assertAlmostEqual(self.v.zoom, z * 1.5, places=6, msg="ピンチで拡大しない")
        self.assertAlmostEqual(self.cv.to_image(at).x(), 120.5, places=6)

    def test_large_image_zoom_does_not_build_huge_pixmaps(self):
        big = Path(self.tmp.name) / "4096.png"
        img = QImage(4096, 4096, QImage.Format_RGB32)
        img.fill(0xFF336699)
        img.save(str(big))
        self.v.show_paths([str(big)], 0, None)
        self.qapp.processEvents()
        at = QPointF(self.cv.width() / 2, self.cv.height() / 2)
        t = time.perf_counter()
        steps = 0
        for d in [120] * 25 + [-120] * 25:
            wheel(self.cv, at, d)
            self.cv.repaint()
            steps += 1
        per = (time.perf_counter() - t) / steps
        self.assertGreater(self.v.zoom, 0)
        largest = max(max(p.width(), p.height()) for p in self.cv.levels)
        self.assertLessEqual(largest, 4096, "倍率ぶんの大きな絵を作っている")
        self.assertLess(per, 0.1, f"4096 角の拡大・縮小 1 回に {per * 1000:.0f} ms かかる")
        print(f"\n4096 角: ホイール 1 回と描き直し {per * 1000:.1f} ms（{steps} 回の平均）、"
              f"縮小の絵 {len(self.cv.levels)} 枚")

    def test_magnified_pixels_are_not_blurred(self):
        img = QImage(4, 4, QImage.Format_RGB32)
        img.fill(0xFF000000)
        img.setPixel(1, 1, 0xFFFFFFFF)
        p = Path(self.tmp.name) / "dot.png"
        img.save(str(p))
        self.v.show_paths([str(p)], 0, None)
        self.qapp.processEvents()
        self.v.set_zoom(16.0)
        self.qapp.processEvents()
        shot = self.cv.grab().toImage()
        o = self.cv.origin
        colors = set()
        for y in range(int(o.y()) + 1, int(o.y() + 64) - 1):
            for x in range(int(o.x()) + 1, int(o.x() + 64) - 1):
                if 0 <= x < shot.width() and 0 <= y < shot.height():
                    colors.add(shot.pixelColor(x, y).red())
        self.assertLessEqual(colors, {0, 255}, "拡大した絵がぼけている（中間の色がある）")


if __name__ == "__main__":
    unittest.main()
