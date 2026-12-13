"""Pro の色の工程の塗り方と、清書の線の扱いを、本物の窓の工程の立て方（_tool_prepare）と Canvas・ToolPlayer で数える試験。

- 色の工程は Plus の塗りと同じ仕組み（plus_reveal.ColorReplay）で、工程のレイヤーの手本の画素を筆の形で置く。前は本物の
  柔らかい筆で塗って縁を細い筆で何千回も合わせ（ナメクジの跡のような動き）、32 画素のかけらの画素合わせで四角く埋めた
- 線は下絵として扱い、色で消えてよい（既定）。線を強調する画風の頼み（工程の印の keep_ink）のときだけ、色の工程は清書の
  線の芯を塗らない。前は画風によらず色のレイヤーが清書の線を覆い、塗りの手本に線が無いと線が全部消えた
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from tests import test_pro_draw_with_tools as T  # noqa: E402

BOX = ([20, 15, 108, 100], [35, 100, 93, 180])


def _lines(size):
    """清書の線（黒、太さ 3）を透明の上に置いた絵"""
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    g = ImageDraw.Draw(im)
    g.ellipse(BOX[0], outline=(0, 0, 0, 255), width=3)
    g.rectangle(BOX[1], outline=(0, 0, 0, 255), width=3)
    return im


def _flat(size):
    """線の無い固有色の手本（模型の塗りの絵が線を描かなかった形）"""
    im = Image.new("RGB", size, "white")
    g = ImageDraw.Draw(im)
    g.ellipse(BOX[0], fill=(240, 200, 170))
    g.rectangle(BOX[1], fill=(80, 90, 200))
    return im


class ProColorPhaseTest(unittest.TestCase):
    setUp = T.ProWindowDrawsWithToolsTest.setUp
    _close = T.ProWindowDrawsWithToolsTest._close

    def _paint(self, keep_lines):
        from atelier.app.window.image_convert import qimage_from_pil, qimage_to_pil
        from atelier.paint.tool_player import ToolPlayer
        w = self.w
        w._pro_keep_lines = keep_lines
        size = w.canvas.size_px()
        line = _lines(size)
        w._tool_prepare(line.convert("RGB"), "清書", "gpen")
        w._run_layers()["清書"].image = qimage_from_pil(line)   # 清書は描き終えた形で置く（試験が見るのは塗りの工程）
        w.canvas.rebuild()
        index, job = w._tool_prepare(_flat(size), "塗り", "brush")
        p = ToolPlayer(w.canvas, threaded=False)
        p.rate = 50.0
        p.start(job, index)
        while p.active():
            p.step(0.05)
        self.assertIsNone(p.error)
        core = np.asarray(line)[..., 3] >= 128
        out = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB")).astype(int)
        return p, core, out

    def test_strong_line_style_keeps_the_clean_lines(self):
        p, core, out = self._paint(True)
        kept = float((out[core].max(axis=1) < 90).mean())
        self.assertGreaterEqual(kept, 0.99, f"清書の線の芯のうち塗りのあとも見える割合 {kept:.3f}")
        flat = np.asarray(_flat(out.shape[1::-1])).astype(int)
        paint = ~core & (flat.min(axis=2) < 250)
        self.assertEqual(0, int((np.abs(out - flat).max(axis=2) > 0)[paint].sum()), "線の外の塗る所が手本と違う")

    def test_default_style_follows_the_painting(self):
        """線を強調しない画風では、色の工程の見え方が手本と画素ごとに同じ（線は色で消えてよい）"""
        p, core, out = self._paint(False)
        flat = np.asarray(_flat(out.shape[1::-1])).astype(int)
        self.assertEqual(0, int((np.abs(out - flat).max(axis=2) > 0).sum()))

    def test_color_phase_paints_with_plus_like_strokes(self):
        """Plus の塗りと同じく、色ごと・形ごとの少ない筆で塗る（前は 4,000 本ほど、1 画素以下の筆が 3,000 本ほど）"""
        p, core, out = self._paint(False)
        self.assertGreater(p.strokes_done, 0)
        self.assertLessEqual(p.strokes_done, 200, p.strokes_done)
        self.assertEqual(1.0, p.scores[-1]["close"], p.scores)


if __name__ == "__main__":
    unittest.main()
