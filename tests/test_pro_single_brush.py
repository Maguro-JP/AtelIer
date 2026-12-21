"""Pro の 1 回を本物の窓の経路（_draw_now、裏の糸、筆のタイマー）で流し、筆が 1 本で、画面の 1 コマに 1 か所しか描かないかを数える。

人の描き方と同じく、筆は 1 本で、同時に 1 か所しか塗らない。前は色の工程の筆（atelier/paint/replay_job.py）が、画面のコマが
遅れた・速さの倍率を上げた回に 1 回の呼び出しで n コマを進め、コマごとにストロークの終わりで止めるだけだったので、次のコマが
離れた所で次のストロークを塗り始め、同じ画面のコマに離れた 2〜4 か所の塗りが出た（筆が分かれて 2 か所で同時に塗って見えた）。

数え方: 筆の 1 コマ（ToolPlayer.step の 1 回）の前と後で、全部のレイヤーの画素を比べ、変わった画素に、そのコマで筆が通った区切り
（ReplayJob.dabs）を足して、筆の半径だけ広げてつながった塊を数える。筆が 1 本なら塊は 1 つ（筆の直径より離れた所に 2 つ目は出ない）。
同じ窓で、色の工程の筆（ToolQueue）と Plus の筆（brush_reveal.Player）が同時に動いたコマも数える。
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


def _capsules(mask, dabs):
    """mask に、筆が通った区切り (始め, 終わり, 半径) の丸を足す"""
    h, w = mask.shape
    for a, b, r in dabs:
        m = r + 1
        x0, x1 = max(0, int(np.floor(min(a[0], b[0]) - m))), min(w, int(np.ceil(max(a[0], b[0]) + m)) + 1)
        y0, y1 = max(0, int(np.floor(min(a[1], b[1]) - m))), min(h, int(np.ceil(max(a[1], b[1]) + m)) + 1)
        if x0 >= x1 or y0 >= y1:
            continue
        yy, xx = np.mgrid[y0:y1, x0:x1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = dx * dx + dy * dy
        t = np.clip(((xx - a[0]) * dx + (yy - a[1]) * dy) / n, 0, 1) if n else 0.0
        mask[y0:y1, x0:x1] |= (xx - (a[0] + t * dx)) ** 2 + (yy - (a[1] + t * dy)) ** 2 <= m * m
    return mask


class ProSingleBrushTest(unittest.TestCase):
    def test_one_brush_paints_one_place_per_frame(self):
        from scipy import ndimage
        from atelier.ai import phases
        from atelier.ai import phase_tools as pt
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.settings import PRECISE
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import tool_motion
        from atelier.paint.tool_player import ToolPlayer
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
        frames = []   # 筆が画素を置いたコマごとの (工程, 段, 塊の数)
        step = ToolPlayer.step

        def layers():
            return [(id(x), np.asarray(qimage_to_pil_rgba(x.image)).copy()) for x in c.layers]

        def counted_step(player, dt):
            before = layers()
            name = getattr(getattr(w, "_pro_tool_queue", None), "current", None)
            phase, job = player.phase, player.job
            got = step(player, dt)
            after = layers()
            if [i for i, _a in before] != [i for i, _a in after]:
                return got   # 工程の用意でレイヤーが立った・外れたコマ（筆は描いていない）
            changed = None
            for (_i, a), (_j, b) in zip(before, after):
                if a.shape == b.shape:
                    diff = (a != b).any(axis=2)
                    changed = diff if changed is None else changed | diff
            if changed is None or not changed.any():
                return got
            if phase == "replay":
                # 筆が通った区切りの丸を足す（同じ色を置き直した画素は変わらないので、1 本のストロークの中でも変わった画素は途切れる）
                reach = 2
                changed = _capsules(changed.copy(), getattr(job, "dabs", []) or [])
            else:
                reach = max(2, int(round(float(getattr(player.op, "size", 2.0) or 2.0))))
            _lab, n = ndimage.label(ndimage.binary_dilation(changed, iterations=reach))
            frames.append((name, phase, n))
            return got

        both = []   # 色の工程の筆と Plus の筆が同時に動いていたコマ
        C, _ = checks(False)
        with mock.patch.object(ToolPlayer, "step", counted_step), \
             mock.patch.object(w, "check_ai", return_value={"image": True, "reason": ""}), \
             mock.patch.object(w, "_keep_original", lambda x: x), \
             mock.patch.object(w, "offer_two_stage_parts", lambda: None), \
             mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
             mock.patch.object(phases.Checks, "request", staticmethod(C.request)), \
             mock.patch.object(phases.Checks, "body", staticmethod(C.body)), \
             mock.patch.object(phases.Checks, "points", staticmethod(C.points)), \
             mock.patch.object(phases.Checks, "pose", staticmethod(C.pose)), \
             mock.patch.object(phases.Checks, "hands", staticmethod(C.hands)):
            # 速さは test_pro_only_brush_adds と同じ（人の手の 10 倍の下限）。速めると 1 回の呼び出しで進む筆のコマが増え、
            # 本物の窓で画面のコマが遅れたときと同じ形（1 回に n コマ）になる
            w._tool_queue().rate = 10.0 / tool_motion.PRO_SPEED
            w._draw_now("赤いマフラーの子")
            t0 = time.time()
            while time.time() - t0 < 900:
                qapp.processEvents()
                time.sleep(0.003)
                pp = getattr(w, "_phase_player", None)
                queue = getattr(w, "_pro_tool_queue", None)
                if pp is not None and pp.active() and queue is not None and queue.player.active():
                    both.append(round(time.time() - t0, 2))
                if (w.thread is None and not (pp is not None and pp.active()) and not w._tool_drawing()
                        and time.time() - t0 > 3):
                    break
            qapp.processEvents()
        names = [x.name for x in c.layers]
        self.assertTrue(any(n.startswith("塗り") for n in names), names)
        painted = [f for f in frames if f[1] == "replay"]
        self.assertGreater(len(painted), 100, "色の工程の筆が塗ったコマが少ない")
        split = [f for f in frames if f[2] >= 2]
        self.assertEqual([], split[:20], f"筆が 1 コマに離れた 2 か所以上を描いた（{len(split)} コマ / {len(frames)} コマ）")
        self.assertEqual([], both[:20], "色の工程の筆と Plus の筆が同時に動いた")


if __name__ == "__main__":
    unittest.main()
