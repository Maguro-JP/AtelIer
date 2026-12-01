"""描く様子を、本物の筆で、なめらかに見せるための試験。

基準は 6 つ。
(1) 見せ方の筆の跡は、同じ点の列を Canvas.draw_stroke で描いた跡と同じ形（同じ筆の関数を通る）。
(2) 見せても、利用者のレイヤーと「元に戻す」の履歴は変わらない。
(3) 最後のコマは渡された絵と 1 画素も違わない。
(4) コマが遅れても、見せる長さは実の時間で変わらない（筆が遅くならない）。
(5) 筆の先が 1 コマで進む幅に上限がある（跳ばない）。
(6) 塗り進む縁が、計算の升を引き伸ばした階段にならない。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def pictures(w, h):
    """斜めの縁を持つ線の絵と色の絵（ひし形と丸）"""
    line = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(line)
    d.polygon([(w * .5, h * .08), (w * .92, h * .5), (w * .5, h * .92), (w * .08, h * .5)], outline=(20, 20, 20), width=max(3, w // 240))
    d.ellipse([w * .38, h * .4, w * .62, h * .6], outline=(20, 20, 20), width=max(3, w // 240))
    col = line.copy()
    ImageDraw.floodfill(col, (int(w * .5), int(h * .2)), (200, 60, 60))
    ImageDraw.floodfill(col, (int(w * .5), int(h * .5)), (240, 200, 90))
    ImageDraw.floodfill(col, (3, 3), (170, 205, 235))
    return line, col


def to_np(im):
    """重ね絵（PIL か QImage）を数の表にする"""
    if isinstance(im, Image.Image):
        return np.asarray(im.convert("RGB")).astype(np.int16)
    from atelier.app.window.image_convert import qimage_to_pil
    return np.asarray(qimage_to_pil(im)).astype(np.int16)


def runs(edge):
    out = []
    for row in edge:
        if row.any():
            d = np.diff(np.concatenate([[0], row.view(np.int8), [0]]))
            out.extend((np.nonzero(d == -1)[0] - np.nonzero(d == 1)[0]).tolist())
    return out


def step_size(mask, ok):
    """塗り進む縁の段の大きさ（画素）: 縁をたどる横の線分と縦の線分の長さの中央値の、小さい方。
    斜めのなめらかな縁は 1、計算の升を引き伸ばした縁は引き伸ばしの倍率（3〜4）になる"""
    he = (mask[1:] != mask[:-1]) & ok[1:] & ok[:-1]
    ve = (mask[:, 1:] != mask[:, :-1]) & ok[:, 1:] & ok[:, :-1]
    return float(min(np.median(runs(he)), np.median(runs(ve.T))))


class WindowCase(unittest.TestCase):
    def run_in_window(self, body):
        from tests.test_uifix import spin
        from tests.test_works import window
        with TemporaryDirectory() as d:
            w = window(d)
            try:
                body(w)
            finally:
                pl = getattr(w, "_phase_player", None)
                if pl is not None:
                    pl.finish()
                w.hide()
                w.deleteLater()
                spin()


class RealBrushTest(WindowCase):
    def test_trace_matches_draw_stroke(self):
        """(1) 見せ方の筆の跡は、Canvas.draw_stroke が同じ点の列で描く跡と同じ濃さの型になる"""
        from PySide6.QtGui import QImage

        from atelier.paint.brush_reveal import Player

        def body(w):
            c = w.canvas
            cw, ch = c.size_px()
            pts = [(100.0 + i * 23.0, 200.0 + 60.0 * np.sin(i / 2.0)) for i in range(16)]
            pr = [Player.pressure(i / 15) for i in range(16)]
            pl = Player(c)
            for kind, name in (("line", "ペン"), ("fill", "筆")):
                self.assertEqual(Player.BRUSH[kind], name)
                c.new_canvas(cw, ch)
                c.draw_stroke(pts, color="#000000", size=24, brush=name, pressures=pr)
                layer = c.layers[c.current].image.convertToFormat(QImage.Format_ARGB32)
                want = np.frombuffer(layer.constBits(), np.uint8).reshape(ch, cw, 4)[..., 3].astype(np.int16)
                got_img = QImage(cw, ch, QImage.Format_ARGB32_Premultiplied)
                got_img.fill(0)
                pl.stamp_path(got_img, kind, pts, pr, 24)
                got = np.frombuffer(got_img.constBits(), np.uint8).reshape(ch, cw, 4)[..., 3].astype(np.int16)
                self.assertGreater(int((want > 0).sum()), 2000)
                self.assertLessEqual(int(np.abs(want - got).max()), 2, f"{name}: 見せ方の筆の跡が、本物の筆の跡と違う")
        self.run_in_window(body)

    def test_reveal_keeps_layers_and_undo_and_ends_exact(self):
        """(2)(3)(6) 見せている間、重ね絵の縁は階段にならず、レイヤーと履歴は変わらず、最後は渡された絵そのもの"""
        import scipy.ndimage as ndi

        from atelier.paint import brush_reveal as br
        from tests.test_uifix import app

        def body(w):
            c = w.canvas
            c.draw_stroke([(50, 50), (300, 400)], color="#3060c0", size=12)   # 利用者の絵
            layers = [bytes(layer.image.constBits()) for layer in c.layers]
            undo = len(c.undo_stack)
            line, col = pictures(*c.size_px())
            pl = br.Player(c)
            seen, grab = [None], []
            real = pl._overlay

            def over(im):
                seen[0] = im
                real(im)
                p = pl.plan
                if p is not None and not grab and "fill" in p.stage and p.is_drawing(pl.t):
                    f0, f1 = p.stage["fill"]
                    if pl.t >= f0 + (f1 - f0) * 0.45:
                        grab.append(to_np(im))
            pl._overlay = over
            pl.show(line, col, keep=True)
            plan = None
            t0 = time.time()
            while pl.active() and time.time() - t0 < 120:
                app().processEvents()
                plan = pl.plan or plan
                time.sleep(0.001)
            self.assertFalse(pl.active())
            # (6) 塗っている途中の縁
            self.assertTrue(grab, "塗っている途中のコマが取れなかった")
            a, b = plan.A_full.astype(np.int16), plan.B_full.astype(np.int16)
            inner = ndi.binary_erosion(np.abs(a - b).max(axis=2) > 60, iterations=8)   # 絵そのものの縁は見ない
            shown = np.abs(grab[0] - b).max(axis=2) > np.abs(grab[0] - a).max(axis=2)
            self.assertLess(step_size(shown, inner), 2.0, "塗り進む縁が階段になっている")
            # (3) 最後のコマ
            want = np.asarray(col.convert("RGB"))
            self.assertTrue(np.array_equal(to_np(seen[0]), want))
            self.assertTrue(np.array_equal(np.asarray(pl.shown.convert("RGB")), want))
            # (2) 利用者の絵と履歴
            self.assertEqual(len(c.undo_stack), undo)
            self.assertEqual([bytes(layer.image.constBits()) for layer in c.layers], layers)
        self.run_in_window(body)

    def test_brush_never_leaves_differences_behind_a_finished_stroke(self):
        """筆を上げた所には差を残さない（見せ終わりにまとめて出さない）"""
        from atelier.paint import brush_reveal as br

        def body(w):
            line, col = pictures(480, 640)
            pl = br.Player(w.canvas)
            plan = br.Plan(line, col)
            plan.prepare_play()
            pl.plan, pl.final, pl.seconds = plan, col, plan.seconds
            a0, a1, _k = plan.strokes[len(plan.strokes) // 2]
            step = 0.016 / plan.seconds
            t = 0.0
            while t < a1 + 2 * step:
                img = pl._paint(t, min(1.0, t + step))
                t += step
            got = to_np(img)
            done = plan._lift_full() <= a1
            self.assertGreater(int(done.sum()), 1000)
            done = plan._lift_full() <= a1 - 1e-6
            self.assertTrue(np.array_equal(got[done], plan.A_full.astype(np.int16)[done]))
        self.run_in_window(body)


class SmoothTimeTest(WindowCase):
    def test_late_frames_do_not_stretch_the_reveal(self):
        """(4) コマが遅れても（裏で模型が描いていて画面が遅い）、見せる長さは実の時間で変わらない"""
        from atelier.paint import brush_reveal as br
        from tests.test_uifix import app

        def body(w):
            line, _col = pictures(320, 320)
            pl = br.Player(w.canvas)
            real = pl._overlay

            def slow(im):
                time.sleep(0.06)   # 1 コマに 60 ミリ秒かかる画面
                real(im)
            pl._overlay = slow
            pl.show(None, line, keep=True)
            t_play, plan = None, None
            t0 = time.time()
            while pl.active() and time.time() - t0 < 60:
                app().processEvents()
                if plan is None and pl.plan is not None:
                    plan, t_play = pl.plan, time.time()
                time.sleep(0.001)
            took = time.time() - t_play
            self.assertLess(took, plan.seconds * 1.2 + 0.2, f"予定 {plan.seconds:.2f} 秒の見せ方に {took:.2f} 秒かかった")
            self.assertGreater(took, plan.seconds * 0.8 - 0.2)
        self.run_in_window(body)

    def test_a_long_freeze_does_not_make_the_brush_leap(self):
        """画面が長く止まったあとは、止まっていた時間をまるごとは進めない（筆が絵の半分を一気に跳ばない）"""
        from unittest import mock

        from atelier.paint import brush_reveal as br

        def body(w):
            line, _col = pictures(320, 320)
            pl = br.Player(w.canvas)
            plan = br.Plan(None, line)
            pl.plan, pl.final, pl.seconds, pl.t = plan, line, plan.seconds, 0.1
            pl.timer.start()
            clock = [100.0]
            with mock.patch("time.monotonic", lambda: clock[0]):
                pl._tick()
                t1 = pl.t
                clock[0] += 5.0   # 5 秒止まった
                pl._tick()
            self.assertGreater(pl.t, t1)
            self.assertLessEqual((pl.t - t1) * plan.seconds, br.Player.MAX_LAG + 1e-6)
        self.run_in_window(body)


class HopTest(unittest.TestCase):
    def test_tip_hop_per_frame_is_bounded(self):
        """(5) 筆の先が 1 コマで進む幅は、絵の長い辺の 2 割まで（33 ミリ秒の刻みでは 3 割を超えて跳んだ）"""
        from atelier.paint import brush_reveal as br
        line, col = pictures(600, 800)
        for before, after in ((None, line), (line, col)):
            p = br.Plan(before, after)
            dt = br.Player.TICK_MS / 1000.0 / p.seconds
            worst = 0.0
            for a0, a1, _k in p.strokes:
                ts = np.arange(a0, a1, dt)
                pts = [p.tip(float(t)) for t in ts] + [p.tip(a1)]
                pts = np.array([(q[0], q[1]) for q in pts if q])
                if len(pts) > 1:
                    worst = max(worst, float(np.hypot(*np.diff(pts, axis=0).T).max()))
            self.assertLess(worst, 0.2 * 800, f"筆の先が 1 コマで {worst:.0f} 画素進む")

    def test_line_path_does_not_jitter(self):
        """線をなぞる筆の先は、線の上をなめらかに進む（升ごとの真ん中を結んだ小刻みな震えを残さない）"""
        from atelier.paint import brush_reveal as br

        class NoCanvas:   # 筆の先の位置だけを見る（画面は要らない）
            def installEventFilter(self, _f):
                pass

            def viewport(self):
                return self
        im = Image.new("RGB", (800, 800), "white")
        ImageDraw.Draw(im).line((100, 130, 700, 610), fill="black", width=5)
        p = br.Plan(None, im)
        from tests.test_uifix import app
        app()
        pl = br.Player(NoCanvas())
        pl.plan, pl.seconds = p, p.seconds
        a0, a1, _k = max(p.strokes, key=lambda s: s[1] - s[0])
        step = br.Player.SUB_STEP / p.seconds
        pts = np.array([pl.tip_at(t)[:2] for t in np.arange(a0 + 0.05 * (a1 - a0), a0 + 0.95 * (a1 - a0), step)])
        # 真っすぐな線からの、筆の先の外れ（画素）が、点から点へ急に変わらない
        d = np.array([700 - 100, 610 - 130], float)
        d /= np.hypot(*d)
        off = (pts[:, 0] - 100) * d[1] - (pts[:, 1] - 130) * d[0]
        self.assertLess(float(np.abs(np.diff(off)).max()), 1.0, "筆の先が線の上で小刻みに震えている")


if __name__ == "__main__":
    unittest.main()
