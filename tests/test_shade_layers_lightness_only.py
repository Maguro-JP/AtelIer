"""影と明暗のレイヤーは明度だけを持ち、色を置かない（#449）。

利用者の設計: 色は塗り（着彩）のレイヤーへ、影と明暗は専用のレイヤーで明るさだけを変える。
前は、Plus の工程（exact_color）と Pro の確定の置き方（_pro_put → paint_layer）が、工程の絵の色を
そのまま影・明暗のレイヤーへ書き、影を隠しても色の変わりが消えなかった。
本物の窓（offscreen の Window）の _pro_put に、同じ明るさで色相だけが変わる所と、暗く・明るくなる所を持つ絵を渡して確かめる:
- 影・明暗のレイヤーの画素は黒か白の膜だけ（色を持たない）
- 同じ明るさで色相だけが変わった所は、影・明暗のレイヤーに何も置かない
- 影・明暗のレイヤーを隠すと、見え方は塗りだけの見え方に戻る（その効果だけが消える）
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
from PIL import Image  # noqa: E402

from atelier.paint import pro_layers as pro  # noqa: E402

W, H = 32, 24
BASE = (200, 120, 80)      # 塗りの固有色（橙）
SAME_LUMA = (100, 170, 85)  # BASE と同じ明るさで色相だけが違う色（0.299/0.587/0.114 で 139.36 と 139.38）
DARK_BLUE = (40, 60, 140)  # 暗くて青い（影の所に色が入るかを見る）
LIGHT_GREEN = (180, 250, 160)  # 明るくて緑（明暗の所に色が入るかを見る）


def stage(kind_color):
    im = Image.new("RGB", (W, H), BASE)
    a = np.asarray(im).copy()
    a[:, 0:10] = SAME_LUMA
    a[:, 10:20] = kind_color
    return Image.fromarray(a)


def luma(rgb):
    return float(np.dot(np.asarray(rgb, np.float32), [0.299, 0.587, 0.114]))


class LightLayerTest(unittest.TestCase):
    def test_film_keeps_hue_and_matches_lightness(self):
        below = Image.new("RGB", (W, H), BASE)
        film = np.asarray(pro.light_layer(stage(DARK_BLUE), below))
        on = film[..., 3] > 0
        self.assertTrue(on[:, 10:20].all(), "暗い所に膜が無い")
        self.assertFalse(on[:, 0:10].any(), "同じ明るさの色相の違いに膜を置いた")
        self.assertTrue({tuple(c) for c in film[on][:, :3]} <= {(0, 0, 0), (255, 255, 255)})
        a = film[0, 12, 3] / 255.0
        shown = np.asarray(BASE, np.float32) * (1 - a)
        self.assertLess(abs(luma(shown) - luma(DARK_BLUE)), 1.5)


class ShadeLayersWindowTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.tour_first = lambda *a, **k: False
        self.w.canvas.new_canvas(W, H)
        self.addCleanup(self._close)

    def _close(self):
        self.w.thread = None
        self.w.dirty = False
        self.w.close()

    def flat(self):
        from atelier.app.window.image_convert import qimage_to_pil
        return np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB"), np.int16)

    def layer(self, name):
        return next(l for l in self.w.canvas.layers if l.name == name)

    def check(self, kind, color, exact):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        w = self.w
        w._pro_put(Image.new("RGB", (W, H), BASE), "塗り", exact_color=True)
        painted = self.flat()
        w._pro_put(stage(color), kind, exact_color=exact)
        rgba = np.asarray(qimage_to_pil_rgba(self.layer(kind).image))
        on = rgba[..., 3] > 0
        self.assertTrue(on[:, 10:20].any(), f"{kind}: 効果が置かれていない（試せていない）")
        colors = {tuple(c) for c in rgba[on][:, :3]}
        self.assertTrue(colors <= {(0, 0, 0), (255, 255, 255)}, f"{kind} のレイヤーに色を置いた: {sorted(colors)[:4]}")
        self.assertFalse(on[:, 0:10].any(), f"{kind}: 同じ明るさで色相だけ違う所に画素を置いた")
        shown = self.flat()
        self.assertLess(abs(luma(shown[5, 15]) - luma(color)), 3.0, f"{kind}: 明るさが工程の絵に合わない")
        self.layer(kind).visible = False
        w.canvas.rebuild()
        self.assertLessEqual(int(np.abs(self.flat() - painted).max()), 1, f"{kind} を隠しても効果が残った")

    def test_plus_shadow_is_lightness_only(self):
        self.check("影", DARK_BLUE, exact=True)

    def test_plus_tone_is_lightness_only(self):
        self.check("明暗", LIGHT_GREEN, exact=True)

    def test_pro_shadow_is_lightness_only(self):
        self.check("影", DARK_BLUE, exact=False)


if __name__ == "__main__":
    unittest.main()
