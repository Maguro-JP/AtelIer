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


if __name__ == "__main__":
    unittest.main()
