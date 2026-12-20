"""人が描く道具の設定（筆圧の曲線・手ぶれ補正・抜き）と、レイヤーの色の置き換え・選択範囲と表示の元に戻す・余白を足す の試験。
入力は Qt の入力の知らせ（QTabletEvent・QMouseEvent）で流す（atelier/bench/paint_quality_bench.py の tablet_live・mouse_live）。
数字の前と後は docs/knowledge/paint-quality.md"""
import math
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def bench():
    from atelier.bench import paint_quality_bench as b
    b.app()
    return b


class InputTest(unittest.TestCase):
    def test_mouse_after_tablet_draws_full_line(self):
        """ペンタブレットのあとのマウスの線が、離したときの筆圧（0.05）で細く薄くならない（前は太さ 0.3 画素・濃さ 1 割）"""
        b = bench()
        r = b.measure_taper()
        self.assertAlmostEqual(r["mouse_after_tablet_筆"]["width_px"], r["mouse_only_筆"]["width_px"], delta=0.2)
        self.assertGreater(r["mouse_after_tablet_筆"]["centre_alpha_pct"], 95)

    def test_mouse_gpen_has_exit_taper(self):
        """マウスの Gペンの線の終わりが細く抜ける（前は終わりが太さ 100% のまま切れた）。切ると前と同じ"""
        b = bench()
        pts = [(100.0 + 5.0 * i, 300.0) for i in range(81)]
        out = {}
        for on in (True, False):
            c = b.canvas()
            c.mouse_taper = on
            b.mouse_live(c, pts, brush="Gペン", size=12)
            out[on] = b._taper_lengths(b.width_along_x(b.alpha_of(c.layers[1].image), 0, 800), 100, 501)
        self.assertLess(out[True]["end_width_pct"], 20)
        self.assertGreaterEqual(out[True]["exit_px"], 8)
        self.assertGreater(out[False]["end_width_pct"], 90)
        self.assertEqual(out[True]["entry_px"], out[False]["entry_px"])   # 入りは変えない

    def test_pressure_curve_changes_width(self):
        b = bench()
        r = b.measure_pressure_curve()
        self.assertGreater(r["curve_0.5"]["0.25"], r["default"]["0.25"] + 10)   # 柔らかいと軽い力で太い
        self.assertLess(r["curve_2.0"]["0.5"], r["default"]["0.5"] - 10)        # 硬いと強く押すまで細い

    def test_pressure_jitter_is_smoothed(self):
        """揺れのある筆圧で引いた線の太さのむらを抑える（前は 6.5%）"""
        self.assertLess(bench().measure_pressure_jitter()["width_cv_pct"], 5.5)

    def test_stabilizer_does_not_depend_on_input_rate(self):
        """手ぶれ補正の効きが入力の点の間隔で変わらない（前は強さ 50 の円の縮みが 2 画素おきで 1.7、8 画素おきで 21 画素）"""
        r = bench().measure_stabilizer()
        for k in ("strength_20", "strength_50"):
            self.assertAlmostEqual(r[k]["ring_shrink_gap2_px"], r[k]["ring_shrink_gap8_px"], delta=0.5)
        self.assertLess(r["strength_20"]["wobble_rms_px"], 0.5 * r["strength_0"]["wobble_rms_px"])
        self.assertLess(r["strength_50"]["ring_shrink_gap8_px"], 8)


