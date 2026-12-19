"""描き終わりの知らせ（done / failed）が画面に届く前に「止める」を押しても、裏の QThread が必ず終わるかの試験（#530）。

前は、止めるで初めて done / failed を QThread.quit につないでいたため、止める前に出ていた知らせはその接続に届かず、
遅れて届いた画面への知らせは止めた回として捨てられて、QThread の事件の輪が終わらず、窓を閉じられなかった。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QObject, QThread, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.app.window.results_and_progress import ResultsAndProgressMixin  # noqa: E402


class FakeJob(QObject):
    done = Signal()
    failed = Signal(str)

    def __init__(self, fail: bool):
        super().__init__()
        self.fail_it = fail
        self.tid = None

    def run(self):
        if self.fail_it:
            self.failed.emit("うまくいきませんでした")
        else:
            self.done.emit()


class Screen(QObject):
    """画面の finish / fail の代わり。画面の糸に住むので、知らせは画面の糸で事件を回すまで届かない"""

    def __init__(self):
        super().__init__()
        self.got = []

    def finish(self):
        self.got.append("done")

    def fail(self, _why):
        self.got.append("failed")


class Button:
    def setEnabled(self, _on):
        pass


class Bar:
    def showMessage(self, *_a):
        pass


class Host(ResultsAndProgressMixin):
    """_halt が触る物だけを持つ窓の代わり"""

    def __init__(self):
        self.studio = SimpleNamespace(painter=None)
        self.activity = SimpleNamespace(started=None, idle_check=lambda: None)
        self.stop_button = Button()
        self.button = Button()
        self.reaped = 0
        self.thread = None
        self._worker = None

    def statusBar(self):
        return Bar()

    def gc_guard(self):
        pass

    def _reap(self):
        self.reaped += 1


def pump(a, sec: float, until):
    end = time.time() + sec
    while time.time() < end and not until():
        a.processEvents()
        time.sleep(0.01)


class HaltAfterDoneTest(unittest.TestCase):
    def check(self, fail: bool):
        a = QApplication.instance() or QApplication([])
        host = Host()
        thread = QThread()
        job = FakeJob(fail)
        host.thread, host._worker = thread, job
        job.moveToThread(thread)
        thread.started.connect(job.run)
        screen = Screen()
        got = screen.got
        job.done.connect(screen.finish)
        job.failed.connect(screen.fail)
        thread.start()
        # 裏の処理は知らせを出して終わったが、画面の糸はまだ知らせを受けていない（事件を回さずに待つ）
        end = time.time() + 5
        while time.time() < end and not thread.isRunning():
            time.sleep(0.01)
        time.sleep(0.3)
        self.assertEqual(got, [], "画面の知らせはまだ処理していない前提")
        try:
            self.assertTrue(host._halt())
        finally:
            pump(a, 3.0, lambda: not thread.isRunning())
            stopped = not thread.isRunning()
            if not stopped:
                thread.quit()
                thread.wait(3000)

        self.assertTrue(stopped, "止めたあとも QThread が終わらない（閉じられない）")
        pump(a, 1.0, lambda: host.reaped > 0)
        self.assertGreater(host.reaped, 0, "止めた回の糸が片付けられない")

    def test_done_before_halt(self):
        self.check(fail=False)

    def test_failed_before_halt(self):
        self.check(fail=True)


if __name__ == "__main__":
    unittest.main()
