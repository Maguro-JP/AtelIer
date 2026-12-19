"""一括描画と停止の不具合の試験（#439、#442、#443、#444、#445、#455、#463）。

連続で描く回は、受け付けた描き方・1 枚ごとの描き終わりの状態を、窓が後から受け取っても変えずに扱う。
止めた回は、裏の検品を待たずに抜け、描いていない見え方を絵に焼き込まない。タイムラプスには描いた物だけを残す。
"""
from __future__ import annotations

import threading
import time
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image, ImageDraw

from atelier.ai import engine
from atelier.ai.plus_pipeline import PlusReplayIncomplete
from atelier.app.settings import PLUS, PRECISE
from atelier.app.window.ai_results import AiResultsMixin
from atelier.app.window.files import FilesMixin
from atelier.app.window.jobs import Job
from atelier.files import pause_keep as pausekeep


class FakeStudio:
    """描くたびに、描いた時点の描き方と種を控える描き手"""

    def __init__(self, way, draw):
        self.way = way
        self.painter = types.SimpleNamespace(model="m")
        self._draw = draw
        self.seen = []

    def draw(self, text, seed, **_kw):
        self.seen.append((seed, self.way))
        return self._draw(self, seed)


def run_job(job):
    """裏の糸の代わりに、この糸で 1 回分を走らせる（止める旗は試験の前後で戻す）"""
    engine.STOP.clear()
    failed = []
    job.failed.connect(failed.append)
    job._run()
    return failed


class ModeKeptForBatchTest(unittest.TestCase):
    """#442: 描いている間に描き方を切り替えても、同じ依頼の残りの枚は受け付けた描き方で描く"""

    def window(self, studio, job):
        settings = {"draw_way": PRECISE, "ai_way": ""}
        win = types.SimpleNamespace(
            settings=types.SimpleNamespace(get=settings.get, set=settings.__setitem__),
            way_pick=types.SimpleNamespace(currentData=lambda: PLUS),
            studio=studio, _worker=job, thread=object(), shown=[])
        win._sync_proposals = lambda: None
        win.statusBar = lambda: types.SimpleNamespace(showMessage=lambda m, *_: win.shown.append(m))
        win._apply_way = types.MethodType(AiResultsMixin._apply_way, win)
        win._pick_way = types.MethodType(AiResultsMixin._pick_way, win)
        return win

    def test_switch_during_batch_applies_to_next_request(self):
        holder = {}

        def draw(st, seed):
            if seed == 1:
                holder["win"]._pick_way()   # 1 枚目を描いている間に、利用者が Plus に切り替える
            return "p", f"/dev/shm/none-{seed}.png"

        studio = FakeStudio("phases", draw)
        job = Job(studio, "a cat", [1, 2, 3])
        holder["win"] = win = self.window(studio, job)
        with mock.patch("atelier.app.window.jobs.preload"):
            self.assertEqual(run_job(job), [])
        self.assertEqual(studio.seen, [(1, "phases"), (2, "phases"), (3, "phases")])
        self.assertTrue(win.shown, "描いている間の切り替えは、次の依頼からと知らせる")
        win.thread = None   # 描き終わり（_end）
        self.assertTrue(win._apply_way())
        self.assertEqual(studio.way, "plus")


