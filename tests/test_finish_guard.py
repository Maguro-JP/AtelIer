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

    def test_fail_cleanup_failure_does_not_leave_window_busy(self):
        """描けなかったときの片付け（一時停止の件を読み直すなど）が落ちても、裏の糸を片付けてボタンを戻す。
        一時停止の置き場を読む間にファイルが消えると、読み直しが OSError で落ちた"""
        w = self.window()
        w.choose_way(AI_MODE)
        w._pick_way()

        def broken(*a, **k):   # 理由に「一時停止」を含む回は、fail が一時停止の件を読み直す（offer_paused）
            raise RuntimeError("メモリが足りないので一時停止しました")
        with mock.patch.object(w.studio, "draw", broken), mock.patch.object(w.studio, "draw_anyway", broken, create=True), \
                mock.patch.object(type(w), "offer_paused", side_effect=OSError("消えた")), \
                mock.patch("atelier.agent.commands.needs_model", lambda *a, **k: False):
            w.entry.setText("赤いマフラーの女の子")
            w.send()
            self.assertTrue(self.wait(w, lambda: w.thread is None, 20), "描けなかったときの片付けで止まった")
        self.assertIsNone(w.activity.started)
        self.assertTrue(w.button.isEnabled())


class AnswerWhileBusyTest(Base):
    def test_words_model_answer_does_not_replace_running_work(self):
        """言葉の模型の答えを待つ間に別の AI の作業（拡大など）を始めると、答えが来たときに描く仕事を始めて、
        動いている裏の糸を上書きした（動いている QThread が消され、アプリごと落ちる）。答えが来たときに作業中なら描かない"""
        import threading
        w = self.window()
        release = threading.Event()

        def slow_answer(text, words):
            release.wait(20)
            return None   # 操作の頼みではない（絵を描く頼み）
        busy = threading.Event()
        with mock.patch("atelier.agent.commands.needs_model", lambda *a, **k: True), \
                mock.patch("atelier.agent.commands.by_model", slow_answer):
            w.entry.setText("赤いマフラーの女の子")
            w.send()
            self.assertTrue(w.asking)
            w._run_task(lambda step: busy.wait(20) or 1, lambda _r: w._end("拡大しました"))
            running = w.thread
            self.assertIsNotNone(running)
            release.set()
            self.wait(w, lambda: not w.asking, 20)
            self.assertIs(w.thread, running, "動いている裏の糸を上書きした")
            busy.set()
            self.finish(w)

    def test_words_model_answer_keeps_draw_button_off_while_other_work_runs(self):
        """言葉の模型の答えが拡大などの作業中に届くと、描かずに戻るのに描くボタンだけが押せる形に戻り、
        押すたびに「描いている途中です」が出た。作業中は描くボタンを止めたままにし、作業が終われば戻す"""
        import threading
        w = self.window()
        release = threading.Event()

        def slow_answer(text, words):
            release.wait(20)
            return None
        busy = threading.Event()
        with mock.patch("atelier.agent.commands.needs_model", lambda *a, **k: True), \
                mock.patch("atelier.agent.commands.by_model", slow_answer):
            w.entry.setText("赤いマフラーの女の子")
            w.send()
            w._run_task(lambda step: busy.wait(20) or 1, lambda _r: w._end("拡大しました"))
            self.assertFalse(w.button.isEnabled())
            release.set()
            self.assertTrue(self.wait(w, lambda: not w.asking, 20), "言葉の模型の答えが届かない")
            self.assertIsNotNone(w.thread)
            self.assertFalse(w.button.isEnabled(), "作業中なのに描くボタンが押せる形に戻った")
            busy.set()
            self.assertTrue(self.wait(w, lambda: w.thread is None, 20))
        self.assertTrue(w.button.isEnabled(), "作業が終わっても描くボタンが戻らない")


if __name__ == "__main__":
    unittest.main()
