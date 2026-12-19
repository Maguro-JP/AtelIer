"""実寸（768×1152）の Pro の 1 回が、道具で全部の工程を描き終える時間に収まるかを、本物の窓の経路（偽の模型）で確かめる。

道具は人の手の速さで描くので、実寸の絵では 1 工程に 1〜3 分かかり（手本の線と面が多い）、1 回が 15 分を超えて
「描けない・終わらない」に見えた。今は工程の初めに、工程全体が目安（ToolPlayer.PHASE_SECONDS の SPAN 倍）ほどで終わる
速さ（pace）を決め、その工程の終わりまで同じ速さで描く（途中から急に速めない。tests/test_tool_pace_constant.py）。
ここでは、道具の時計を画面のタイマーでなく試験のコマ（DT 秒）で進め、機械の速さによらない秒で測る。
- 工程ごとの速さが、工程の始めから終わりまで同じ
- 受け取った操作は全部ストロークとして描いた（捨てていない）、工程のレイヤーが全部立った
- 実寸では速めた工程がある（人の手の速さのままでは収まらない大きさで試している）
- 描き終わりの見えている絵が、最後の工程の手本（模型の絵）と画素ごとに 24 の内に収まり、FINISH_TOL を超える画素は 1 万画素に 1 つまで
"""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import test_layout_entrances as LE  # noqa: E402
from tests import test_new_draw_blank as NB  # noqa: E402
from tests import test_phases as TP  # noqa: E402

SIZE = (768, 1152)
DT = 0.016


