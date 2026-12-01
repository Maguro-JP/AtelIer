"""描き味（線のなめらかさ、縁、筆圧、塗りつぶしの縁、入力の細かさ）の試験。数字は atelier/bench/paint_quality_bench.py で測る"""
import math
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class CurveMathTest(unittest.TestCase):
    """点の間を曲線でつなぐ計算（画面の部品なし）"""

    def test_sharp_corner_is_kept(self):
        from atelier.paint import drawing_assist as assist
        self.assertIsNone(assist.curve_tangent((0, 0), (50, 0), (50, 50)))        # 直角は角のまま
        self.assertIsNotNone(assist.curve_tangent((0, 0), (50, 0), (95, 20)))     # ゆるい曲がりは曲線にする
        self.assertIsNone(assist.curve_tangent((0, 0), (50, 0), (50, 0)))         # 重なった点

    def test_curve_passes_through_both_ends_and_bends(self):
        from atelier.paint import drawing_assist as assist
        r = 150.0
        pts = [(r * math.cos(t), r * math.sin(t)) for t in (0.0, 0.2, 0.4, 0.6)]
        ta, tb = assist.curve_tangent(*pts[0:3]), assist.curve_tangent(*pts[1:4])
        out, ks = assist.curve_points(pts[1], pts[2], ta, tb)
        self.assertEqual(out[-1], pts[2])
        self.assertEqual(ks[-1], 1.0)
        self.assertGreater(len(out), 5)
        # 真っすぐつなぐと弦の真ん中は円から 0.75 画素内側。曲線は円に沿う
        self.assertLess(max(abs(math.hypot(x, y) - r) for x, y in out), 0.1)

    def test_straight_input_stays_straight(self):
        from atelier.paint import drawing_assist as assist
        ta = assist.curve_tangent((0, 0), (30, 10), (60, 20))
        out, _ks = assist.curve_points((30, 10), (60, 20), ta, ta)
        self.assertLess(max(abs(y - x / 3) for x, y in out), 1e-9)

    def test_short_segment_is_not_split(self):
        from atelier.paint import drawing_assist as assist
        self.assertEqual(assist.curve_points((0, 0), (2, 1), (1, 0), (1, 0))[0], [(2, 1)])


class DabTest(unittest.TestCase):
    def setUp(self):
        app()

    def test_thin_dab_keeps_its_area_at_any_offset(self):
        """1 画素の点は、画素の中のどこに置いても同じ濃さの合計になる（前は中心の端数で 0〜8 割まで変わった）"""
        from PySide6.QtGui import QColor
        from atelier.bench.paint_quality_bench import alpha_of
        from atelier.paint.brush import Dabs
        dabs = Dabs()
        sums = []
        for x, y in ((10.0, 10.0), (10.25, 10.5), (10.75, 10.75), (10.5, 10.0)):
            img, _ox, _oy = dabs.tip(1.0, 0.95, QColor("black"), 0.0, x, y)
            sums.append(float(alpha_of(img).sum()))
        self.assertGreater(min(sums), 0.7)
        self.assertLess(max(sums) - min(sums), 0.05)

    def test_dab_is_placed_at_fraction_of_pixel(self):
        import numpy as np
        from PySide6.QtGui import QColor, QPainter
        from atelier.bench.paint_quality_bench import alpha_of
        from atelier.paint.brush import Dabs
        from atelier.paint.canvas import blank
        img = blank(24, 24)
        tip, ox, oy = Dabs().tip(6.0, 0.95, QColor("black"), 0.0, 10.25, 12.75)
        p = QPainter(img)
        p.drawImage(ox, oy, tip)
        p.end()
        a = alpha_of(img)
        yy, xx = np.mgrid[0:24, 0:24]
        self.assertAlmostEqual(float((a * (xx + 0.5)).sum() / a.sum()), 10.25, delta=0.03)
        self.assertAlmostEqual(float((a * (yy + 0.5)).sum() / a.sum()), 12.75, delta=0.03)

    def test_diameter_steps_are_finer_than_a_pixel(self):
        from atelier.paint.brush import quantize_diameter
        self.assertEqual(quantize_diameter(3.3), 3.25)
        self.assertLess(abs(quantize_diameter(201.3) - 201.3), 0.5)
        self.assertEqual(quantize_diameter(0.1), 0.5)   # 細すぎる点は作らない


