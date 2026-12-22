"""筆圧が全部の道具で効くことと、AI が描くストロークに人の手と同じ形の筆圧（入りで上がり、途中で強弱があり、抜きで下がる）が
載ることを見る試験。

前は細いペンとペンが筆圧で太さを変えず（細いペンの線画に入り抜きが出なかった）、消しゴムは筆圧で消す強さが変わらず、
AI の塗りと目安の線は筆圧が一定（1.0・0.9）で、AI の線の筆圧は左右対称の山で途中の強弱が無かった（2026-12-20）。
道具は人の手と同じ Canvas の道具の経路（tool_stroke_begin → tool_stroke_to → tool_stroke_end）で引いて測る。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

SIZE = 24          # 筆圧 1 での太さ（画素）
ROW = 40           # 線を引く行


def _line(brush: str, pressure: float, erase_over_ink: bool = False):
    """横線を一定の筆圧で引き、真ん中の列の (太さ, 濃さ) を返す。消しゴムは黒く塗った上を消し、(太さ, 消えた割合)"""
    from tests.test_pro_draw_with_tools import make_canvas
    from atelier.app.window.image_convert import qimage_to_pil_rgba
    c = make_canvas(220, 80)
    c.tool_work_begin()
    if erase_over_ink:
        c.tool_stroke_begin(10, ROW, "ペン", (0, 0, 0), 40, 1.0)
        for x in range(10, 211, 2):
            c.tool_stroke_to(x, ROW, 1.0)
        c.tool_stroke_end()
    c.tool_stroke_begin(20, ROW, brush, (0, 0, 0), SIZE, pressure)
    for x in range(22, 201, 2):
        c.tool_stroke_to(x, ROW, pressure)
    c.tool_stroke_end()
    c.tool_work_end()
    a = np.asarray(qimage_to_pil_rgba(c.layers[c.current].image))[..., 3].astype(float) / 255.0
    col = a[:, 100:121].mean(axis=1)
    if erase_over_ink:
        return float((col < 0.9).sum()), 1.0 - float(col[ROW])
    return float((col > 0.1).sum()), float(col.max())


class ToolPressureTest(unittest.TestCase):
    """道具ごとに、筆圧が低いときと高いときで太さか濃さが変わる（実物の画材の効き方）"""

    def test_gpen_and_maru_pen_change_width_a_lot(self):
        for name in ("Gペン", "細いペン"):
            lo, hi = _line(name, 0.2)[0], _line(name, 1.0)[0]
            self.assertLessEqual(lo / hi, 0.4, f"{name}: 筆圧 0.2 で {lo}、1.0 で {hi} 画素")

    def test_pen_changes_width_a_little(self):
        lo, hi = _line("ペン", 0.2)[0], _line("ペン", 1.0)[0]
        self.assertGreater(lo / hi, 0.55, f"ペンが筆圧で細くなりすぎた（{lo} / {hi}）")
        self.assertLess(lo / hi, 0.95, f"ペンが筆圧で太さを変えない（{lo} / {hi}）")

    def test_pen_has_entry_taper(self):
        from atelier.paint.brush import PRESETS
        pen = next(b for b in PRESETS if b.name == "ペン")
        self.assertGreater(pen.taper, 0.0, "ペンに入りが無い")

    def test_pencil_changes_darkness_and_width(self):
        (w0, d0), (w1, d1) = _line("鉛筆", 0.2), _line("鉛筆", 1.0)
        self.assertLess(w0, w1 * 0.6, f"鉛筆の太さ {w0} / {w1}")
        self.assertLess(d0, d1 - 0.2, f"鉛筆の濃さ {d0:.2f} / {d1:.2f}")

    def test_brushes_change_width_a_lot(self):
        for name in ("筆", "筆ペン", "水彩の筆"):
            lo, hi = _line(name, 0.2)[0], _line(name, 1.0)[0]
            self.assertLessEqual(lo / hi, 0.4, f"{name}: 筆圧 0.2 で {lo}、1.0 で {hi} 画素")

    def test_eraser_strength_follows_pressure(self):
        for name in ("消しゴム", "練り消し"):
            weak = _line(name, 0.2, erase_over_ink=True)[1]
            strong = _line(name, 1.0, erase_over_ink=True)[1]
            self.assertLess(weak, strong - 0.2, f"{name}: 消えた割合 {weak:.2f} / {strong:.2f}")
        self.assertGreater(_line("消しゴム", 1.0, erase_over_ink=True)[1], 0.98, "強く押した消しゴムが消しきらない")


def _peak_shape(pr):
    pr = np.asarray(pr, float)
    top = int(np.argmax(pr))
    return pr, top


class AiStrokePressureTest(unittest.TestCase):
    """AI が描くストロークは、入りで上がり、途中で強弱があり、抜きで下がる"""

    def _check(self, pr, label, swell=True):
        pr, top = _peak_shape(pr)
        self.assertLess(pr[0], pr.max() - 0.05, f"{label}: 入りが無い")
        self.assertLess(pr[-1], pr.max() - 0.05, f"{label}: 抜きが無い")
        n = len(pr)
        # 入りと抜きの長さは、端から端と一番強い所の真ん中の筆圧に届くまでの点の数で比べる（点は道のりに沿って並ぶ）
        rise = int(np.argmax(pr >= pr[0] + 0.5 * (pr.max() - pr[0])))
        fall = int(np.argmax(pr[::-1] >= pr[-1] + 0.5 * (pr.max() - pr[-1])))
        self.assertLess(rise, fall, f"{label}: 抜きが入りより短い（入り {rise} 点、抜き {fall} 点）")
        if swell:
            body = pr[2 * rise: n - 2 * fall]
            self.assertGreater(body.max() - body.min(), 0.03, f"{label}: 途中の強弱が無い（一定の管）")

    def test_shape_strokes(self):
        from atelier.ai import stroke_shapes as ss
        st = ss.stroke("pen", (0, 0, 0), 2.0, [(10, 10), (310, 40)], "輪郭", 400, 100, step=1.0, low=0.3, high=0.95)
        self._check([p[2] for p in st["points"]], "ストロークの形")

    def test_flat_strokes_keep_body_but_get_entry_and_exit(self):
        from atelier.ai import stroke_shapes as ss
        st = ss.stroke("color_pencil", (0, 0, 0), 2.0, [(0, 50), (399, 50)], "地面", 400, 100, flat=0.9)
        pr = np.asarray([p[2] for p in st["points"]])
        self.assertAlmostEqual(float(pr.max()), 0.9, places=3)
        self._check(pr, "目安の線", swell=False)
        mid = pr[len(pr) // 3: 2 * len(pr) // 3]
        self.assertLess(float(mid.max() - mid.min()), 1e-6, "目安の線の途中で筆圧が変わった（縮めると段に見える）")

    def test_tool_ops_line(self):
        from atelier.paint import stroke_paths
        from atelier.paint.tool_ops import stroke_to_op
        path = np.stack([np.linspace(10, 300, 200), np.full(200, 40.0)], 1)
        st = stroke_paths.Stroke("line", 0, path)
        st.need = np.full(len(path), 3.0)
        op = stroke_to_op(st, "gpen", (0, 0, 0), "line", 320)
        self._check(op.pressures, "道具の線（G ペン）")

    def test_tool_ops_pressed_line_keeps_entry_exit_and_swell(self):
        """線の内側を押して埋める線（硬いペンの描き足し。B-463）も筆圧を一定にしない。押して運ぶが、入りと抜きと途中の強弱を持つ"""
        from atelier.paint import stroke_paths
        from atelier.paint.stroke_pressure import FILL_LOW
        from atelier.paint.tool_ops import stroke_to_op
        path = np.stack([np.linspace(10, 300, 200), np.full(200, 40.0)], 1)
        st = stroke_paths.Stroke("line", 0, path)
        st.need = np.full(len(path), 3.0)
        op = stroke_to_op(st, "gpen", (0, 0, 0), "line", 320, press=True)
        self.assertGreaterEqual(float(op.pressures.min()), FILL_LOW - 1e-9, "押して運ぶ線の筆圧を弱めすぎた（線の内側に紙が残る）")
        self._check(op.pressures, "線の内側を埋める線（G ペン）")

    def test_tool_ops_eraser_presses_firmly(self):
        from atelier.paint import stroke_paths
        from atelier.paint.tool_ops import stroke_to_op
        path = np.stack([np.linspace(10, 300, 200), np.full(200, 40.0)], 1)
        st = stroke_paths.Stroke("erase", 0, path)
        st.need = np.full(len(path), 0.6)   # 受け持つ画素が近くても、消す強さは弱めない
        op = stroke_to_op(st, "eraser", (0, 0, 0), "erase", 320)
        from atelier.paint.brush import erase_strength
        self.assertGreater(erase_strength(float(op.pressures.min())), 0.95, "消しゴムの端で消し残す")
        self._check(op.pressures, "消しゴム", swell=False)

    def test_fill_strokes_have_entry_exit(self):
        from atelier.paint.stroke_pressure import FILL_LOW, fill
        pts = np.stack([np.linspace(0, 200, 100), np.full(100, 5.0)], 1)
        pr = fill(pts, 12.0)
        self.assertGreaterEqual(float(pr.min()), FILL_LOW - 1e-9, "塗りの筆圧を弱めすぎた（帯の端に塗り残す）")
        self._check(pr, "塗り")

    def test_window_and_sample_use_the_same_pen(self):
        """Pro の手本を描く筆と窓の道具が同じ筆（違うと筆圧での太さが食い違い、描き足しが切れ端を重ねた）"""
        from atelier.paint import stroke_render, tool_ops
        self.assertEqual(stroke_render.BRUSH_OF["pen"], tool_ops.BRUSH_OF["pen"])

    def test_pro_line_ops_keep_stroke_pressure(self):
        from atelier.ai import stroke_shapes as ss
        from atelier.paint import pro_layers as pro
        st = ss.stroke("pen", (0, 0, 0), 2.0, [(10, 10), (190, 40)], "輪郭", 200, 100, step=1.0, low=0.3, high=0.95)
        ops = pro.stroke_ops({"layer": "線画", "strokes": [st]}, (200, 100), (200, 100), "pen")
        self.assertTrue(np.allclose(ops[0].pressures, [p[2] for p in st["points"]]))
        self._check(ops[0].pressures, "Pro の線")


if __name__ == "__main__":
    unittest.main()