class RealSizeProRunTest(NB.Base):
    painter_class = LE.GatePhasePainter

    def test_real_size_run_ends_with_every_phase_drawn(self):
        from atelier.ai import phase_tools as pt, phases
        from atelier.app.settings import PRECISE
        from atelier.paint.tool_player import ToolPlayer
        w = self.w
        self.way(PRECISE)
        # way は試験用の小さな大きさと速い道具にする。ここでは実寸と人の手の速さ（rate 1）で、コマを試験が進める
        w._pro_tool_queue = None
        w.PRO_TOOL_THREADED = False
        sizes = w.size_pick
        if sizes.findData(SIZE) < 0:
            sizes.addItem("実寸", SIZE)
        sizes.setCurrentIndex(sizes.findData(SIZE))
        C, _ = TP.checks(False)
        ps = [mock.patch.object(w, "_keep_original", lambda x: x),
              mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        ps += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k))) for k in ("request", "body", "points", "pose", "hands")]
        jobs = []
        from atelier.paint.tool_player import ToolJob
        job_init = ToolJob.__init__

        def keep_job(job, *a, **k):
            job_init(job, *a, **k)
            jobs.append(job)
        ps.append(mock.patch.object(ToolJob, "__init__", keep_job))
        # 色の工程は 1 色ずつの筆（replay_job.ReplayJob）。手本は工程のレイヤーを重ねた見え方（after）
        from atelier.paint.replay_job import ReplayJob
        replay_init = ReplayJob.__init__

        def keep_replay(job, *a, **k):
            replay_init(job, *a, **k)
            jobs.append(job)
        ps.append(mock.patch.object(ReplayJob, "__init__", keep_replay))
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        t0 = time.time()
        self.start()
        self.painter.gate.set()
        end = time.time() + 1500   # 機械が止まったときだけの安全の上限（描き終えるかは下の道具の秒で見る）
        frames = 0
        q = lambda: getattr(w, "_pro_tool_queue", None)   # noqa: E731
        while (w.thread is not None or (q() is not None and q().active())) and time.time() < end:
            self.pump(5)
            queue = q()
            while queue is not None and queue.active() and time.time() < end:
                self.assertEqual(1.0, queue.rate)
                queue.step(DT)
                frames += 1
                if frames % 50 == 0:
                    self.pump(1)   # 描き手（裏のスレッド）の知らせも受ける
        wall = time.time() - t0
        queue = q()
        self.assertIsNotNone(queue, "道具で描いていない")
        self.assertFalse(queue.active(), "道具が描き終えていない")
        self.assertIsNone(w.thread, "描き手が終わっていない")
        self.assertEqual(self.failed, [])
        self.assertEqual(w.canvas.size_px(), SIZE)
        log = queue.log
        names = [e["name"] for e in log]
        print(f"\n実寸 {SIZE}: 道具の秒 {frames * DT:.1f}、実の秒 {wall:.1f}、工程 {names}", file=sys.stderr)
        for e in log:
            print(f"  {e['name']}: ストローク {e['strokes']}/{e['ops']}、回 {len(e['scores'])}、道具の秒 {e['seconds']}、"
                  f"速さ {e['paces']}", file=sys.stderr)
            self.assertIsNone(e["error"], e)
            if e["strokes"] == 0:
                # 色の工程（replay_job）は、見え方が既に工程の手本どおりなら筆を出さない
                self.assertEqual(1.0, e["scores"][-1]["close"], e)
            else:
                self.assertGreater(e["strokes"], 0, e)
            self.assertEqual(e["ops"], e["strokes"], f"受け取った操作を描いていない: {e}")
            # 目安は工程ごと（線画・清書は丁寧に引く TOOL_SECONDS、塗りから仕上げは COLOR_SECONDS、ほかは PHASE_SECONDS）
            self.assertIn(e["target"], (ToolPlayer.PHASE_SECONDS, ToolPlayer.COLOR_SECONDS, *ToolPlayer.TOOL_SECONDS.values()), e)
            self.assertLessEqual(len(set(e["paces"])), 1, f"工程の途中で速さが変わった: {e}")
        self.assertTrue(any(max(e["paces"] or [1.0]) > 1.0 for e in log), "実寸でも速めた工程が無い（大きさが効いていない）")
        # 最後の工程の手本（模型の描いた仕上げの絵）と、見えている絵を画素ごとに比べる。仕上げの画素合わせ
        # （refine_ops.finish_pixels）のあとは、差が FINISH_TOL を超える画素が 1 つも無い（前は 24 を超える画素が 249、
        # 8 を超える画素が 7,926 残った）
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint.refine_ops import FINISH_TOL
        last = [j for j in jobs if j.kind == "fill"]
        self.assertTrue(last, "塗りの工程を道具で描いていない")
        shown = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB"), np.int16)
        goal = getattr(last[-1], "raw", None)
        goal = last[-1].after if goal is None else goal
        diff = np.abs(shown - np.asarray(goal, np.int16)).max(axis=2)
        off = diff > FINISH_TOL
        print(f"  描き終わりと {FINISH_TOL} より違う画素: {int(off.sum())}、24 より違う画素: {int((diff > 24).sum())}", file=sys.stderr)
        # Pro の色の筆は 1 本のストロークに 1 色だけを置く（#432）。画素ごとの色まで分けて 1 画素ずつ点で合わせることはしないので、
        # FINISH_TOL を超える画素は 1 万画素に 1 つまで許す（768×1152 で 88 画素。1 色ずつの筆で 1 画素）。大きく違う画素は残さない
        self.assertLessEqual(int(off.sum()), off.size // 10000, np.argwhere(off)[:10].tolist())
        self.assertEqual(0, int((diff > 24).sum()), np.argwhere(diff > 24)[:10].tolist())
        # 検品を通っていない回は、一番上の Pro のレイヤーの名前に印が付く（ai_results）。印の前の種類で見る
        layers = [layer.name.split("（")[0] for layer in w.canvas.layers]
        for kind in ("構図ラフ", "アタリ", "線画", "清書", "塗り", "影", "明暗", "ハイライト", "仕上げ"):
            self.assertIn(kind, layers, f"工程のレイヤーが無い: {layers}")


if __name__ == "__main__":
    unittest.main()
