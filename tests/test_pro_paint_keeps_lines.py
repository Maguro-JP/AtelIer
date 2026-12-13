"""Pro の色の工程の塗り方と、清書の線の扱いを、本物の窓の工程の立て方（_tool_prepare）と Canvas・ToolPlayer で数える試験。

- 色の工程は人の塗り方の運び（atelier/paint/human_paint.py）で、太い筆から細い筆へ重ねて塗る。前は Plus の塗りの運びで
  区画を縁から帯で埋め切ってから次へ移り、最後に 1 画素の筆で残りを拾った（プリンターのような動き）
- 線は下絵。清書の線のレイヤーは色のレイヤーより上に置き、色のレイヤーは線の下も面として塗る（線の形の穴を開けない）。
  色の筆は線をなぞらない（線を消しに行く動きを見せない）。線を強調する画風（工程の印の keep_ink）では清書を見せたまま、
  そうでない画風では塗りを描き終えたあとに清書を隠して下絵にする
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
        from atelier.app.window.image_convert import qimage_from_pil, qimage_to_pil, qimage_to_pil_rgba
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
        steps = []   # 筆が画素を置いたコマごとの (置いた区切り, 増えた画素)
        prev = np.asarray(qimage_to_pil_rgba(w.canvas.layers[index].image)).copy()
        while p.active():
            p.step(0.05)
            now = np.asarray(qimage_to_pil_rgba(w.canvas.layers[index].image)).copy()
            changed = (now != prev).any(axis=2)
            if changed.any() or job.dabs:
                steps.append((list(job.dabs), changed))
            prev = now
        self.assertIsNone(p.error)
        core = np.asarray(line)[..., 3] >= 128
        out = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB")).astype(int)
        paint = np.asarray(qimage_to_pil_rgba(w._run_layers()["塗り"].image)).astype(int)
        return p, core, out, paint, steps

    def _order(self):
        names = [x.name for x in self.w.canvas.layers]
        return names.index("清書") > names.index("塗り")

    def test_strong_line_style_keeps_the_clean_lines(self):
        p, core, out, paint, _steps = self._paint(True)
        self.assertTrue(self._order(), "清書のレイヤーが塗りより上に無い")
        kept = float((out[core].max(axis=1) < 90).mean())
        self.assertGreaterEqual(kept, 0.99, f"清書の線の芯のうち塗りのあとも見える割合 {kept:.3f}")
        flat = np.asarray(_flat(out.shape[1::-1])).astype(int)
        far = ~core & (flat.min(axis=2) < 250)
        self.assertEqual(0, int((np.abs(out - flat).max(axis=2) > FINISH)[far].sum()), "線の外の塗る所が手本と違う")
        self.w._tool_prepare(_flat(self.w.canvas.size_px()), "影", "brush")
        self.assertTrue(self.w._run_layers()["清書"].visible, "線を強調する画風で清書を隠した")

    def test_default_style_follows_the_painting(self):
        """線を強調しない画風: 塗りのレイヤーは線の下も面として塗り（穴が無い）、清書は塗りの上。途中の色の工程（影）では清書を
        見せたままにし、色の工程を描き終えたあと（_tool_lines_to_sketch）に清書を隠す。隠したあとの見え方は手本と FINISH の内で同じ"""
        p, core, out, paint, _steps = self._paint(False)
        flat = np.asarray(_flat(out.shape[1::-1])).astype(int)
        self.assertTrue(self._order(), "清書のレイヤーが塗りより上に無い")
        body = (255 - flat).max(axis=2) > FINISH   # 紙と FINISH より違う、塗る所（それより小さい差は筆で塗らずに残す）
        self.assertTrue((paint[..., 3][core & body] == 255).all(), "塗りのレイヤーに線の形の穴がある")
        self.assertEqual(0, int((paint[..., :3].max(axis=2) < 90)[core & body].sum()), "塗りのレイヤーが線の下を線の色で塗った")
        self.w._tool_prepare(_flat(self.w.canvas.size_px()), "影", "brush")
        self.assertTrue(self.w._run_layers()["清書"].visible, "描き終える前に清書を隠した（絵の線が一度に消える）")
        self.w._tool_lines_to_sketch()
        self.assertTrue(self.w._run_layers()["清書"].visible, "描き終えたあとに清書を隠した（描いた線を消さない）")
        from atelier.app.window.image_convert import qimage_to_pil
        shown = np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB")).astype(int)
        self.assertEqual(0, int((np.abs(shown - flat).max(axis=2) > FINISH).sum()))

    def test_color_phase_paints_with_layered_brush_strokes(self):
        """太い筆から細い筆へ重ねて塗る。置いた画素はどのコマも、そのコマの筆の区切りの中（最後に一度に置く所が無い）"""
        p, core, out, paint, steps = self._paint(False)
        self.assertGreater(p.strokes_done, 0)
        h, w = core.shape
        yy, xx = np.mgrid[0:h, 0:w]
        outside = 0
        radii = []
        for dabs, changed in steps:
            inside = np.zeros_like(changed)
            for a, b, r in dabs:
                dx, dy = b[0] - a[0], b[1] - a[1]
                n = dx * dx + dy * dy
                t = np.clip(((xx - a[0]) * dx + (yy - a[1]) * dy) / n, 0, 1) if n else 0.0
                inside |= (xx - (a[0] + t * dx)) ** 2 + (yy - (a[1] + t * dy)) ** 2 <= (r + 1) ** 2
                radii.append(r)
            outside += int((changed & ~inside).sum())
        self.assertEqual(0, outside, "筆の区切りの外で画素が変わった（一度に置いた所がある）")
        self.assertGreater(radii[0], radii[-1], "太い筆から細い筆の順に塗っていない")


FINISH = 8   # refine_ops.FINISH_TOL（細い筆で塗り終える手本との差）


if __name__ == "__main__":
    unittest.main()