class LayerEditTest(unittest.TestCase):
    """Issue #558 の合格条件"""

    def _figure(self):
        """背景・下塗り（服の基本色と顔の肌）・影（乗算）・線を、別々のレイヤーに描いた絵"""
        from PySide6.QtCore import QPointF, QRectF
        from PySide6.QtGui import QColor, QPainter
        from atelier.paint.canvas import Layer, blank
        b = bench()
        c = b.canvas(200, 200, layers=0)
        w = h = 200
        base, shade, line = blank(w, h), blank(w, h), blank(w, h)
        p = QPainter(base)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(0, 0, 0, 0))
        p.setBrush(QColor("#3060c0"))   # 服の基本色
        p.drawEllipse(QRectF(40, 90, 120, 100))
        p.setBrush(QColor("#f5d0b5"))   # 顔の肌
        p.drawEllipse(QPointF(100, 55), 35, 35)
        p.end()
        p = QPainter(shade)
        p.setBrush(QColor(120, 110, 160, 160))
        p.setPen(QColor(0, 0, 0, 0))
        p.drawRect(QRectF(40, 150, 120, 40))
        p.end()
        p = QPainter(line)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor("#202020"))
        p.drawEllipse(QRectF(40, 90, 120, 100))
        p.drawEllipse(QPointF(100, 55), 35, 35)
        p.end()
        c._reset([c.layers[0], Layer("下塗り", base), Layer("影", shade), Layer("線", line)], 1)
        return c

    def test_recolor_base_keeps_line_shadow_face(self):
        import numpy as np
        from PySide6.QtGui import QColor
        from atelier.paint.canvas import _rgba
        c = self._figure()
        before = [_rgba(layer.image).copy() for layer in c.layers]
        n = c.recolor_layer(QColor("#3060c0"), QColor("#c03040"))
        self.assertGreater(n, 5000)
        after = [_rgba(layer.image) for layer in c.layers]
        for k in (0, 2, 3):   # 背景・影・線は 1 画素も変わらない
            self.assertTrue(np.array_equal(before[k], after[k]), c.layers[k].name)
        b, a = before[1], after[1]
        face = (b[..., :3] == (245, 208, 181)).all(axis=2)
        self.assertTrue(np.array_equal(b[face], a[face]))            # 顔の肌は同じ
        self.assertTrue(np.array_equal(b[..., 3], a[..., 3]))         # 縁の薄さ（透明度）も同じ
        cloth = (b[..., :3] == (48, 96, 192)).all(axis=2)
        solid = cloth & (b[..., 3] == 255)
        self.assertTrue((a[solid][:, :3] == (192, 48, 64)).all())     # 服は新しい色
        # 縁の薄い画素も新しい色（前掛けの透明度で持つので、薄い画素ほど色の値に丸めの差が出る）
        edge = cloth & (b[..., 3] >= 32) & (b[..., 3] < 255)
        self.assertGreater(int(edge.sum()), 50)
        diff = np.abs(a[edge][:, :3].astype(int) - (192, 48, 64)).max(axis=1)
        self.assertLessEqual(int(diff.max()), 8)
        c.undo()
        self.assertTrue(np.array_equal(_rgba(c.layers[1].image), before[1]))

    def test_selection_and_visibility_undo(self):
        from PySide6.QtCore import QRect
        c = self._figure()
        c.change_selection(QRect(10, 10, 50, 50))
        c.change_selection(QRect(60, 60, 80, 80))
        c.set_visible(3, False, record=True)
        self.assertFalse(c.layers[3].visible)
        c.undo()
        self.assertTrue(c.layers[3].visible)
        c.undo()
        self.assertEqual(c.selection, QRect(10, 10, 50, 50))
        c.undo()
        self.assertIsNone(c.selection)
        c.redo()
        c.redo()
        self.assertEqual(c.selection, QRect(60, 60, 80, 80))
        c.change_selection(QRect(60, 60, 80, 80))   # 同じ選択は積まない
        self.assertEqual(c.undo_names[-1], "選択範囲")
        n = len(c.undo_stack)
        c.change_selection(QRect(60, 60, 80, 80))
        self.assertEqual(len(c.undo_stack), n)

    def test_margin_keeps_every_original_pixel(self):
        import numpy as np
        from atelier.paint.canvas import _rgba
        c = self._figure()
        before = [_rgba(layer.image).copy() for layer in c.layers]
        self.assertTrue(c.add_margin(13, 7, 21, 5))
        self.assertEqual(c.size_px(), (234, 212))
        for k, layer in enumerate(c.layers):
            got = _rgba(layer.image)[7:207, 13:213]
            self.assertTrue(np.array_equal(got, before[k]), layer.name)
        paper = _rgba(c.layers[0].image)
        self.assertTrue((paper[0, 0] == (255, 255, 255, 255)).all())   # 白い紙の続きで埋める
        self.assertEqual(int(_rgba(c.layers[3].image)[:7].max()), 0)    # 上のレイヤーの余白は透明
        c.undo()
        self.assertEqual(c.size_px(), (200, 200))
        self.assertTrue(np.array_equal(_rgba(c.layers[1].image), before[1]))


if __name__ == "__main__":
    unittest.main()
