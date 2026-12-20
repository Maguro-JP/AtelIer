"""Pro モードで「新規」から描き、模型の回が終わって、仕上げまでの絵がキャンバスに来ることを、窓の経路で確かめる。

道具は本番と同じく画面のタイマーと裏のスレッドで、人の速さ（rate 1）で描く。0.1.244 では、模型の回が 240 秒を過ぎても
終わらず（偽の模型・128x192 で、道具の工程を描き終えるのを待つ間に次の工程が進まなかった）、利用者には描けないように見えた。
回が終わったあとに順番待ちが残っていれば速めて描き終えさせ、届いた工程がキャンバスのレイヤーに描かれたかを見る。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 描く様子は高速モード（16 倍）で流す。見るのは筆の動き・レイヤー・出来た絵で、速さではない

import numpy as np  # noqa: E402

from tests import test_layout_entrances as LE  # noqa: E402
from tests import test_new_draw_blank as NB  # noqa: E402
from tests import test_phases as TP  # noqa: E402
from tests import test_reveal_pro_only as RP  # noqa: E402

STALL = 180.0   # 何も進まないまま待つ秒（progress_watch.STALL_SECONDS）。回の全体の秒では切らない。動いたら数え直す


class ProRunEndsTest(NB.Base):
    painter_class = LE.GatePhasePainter

    def test_new_pro_run_ends_and_the_picture_reaches_the_canvas(self):
        self.run_pro_from_new()

    @unittest.skipUnless(os.environ.get("ATELIER_PRO_REALSIZE") == "1", "本物の大きさは長くかかるので、ATELIER_PRO_REALSIZE=1 のときだけ流す")
    def test_new_pro_run_at_real_size_is_not_cut_off(self):
        """利用者と同じ 768x1152 で「新規」から描く。回の全体が長くても、進んでいる間は切らずに最後まで描く"""
        self.run_pro_from_new(size=(768, 1152))

    def run_pro_from_new(self, size=None):
        from atelier.ai import phase_tools as pt
        from atelier.ai import progress_watch
        from atelier.ai import phases
        from atelier.app.settings import PRECISE
        from tests.test_pro_draw_with_tools import drain
        w = self.w
        self.way(PRECISE)
        if size is not None:
            if w.size_pick.findData(size) < 0:
                w.size_pick.addItem("試験", size)
            w.size_pick.setCurrentIndex(w.size_pick.findData(size))
        self.want = tuple(w.size_pick.currentData())
        C, _ = TP.checks(False)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k)))
                    for k in ("request", "body", "points", "pose", "hands")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.assertTrue(w.PRO_TOOL_THREADED)   # 本番と同じ、タイマーと裏のスレッドで進む道具
        self.start()   # 「新規」: 前の絵を元に戻すに積んで白紙から描く
        self.assert_blank_while_drawing("Pro モードで描いている途中")
        self.painter.gate.set()
        t0 = time.time()
        # 回の全体の秒では切らない。工程・途中の絵・道具の筆・拡散の 1 歩のどれかが届けば数え直し、
        # 何も進まないまま STALL 秒経ったときだけ、描けない（止まった）として落とす
        watch = progress_watch.StallClock(STALL)
        while w.thread is not None and not watch.stalled():
            self.pump(50)
        print(f"Pro の回 {self.want[0]}x{self.want[1]}: {time.time() - t0:.0f} 秒で終わった", file=sys.stderr, flush=True)
        self.assertIsNone(w.thread, f"Pro モードの回が {STALL:g} 秒の間進まない（描けない）")
        NB.wait_bg(self.qapp, w)
        self.assertEqual(self.failed, [])
        self.assertTrue(self.done, "回が完了していない")
        # 順番待ちに残った工程（描き終わりの絵まで）を速めて描き終えさせる。操作は捨てない
        drain(w, rate=200.0)
        self.qapp.processEvents()
        queue = getattr(w, "_pro_tool_queue", None)
        self.assertIsNotNone(queue, "道具で描いていない")
        self.assertFalse(queue.active(), "道具の順番待ちが描き終わらない")
        names = [layer.name.split("（")[0] for layer in w.canvas.layers]
        for kind in ("線画", "清書", "塗り"):
            self.assertIn(kind, names, f"「{kind}」のレイヤーがキャンバスに無い: {names}")
        flat = np.asarray(RP.flat(w).convert("L"))
        self.assertGreater(int((flat < 240).sum()), flat.size // 20, "キャンバスに絵が描かれていない")


if __name__ == "__main__":
    unittest.main()
