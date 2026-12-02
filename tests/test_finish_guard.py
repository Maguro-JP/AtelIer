"""描き終わり・裏の処理の終わりの片付けで落ちても、窓が「描いている途中」のまま止まらないか。

描けた絵をキャンバスに置けない（絵が読めない）と、終わりの処理（finish）が途中で落ち、
進みの欄は「仕上げ中」のまま、描くボタンは押せず、止めるボタンだけが押せる形で止まった。
閉じると動いたままの裏の糸を消して、アプリごと落ちた（QThread: Destroyed while thread is still running）。
絵の模型と言葉の模型は偽物にし、画面の無い窓で流れだけを確かめる"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_stuck_checking import Base  # noqa: E402

AI_MODE = "AI モード（今までの描き方。速い）"


class FinishGuardTest(Base):
    def test_unplaceable_result_does_not_leave_window_busy(self):
        """描けた絵が置けなくても、描き終わりの片付けをして、描くボタンを戻し、進みの欄を待機に戻す"""
        w = self.window()
        w.choose_way(AI_MODE)
        w._pick_way()
        with mock.patch.object(type(w.canvas), "place_result", side_effect=ValueError("絵を読めません: x")), \
                mock.patch("atelier.agent.commands.needs_model", lambda *a, **k: False):
            w.entry.setText("赤いマフラーの女の子")
            w.send()
            self.assertTrue(self.wait(w, lambda: w.thread is None, 20), "描き終わりの片付けで止まった")
        self.assertIsNone(w.activity.started)
        self.assertTrue(w.button.isEnabled())
        self.assertFalse(w.stop_button.isEnabled())

    def test_task_then_failure_does_not_leave_window_busy(self):
        """時間のかかる処理（拡大など）の受け取りが落ちても、裏の糸を片付けてボタンを戻す"""
        w = self.window()
        w.activity.begin("絵を 2 倍に拡大", "拡大")

        def then(_result):
            raise ValueError("受け取りで落ちた")
        w._run_task(lambda step: 1, then)
        self.assertTrue(self.wait(w, lambda: w.thread is None, 20), "裏の処理の受け取りで止まった")
        self.assertIsNone(w.activity.started)
        self.assertTrue(w.button.isEnabled())


if __name__ == "__main__":
    unittest.main()
