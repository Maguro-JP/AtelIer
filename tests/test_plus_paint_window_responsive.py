"""Plus の色の工程を実寸（832×1216）で置いて描き終えるまで、画面のスレッドが 0.5 秒より長く止まらないこと（B-462、Windows の「応答なし」）。

本物の窓（offscreen の Window）に清書の線を置いたあと、Plus の「塗り」の工程を、窓が受け取るのと同じ入口（_plus_receipt の付いた印）で
show_phase_work に渡し、ToolPlayer ではなく Plus の筆（brush_reveal.Player）の本物のタイマーで描き終わりの確定まで流す。
画面のスレッドに 50 ミリ秒ごとの時計を置き、時計の間が空いた一番長い秒を測る（tests/test_pro_paint_window_responsive.py と同じ測り方）。
前は工程の絵をレイヤーに置く計算（pro.layer_target と塗りの膜）を画面のスレッドで求め、筆を始める前と確定の 2 回、1 回 3〜3.5 秒止まった。
筆の速さだけは試験の時間を抑えるために上げる（止まりは筆の速さでは変わらない。確定まで流すことが要る）。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

W, H = 832, 1216
MOST = 0.5     # 画面のスレッドが止まってよい一番長い秒
BEAT_MS = 50   # 画面のスレッドの時計の間
SAMPLE = ROOT / "tests" / "fixtures" / "swordswoman-front.png"


class PlusPaintWindowResponsiveTest(unittest.TestCase):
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

    def test_plus_paint_stage_does_not_stall_the_window(self):
        from PySide6.QtCore import QEventLoop, QTimer
        from atelier.ai import phases
        w = self.w
        with Image.open(SAMPLE) as im:
            picture = im.convert("RGB").resize((W, H), Image.LANCZOS)
        a = np.asarray(picture, np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
        line = Image.fromarray(np.where(a < 70, 0, 255).astype(np.uint8)).convert("RGB")
        w._pro_put(line, "清書")   # 前の工程（清書）は試験の用意。測るのは塗りの工程から
        self.qapp.processEvents()

        class Job:
            phase_document_epoch = None
            seeds = (1,)
        job = Job()
        w._worker = w.job = job
        w.thread = object()
        w.job_kind = "draw"
        receipt = {}
        img = picture.copy()
        tag = {"phase": "塗り", "no": 1, "need": 1, "total": 1, "layer": "塗り", "tool": "brush", "plus_trace": True,
               "_plus_receipt": receipt, "_plus_job": job}
        img.info[phases.PHASE_TAG] = tag
        player = w._player()

        gaps, last = [], [time.monotonic()]

        def beat():
            now = time.monotonic()
            gaps.append(now - last[0])
            last[0] = now
        loop = QEventLoop()
        end = time.monotonic() + 600
        got = {}

        def begin():
            w.show_phase_work(img, tag)
            got["started"] = True

        def check():
            replay = getattr(player, "_replay", None)
            if replay is not None and not got.get("fast"):
                replay.pace_px_s = replay.pace_px_s * 200   # 筆の速さだけを上げる（試験の時間を抑える）
                replay.travel_px_s = replay.travel_px_s * 200
                got["fast"] = True
            if got.get("started") and not player.active():
                loop.quit()
            if time.monotonic() > end:
                loop.quit()
        hb, chk = QTimer(), QTimer()
        hb.setInterval(BEAT_MS)
        hb.timeout.connect(beat)
        chk.setInterval(100)
        chk.timeout.connect(check)
        hb.start()
        chk.start()
        QTimer.singleShot(200, begin)
        loop.exec()
        hb.stop()
        chk.stop()
        self.assertTrue(got.get("started"), "工程を渡せなかった")
        self.assertFalse(player.active(), "600 秒で筆が描き終わらなかった")
        self.assertTrue(receipt.get("accepted"), f"塗りの工程が確定しなかった（{receipt.get('reason')}）")
        # レイヤーの順番は、工程の絵を画面のスレッドで置いていた前の版と同じ（紙・清書・塗り。筆の途中のレイヤーは残らない）
        names = [layer.name for layer in w.canvas.layers]
        print(f"\nレイヤー: {names}", file=sys.stderr)
        self.assertEqual(names[-2:], ["清書", "塗り"], names)
        worst = max(gaps)
        print(f"\n画面のスレッドが止まった一番長い秒: {worst:.2f}（時計 {len(gaps)} 回）", file=sys.stderr)
        self.assertLessEqual(worst, MOST, f"画面のスレッドが {worst:.2f} 秒止まった（Windows では「応答なし」になる）")


if __name__ == "__main__":
    unittest.main()
