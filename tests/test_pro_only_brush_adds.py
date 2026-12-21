"""Pro の 1 回を窓の経路（_draw_now、裏の糸、筆のタイマー）で流し、キャンバスの絵がコマごとに筆で描き足されるだけかを確かめる。

前は、工程の切り替わり（検品のあと）に下の工程のレイヤーを隠してキャンバスが白紙に戻ってから描き始め、
描き終わりのコマで工程の絵に差し替え、最後に描き終わりの絵を「塗り」に作り直して出し直していた。
筆が描いた物がそのまま工程の結果になり、絵が消えたり一度に入れ替わったりしないことを、コマごとに数える。
下の工程を薄くする（pro.FADE）のと、線画が終わって清書に入ったら構図ラフとアタリを隠す（pro.HIDE）のは決まりなので、消えたとは数えない。
薄くしたコマでは、薄くしたレイヤーが画素を持つ所だけを除き、ほかの所が紙に戻っていないかは数え続ける。前は表示を切った物だけを除き、
線画に入るコマで描き込みラフを 1.0 → 0.15 に薄くした分（ラフの線の薄い縁）を、消えたと数えて落ちた（192×288 で 0.0037）。
"""
from __future__ import annotations

import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

DRAWN = 230      # これより暗い画素を、何かが描いてある所とみる
PAPER = 250      # これより明るくなったら、紙に戻った（消えた）とみる
LOST_MOST = 0.002   # 1 コマで紙に戻ってよい画素の割合（筆の縁の揺れ）
GAIN_MOST = 0.08    # 1 コマで新しく描かれてよい画素の割合（太い筆の 1 コマ分）


