"""何も動いていないときに「止める」を押したら、「動いている処理はありません」と出すか。

言葉の模型に頼みの種類を聞いたことがあると（asking が False で残る）、何も動いていなくても「止めました」と出し、
止める物が無いのに何かを止めたように見えた。聞いている途中に押したときだけ「止めました」と出す"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.ai.engine import STOP, Studio  # noqa: E402
from test_draw import FakePainter, FakeWords, sweep_windows  # noqa: E402


class WindowBase(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.d = TemporaryDirectory()
        from atelier.app.main_window import Window
        self.w = Window(Studio(FakeWords(), FakePainter(), Path(self.d.name)))
        self.w.closing_checked = True

    def tearDown(self):
        STOP.clear()
        sweep_windows()
        self.d.cleanup()


class StopIdleMessageTest(WindowBase):
    def test_idle_after_asking_once_says_nothing_running(self):
        w = self.w
        w.asking = False   # 前に言葉の模型に聞き終えた
        w.stop()
        self.assertEqual(w.statusBar().currentMessage(), "動いている処理はありません")

    def test_stop_while_asking_says_stopped(self):
        w = self.w
        w.asking = True
        w.button.setEnabled(False)
        w.stop()
        self.assertEqual(w.statusBar().currentMessage(), "止めました")
        self.assertFalse(w.asking)
        self.assertTrue(w.button.isEnabled())


class UnloadAfterStopTest(WindowBase):
    """「模型をメモリから降ろす」で止めた回の後片付け（_reap）が、次に始めた回の模型を降ろさないか。
    止めた回の裏の糸が終わる前に次の頼みを始めると、次の回が模型を読んで描いている最中に降ろしていた"""

    def test_reap_does_not_unload_while_next_job_runs(self):
        w = self.w
        unloaded = []
        w.studio.painter.unload = lambda: unloaded.append(1)
        w._unload_after, w._zombies = True, []
        w.thread = object()   # 次の回が描いている
        w._reap()
        self.assertEqual(unloaded, [])
        self.assertTrue(w._unload_after)   # 次の回が終わったら降ろす（_end）
        w.thread = None
        w._end("できました")
        self.assertEqual(unloaded, [1])


class StopRightAfterDoneTest(WindowBase):
    """裏の糸が描き終えて done を出し、後片付け（鍵を返す）まで済ませた直後、画面の糸がその知らせを受け取る前に
    止めたとき、止めた回の QThread が終わるか。前は止めるときに done/failed へ quit をつないでいたが、done はもう
    出たあとなので届かず、糸の exec が回り続けた。メモリが返らず、閉じても裏の処理が残った"""

    def _finished_but_not_received(self):
        """裏の糸が done を出して鍵まで返したが、画面の糸はまだ何も受け取っていない所まで進める。
        糸が終わったら ended に 1 を足す（終わった糸は _reap が消すので、あとから糸そのものには触らない）"""
        import threading
        import time
        from PySide6.QtCore import Qt
        from shiboken6 import isValid
        from atelier.ai import engine
        w = self.w
        emitted, got, ended = threading.Event(), [], []
        self.assertIsNot(w._run_task(lambda step: 42, lambda r: got.append(r)), False)
        worker, obj = w.thread, w._worker
        # 落ちても糸を残さない。片付け（_reap）が済んでいれば糸はもう消えている
        self.addCleanup(lambda: isValid(worker) and (worker.quit(), worker.wait(5000)))
        worker.finished.connect(lambda: ended.append(1), Qt.DirectConnection)
        obj.done.connect(lambda _r: emitted.set(), Qt.DirectConnection)   # 裏の糸の中で、出たことだけを記す
        self.assertTrue(emitted.wait(5))
        limit = time.time() + 5
        while (engine.WORK.locked() or obj.tid is not None) and time.time() < limit:
            time.sleep(0.005)
        self.assertFalse(engine.WORK.locked())
        self.assertEqual(ended, [])   # まだ exec が回っている（止める前に糸が終わっていたら、この試験は何も確かめない）
        return got, ended

    def _pump(self, secs=3.0):
        import time
        limit = time.time() + secs
        while getattr(self.w, "_zombies", []) and time.time() < limit:
            self.app.processEvents()
            time.sleep(0.01)
        self.app.processEvents()

    def test_stop_after_done_ends_thread_and_closes(self):
        w = self.w
        got, ended = self._finished_but_not_received()
        w.stop()
        self._pump()
        self.assertEqual(ended, [1])   # 止めた回の糸が終わった
        self.assertEqual(w._zombies, [])   # 片付け（_reap）まで済んだ
        self.assertEqual(got, [])   # 止めた回の答えはキャンバスに置かない
        self.assertTrue(w.finish_threads_before_close(wait_ms=1000))

    def test_unload_after_done_still_unloads(self):
        w = self.w
        unloaded = []
        w.studio.painter.unload = lambda: unloaded.append(1)
        _got, ended = self._finished_but_not_received()
        w.unload_model()
        self._pump()
        self.assertEqual(ended, [1])
        self.assertEqual(unloaded, [1])
        self.assertFalse(w._unload_after)


if __name__ == "__main__":
    unittest.main()
