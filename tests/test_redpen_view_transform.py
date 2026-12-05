"""左右反転・回転で見ても、赤ペンの番号の丸が同じ大きさに出て、見えている丸の所だけが当たるかを、本物の窓で確かめる。
番号の丸の大きさを表示の変形の m11 だけで決めると、反転（m11 が負）と 90 度（m11 が 0）で下限に切り上げられ、
丸が 10 倍になって絵を覆い、離れた所にカーソルを置いても指示の札が出た"""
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

from PySide6.QtCore import QEvent, QPointF  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QGraphicsSceneHoverEvent  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402


class RedPenViewTransformTest(unittest.TestCase):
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

    def red(self):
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

    def hover(self, pos):
        e = QGraphicsSceneHoverEvent(QEvent.GraphicsSceneHoverMove)
        e.setPos(pos)
        self.c.redpen.hoverMoveEvent(e)
        return self.c.redpen.focus

    def test_number_circle_keeps_size_when_flipped_or_rotated(self):
        pen = self.c.redpen
        # 1 点だけの印にして、測る赤を番号の丸にほぼ限る（長い線は斜めにすると縁のぼけで数が変わる）
        pen.begin(QPointF(120, 120))
        pen.end()
        self.c.set_zoom(0.5)
        start = pen.marks[0][0]
        r = 13 / self.c.zoom()   # 番号の丸の半径（絵の画素）
        circle = start + QPointF(-r, -r)
        far = start + QPointF(-200, -200)   # 丸の中心から画面で 120 画素ほど離れた所
        count, dims = self.red()
        self.assertEqual((self.hover(circle), self.hover(far)), (1, 0))

        self.c.flip_view(True)
        self.assertLess(self.c.transform().m11(), 0)
        got, got_dims = self.red()
        self.assertLess(abs(got - count), count * 0.15, f"反転で番号の丸の大きさが変わった（{count} → {got} 画素）")
        for a, b in zip(got_dims, dims):
            self.assertLessEqual(abs(a - b), 3)
        self.assertEqual((self.hover(circle), self.hover(far)), (1, 0))   # 見えている丸だけが当たる
        self.c.flip_view(False)

        for angle in (45, 90):
            self.c.set_angle(angle)
            got, got_dims = self.red()
            self.assertLess(abs(got - count), count * 0.15,
                            f"{angle} 度で番号の丸の大きさが変わった（{count} → {got} 画素）")
            if angle == 90:   # 45 度は斜めの縁のぼけで外接矩形が少し変わるので、画素の数だけを見る
                for a, b in zip(got_dims, dims):
                    self.assertLessEqual(abs(a - b), 3)
            self.assertEqual((self.hover(circle), self.hover(far)), (1, 0))

    def test_hover_matches_right_click_and_double_click(self):
        """hover の当たりは、右クリックとダブルクリックが使う Canvas.zoom() と同じ大きさで測る"""
        pen = self.c.redpen
        pen.begin(QPointF(120, 120))
        pen.end()
        self.c.set_zoom(0.5)
        start = pen.marks[0][0]
        for flipped, angle in ((True, 0), (False, 90), (True, 180)):
            self.c.flip_view(flipped)
            self.c.set_angle(angle)
            for off in (QPointF(-26, -26), QPointF(-60, -60), QPointF(-200, -200), QPointF(40, 0)):
                pos = start + off
                self.assertEqual(self.hover(pos), pen.number_at(pos, self.c.zoom()),
                                 f"反転 {flipped}・{angle} 度で、{off.x()},{off.y()} の当たりが右クリックと違う")


if __name__ == "__main__":
    unittest.main()