class CompletionPerImageTest(unittest.TestCase):
    """#443: 前の枚の知らせが、後の枚を描き始めたあとに届いても、前の枚の検品の結果で分ける"""

    def test_late_delivery_uses_the_image_own_state(self):
        def draw(st, seed):
            st.last_phases = [{"phase": "線画", "image": f"{seed}.png"}]
            st.last_passed = seed == 1   # 1 枚目は検品を通り、2 枚目は通らない
            st.last_asked = None if seed == 1 else {"key": "k2"}
            st.last_lost, st.last_check = [], None
            return "p", f"/dev/shm/none-{seed}.png"

        studio = FakeStudio("phases", draw)
        job = Job(studio, "a cat", [1, 2])
        delivered = []
        job.one.connect(lambda prompt, path: delivered.append(path))   # 知らせは窓の糸で後から読まれる
        with mock.patch("atelier.app.window.jobs.preload"):
            run_job(job)
        self.assertFalse(studio.last_passed, "試験の前提: 描き手の今の記録は 2 枚目の物")
        seen = {}
        win = types.SimpleNamespace(_worker=job, job_kind="draw", job_studio=studio, studio=studio,
                                    _stale=lambda: False)
        win._done_state = types.MethodType(AiResultsMixin._done_state, win)
        win._phases_undone = types.MethodType(AiResultsMixin._phases_undone, win)
        win._phases_asked = types.MethodType(AiResultsMixin._phases_asked, win)
        win._on_one = lambda prompt, path: seen.setdefault(path, (win._phases_undone(), win._phases_asked()))
        for path in delivered:
            AiResultsMixin.on_one(win, "p", path)
        self.assertEqual(seen[delivered[0]], (False, False))   # 検品を通った 1 枚目は、通常の作品として登録される
        self.assertEqual(seen[delivered[1]], (True, True))


class PlusPreviewFailureTest(unittest.TestCase):
    """#444: Plus の 1 枚の見せ方が成り立たなくても、利用者が止めていなければ残りの枚を描く"""

    def test_incomplete_replay_is_one_image_failure(self):
        def draw(st, seed):
            if seed == 2:
                raise PlusReplayIncomplete("線画", "筆の完了を確認できません")
            return "p", f"/dev/shm/none-{seed}.png"

        studio = FakeStudio("plus", draw)
        job = Job(studio, "a cat", [1, 2, 3, 4])
        done = []
        job.done.connect(lambda: done.append(True))
        with mock.patch("atelier.app.window.jobs.preload"):
            self.assertEqual(run_job(job), [])
        self.assertEqual([s for s, _ in studio.seen], [1, 2, 3, 4])
        self.assertEqual(job.drawn, 3)
        self.assertTrue(job.reasons and job.reasons[0].startswith("2 枚目"))
        self.assertEqual(done, [True])

    def test_user_stop_still_stops_the_batch(self):
        def draw(st, seed):
            if seed == 2:
                engine.STOP.set()   # 利用者が止めた
                raise PlusReplayIncomplete("線画", "止めました")
            return "p", f"/dev/shm/none-{seed}.png"

        studio = FakeStudio("plus", draw)
        job = Job(studio, "a cat", [1, 2, 3])
        try:
            with mock.patch("atelier.app.window.jobs.preload"):
                self.assertEqual(run_job(job), ["止めました"])
        finally:
            engine.STOP.clear()
        self.assertEqual([s for s, _ in studio.seen], [1, 2])


