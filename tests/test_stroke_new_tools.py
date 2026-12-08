"""増やした道具（ペンキ・スプレー・マーカー・ドライブラシ）が、それぞれの質で描けること。

利用者の指示「ツールの種類も増やせ。筆圧やサイズは勿論、ペンキやスプレー、特殊なブラシや筆も」への対応。
工程の側が道具名（paint / spray / marker / dry_brush）を渡したら、stroke_render.brush_for が
対応する筆を返し、実際に描いた跡が次の質を持つことを、画素を測って確かめる。

- ペンキ（平筆）: 1 本のなぞりで、被覆が不透明で均一（芯の画素はほぼ真っ黒で、列ごとの太さがそろう）
- スプレー: 点が散布される（帯の中に中間の濃さの画素が多く、列ごとの濃さがばらつく）。
  重ねると濃くなる
- マーカー: 半透明（1 本では真っ黒にならない）。重ねると濃くなる。筆圧で濃さが変わる
- ドライブラシ（特殊な筆）: 低い筆圧ではかすれる（被覆率が下がる）。高い筆圧でも質感が残る
- どの道具も、筆圧とサイズに応答する（跡の太さか濃さが変わる）
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from atelier.paint import brush as br  # noqa: E402
from atelier.paint import stroke_render as sr  # noqa: E402

SIZE = (280, 120)
CY = 60          # ストロークの中心の行
XS = slice(40, 240)   # 測る列の範囲（入りと抜きの端を除く）


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def line(tool, pressures, width=24.0):
    """横一直線のストローク。点は 8 画素おき、筆圧は pressures の並び"""
    pts = [(20 + 8 * i, CY, p) for i, p in enumerate(pressures)]
    return {"tool": tool, "color": (0, 0, 0), "width": width, "points": pts, "what": "線"}


def const(tool, pressure, width=24.0):
    return line(tool, [pressure] * 30, width)


def gray(img):
    return np.asarray(img.convert("L"), dtype=int)


def band(g, half):
    """中心の帯（行）× 測る列の画素"""
    return g[CY - half:CY + half + 1, XS]


def coverage(g, half, thr=160):
    """帯の中で、濃さが thr 未満（= インクが乗った）画素の割合"""
    b = band(g, half)
    return float((b < thr).mean())


def ink_rows(g):
    """測る列の中で、インクのある行の数（跡の太さの目安）"""
    mid = g[:, XS]
    return int((mid < 160).any(axis=1).sum())


def edge_jitter(g):
    """列ごとに一番上のインクの行を取り、緩やかな弧の傾きを取り除いた残りのばらつき（標準偏差）。
    硬い筆の縁はなめらかな弧になるのでほぼ 0、点の散布では縁の位置が列ごとに飛ぶ"""
    tops = []
    for x in range(XS.start, XS.stop):
        rows = np.nonzero(g[:, x] < 160)[0]
        if len(rows):
            tops.append(float(rows.min()))
    t = np.array(tops)
    k = np.arange(len(t))
    trend = np.polyval(np.polyfit(k, t, 2), k)
    return float((t - trend).std())


class NewToolsResolve(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_tools_resolve_to_their_own_brushes(self):
        self.assertEqual(sr.brush_for("paint").name, "ペンキ")
        self.assertEqual(sr.brush_for("spray").name, "スプレー")
        self.assertEqual(sr.brush_for("marker").name, "マーカー")
        self.assertEqual(sr.brush_for("dry_brush").name, "ドライブラシ")
        names = [b.name for b in br.PRESETS]
        for want in ("ペンキ", "スプレー", "マーカー", "ドライブラシ"):
            self.assertIn(want, names)


class PaintBrush(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_paint_covers_opaque_and_even(self):
        g = gray(sr.render([const("paint", 0.85)], SIZE))
        core = band(g, 3)
        self.assertGreaterEqual(float((core < 160).mean()), 0.98,
                                "ペンキの芯はほぼ全面にインクが乗るはず")
        self.assertLessEqual(int(core.min()), 40, "ペンキの芯は不透明（ほぼ真っ黒）なはず")
        heights = (g < 160).sum(axis=0)[XS]
        self.assertLess(float(heights.std()) / float(heights.mean()), 0.15,
                        "ペンキの太さは列ごとにそろうはず")


class Spray(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_spray_scatters_dots_with_uneven_edge(self):
        g = gray(sr.render([const("spray", 0.85, width=40.0)], SIZE))
        cov = coverage(g, 17)
        self.assertGreater(cov, 0.1, "スプレーの帯にはインクが散らばっているはず")
        self.assertLess(cov, 0.95, "スプレーはベタ塗りではなく点の散布のはず")
        b = band(g, 17)
        mid_gray = float(((b > 40) & (b < 220)).mean())
        self.assertGreater(mid_gray, 0.2, "スプレーには中間の濃さの画素（点の縁）が多いはず")
        self.assertGreater(edge_jitter(g), 0.8,
                           "スプレーは縁の位置が列ごとにばらついて不均一なはず")

    def test_spray_edge_is_rougher_than_pen(self):
        spray = gray(sr.render([const("spray", 0.85, width=40.0)], SIZE))
        pen = gray(sr.render([const("pen", 0.85, width=40.0)], SIZE))
        self.assertGreater(edge_jitter(spray), edge_jitter(pen) + 0.8,
                           "スプレーの縁は、硬い筆のなめらかな縁より荒いはず")

    def test_spray_builds_up_when_layered(self):
        one = gray(sr.render([const("spray", 0.85, width=40.0)], SIZE))
        two = gray(sr.render([const("spray", 0.85, width=40.0),
                              const("spray", 0.85, width=40.0)], SIZE))
        self.assertLess(float(band(two, 17).mean()), float(band(one, 17).mean()) - 10,
                        "スプレーは重ねるほど濃くなるはず")


class Marker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_marker_is_translucent_and_builds_up(self):
        one = gray(sr.render([const("marker", 0.85)], SIZE))
        core1 = float(band(one, 6).mean())
        self.assertGreater(core1, 60, "マーカーの 1 本は半透明で、真っ黒にはならないはず")
        self.assertLess(core1, 200, "マーカーの 1 本でも跡は見えるはず")
        two = gray(sr.render([const("marker", 0.85), const("marker", 0.85)], SIZE))
        self.assertLess(float(band(two, 6).mean()), core1 - 25,
                        "マーカーは重ねると濃くなるはず")

    def test_marker_responds_to_pressure(self):
        low = gray(sr.render([const("marker", 0.3)], SIZE))
        high = gray(sr.render([const("marker", 0.95)], SIZE))
        self.assertLess(float(band(high, 6).mean()), float(band(low, 6).mean()) - 15,
                        "マーカーは筆圧が高いほど濃くなるはず")


class DryBrush(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_drybrush_breaks_up_at_low_pressure(self):
        low = gray(sr.render([const("dry_brush", 0.25)], SIZE))
        high = gray(sr.render([const("dry_brush", 1.0)], SIZE))
        cov_low, cov_high = coverage(low, 10), coverage(high, 10)
        self.assertLess(cov_low, cov_high * 0.5,
                        "ドライブラシは低い筆圧でかすれて被覆率が下がるはず")
        self.assertLess(cov_high, 0.9, "ドライブラシは高い筆圧でも質感（欠け）が残るはず")
        self.assertGreater(cov_high, 0.2, "ドライブラシでも高い筆圧では描けるはず")


class PressureAndSize(unittest.TestCase):
    """どの道具も筆圧とサイズに応答すること"""

    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_pressure_changes_the_mark(self):
        for tool in ("paint", "spray", "marker", "dry_brush"):
            with self.subTest(tool=tool):
                low = gray(sr.render([const(tool, 0.3)], SIZE))
                high = gray(sr.render([const(tool, 0.95)], SIZE))
                darker = float(band(low, 12).mean()) - float(band(high, 12).mean())
                taller = ink_rows(high) - ink_rows(low)
                self.assertTrue(darker > 8 or taller >= 2,
                                f"{tool} は筆圧で濃さか太さが変わるはず（濃さ差 {darker:.1f}、太さ差 {taller}）")

    def test_size_changes_the_mark(self):
        for tool in ("paint", "spray", "marker", "dry_brush"):
            with self.subTest(tool=tool):
                small = gray(sr.render([const(tool, 0.85, width=12.0)], SIZE))
                big = gray(sr.render([const(tool, 0.85, width=36.0)], SIZE))
                self.assertGreaterEqual(ink_rows(big) - ink_rows(small), 6,
                                        f"{tool} はサイズで跡の太さが変わるはず")


if __name__ == "__main__":
    unittest.main()
