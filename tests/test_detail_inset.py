"""細かい所を描いている間の、枠・筆の大きさの円・拡大の小窓（atelier/paint/detail_inset.py）の試験。

確かめること:
- 細い筆で狭い所を描いている間は、枠と小窓が出る（Pro の道具の再生 ToolPlayer から届く）
- 太い筆・広い塗りの間は出ない（邪魔しない）。細かくなくなったら少し置いて消える
- 出している間も、レイヤーの画素・重ねた絵（保存する絵）・元に戻すの履歴・場面の項目が変わらない
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def make_canvas(w, h):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from atelier.paint.canvas import Canvas
    c = Canvas()
    c.resize(640, 640)
    c.new_canvas(w, h)
    c.add_layer()
    c.show()
    c.fit()
    return c


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def pixels(c):
    from atelier.app.window.image_convert import qimage_to_pil_rgba
    return np.asarray(qimage_to_pil_rgba(c.flatten())).copy()


class DetailInsetTest(unittest.TestCase):
    def detail(self, c):
        from atelier.paint.detail_inset import DetailInset
        c._detail = DetailInset(c, clock=Clock())
        return c._detail

    def test_fine_brush_in_small_area_shows_frame_ring_and_inset(self):
        c = make_canvas(1200, 1200)   # 全体表示で絵の 1 画素が画面の 0.5 画素ほど
        d = self.detail(c)
        for i in range(10):
            d.clock.t += 0.016
            c.show_detail(300 + i, 400, 1.5)
        self.assertTrue(d.visible())
        self.assertTrue(d.widget.isVisible())
        fx, fy, side = d.frame
        self.assertTrue(fx <= 309 <= fx + side and fy <= 400 <= fy + side, "枠が筆を囲んでいない")
        self.assertGreater(d.widget.width() / (side * c.zoom()), 1.5, "小窓が拡大になっていない")
        c.hide_detail()
        self.assertFalse(d.visible())
        self.assertFalse(d.widget.isVisible())

    def test_thick_brush_and_wide_fill_do_not_show(self):
        c = make_canvas(1200, 1200)
        d = self.detail(c)
        for i in range(30):   # 太い筆（画面で 20 画素より太い）
            d.clock.t += 0.016
            c.show_detail(100 + i * 30, 600, 60)
        self.assertFalse(d.visible())
        self.assertTrue(d.widget is None or not d.widget.isVisible())
        d.hide()
        for i in range(30):   # 中くらいの筆で広く塗る（画面で 6 画素より太く、動いた範囲が広い）
            d.clock.t += 0.016
            c.show_detail(100 + i * 30, 600, 10)
        self.assertFalse(d.visible())

    def test_thin_brush_long_sweep_does_not_show(self):
        c = make_canvas(1200, 1200)
        d = self.detail(c)
        for i in range(60):   # 細い筆でも、絵の端から端へ広く動く間（長い線・広い塗り）は出さない
            d.clock.t += 0.016
            c.show_detail(50 + i * 18, 600, 1.0)
        self.assertFalse(d.visible())

    def test_medium_brush_in_small_area_shows(self):
        c = make_canvas(1200, 1200)
        d = self.detail(c)
        for i in range(40):   # 画面で 10 画素ほどの筆で、狭い所（髪の先ほど）を往復する
            d.clock.t += 0.016
            c.show_detail(500 + (i % 8) * 4, 500, 10)
        self.assertTrue(d.visible())

    def test_hides_after_detail_ends(self):
        c = make_canvas(1200, 1200)
        d = self.detail(c)
        d.clock.t += 0.016
        c.show_detail(500, 500, 1.0)
        self.assertTrue(d.visible())
        d.clock.t += 0.1   # すぐ太い筆に替わっても、少しの間は消さない（点滅しない）
        c.show_detail(500, 500, 60)
        self.assertTrue(d.visible())
        d.clock.t += 1.0
        c.show_detail(500, 500, 60)
        self.assertFalse(d.visible())

    def test_overlay_does_not_change_saved_pixels_history_or_scene(self):
        from atelier.paint.canvas import LayerItem
        c = make_canvas(1200, 1200)
        p = c.layers[c.current].image
        from PySide6.QtGui import QColor, QPainter
        q = QPainter(p)
        q.fillRect(200, 200, 300, 300, QColor(200, 40, 40))
        q.end()
        before = pixels(c)
        layers = [np.asarray(_rgba(l.image)).copy() for l in c.layers]
        undo = len(c.undo_stack)
        items = len([it for it in c.scene().items() if not isinstance(it, LayerItem)])
        d = self.detail(c)
        for i in range(10):
            d.clock.t += 0.016
            c.show_detail(350 + i, 350, 1.5)
        c.viewport().grab()        # 画面の前景（枠と円）を描かせる
        d.widget.grab()            # 小窓を描かせる
        self.assertTrue(d.visible())
        self.assertTrue(np.array_equal(before, pixels(c)), "重ねた絵の画素が変わった")
        for a, l in zip(layers, c.layers):
            self.assertTrue(np.array_equal(a, np.asarray(_rgba(l.image))), "レイヤーの画素が変わった")
        self.assertEqual(undo, len(c.undo_stack))
        self.assertEqual(items, len([it for it in c.scene().items() if not isinstance(it, LayerItem)]),
                         "場面に項目を足した")

    def test_inset_shows_magnified_drawing(self):
        c = make_canvas(1200, 1200)
        p = c.layers[c.current].image
        from PySide6.QtGui import QColor, QPainter
        q = QPainter(p)
        q.fillRect(0, 0, 600, 1200, QColor(0, 0, 0))   # 左半分を黒
        q.end()
        d = self.detail(c)
        for _ in range(3):
            d.clock.t += 0.016
            c.show_detail(600, 600, 1.0)   # 黒と白の境目
        shot = d.widget.grab().toImage()
        w = shot.width()
        left = QColorAt(shot, w // 4, w // 2)
        right = QColorAt(shot, 3 * w // 4, w // 2)
        self.assertLess(left, 60, "小窓の左（黒の所）が黒く写っていない")
        self.assertGreater(right, 200, "小窓の右（白の所）が白く写っていない")

    def test_tool_player_fine_lines_show_then_hide(self):
        from atelier.paint.tool_player import ToolJob, ToolPlayer
        c = make_canvas(1200, 1200)
        im = Image.new("RGB", (1200, 1200), "white")
        dr = ImageDraw.Draw(im)
        for i in range(4):   # 目の縁ほどの短く細い線
            dr.line((500, 500 + i * 6, 540, 503 + i * 6), fill=(20, 20, 20), width=2)
        pl = ToolPlayer(c, threaded=False)
        pl.start(ToolJob(im, "line", "pen"))
        shown = 0
        for _ in range(4000):
            if not pl.active():
                break
            pl.step(0.016)
            shown += int(getattr(c, "_detail", None) is not None and c._detail.visible())
        self.assertFalse(pl.active())
        self.assertGreater(shown, 0, "細い線を描いている間に枠と小窓が出なかった")
        self.assertFalse(c._detail.visible(), "描き終えたのに枠が残った")

    def test_pro_long_pen_lines_keep_the_brush_ring(self):
        """Pro の線画の長いペンの線でも、筆が紙に付いている間はずっと筆の大きさの円（外縁）を出す。筆の印（穂先と柄、F103）は出さない。
        0.1.358 で筆の印を外したとき、円も細かい所だけになり、長い線・太い筆の間は何も出ず、どこを描いているか分からなかった（B-362）"""
        from atelier.paint.tool_player import ToolJob, ToolPlayer
        c = make_canvas(600, 600)
        im = Image.new("RGB", (600, 600), "white")
        dr = ImageDraw.Draw(im)
        for k in range(3):   # 絵の上から下までの長い線（細かくない所）
            dr.line((120 + k * 150, 60, 150 + k * 150, 540), fill=(20, 20, 20), width=3)
        pl = ToolPlayer(c, threaded=False)
        pl.start(ToolJob(im, "line", "pen"))
        drawing = ring = mark = 0
        for _ in range(40000):
            if not pl.active():
                break
            pl.step(0.016)
            st = pl.tip_state()
            if st is None or not st[5]:
                continue
            drawing += 1
            d = getattr(c, "_detail", None)
            ring += int(d is not None and d.ring_visible())
            tip = getattr(c, "_tool_tip", None)
            mark += int(tip is not None and tip.isVisible())
        self.assertFalse(pl.active())
        self.assertGreater(drawing, 50, "長い線を描いていない")
        self.assertEqual(ring, drawing, f"描いている {drawing} コマのうち {drawing - ring} コマで筆の円が出ていない")
        self.assertEqual(mark, 0, "Pro に筆の印（穂先と柄）を出した（F103）")
        self.assertFalse(c._detail.ring_visible(), "描き終えたのに円が残った")

    def test_ring_and_center_dot_use_the_stroke_color(self):
        """円の輪と筆の中央の点は、そのときのストロークの色で出す（F143）。外側に明暗の逆の縁を付ける。消しゴムは前と同じ見え方。
        Pro の塗り（肌色）を ToolPlayer で描き、描いているコマの画面を写して、筆の中央と円の上の画素の色を確かめる"""
        from PySide6.QtCore import QPointF
        from atelier.paint.detail_inset import edge_rgb
        from atelier.paint.tool_player import ToolJob, ToolPlayer
        skin = (246, 214, 190)
        c = make_canvas(600, 600)
        im = Image.new("RGB", (600, 600), "white")
        ImageDraw.Draw(im).rectangle((150, 150, 450, 450), fill=skin)
        pl = ToolPlayer(c, threaded=False)
        pl.start(ToolJob(im, "fill", "brush"))
        checked = 0
        for _ in range(40000):
            if not pl.active() or checked >= 3:
                break
            pl.step(0.016)
            st = pl.tip_state()
            if st is None or not st[5] or st[4] == "eraser":
                continue
            d = c._detail
            want = tuple(int(v) for v in st[3])
            self.assertEqual(d.color, want, "円に渡した色が今のストロークの色と違う")
            if d.tip[2] * d.scale() < 12:
                continue
            shot = c.viewport().grab().toImage()
            x, y, r = d.tip
            ctr = c.mapFromScene(QPointF(x, y))
            got = shot.pixelColor(ctr.x(), ctr.y())
            self.assertLessEqual(max(abs(got.red() - want[0]), abs(got.green() - want[1]), abs(got.blue() - want[2])), 12,
                                 f"筆の中央の点の色 {got.getRgb()[:3]} が今の色 {want} でない")
            on = c.mapFromScene(QPointF(x + r, y))
            ring = [shot.pixelColor(on.x() + k, on.y()) for k in (-1, 0, 1)]
            self.assertTrue(any(max(abs(q.red() - want[0]), abs(q.green() - want[1]), abs(q.blue() - want[2])) <= 24 for q in ring),
                            f"円の輪が今の色 {want} でない: {[q.getRgb()[:3] for q in ring]}")
            edge = edge_rgb(want)
            out = [shot.pixelColor(on.x() + k, on.y()) for k in range(1, 5)]
            self.assertTrue(any(abs(q.lightness() - (sum(edge) // 3)) < 70 for q in out), "円の外側に縁が無い")
            checked += 1
        self.assertGreater(checked, 0, "塗っているコマで色を確かめられなかった")
        self.assertEqual(edge_rgb((20, 20, 20)), (245, 245, 245), "暗い色の縁が明るくない")
        self.assertEqual(edge_rgb((246, 214, 190)), (25, 25, 25), "明るい色の縁が暗くない")
        c.show_detail(300, 300, 30, True, color=None)   # 消しゴム
        self.assertIsNone(c._detail.color, "消しゴムなのに色を出した")


def _rgba(img):
    from atelier.app.window.image_convert import qimage_to_pil_rgba
    return qimage_to_pil_rgba(img)


def QColorAt(img, x, y):
    from PySide6.QtGui import QColor
    return QColor(img.pixel(x, y)).lightness()


if __name__ == "__main__":
    unittest.main()
