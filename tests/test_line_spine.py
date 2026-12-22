"""なぞる線の太さの表（line_spine.DRAWN・DRAWN_CRISP）が、今の筆の描く太さと合っているか。

手本の線をなぞる穂先の直径は、この表から決める。筆（brush）や、点を重ねる描き方（canvas）が変わると、表だけが古いまま残り、
直した線がどれも太るか細る。本物のキャンバスで線を引き、濃さの合計 ÷ 長さを描かれた太さとして比べる。"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

OFF_MOST = 0.12   # 表と描かれた太さの差の上限（画素。線の縁の濃さで 1 割ほど）


class BrushWidthTableTest(unittest.TestCase):
    def check(self, tool, table):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint.brush import PRESETS
        from atelier.paint.tool_ops import BRUSH_OF
        from tests.test_pro_draw_with_tools import make_canvas
        brush = next(b for b in PRESETS if b.name == BRUSH_OF[tool])
        canvas = make_canvas(400, 300)
        slope = 0.37   # 斜めの線で、画素との位置のずれをならす
        for dia, drawn in table:
            size = max(dia, 1.0)
            pressure = (dia / size) ** (1.0 / brush.size_curve)
            canvas.new_canvas(400, 300)
            canvas.add_layer()
            i = len(canvas.layers) - 1
            canvas.tool_work_begin(i, record=False)
            xs = np.linspace(50.0, 350.0, 301)
            ys = 60.3 + slope * (xs - 50.0)
            canvas.tool_stroke_begin(xs[0] + 0.5, ys[0] + 0.5, BRUSH_OF[tool], (0, 0, 0), size, pressure, lead=10000.0)
            for x, y in zip(xs[1:], ys[1:]):
                canvas.tool_stroke_to(x + 0.5, y + 0.5, pressure)
            canvas.tool_stroke_end()
            canvas.tool_work_end()
            alpha = np.asarray(qimage_to_pil_rgba(canvas.layers[i].image))[..., 3] / 255.0
            got = float(alpha[:, 100:300].sum() / (200.0 * np.hypot(1.0, slope)))
            self.assertLessEqual(abs(got - drawn), OFF_MOST, f"{tool} の直径 {dia} の線は {got:.2f} 画素で描かれ、表の {drawn} と違う")

    def test_gpen(self):
        from atelier.paint.line_spine import DRAWN
        self.check("gpen", DRAWN)

    def test_pen(self):
        from atelier.paint.line_spine import DRAWN_CRISP
        self.check("pen", DRAWN_CRISP)


class FaintLineTest(unittest.TestCase):
    """薄い灰色の線は、薄いまま引く。前は絵の中のいちばん濃い線の色で全部を引き、薄い線が黒い線になった（B-484）"""

    def test_faint_line_beside_dark_lines_keeps_its_shade(self):
        from PIL import Image, ImageDraw
        from atelier.paint.line_spine import traced_ops
        img = Image.new("RGB", (832, 1216), (255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.line([(100, 200), (700, 260)], fill=(20, 20, 20), width=4)
        draw.line([(100, 300), (700, 420)], fill=(20, 20, 20), width=1)   # 細くても濃い線は濃いまま
        draw.line([(100, 500), (700, 620)], fill=(165, 165, 165), width=2)
        ops = traced_ops(img, "pen", wide=3.0)
        for y0, y1, want in ((190, 270, 20), (290, 430, 20), (490, 630, 165)):
            mine = [o for o in ops if y0 <= float(o.points[:, 1].mean()) <= y1]
            self.assertTrue(mine, f"縦 {y0}〜{y1} の線を引いていない")
            long = sum(o.length for o in mine)
            self.assertGreater(long, 560, f"縦 {y0}〜{y1} の線が短い")
            for o in mine:
                self.assertLessEqual(abs(o.color[0] - want), 15, f"明るさ {want} の線を、明るさ {o.color[0]} で引いた")


if __name__ == "__main__":
    unittest.main()