class StrokeQualityTest(unittest.TestCase):
    """人の入力と同じ順（押す・動かす・離す）で描いた線を測る"""

    def setUp(self):
        app()

    def test_fast_stroke_is_a_curve_not_a_polygon(self):
        from atelier.bench.paint_quality_bench import measure_smoothness
        got = measure_smoothness()
        for name in ("arc", "s"):
            # 前は円弧で 1.04 画素、S 字で 2.0 画素、理想の曲線から外れた（点の間が真っすぐ）
            self.assertLess(got[name]["center_max_px"], 0.6, name)
            self.assertLess(got[name]["kink_deg"], got[name]["kink_floor_deg"] + 3.0, name)

    def test_slow_thin_line_has_no_staircase(self):
        from atelier.bench.paint_quality_bench import measure_edges
        got = measure_edges()
        for name in ("pen1", "pen2", "pen3", "pen6"):
            self.assertLess(got[name]["center_range_px"], 0.3, name)   # 前は 0.62〜0.89 画素の階段
        self.assertGreater(got["pen1"]["width_mean_px"], 0.8)          # 1 画素の線が薄れて消えない

    def test_pressure_changes_width_without_steps(self):
        from atelier.bench.paint_quality_bench import measure_pressure
        self.assertLess(measure_pressure()["width_step_max_px"], 0.5)   # 前は 1 画素ずつの段

    def test_eraser_edge_has_no_staircase(self):
        from atelier.bench.paint_quality_bench import measure_eraser
        got = measure_eraser()
        self.assertLess(got["center_rms_px"], 0.1)    # 前は 0.17
        self.assertEqual(got["left_in_core_pct"], 0.0)

    def test_line_reaches_release_point_and_pause_point(self):
        """曲線のために最後の区切りは次の点を待つ。離したとき・手を止めたときには、そこまで線が届く"""
        from PySide6.QtCore import QPointF
        from atelier.bench.paint_quality_bench import alpha_of, canvas
        c = canvas(300, 200)
        c.size = 6
        c._press(QPointF(20, 100), 1.0)
        for x in (60, 100, 140):
            c._brush_move(QPointF(x, 100))
        self.assertLess(alpha_of(c.buffer)[100, 135], 0.1)    # 最後の区切りはまだ待っている
        c._trail_flush()                                      # 手を止めた（時計が呼ぶ）
        self.assertGreater(alpha_of(c.buffer)[100, 135], 0.9)
        c._brush_move(QPointF(180, 100))
        c._end_brush(QPointF(180, 100))
        c.last = None
        a = alpha_of(c.layers[1].image)
        self.assertGreater(a[100, 178], 0.9)
        self.assertEqual(c._trail, [])
        self.assertFalse(c._trail_timer.isActive())

    def test_draw_stroke_keeps_corners_of_a_square(self):
        """AI の入口も曲線でつなぐが、直角は角のまま（四角が丸くふくらまない）"""
        from atelier.bench.paint_quality_bench import alpha_of, canvas
        c = canvas(200, 200)
        c.draw_stroke([(50, 50), (150, 50), (150, 150), (50, 150), (50, 50)], size=4)
        a = alpha_of(c.layers[1].image)
        self.assertGreater(a[50, 148], 0.9)
        self.assertGreater(a[148, 150], 0.9)
        self.assertEqual(float(a[:46].max()), 0.0)        # 辺の外へふくらまない
        self.assertEqual(float(a[:, 154:].max()), 0.0)
        self.assertEqual(float(a[60:140, 60:140].max()), 0.0)

    def test_tablet_position_keeps_fraction(self):
        """ペンタブレットの位置を画面の画素に丸めない"""
        from PySide6.QtCore import QPointF
        from atelier.bench.paint_quality_bench import canvas

        class Event:
            def position(self):
                return QPointF(40.4, 30.6)
        c = canvas(300, 200)
        c.resize(400, 300)
        c.auto_fit = False
        c.resetTransform()
        a = c._scene_pos(Event())
        b = c.mapToScene(40, 30)
        self.assertAlmostEqual(a.x() - b.x(), 0.4, places=6)
        self.assertAlmostEqual(a.y() - b.y(), 0.6, places=6)


class FillEdgeTest(unittest.TestCase):
    def setUp(self):
        app()

    def test_fill_reaches_under_antialiased_line(self):
        from atelier.bench.paint_quality_bench import measure_fill
        got = measure_fill()
        for name in ("same_layer", "layer_below", "opaque_layer"):
            self.assertEqual(got[name]["gap_pixels"], 0, name)       # 前はどれも 228 画素の白い輪
            self.assertLess(got[name]["white_area_px"], 2.0, name)

    def test_fill_does_not_cross_a_thin_line(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor
        from atelier.bench.paint_quality_bench import canvas, live, rgb_of
        c = canvas(120, 120)
        live(c, [(0.0, 60.3), (119.0, 62.1)], size=1)   # 薄い 1 画素の線で上下に分ける
        c.color = QColor("#ff0000")
        c.fill(QPointF(60, 20))
        rgb = rgb_of(c.flatten())
        self.assertEqual(tuple(rgb[20, 60]), (255.0, 0.0, 0.0))
        self.assertEqual(tuple(rgb[66, 60]), (255.0, 255.0, 255.0))   # 線の向こう側は白のまま
        self.assertEqual(tuple(rgb[110, 60]), (255.0, 255.0, 255.0))

    def test_fill_edge_stays_inside_selection(self):
        from PySide6.QtCore import QPointF, QRect
        from PySide6.QtGui import QColor
        from atelier.bench.paint_quality_bench import alpha_of, canvas, live
        c = canvas(120, 120)
        live(c, [(0.0, 60.3), (119.0, 62.1)], size=3)
        before = alpha_of(c.layers[1].image).copy()
        c.set_selection(QRect(10, 10, 50, 100))
        c.color = QColor("#ff0000")
        c.fill(QPointF(30, 20))
        after = alpha_of(c.layers[1].image)
        self.assertTrue((after[:, 60:] == before[:, 60:]).all())   # 選択の外は 1 画素も変えない
        self.assertGreater(after[20, 30], 0.99)

    def test_fill_can_be_undone(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor
        from atelier.bench.paint_quality_bench import alpha_of, canvas, live
        c = canvas(120, 120)
        live(c, [(0.0, 60.3), (119.0, 62.1)], size=3)
        before = alpha_of(c.layers[1].image).copy()
        c.color = QColor("#ff0000")
        c.fill(QPointF(30, 20))
        c.undo()
        self.assertTrue((alpha_of(c.layers[1].image) == before).all())


if __name__ == "__main__":
    unittest.main()
