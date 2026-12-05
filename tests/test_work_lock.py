"""緊急停止の投げ込み（Stopped）が、裏の 1 回分の終わり際に届いても、裏の 1 回分の鍵（WORK）を返すか。

緊急停止は、動いている糸の番号（tid）を読んでから Stopped を投げ込む（engine.kill_thread）。読んだ直後に糸が描き終えると、
投げ込んだ Stopped は後片付け（tid を戻して鍵を返す所）で届くことがある。鍵を返す前に届くと鍵が返らず、
次からの頼みが全部「前の処理の後片付けを待っています」のまま進まなくなった。
届く時を決めて再現するため、tid を戻す所で Stopped が出る物を渡す"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai.engine import STOP, WORK, Stopped  # noqa: E402


class LateStop:
    """後片付けで tid を戻した所に、投げ込んだ Stopped が届く 1 回分"""

    def __init__(self):
        self._tid = None
        self.failed_with = []
        self.status = self
        self.failed = self

    def emit(self, msg):
        self.failed_with.append(msg)

    @property
    def tid(self):
        return self._tid

    @tid.setter
    def tid(self, v):
        self._tid = v
        if v is None:
            raise Stopped()


class WorkLockTest(unittest.TestCase):
    def tearDown(self):
        STOP.clear()
        if WORK.locked():
            WORK.release()

    def test_late_stop_still_releases_work(self):
        from atelier.app.window.jobs import guarded
        obj = LateStop()
        guarded(obj, lambda: None)
        self.assertFalse(WORK.locked(), "鍵が返らず、次の頼みが待ち続ける")


if __name__ == "__main__":
    unittest.main()
