"""Pro の回で、消しゴムが出来ていた絵を壊さないことを、本物の窓の経路で数える試験。

消しゴムが消してよいのは、同じ工程がいま描いたレイヤーに置いた誤りだけ。ほかのレイヤーの画素と、前の工程（同じレイヤーの
前の回の描き込み、直しの工程の前の絵）が描いた画素は、1 画素も消さない。前は直しの工程と描き終わりの絵を、前に描いた
線画・塗りのレイヤーに描き足すとき、手本と違う前の線や色を「はみ出し」とみて消しゴムで消し、絵を壊した。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 描く様子は高速モード（16 倍）で流す。見るのは筆の動き・レイヤー・出来た絵で、速さではない

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from tests import test_pro_draw_with_tools as T  # noqa: E402


def _moved_painting():
    """塗りの直しと描き終わりの手本。下塗りから形が少しずれた絵（模型の直しで形が動いた所）"""
    im = Image.new("RGB", (T.WW, T.WH), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([30, 25, 118, 110], fill=(240, 200, 170), outline=(20, 20, 20), width=3)
    g.rectangle([45, 110, 103, 190], fill=(80, 90, 200), outline=(20, 20, 20), width=3)
    return im


def _moved_lines():
    """線画の直しの手本。前の線画から線が少しずれた絵"""
    return T._figure(1, (30, 30, 30)).transform((T.WW, T.WH), Image.AFFINE, (1, 0, -6, 0, 1, -5), fillcolor="white")


class EraserKeepsWorkTest(unittest.TestCase):
    """ProWindowDrawsWithToolsTest の窓と送り方を使い（試験そのものは受け継がない）、消しゴムのストロークごとに消えた画素の持ち主を数える"""
    setUp = T.ProWindowDrawsWithToolsTest.setUp
    _close = T.ProWindowDrawsWithToolsTest._close
    begin_run = T.ProWindowDrawsWithToolsTest.begin_run
    send = T.ProWindowDrawsWithToolsTest.send

    def _watch(self):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint.canvas import Canvas
        from atelier.paint.tool_player import ToolPlayer
        got = {"strokes": 0, "other_layers": 0, "earlier": 0, "same_step": 0, "rows": []}
        state = {}
        begin0, end0, start0 = Canvas.tool_stroke_begin, Canvas.tool_stroke_end, ToolPlayer.start

        def alpha(layer):
            return np.asarray(qimage_to_pil_rgba(layer.image))[..., 3].copy()

        def start(self_, job, layer=None, record=True):
            start0(self_, job, layer, record)
            work = self_.canvas.layers[self_.canvas.tool_work_layer()]
            state["job"] = (work, alpha(work))

        def begin(self_, x, y, brush, color, size, pressure=1.0, **more):
            if brush == "消しゴム":
                got["strokes"] += 1
                state["snap"] = [(L, alpha(L)) for L in self_.layers]
            return begin0(self_, x, y, brush, color, size, pressure, **more)

        def end(self_):
            out = end0(self_)
            snap = state.pop("snap", None)
            for L, a in snap or []:
                gone = (a > 0) & (alpha(L) < a)
                if not gone.any():
                    continue
                work, a0 = state["job"]
                if L is not work:
                    got["other_layers"] += int(gone.sum())
                    got["rows"].append((L.name, "ほかのレイヤー", int(gone.sum())))
                else:
                    got["earlier"] += int((gone & (a0 > 0)).sum())
                    got["same_step"] += int((gone & (a0 == 0)).sum())
                    got["rows"].append((L.name, "前の工程", int((gone & (a0 > 0)).sum())))
            return out
        from unittest import mock
        for target, name, fn in ((Canvas, "tool_stroke_begin", begin), (Canvas, "tool_stroke_end", end), (ToolPlayer, "start", start)):
            p = mock.patch.object(target, name, fn)
            p.start()
            self.addCleanup(p.stop)
        return got

    def test_full_pro_run_with_mends_erases_nothing_drawn_before(self):
        got = self._watch()
        w = self.w
        w._tool_queue().player.paced = True   # 窓の本物の速め方（操作は捨てない）
        self.begin_run()
        for k, (phase, img, layer, tool) in enumerate(T.WINDOW_SEQ, 1):
            self.send(phase, img, k, layer, tool)
        # 直しの工程: 同じ線画の描き直しと、名前で決まらない直し（塗りのレイヤーに描く）
        self.send("線画", _moved_lines(), 6, "線画", "pen")
        self.send("顔の描き直し", _moved_painting(), 7, None, "brush")
        path = self.d / "final.png"
        _moved_painting().save(path)
        w.place(str(path))
        w.thread = None
        T.drain(w)
        names = [r["name"] for r in w._pro_tool_queue.log]
        self.assertEqual(["構図ラフ", "アタリ", "線画", "清書", "塗り", "線画", "塗り"], names[:7], names)
        for r in w._pro_tool_queue.log:
            self.assertIsNone(r["error"], r)
        self.assertEqual(0, got["other_layers"], got["rows"])
        self.assertEqual(0, got["earlier"], got["rows"])

    def test_fill_phase_does_not_erase_lines_of_the_layers_below(self):
        """塗りの手本に無い線が下のレイヤーにあっても、塗りの工程は消しゴムを出さない。塗りの消しゴムは塗りのレイヤーしか消せず、
        初めの描き込みでは何も消さずに消しゴムだけが出た。直しの回では、塗りのレイヤーに前からある色を削った"""
        from atelier.paint.tool_player import ToolJob
        # 線の頃に届いた名前で決まらない直しの工程（顔の描き直しなど）は「塗り」のレイヤーに描く（pro_layers.kind_of）。
        # 手本も下の見え方も線の絵で、下の線画の線のうち手本で消えた線を「消す所」とみていた
        sample = T._figure(3, (0, 0, 0))
        below = sample.copy()
        ImageDraw.Draw(below).line([(5, 186), (122, 186)], fill=(30, 30, 30), width=2)
        ops = ToolJob(sample, "fill", "brush", below=below).first_ops()
        self.assertEqual([], [op for op in ops if op.kind == "erase"])
        job = ToolJob(sample, "fill", "brush", below=below)
        job._prepare()
        layer = np.zeros((T.WH, T.WW, 4), np.uint8)
        self.assertEqual([], [op for op in job.refine(layer, 0) if op.kind == "erase"])

if __name__ == "__main__":
    unittest.main()