class PlusResumeKeepsRecordTest(unittest.TestCase):
    """#445: 再開できない描き方では、始める前に知らせて記録を残す。再開した記録は描き終えてから消す"""

    def setUp(self):
        self.tmp = TemporaryDirectory()
        patcher = mock.patch.object(pausekeep, "ROOT", Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        self.k = pausekeep.key("draw", "a cat", 5, "")
        pausekeep.save(self.k, "draw", "a cat", {"text": "a cat", "seeds": [5, 6]})

    def test_plus_refuses_before_clearing(self):
        told = []
        win = types.SimpleNamespace(studio=types.SimpleNamespace(way="plus"), busy=lambda _w: False,
                                    _apply_way=lambda: True, notify=lambda *a: told.append(a))
        self.assertFalse(FilesMixin.resume_paused(win, self.k))
        self.assertIsNotNone(pausekeep.info(self.k))
        self.assertTrue(told and "Plus" in told[0][0])

    def test_record_is_cleared_only_after_drawing(self):
        def broken(st, seed):
            raise ValueError("模型が読めません")

        job = Job(FakeStudio("phases", broken), "a cat", [5])
        job.resume_key = self.k
        self.assertEqual(len(run_job(job)), 1)
        self.assertIsNotNone(pausekeep.info(self.k), "受け付けられずに落ちた回は、記録を残す")
        job = Job(FakeStudio("phases", lambda st, seed: ("p", "/dev/shm/none.png")), "a cat", [5, 6])
        job.resume_key = self.k
        with mock.patch("atelier.app.window.jobs.preload"):
            self.assertEqual(run_job(job), [])
        self.assertIsNone(pausekeep.info(self.k))


def _both_ink(image, _stop):
    """線画と清書を出す trace（Plus は線画・清書が欠けたら下塗りへ進まない。tests/test_plus_pipeline.py と同じ形）"""
    yield image, [{"tool": "pen", "points": [(10, 30, .5), (20, 25, .6)]}], "線画", "pen"
    yield image, [{"tool": "pen", "points": [(12, 30, .5), (22, 25, .6)]}], "清書", "gpen"


class PlusReviewStopTest(unittest.TestCase):
    """#455: Plus を止めたら、裏の検品が終わるのを待たずに描く仕事を抜ける。止めた回の検品の結果は使わない"""

    def test_stop_while_review_runs_returns_without_waiting(self):
        from atelier.ai import plus_pipeline as pp
        held, release, flag = threading.Event(), threading.Event(), threading.Event()
        out = {}

        def review(image, prompt):
            held.set()
            release.wait(10)
            return pp.Inspection(unknown=("fixture",))

        def stop():
            if flag.is_set():
                raise engine.Stopped("止めました")

        painter = types.SimpleNamespace(paint=lambda *a, **k: Image.new("RGB", (32, 32), "red"))
        stages = []
        with TemporaryDirectory() as d:
            def work():
                try:
                    pp.run(painter, "an apple", 1, (32, 32), Path(d), be_inspected=review, stop=stop,
                           trace=_both_ink, on_stage=lambda image, row: stages.append(row["phase"]))
                    out["result"] = "done"
                except engine.Stopped:
                    out["result"] = "stopped"

            t = threading.Thread(target=work)
            t.start()
            try:
                self.assertTrue(held.wait(10), "試験の前提: 検品が始まった")
                flag.set()   # 筆を見せ終えたあと、検品の途中で止める
                t0 = time.monotonic()
                t.join(5)   # 検品は 10 秒止めてある。混んだ機械でも、止めたあと 5 秒で抜ければ検品を待っていない
                left = t.is_alive()
                spent = time.monotonic() - t0
            finally:
                release.set()
                t.join(10)
        self.assertFalse(left, "止めたのに、検品の終わりを待っている")
        self.assertLess(spent, 5)
        self.assertEqual(out.get("result"), "stopped")
        self.assertNotIn("仕上がりの確認", stages)

    def test_review_that_takes_stop_ends_too(self):
        """本物の検品（engine が渡す stop を受け取る形）は、止めたら区切りで自分も終わる"""
        from atelier.ai import plus_pipeline as pp
        held, flag, ended = threading.Event(), threading.Event(), threading.Event()

        def review(image, prompt, stop=lambda: None):
            held.set()
            try:
                for _ in range(1000):
                    stop()
                    time.sleep(.01)
            finally:
                ended.set()
            return pp.Inspection(unknown=("fixture",))

        def stop():
            if flag.is_set():
                raise engine.Stopped("止めました")

        painter = types.SimpleNamespace(paint=lambda *a, **k: Image.new("RGB", (32, 32), "red"))
        with TemporaryDirectory() as d:
            t = threading.Thread(target=lambda: self.assertRaises(
                engine.Stopped, pp.run, painter, "an apple", 1, (32, 32), Path(d), be_inspected=review,
                stop=stop, trace=_both_ink))
            t.start()
            self.assertTrue(held.wait(10))
            flag.set()
            t.join(5)
            self.assertFalse(t.is_alive())
            self.assertTrue(ended.wait(5), "止めたあとも検品が回り続けた")


from tests.test_proposals import Flow  # noqa: E402
from tests import test_plus_replay_failure as replay_tests  # noqa: E402


class PlusStopBeforeFirstFrameTest(Flow):
    """#463: 清書で下の線画を仮に薄くしたあと、筆の 1 コマ目より前に止まっても、薄くした見え方を絵に焼き込まない"""
    configure = replay_tests.PlusReplayFailure.configure

    def test_dim_is_not_baked_when_no_frame_was_shown(self):
        from atelier.ai.plus_pipeline import Inspection
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint.plus_reveal import InkTraceReplay
        _guide, _calls, stages = self.configure()
        self.w._player().timer.setInterval(0)
        canvas = self.w.canvas
        before = []
        original = InkTraceReplay.step   # 窓は区切り（step）を進めてから 1 コマの絵を作る。初めの区切りで落とせば絵は出ない

        def step(replay):
            if stages and stages[-1] == "清書":
                if not before:
                    raise AssertionError("試験の前提: 清書の前の見え方を控えていない")
                raise OSError("fixture: stopped before the first clean-up frame")
            return original(replay)

        run = self.w.show_phase_work

        def capture(img, tag):
            if tag.get("layer") == "清書" and not before:
                before.append(([(layer.name, layer.visible, layer.opacity) for layer in canvas.layers],
                               len(canvas.undo_stack), qimage_to_pil(canvas.flatten()).tobytes()))
            return run(img, tag)

        self.w.show_phase_work = capture
        with mock.patch.object(InkTraceReplay, "step", step), \
             mock.patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("fixture",))):
            self.draw("minimal subject")
        self.assertTrue(before, "試験の前提: 清書の工程まで進んだ")
        names = [layer.name for layer in canvas.layers]
        self.assertNotIn("途中（Plus・清書）", names)
        self.assertEqual(([(layer.name, layer.visible, layer.opacity) for layer in canvas.layers],
                          len(canvas.undo_stack), qimage_to_pil(canvas.flatten()).tobytes()), before[0])


