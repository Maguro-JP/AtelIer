"""線を強調する画風（漫画・アニメ・イラスト・線画の頼み）で、塗りの上に「線の重ね」のレイヤーを置くこと（pro_layers.line_overlay）。

塗り・影・仕上げは、清書の線を埋めることがある。線を強調する画風では、清書の線を周りの塗りの色を暗くした色の線（色トレス）にして
一番上のレイヤーに置き、線が絵に残るようにする。線を強調しない画風（keep_ink が False）では置かない。
ここでは、線の形と濃さが清書の線のままであること、線の色が周りの塗りの色を暗くした色であること、線の無い所が透明であること、
本物の窓で、線を強調する回にだけ一番上にレイヤーが立ち、見えている絵で線が残ることを確かめる。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.paint import pro_layers as pro  # noqa: E402

W, H = 128, 192


def ink_picture():
    im = Image.new("RGB", (W, H), "white")
    ImageDraw.Draw(im).line((64, 20, 64, 170), fill="black", width=3)
    return im


def paint_picture():
    """左が赤、右が青の塗り。線（清書）を塗りが埋めた絵"""
    im = Image.new("RGB", (W, H), (200, 40, 40))
    ImageDraw.Draw(im).rectangle((64, 0, W, H), fill=(40, 60, 200))
    return im


class LineOverlayTest(unittest.TestCase):
    def test_overlay_keeps_the_line_and_takes_the_color_around(self):
        line = pro.line_layer(ink_picture())
        out = np.asarray(pro.line_overlay(line, paint_picture()), np.int16)
        a = np.asarray(line, np.int16)[..., 3]
        self.assertTrue((out[..., 3] == a).all())            # 線の形と濃さは清書の線のまま
        self.assertEqual(int(out[a == 0].max()), 0)          # 線の無い所は透明
        top = out[40, 63, :3]                                # 線の真ん中（左の赤と右の青の境）
        self.assertLess(int(top.max()), 200 * pro.TRACE_DARK + 10)   # 周りの色より暗い
        self.assertGreater(int(top[0]), 20)                  # 色が乗る（墨の黒ではない）
        self.assertGreater(int(top[2]), 20)

    def test_plain_overlay_keeps_the_ink_color(self):
        line = pro.line_layer(ink_picture())
        out = np.asarray(pro.line_overlay(line, paint_picture(), trace=False), np.int16)
        self.assertLess(int(out[40, 64, :3].max()), 30)


class LineOverlayWindowTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.tour_first = lambda *a, **k: False
        self.w.PRO_TOOL_DRAW = False
        self.w.canvas.new_canvas(W, H)

    def tearDown(self):
        self.w.close()

    def names(self):
        return [layer.name for layer in self.w.canvas.layers]

    def test_strong_line_style_puts_the_overlay_on_top(self):
        from atelier.app.window.image_convert import qimage_to_pil
        w = self.w
        w._pro_put(ink_picture(), "清書")
        w._pro_put(paint_picture(), "塗り", keep_ink=True, line_overlay=True)
        self.assertEqual(self.names()[-1], pro.OVERLAY)
        w._pro_put(paint_picture(), "影")
        self.assertEqual(self.names()[-1], pro.OVERLAY)       # 後から足した色のレイヤーより上
        self.assertEqual(self.names().count(pro.OVERLAY), 1)  # 増えない
        shown = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB"), np.int16)
        self.assertLess(int(shown[40, 64].max()), 120)        # 見えている絵で、線が塗りに埋もれずに残る

    def test_marks_without_the_style_get_no_overlay(self):
        """印に keep_ink の無い塗り（前の版の印）では置かない"""
        w = self.w
        w._pro_put(ink_picture(), "清書")
        w._pro_put(paint_picture(), "塗り")
        self.assertNotIn(pro.OVERLAY, self.names())

    def test_other_styles_get_no_overlay(self):
        w = self.w
        w._pro_put(ink_picture(), "清書")
        w._pro_put(paint_picture(), "塗り", keep_ink=False, line_overlay=False)
        w._pro_put(paint_picture(), "影")
        self.assertNotIn(pro.OVERLAY, self.names())


if __name__ == "__main__":
    unittest.main()
