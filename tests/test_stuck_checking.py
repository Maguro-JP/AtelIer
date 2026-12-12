"""「描く」を押したあと、進みの欄が「確認中」のまま止まって見えないか（Pro モード）。

描き始めから最初の工程までの間に、知らせを出さずに長くかかる処理（言葉の模型の読み込みと答え、2 段の部品を聞く窓、
前の回の後片付けの待ち）があると、進みの欄の段が「確認中」から変わらず、止まったように見えた。
絵の模型と言葉の模型は偽物にし、画面の無い窓で流れだけを確かめる"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from test_draw import FakePainter, FakeWords, sweep_windows  # noqa: E402

CHECKING = "確認中"


class Base(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.d = TemporaryDirectory()
        # 偽の描き手なので、描く部品（diffusers, torch）が無い機械でも描く道を通す（tests/test_backui.py と同じ）
        from atelier.app.window import ai_drawing
        real = ai_drawing.check

        def with_parts(painter=None, words=None):
            import types
            stubs = {n: types.ModuleType(n) for n in ("diffusers", "torch") if n not in sys.modules}
            with mock.patch.dict(sys.modules, stubs):
                return real(painter, words)
        patcher = mock.patch.object(ai_drawing, "check", with_parts)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        from atelier.ai.engine import STOP
        STOP.clear()
        sweep_windows()
        self.d.cleanup()

    def window(self, words=None, painter=None):
        from atelier.app.main_window import Window
        from atelier.app.settings import PRECISE
        w = Window(Studio(words or FakeWords(), painter or FakePainter(), Path(self.d.name)))
        w.closing_checked = True
        w.choose_way(PRECISE)
        w._pick_way()   # 設定に Pro モードが残っていて欄の番号が変わらないときも、描き手に効かせる
        self.assertEqual(w.studio.way, "phases")
        # Pro の工程は道具が 1 工程 20 秒ほどで描き、描き手は描き終わるまで待つ（0.1.245、0.1.250）。この試験が見るのは
        # 確認中の表示なので、道具の速さだけを上げる
        w._tool_queue().rate = 50.0
        return w

    def wait(self, w, until, sec=30):
        t0 = time.time()
        while time.time() - t0 < sec:
            self.app.processEvents()
            if until():
                return True
            time.sleep(0.01)
        return False

    def finish(self, w, sec=120):
        # 回の全体の秒では切らない。進み（工程・途中の絵・道具の筆）が sec 秒止まったときだけ落とす
        from atelier.ai import progress_watch
        watch = progress_watch.StallClock(float(sec))
        while w.thread is not None and not watch.stalled():
            self.app.processEvents()
            time.sleep(0.01)
        self.assertIsNone(w.thread, "描き終わらない（進みが止まった）")


class ChoosingModelTest(Base):
    def test_words_model_choice_is_not_shown_as_checking(self):
        """おまかせの絵の模型で、言葉の模型に模型を選ばせている間（読み込みと答え）、段は「確認中」ではない"""
        from atelier.models.catalog import all_images, style
        every = all_images()
        anime = next(m for m in every if style(m) == "anime")
        real = next(m for m in every if style(m) == "real")
        entered, release = threading.Event(), threading.Event()

        class SlowWords(FakeWords):
            path = Path("/nonexistent/words.gguf")   # 読んでいない言葉の模型

            def ask(self, system, text, max_tokens=64, one_line=True):
                entered.set()
                release.wait(20)   # 言葉の模型の読み込みと答えの代わり
                return "1"

        painter = FakePainter()
        painter.model = anime.repo
        w = self.window(SlowWords(), painter)
        w.studio.image_auto = True
        shown = []
        w.activity.changed.connect(lambda text, _pct: shown.append(text))
        with mock.patch("atelier.ai.choose.installed_images", lambda: [anime, real]), \
                mock.patch("atelier.agent.commands.needs_model", lambda *a, **k: False):
            w.entry.setText("赤いマフラーの女の子")
            w.send()
            try:
                self.assertTrue(self.wait(w, entered.is_set, 20), "言葉の模型に聞くところまで進まない")
                self.wait(w, lambda: False, 0.3)   # 届いた知らせを画面の糸で受ける
                state = w.activity.state.text()
                self.assertNotIn(CHECKING, state)
                self.assertIn("模型を準備中", state)
                self.assertIn("言葉の模型を読んでいます", w.activity.detail.text())
            finally:
                release.set()
            self.finish(w)


class TwoStageAskTest(Base):
    def test_pro_mode_does_not_ask_for_two_stage_parts(self):
        """Pro モードは 2 段で描かないので、部品を取るかを聞く窓（描き始めの段で画面を待たせる）を出さない"""
        from atelier.ai import two_stage
        from atelier.ui import confirm
        w = self.window()
        picked, asked = [], []
        with mock.patch.object(two_stage, "pick", lambda *a, **k: picked.append(1) or ("c", "r")), \
                mock.patch.object(two_stage, "parts_ready", lambda: False), \
                mock.patch.object(confirm, "ask", lambda *a, **k: asked.append(a[2]) or "cancel"):
            w.offer_two_stage_parts()
        self.assertEqual((picked, asked), ([], []))


class StartFailsTest(Base):
    def test_failure_after_begin_does_not_leave_checking(self):
        """描き始め（進みの欄の 1 回分を始めたあと）で落ちても、「確認中」のまま残さず理由を出して戻す"""
        w = self.window()
        with mock.patch.object(type(w), "_apply_avoid", side_effect=RuntimeError("壊れた設定")), \
                mock.patch("atelier.agent.commands.needs_model", lambda *a, **k: False):
            w.entry.setText("赤いマフラーの女の子")
            w.send()
        self.app.processEvents()
        self.assertIsNone(w.activity.started)
        self.assertNotIn(CHECKING, w.activity.state.text())
        self.assertIn("描き始められませんでした", w.activity.detail.text())
        self.assertTrue(w.button.isEnabled())
        self.assertIsNone(w.thread)


class PanelTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        from atelier.panels.activity_panel import ActivityPanel
        self.p = ActivityPanel()
        self.p.begin("赤いマフラーの女の子", "Pro モード")
        self.p.status("AI が使えるかを確かめました")

    def test_model_choice_moves_to_model_stage(self):
        self.p.status("頼みに合う絵の模型を選んでいます")
        self.assertEqual(self.p.stage, 2)
        self.assertNotIn(CHECKING, self.p.state.text())

    def test_waiting_for_previous_work_says_so(self):
        self.p.status("前の処理の後片付けを待っています")
        self.assertNotIn(CHECKING, self.p.state.text())
        self.assertIn("前の処理", self.p.state.text())


class WaitStopTest(unittest.TestCase):
    def test_stop_works_while_waiting_for_previous_work(self):
        """前の回が後片付けで裏の 1 回分の鍵（WORK）を持ったままでも、待っている回は「止める」で止まる。
        前は鍵を待ち続け、止めても止まらなかった"""
        QApplication.instance() or QApplication([])
        from atelier.ai.engine import STOP, WORK
        from atelier.app.window.jobs import Task
        task = Task(lambda step: "done")
        said, failed = [], []
        task.status.connect(said.append, Qt.DirectConnection)
        task.failed.connect(failed.append, Qt.DirectConnection)
        self.assertTrue(WORK.acquire(timeout=5))
        try:
            t = threading.Thread(target=task.run, daemon=True)
            t.start()
            t0 = time.time()
            while not said and time.time() - t0 < 5:
                time.sleep(0.01)
            self.assertEqual(said, ["前の処理の後片付けを待っています"])
            STOP.set()
            t.join(3)
            self.assertFalse(t.is_alive(), "止めても鍵を待ち続けた")
            self.assertEqual(failed, ["止めました"])
        finally:
            STOP.clear()
            WORK.release()


if __name__ == "__main__":
    unittest.main()
