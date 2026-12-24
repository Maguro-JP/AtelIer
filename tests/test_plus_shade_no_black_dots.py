"""Plus の影・明暗をもう一度描く回（直しの工程・2 枚目の絵）で、筆の途中に黒い点が出ないことを、本物の窓の経路で数える試験。

0.1.424（#449）で、Plus の筆の途中のレイヤーに、確定で置く明度の膜（黒か白の半透明）を筆が置いた画素だけ写すようにした。
筆の途中のレイヤーは一番上に足し、その下は筆を入れる前の見え方（before）のままなので、同じ種類のレイヤーが先にある回
（検品のあとの直し、2 枚目の絵）は、前の影の膜の上に新しい影の膜が重なり、暗い所がさらに暗くなって黒い点に見えた。
窓（offscreen の Window）の _show_guarded_plus_stage に、影を置いたあとの 2 回目の影を流し、毎コマのキャンバスの見え方
（canvas.flatten）を、筆を入れる前の見え方と描き終わりの見え方の暗い方と比べて、それより 40 以上暗い画素（黒い点）を数える。
筆が描くのは前の見え方から描き終わりの見え方への移り変わりなので、どちらよりも暗い画素は 1 つも出てはいけない。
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

W, H = 96, 128
W8 = np.array([0.299, 0.587, 0.114], np.float32)


def base():
    im = Image.new("RGB", (W, H), (250, 236, 222))
    d = ImageDraw.Draw(im)
    d.rectangle((10, 60, 86, 120), fill=(70, 90, 190))
    return im


def shaded(box, depth):
    im = base()
    a = np.asarray(im).astype(np.float32)
    x0, y0, x1, y1 = box
    a[y0:y1, x0:x1] *= depth   # 下塗りより depth 倍に暗い影
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


class PlusShadeRedoNoBlackDotsTest(unittest.TestCase):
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
        pl = getattr(self.w, "_phase_player", None)
        if pl is not None:
            pl.finish()
        self.w.thread = None
        self.w._worker = None
        self.w.dirty = False
        self.w.close()

    def luma(self):
        from atelier.app.window.image_convert import qimage_to_pil
        return np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB"), np.float32) @ W8

    def brush(self, kind, picture):
        """窓が Plus の色の工程を受け取るのと同じ入口（_plus_receipt の付いた印）で 1 工程を流し、毎コマの見え方を返す"""
        from atelier.ai import phases
        w = self.w

        class Job:
            phase_document_epoch = None
            seeds = (1,)
        job = Job()
        w._worker = w.job = job
        w.thread = object()
        w.job_kind = "draw"
        receipt = {}
        img = picture.copy()
        tag = {"phase": kind, "no": 1, "need": 1, "total": 1, "layer": kind, "tool": "brush", "plus_trace": True,
               "_plus_receipt": receipt, "_plus_job": job}
        img.info[phases.PHASE_TAG] = tag
        start = self.luma()
        w.show_phase_work(img, tag)
        player = w._player()
        frames, self.overlay_colors = [], set()
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        for _ in range(20000):
            if not player.active():
                break
            player._tick()
            frames.append(self.luma())
            top = w.canvas.layers[-1]
            if top.name.startswith(kind):   # 筆の途中のレイヤー（一番上）が置いた画素の色
                rgba = np.asarray(qimage_to_pil_rgba(top.image))
                self.overlay_colors |= {tuple(c) for c in rgba[rgba[..., 3] > 0][:, :3]}
        self.assertFalse(player.active(), "筆が終わらない")
        return start, frames, self.luma(), receipt

    def black_dots(self, start, frames, end):
        floor = np.minimum(start, end)
        return max((int(((floor - f) > 40).sum()) for f in frames), default=0)

    def test_second_shade_pass_has_no_black_dots(self):
        w = self.w
        w._pro_put(base(), "塗り", exact_color=True)
        first = shaded((14, 20, 60, 100), 0.5)
        start, frames, end, receipt = self.brush("影", first)
        self.assertTrue(frames, "1 回目の影の筆が動かない（試せていない）")
        self.assertEqual(self.black_dots(start, frames, end), 0, "1 回目の影の筆の途中に黒い点が出た")
        # 1 回目（同じ種類のレイヤーが無い回）の筆の途中のレイヤーは、確定と同じ明度の膜だけ（#449）
        self.assertTrue(self.overlay_colors, "筆の途中のレイヤーに画素が無い（試せていない）")
        self.assertLessEqual(self.overlay_colors, {(0, 0, 0), (255, 255, 255)}, "1 回目の筆の途中のレイヤーに色を置いた")
        # 直しの工程（同じ影をもう一度描く）。前の影と重なる所は、前より少し暗くする（筆が通る）
        second = shaded((30, 30, 80, 110), 0.4)
        start, frames, end, receipt = self.brush("影", second)
        self.assertTrue(frames, "2 回目の影の筆が動かない（試せていない）")
        dots = self.black_dots(start, frames, end)
        self.assertEqual(dots, 0, f"2 回目の影の筆の途中に、前と後のどちらよりも暗い画素が {dots} 出た（黒い点）")
        # 描き終わりは影を描き直した絵（前の影は残らない）
        want = np.asarray(second, np.float32) @ W8
        self.assertLess(float(np.abs(end - want).max()), 3.0, "描き終わりが 2 回目の影の絵にならない")

    def test_changed_inputs_do_not_bring_the_calculation_back_to_the_window(self):
        """仮に置くときと確定のときに、計算に渡す物が先の計算と食い違っても、重い計算（実寸で 3 秒以上）を画面のスレッドで
        求め直さない（B-552）。仮に置くときの食い違いは裏で求め直し、確定は筆が見せた物をそのまま置く"""
        import threading
        from unittest import mock
        from atelier.app.window import results_and_progress as rp
        self.w._pro_put(base(), "塗り", exact_color=True)
        on_window, compared = [], []
        real, same = rp._stage_layer_content, rp._same_inputs

        def content(*args):
            on_window.append(threading.current_thread() is threading.main_thread())
            return real(*args)

        def differs(a, b):
            compared.append(1)
            # 初めの 1 回（仮に置くとき）と、2 回より後（確定）は食い違う
            return same(a, b) if len(compared) == 2 else False
        with mock.patch.object(rp, "_stage_layer_content", content), mock.patch.object(rp, "_same_inputs", differs):
            _start, frames, _end, receipt = self.brush("影", shaded((14, 20, 60, 100), 0.5))
        self.assertTrue(frames, "影の筆が動かない（試せていない）")
        self.assertTrue(receipt.get("accepted"), receipt.get("reason"))
        self.assertEqual([False, False], on_window, "色の工程の中身を画面のスレッドで求めた")


if __name__ == "__main__":
    unittest.main()