class ProTimelapseRecordsDrawnTest(Flow):
    """#439: Pro のタイムラプスには、道具で描いたキャンバスだけを残す（工程の手本を描く前に写さない）"""

    def test_sample_is_not_recorded_before_the_tool_draws(self):
        from atelier.ai.phases import PHASE_TAG
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint.stroke_render import render
        w = self.w
        w.canvas.new_canvas(128, 160)
        w.thread = object()
        w.PRO_TOOL_THREADED = False
        w.recorder.enabled = True
        w.recorder.clear()
        stroke = {"tool": "pen", "color": (10, 25, 130), "width": 6.0,
                  "points": [(8, 30, 1.0), (114, 30, 1.0), (114, 140, 1.0), (8, 140, 1.0)]}
        stage = render([stroke], (128, 160))
        stage.info[PHASE_TAG] = {"phase": "線画", "layer": "線画", "tool": "pen", "strokes": [stroke],
                                 "draw_on_layer": True}
        w.show_preview(stage)
        queue = w._tool_queue()
        self.assertTrue(queue.active(), "試験の前提: 道具で描く工程に入った")
        self.assertEqual(w.recorder.frames, [], "筆で描く前に、手本がタイムラプスに入った")
        for _ in range(4000):
            if not queue.active():
                break
            queue.step(0.05)
        self.assertFalse(queue.active())
        self.assertTrue(w.recorder.frames)
        shot = w.recorder.frames[-1]
        drawn = qimage_to_pil(w.canvas.flatten()).convert("RGB")
        drawn.thumbnail(shot.size)
        self.assertEqual(shot.tobytes(), drawn.tobytes())

    def tearDown(self):
        self.w.thread = None   # 窓を閉じる前に、試験が置いた仮の糸を外す
        super().tearDown()


if __name__ == "__main__":
    unittest.main()