class ProOnlyBrushAddsTest(unittest.TestCase):
    def test_canvas_only_gains_brush_strokes_frame_by_frame(self):
        from atelier.ai import phases
        from atelier.ai import phase_tools as pt
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.settings import PRECISE
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        from tests.test_draw import FakeWords
        from tests.test_editing import app
        from tests.test_phases import Painter, checks

        qapp = app()
        d = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(mock.patch("atelier.files.paths.HOME", d / "home"))
        s = Studio(FakeWords(), Painter(), d / "out")
        s.way = "phases"
        w = Window(s)
        w.tour_first = lambda *a, **k: False
        w.choose_way(PRECISE)
        w.size_pick.addItem("test", (192, 288))
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        w.resize(1100, 760)
        w.show()
        qapp.processEvents()

        def close():
            p = getattr(w, "_phase_player", None)
            if p is not None:
                p.finish()
            w.thread = None
            w.dirty = False
            w.close()
        self.addCleanup(close)
        c = w.canvas
        C, _ = checks(False)
        frames = []
        with mock.patch.object(w, "check_ai", return_value={"image": True, "reason": ""}), \
             mock.patch.object(w, "_keep_original", lambda x: x), \
             mock.patch.object(w, "offer_two_stage_parts", lambda: None), \
             mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
             mock.patch.object(phases.Checks, "request", staticmethod(C.request)), \
             mock.patch.object(phases.Checks, "body", staticmethod(C.body)), \
             mock.patch.object(phases.Checks, "points", staticmethod(C.points)), \
             mock.patch.object(phases.Checks, "pose", staticmethod(C.pose)), \
             mock.patch.object(phases.Checks, "hands", staticmethod(C.hands)):
            # Pro は道具で工程のレイヤーに 1 本ずつ描き、描き手は道具が描き終えるまで待つ。人の速さのままでは 1 回に 15 分かかるので、
            # 道具の速さだけを上げる（1 コマに描き足す量の上限 GAIN_MOST はそのまま見る）。Pro の道具は一番遅くても人の手の
            # tool_motion.PRO_SPEED 倍で進むので、線の工程の速さが前（人の手の 1 倍の下限に rate 10）と同じになるよう、rate を
            # PRO_SPEED で割る。それでも 1 コマに進む道のりは本物の窓（rate 1）の 2.5 倍ある。rate 10 のままでは、ハイライトの
            # 白い光を 1 コマに置く量が 2 倍になり、紙の白と見分けずに消えたと数えた（rate 10 で 0.0026、rate 5 で 0.0017〜0.0023。上限は 0.002）
            from atelier.paint import tool_motion
            w._tool_queue().rate = 10.0 / tool_motion.PRO_SPEED
            w._draw_now("赤いマフラーの子")
            t0 = time.time()
            last = None
            opacity = {}
            while time.time() - t0 < 600:
                qapp.processEvents()
                time.sleep(0.003)
                im = np.asarray(qimage_to_pil(c.flatten()).convert("L"))
                if last is None or im.shape != last.shape or not np.array_equal(im, last):
                    # このコマで薄くなったレイヤーが画素を持つ所（決まりで薄くした所。消えたとは数えない）
                    faded = None
                    for l in c.layers:
                        if l.visible and l.opacity < opacity.get(id(l), l.opacity) - 1e-6:
                            alpha = np.asarray(qimage_to_pil_rgba(l.image))[..., 3] > 0
                            faded = alpha if faded is None or faded.shape != alpha.shape else faded | alpha
                    opacity = {id(l): l.opacity for l in c.layers}
                    # ハイライトのレイヤーに置いた白い光。紙の白と同じ明るさなので、明るさだけでは消えたのと見分けられない
                    lit = None
                    for l in c.layers:
                        if l.visible and l.name.startswith("ハイライト"):
                            lit = np.asarray(qimage_to_pil_rgba(l.image))[..., 3] > 0
                    frames.append((round(time.time() - t0, 2), im, [(l.name, l.visible, round(l.opacity, 2)) for l in c.layers], (faded, lit)))
                    last = im
                pp = getattr(w, "_phase_player", None)
                if (w.thread is None and not (pp is not None and pp.active()) and not w._tool_drawing()
                        and time.time() - t0 > 3):
                    break
            qapp.processEvents()
        names = [l.name for l in c.layers]
        self.assertTrue(any(n.startswith("塗り") for n in names), names)
        drawn = [f for f in frames if f[1].shape == frames[-1][1].shape]
        self.assertGreater(len(drawn), 30, "筆が描き足すコマが無い")
        worst_lost = worst_gain = (0.0, None)
        for (_ta, a, la, (_fa, lit_a)), (tb, b, lb, (faded, lit_b)) in zip(drawn, drawn[1:]):
            gone = {n for n, v, _o in la if v} - {n for n, v, _o in lb if v}
            if gone and gone <= {"構図ラフ", "アタリ", "描き込みラフ", "線画"} and any(n.startswith(("清書", "塗り")) for n, _v, _o in lb):
                continue   # 清書から後は、線画までの下描き（#453 の描き込みラフを含む）を隠す決まり（pro.HIDE）。工程の切り替わりの 1 回だけ
            if gone and gone <= {"構図ラフ", "アタリ", "描き込みラフ"} and any(n == "線画" and v for n, v, _o in lb):
                continue   # 線画が終わって清書に入ったら（清書の絵が届く前の工程の知らせで）、ラフ画とアタリを隠す決まり
            back = (a < DRAWN) & (b >= PAPER)
            if faded is not None and faded.shape == back.shape:
                back &= ~faded
            if lit_b is not None and lit_b.shape == back.shape:
                # このコマでハイライトの筆が白を置いた所は、描き足した所で、紙に戻った所ではない
                before = lit_a if lit_a is not None and lit_a.shape == lit_b.shape else np.zeros_like(lit_b)
                back &= ~(lit_b & ~before)
            lost = float(back.mean())
            gain = float(((a >= PAPER) & (b < DRAWN)).mean())
            worst_lost = max(worst_lost, (lost, (tb, lb)), key=lambda x: x[0])
            worst_gain = max(worst_gain, (gain, (tb, lb)), key=lambda x: x[0])
        self.assertLessEqual(worst_lost[0], LOST_MOST, f"1 コマで絵が消えた: {worst_lost}")
        self.assertLessEqual(worst_gain[0], GAIN_MOST, f"1 コマで絵が一度に出てきた: {worst_gain}")


if __name__ == "__main__":
    unittest.main()
