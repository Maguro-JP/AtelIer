"""時間切れ・メモリ不足の打ち切りを、止めて捨てずに一時停止にする試験（atelier/files/pause_keep.py）。

偽の模型で、工程の途中・一括生成の途中・取得の途中に打ち切りを起こし、途中が保存され、
再開で同じ工程・同じ枚・同じバイトから続くことを確かめる。窓の写しを撮って「再開」のボタンが見えるかも確かめる。
前は打ち切ると途中が消え、始めから描き直すしかなかった。
"""
import io
import os
import sys
import unittest
import urllib.error
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai import batch
from atelier.ai import engine
from atelier.files import fetch_file as fetchfile
from atelier.ai import memory_budget as membudget
from atelier.files import pause_keep as pausekeep
from atelier.ai import phases  # noqa: E402
from tests.test_phases import Painter, checks  # noqa: E402

SHOTS = ROOT / ".cache" / "shots"


class KeepDir(unittest.TestCase):
    def setUp(self):
        self._d = TemporaryDirectory()
        self.d = Path(self._d.name)
        pausekeep.ROOT = self.d / "paused"

    def tearDown(self):
        pausekeep.ROOT = None
        self._d.cleanup()


class FailingPainter(Painter):
    """fail_at 回目の paint で打ち切りを起こす（1 回だけ）"""

    def __init__(self, fail_at, exc):
        super().__init__()
        self.fail_at, self.exc, self.n_paint = fail_at, exc, 0

    def paint(self, prompt, seed, on_step=None, **kw):
        self.n_paint += 1
        if self.n_paint == self.fail_at:
            raise self.exc
        return super().paint(prompt, seed, on_step=on_step, **kw)


class PhasesPauseTest(KeepDir):
    def setUp(self):
        super().setUp()
        # この試験は一時停止と再開の工程の番号を見る。偽の検品は「何回目で通るか」の回数で組んであり、
        # ラフ画で形を全部確かめて描き直すと（F64）、ラフ画の番号が描き直しの回数だけ並ぶ。
        # ラフ画の確かめと描き直しは tests/test_atari_first.py が見るので、ここでは切る
        from unittest import mock
        p = mock.patch.object(phases, "THUMB_SHAPE", False)
        p.start()
        self.addCleanup(p.stop)

    def run_with(self, exc, **more):
        # 偽の絵は線の輪郭の検品を通らないので、ほかの工程の試験と同じく輪郭は通す（通らない崩れは聞いて止まるため、再開を最後まで見られない）
        from unittest import mock
        from atelier.ai import phase_tools as pt
        p = mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})
        p.start()
        self.addCleanup(p.stop)
        # ラフ画で形を確かめて描き直す作り（THUMB_SHAPE、F64）では、回数で組んだ偽の検品の崩れでラフ画を
        # 描き直し、ラフ画の記録が 3 つになって工程の順の確かめと食い違う。tests/test_phases.py と同じく切って流す
        t = mock.patch.object(phases, "THUMB_SHAPE", False)
        t.start()
        self.addCleanup(t.stop)
        C, _ = checks(False)
        painter = FailingPainter(3, exc)
        said = []
        k = pausekeep.key("phases", "t", 5)
        with self.assertRaises(pausekeep.Paused) as cm:
            phases.draw(painter, "1girl", 5, (64, 96), self.d / "k", say=said.append, checks=C, pause_key=k, pause_job={"text": "t"})
        stopped_at = [s for s in said if s.startswith("工程 ") and ":" in s][-1]
        self.assertEqual(cm.exception.key, k)
        rec = pausekeep.info(k)
        self.assertEqual(rec["kind"], "phases")
        self.assertTrue(rec["has_state"])
        kept = pausekeep.state(k)
        from atelier.ai.phase_plan import Plan
        plan = Plan.load(phases.NAMES, phases.HIDDEN, kept["plan"])
        j, _n = plan.number()   # 止めた工程の、計画の中の見せる番号
        i = plan.current()["phase"]
        self.assertTrue(stopped_at.startswith(f"工程 {j}/"), stopped_at)
        done_before = len([r for r in kept["history"] if r["phase"] != phases.NAMES[i]])
        # 再開: 同じ鍵で呼び直すと、計画の同じ工程から続き、済んだ工程は描き直さない
        said2 = []
        calls_before = painter.n_paint
        got = phases.draw(painter, "1girl", 5, (64, 96), self.d / "k2", say=said2.append, checks=C, pause_key=k, resume=True, **more)
        self.assertIn(f"一時停止した工程 {j}/", said2[0])
        first = next(s for s in said2 if s.startswith("工程 "))
        self.assertTrue(first.startswith(f"工程 {j}/"), (first, stopped_at))
        self.assertEqual([r["phase"] for r in got["phases"]], phases.NAMES)
        # 再開のあと、止めた工程から計画の順に 1 つずつ進み、同じ工程を繰り返さない（止める前に描き終えた工程も描き直さない）
        order = [phases.NAMES.index(r["phase"]) for r in got["history"]]
        self.assertEqual(order, list(range(len(phases.PHASES))), (order, got.get("asked"), said2[-6:]))
        self.assertEqual(len(got["history"]), done_before + (len(phases.PHASES) - i))
        begun = [int(s.split("/")[0].split()[1]) for s in said2 if s.startswith("工程 ") and not s.startswith("工程 0/")]
        self.assertEqual(begun, list(range(j, got["need"] + 1)), begun)
        # 描き終えたら残した途中は消す（keep_record の回だけは残す）
        self.assertEqual(pausekeep.info(k) is not None, bool(more.get("keep_record")))
        self.assertGreater(painter.n_paint, calls_before)

    def test_new_draw_with_same_key_starts_from_blank(self):
        """新しい描画は、同じ頼み・種で残っていた一時停止の途中を引き継がない。
        再開の指定（resume）が無い呼び直しは、前の絵の上に描き始めず、白い紙から
        最初の工程で描き直す（利用者の報告、2026-11-27: 前の絵の上に新しい絵を描き始める）。
        続きから描くのは、窓の「再開」と、聞いて止まった工程への答えだけ"""
        from unittest import mock
        from atelier.ai import phase_tools as pt
        p = mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})
        p.start()
        self.addCleanup(p.stop)
        # ラフ画で形を確かめて描き直す作り（THUMB_SHAPE、F64）では、回数で組んだ偽の検品の崩れでラフ画を
        # 描き直し、ラフ画の記録が 3 つになって工程の順の確かめと食い違う。tests/test_phases.py と同じく切って流す
        t = mock.patch.object(phases, "THUMB_SHAPE", False)
        t.start()
        self.addCleanup(t.stop)
        C, _ = checks(False)
        painter = FailingPainter(3, membudget.MemoryDanger("危ない"))
        k = pausekeep.key("phases", "t", 5)
        with self.assertRaises(pausekeep.Paused):
            phases.draw(painter, "1girl", 5, (64, 96), self.d / "k", checks=C, pause_key=k, pause_job={"text": "t"})
        self.assertIsNotNone(pausekeep.info(k))   # 途中は残っている（再開で使える）
        # 同じ鍵で、再開の指定なしに呼び直す = 新しい描画。途中から続けない
        said = []
        got = phases.draw(painter, "1girl", 5, (64, 96), self.d / "k2", say=said.append, checks=C, pause_key=k)
        self.assertFalse(any("一時停止した工程" in s for s in said), said[:3])
        first = next(s for s in said if s.startswith("工程 "))
        self.assertTrue(first.startswith("工程 0/"), first)   # 最初の工程（目的）から描き直している
        self.assertEqual([r["phase"] for r in got["phases"]], phases.NAMES)

    def test_memory_danger_pauses_and_resumes_same_phase(self):
        self.run_with(membudget.MemoryDanger("危ない"))

    def test_timeout_pauses_and_resumes_same_phase(self):
        self.run_with(TimeoutError("時間切れ"))

    def test_record_stays_until_the_window_has_the_picture(self):
        """B-741: 窓から再開した回（keep_record）は、描き終えても記録を消さない。窓が絵を受け取ってから消す"""
        self.run_with(TimeoutError("時間切れ"), keep_record=True)

    def test_atari_resumes_from_the_saved_thumbnail(self):
        from unittest import mock
        from atelier.ai import phase_tools as pt

        class AtariPainter(Painter):
            # 1 回目の refine はラフ画をラフの画材で描き重ねる所（B-144）。2 回目がアタリの下描きで、そこで時間切れにする
            refines = 0   # FakePainter の calls（呼び出しの控え）とは別に数える

            def refine(self, prompt, seed, image, **kwargs):
                self.refines += 1
                if self.refines == 2:
                    raise TimeoutError("atari")
                return image.copy()

        painter = AtariPainter()
        c, _ = checks(False)
        key = pausekeep.key("phases", "atari", 5)
        args = (painter, "1girl", 5, (64, 96), self.d / "k")
        with mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}):
            with self.assertRaises(pausekeep.Paused):
                phases.draw(*args, checks=c, pause_key=key)
            kept = pausekeep.state(key)
            thumb = kept["st"]["thumb"]
            with mock.patch.object(painter, "refine", wraps=painter.refine) as refine:
                phases.draw(*args, checks=c, pause_key=key, resume=True)

        self.assertEqual(refine.call_args_list[0].args[2].tobytes(), thumb.tobytes())

    def test_foundation_paused_before_it_was_drawn_still_follows_the_rough(self):
        """B-693: 土台を描く途中で止まった Pro の回を再開すると、手本のラフを渡さずに別の絵の土台を描いた"""
        from PIL import Image
        seen = []

        class Recorder(FailingPainter):
            def paint(self, prompt, seed, on_step=None, **kw):
                seen.append((kw.get("base"), kw.get("strength")))
                if len(seen) > 1:
                    raise membudget.MemoryDanger("続きの確かめはここまで")
                return super().paint(prompt, seed, on_step=on_step, **kw)
        rough = Image.new("RGB", (64, 96), "red")
        painter = Recorder(1, membudget.MemoryDanger("危ない"))
        C, _ = checks(False)
        for resume in (False, True):
            guide = {} if resume else dict(guide_base=rough, guide_strength=0.5)
            with self.assertRaises(pausekeep.Paused):
                phases.draw(painter, "1girl", 5, (64, 96), self.d / "k", checks=C, pause_key="k", pause_job={"text": "t"}, resume=resume, **guide)
        self.assertEqual([(b is not None and b.tobytes() == rough.tobytes(), s) for b, s in seen], [(True, 0.5)] * 2)

    def test_emergency_stop_is_not_kept(self):
        C, _ = checks(False)
        k = pausekeep.key("phases", "stop")
        with self.assertRaises(engine.Stopped):
            phases.draw(FailingPainter(2, engine.Stopped("止めました")), "1girl", 5, (64, 96), self.d / "k", checks=C, pause_key=k)
        self.assertIsNone(pausekeep.info(k))   # 緊急停止はそのまま止める（残さない）


class BatchPauseTest(KeepDir):
    def test_memory_error_pauses_then_resumes_at_same_image(self):
        jobs = [{"line": 1, "text": "a", "count": 3, "seed": 10, "negative": ""}]
        drawn, fail = [], [2]

        def draw(text, seed, negative):
            if seed == 11 and fail:
                fail.pop()
                raise MemoryError("足りない")
            drawn.append(seed)
            return f"/x/{seed}.png"
        k = pausekeep.key("batch", "a")
        res = batch.run(jobs, draw, pause_key=k)
        self.assertEqual(res["paused"], 1)
        self.assertEqual(drawn, [10])
        rec = pausekeep.info(k)
        self.assertEqual(rec["job"]["start"], 1)
        res2 = batch.run(rec["job"]["jobs"], draw, start=rec["job"]["start"], pause_key=k)
        self.assertEqual(drawn, [10, 11, 12])   # 一時停止した枚から続き、描いた枚は描き直さない
        self.assertIsNone(res2["paused"])
        self.assertIsNone(pausekeep.info(k))

    def test_resume_summary_counts_images_and_failures_before_pause(self):
        # #529: 再開のあと、一時停止の前に描いた枚と失敗を完了の報告に含める（前は「2 / 3 枚」と 1 枚欠けて見えた）
        jobs = [{"line": 1, "text": "a", "count": 4, "seed": 10, "negative": ""}]
        fail = [2]

        def draw(text, seed, negative):
            if seed == 11:
                raise ValueError("描けない")
            if seed == 12 and fail:
                fail.pop()
                raise MemoryError("足りない")
            return f"/x/{seed}.png"
        k = pausekeep.key("batch", "b")
        res = batch.run(jobs, draw, pause_key=k)
        self.assertEqual(res["paused"], 2)
        job = pausekeep.info(k)["job"]
        res2 = batch.run(job["jobs"], draw, start=job["start"], pause_key=k, prior=job)
        self.assertEqual(res2["done"], ["/x/10.png", "/x/12.png", "/x/13.png"])
        self.assertEqual(res2["new"], ["/x/12.png", "/x/13.png"])   # ライブラリーに足すのは再開の回の枚だけ
        self.assertEqual(len(res2["failed"]), 1)
        self.assertTrue(batch.summary(res2).startswith("3 / 4 枚を描きました"))


class Resp(io.BytesIO):
    def __init__(self, data, status=200, cut=None):
        super().__init__(data)
        self.status, self.cut, self.headers = status, cut, {"Content-Length": str(len(data))}

    def read(self, n=-1):
        if self.cut is not None and self.tell() >= self.cut:
            raise ConnectionError("切れた")
        return super().read(min(n, (self.cut - self.tell()) if self.cut is not None else n))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FetchPauseTest(KeepDir):
    def test_fetch_pauses_keeps_part_and_resumes_with_range(self):
        data = bytes(range(256)) * 40
        dest = self.d / "m.bin"
        ranges = []

        def cut_opener(req, timeout=None):
            return Resp(data, cut=4000)

        with self.assertRaises(fetchfile.FetchPaused) as cm:
            fetchfile.fetch_resumable("http://x/m.bin", dest, len(data), retries=0, opener=cut_opener)
        self.assertEqual(cm.exception.got, 4000)
        self.assertEqual(dest.with_suffix(".part").stat().st_size, 4000)
        rec = pausekeep.info(cm.exception.key)
        self.assertEqual(rec["job"]["got"], 4000)

        def range_opener(req, timeout=None):
            r = req.get_header("Range")
            ranges.append(r)
            start = int(r.split("=")[1].rstrip("-"))
            return Resp(data[start:], status=206)
        fetchfile.fetch_resumable("http://x/m.bin", dest, len(data), opener=range_opener)
        self.assertEqual(ranges, ["bytes=4000-"])   # 取れた所から続ける
        self.assertEqual(dest.read_bytes(), data)
        self.assertIsNone(pausekeep.info(cm.exception.key))

    def test_not_found_is_not_paused(self):
        def nf(req, timeout=None):
            raise urllib.error.HTTPError("http://x", 404, "nf", {}, None)
        with self.assertRaises(urllib.error.HTTPError):
            fetchfile.fetch_resumable("http://x/m.bin", self.d / "m.bin", opener=nf)
        self.assertEqual(pausekeep.listing(), [])


class MemoryRetryTest(unittest.TestCase):
    def test_waits_then_pauses_instead_of_giving_up(self):
        class P:
            unloaded = 0

            def unload(self):
                P.unloaded += 1
        calls = []

        def run():
            calls.append(1)
            raise MemoryError("足りない")
        said = []
        old, engine.MEMORY_WAIT_S = engine.MEMORY_WAIT_S, 0.0
        orig = pausekeep.wait_memory
        pausekeep.wait_memory = lambda need, **k: orig(need, free=lambda: 0.0, sleep=lambda s: None, **k)
        try:
            with self.assertRaises(engine.MemoryPaused):
                engine.memory_retry(P(), run, said.append)
        finally:
            engine.MEMORY_WAIT_S = old
            pausekeep.wait_memory = orig
        self.assertTrue(pausekeep.is_pause(engine.MemoryPaused("x")))
        self.assertIn("メモリが空くのを待っています（模型を降ろしました）", said)
        self.assertGreaterEqual(P.unloaded, 3)

    def test_resumes_when_memory_frees(self):
        n = []

        def run():
            n.append(1)
            if len(n) < 4:
                raise MemoryError("足りない")
            return "描けた"
        self.assertEqual(engine.memory_retry(object(), run), "描けた")   # 空いたら続きから描く（測れない機械では待たない）


class ResumeButtonTest(KeepDir):
    def test_window_shows_resume_and_restarts_job(self):
        from PySide6.QtWidgets import QApplication
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio
        from tests.test_draw import FakePainter, FakeWords
        a = QApplication.instance() or QApplication([])
        k = pausekeep.key("phases", "雪の騎士")
        pausekeep.save(k, "phases", "工程 5/12「顔・手・足の下描き」で一時停止", {"text": "雪の騎士", "seeds": [3], "style": "", "size": [64, 96]})
        w = Window(Studio(FakeWords(), FakePainter(), self.d))
        w.resize(1280, 800)
        w.show()
        self.assertTrue(w.offer_paused())
        a.processEvents()
        btn = w.activity.resume_tool
        self.assertFalse(btn.isHidden())
        self.assertIn("工程 5/12", btn.toolTip())
        self.assertEqual(btn.text(), "▶ 再開")   # 説明はボタンの中ではなくツールチップ
        SHOTS.mkdir(parents=True, exist_ok=True)
        pv = w.activity.progress_view
        if not pv.isVisible():
            pv.show()
            a.processEvents()
        shot = pv.grab()
        shot.save(str(SHOTS / "pause-resume.png"))
        w.grab().save(str(SHOTS / "pause-window.png"))
        from PySide6.QtWidgets import QDockWidget
        self.assertTrue(w.findChild(QDockWidget, "progress").isVisible())   # 起動したときの「続きから」が窓に見えている
        self.assertGreater(btn.width(), 30)   # 幅が潰れていない
        self.assertTrue(btn.isVisibleTo(pv))   # 進み具合の欄の中で見えている
        w.dirty = False
        w.close()

    def test_resume_button_restores_pro_checkpoint_after_switching_to_ai_mode(self):
        import time
        from contextlib import ExitStack
        from unittest import mock

        from atelier.ai import phase_tools as pt
        from atelier.app.main_window import Window
        from atelier.app.settings import AI_MODE, PRECISE
        from atelier.paint.brush_reveal import Player
        from tests.test_atari_first import base_checks
        from tests.test_draw import FakeWords
        from tests.test_phases import CLEAN_HAND
        from tests.test_uifix import app

        from atelier.ai import atari_guides

        roughs = []
        corroborate = atari_guides.corroborated_draft

        def pause_atari(rough, guides, reference):
            roughs.append(rough.tobytes())
            if len(roughs) == 1:
                raise TimeoutError("アタリの処理が時間切れ")
            return corroborate(rough, guides, reference)

        def wait_for_job():
            # 回の全体の秒では切らない。工程・途中の絵・道具の筆のどれかが届けば数え直し、
            # 何も進まないまま 120 秒経ったときだけ、回が止まったとして落とす（progress_watch）
            from atelier.ai import progress_watch
            watch = progress_watch.StallClock(120.0)
            t0 = time.monotonic()
            while w.thread is not None and not watch.stalled():
                a.processEvents()
                time.sleep(0.01)
            print(f"回: {time.monotonic() - t0:.0f} 秒", file=sys.stderr, flush=True)
            self.assertIsNone(w.thread, "回の進みが 120 秒止まった")

        painter = Painter()
        studio = engine.Studio(FakeWords(), painter, self.d)
        a = app()
        w = Window(studio)
        original = w.settings.get("draw_way"), w.settings.get("phase_confirm")
        w.show()
        try:
            w.choose_way(PRECISE)
            w.settings.set("phase_confirm", 0)
            w._two_parts_asked = True
            w.mode.setCurrentIndex(0)
            w.size_pick.addItem("試験", (64, 96))
            w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
            # Pro の線画・清書・色は道具が人の速さで描く。この試験が見るのは途中保存からの再開なので、道具の速さだけを上げる
            # （人の速さのままでは 64x96 でも再開の回に 640 秒かかり、試験の待ちの 120 秒を超えて落ちていた）
            w._tool_queue().rate = 50.0
            # 種を決める。毎回同じ絵で、アタリを引く回数を比べる
            w.ai_panel.seed_lock.setChecked(True)
            w.ai_panel.seed.setValue(2)
            C = base_checks(lambda _im: dict(CLEAN_HAND))
            from tests.legacy_sketch_case import start_legacy_sketch
            with ExitStack() as patches:
                patches.enter_context(start_legacy_sketch())
                patches.enter_context(mock.patch.object(Player, "PHASE_RATE", 8.0))
                patches.enter_context(mock.patch.object(atari_guides, "corroborated_draft", side_effect=pause_atari))
                for name in ("request", "body", "points", "pose", "hands"):
                    patches.enter_context(mock.patch.object(phases.Checks, name, staticmethod(getattr(C, name))))
                patches.enter_context(mock.patch.object(w, "check_ai", return_value={"image": True, "reason": ""}))
                patches.enter_context(mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}))
                patches.enter_context(mock.patch("atelier.agent.commands.needs_model", return_value=False))
                w.entry.setText("1girl, red scarf")
                w.button.click()
                self.assertIsNotNone(w.thread)
                wait_for_job()
                rec, = pausekeep.listing()
                self.assertIn("アタリ", rec["label"])
                thumb = pausekeep.state(rec["key"])["st"]["thumb"].tobytes()
                self.assertFalse(w.activity.resume_tool.isHidden())

                w.choose_way(AI_MODE)
                current_way = studio.way
                self.assertNotEqual(current_way, "phases")
                w.activity.resume_tool.click()
                self.assertIsNotNone(w.thread)
                wait_for_job()

            self.assertEqual(studio.way, current_way)
            self.assertEqual([r["phase"] for r in studio.last_phases or []], phases.NAMES)
            # 再開後も、途中保存と同じラフ画にアタリを引く。引くのは、止めた 1 回と再開した工程の 1 回だけ。塗り終えた絵の形の崩れでは
            # 線の工程へ戻らないので、最後の検品のあとにアタリを引き直さない（B-830）
            self.assertEqual(roughs, [thumb, thumb])
            self.assertEqual(pausekeep.listing(), [])
        finally:
            w.settings.set("draw_way", original[0])
            w.settings.set("phase_confirm", original[1])
            w.dirty = False
            saves, put = w._io_queue, w._io_queue.put
            # 保存の 1 件を 0.5 秒遅くする（速い機械では、待たなくても書き終わって見逃した）
            saves.put = lambda job: put(job and (lambda: (time.sleep(0.5), job[0]())[1], job[1]))
            w.close()
        # 閉じ終えたら、裏で書いている物が残っていない。道具の順番待ちを閉じるときに入る絵の保存が、待ち終えたあとに列へ入り、
        # 窓を閉じたあとで書かれていた（B-894）
        def written():
            return {p.name: p.stat().st_mtime_ns for p in self.d.rglob("*") if p.is_file()}
        closed = written()
        saves.join()
        self.assertEqual({k: v for k, v in written().items() if closed.get(k) != v}, {})


class SameRequestKeepsOlderPauseTest(KeepDir):
    """B-553: 同じ頼み・種の新しい回が、前に一時停止した回の記録を上書き・消去しない"""

    def test_new_pro_draw_keeps_the_older_checkpoint(self):
        from unittest import mock
        from tests.test_draw import FakeWords

        studio = engine.Studio(FakeWords(), Painter(), self.d)
        used = []

        def pause(*_a, **kw):
            used.append(kw["pause_key"])
            pausekeep.save(kw["pause_key"], "phases", f"{len(used)} 回目", kw["pause_job"], {"plan": len(used)})
            raise pausekeep.Paused("止めた", kw["pause_key"])

        def finish(*_a, **kw):
            used.append(kw["pause_key"])
            pausekeep.clear(kw["pause_key"])   # 描き終えた回は phases.draw が自分の鍵を消す
            raise RuntimeError("描き終えた所まで")

        def draw(way, **kw):
            with mock.patch.object(phases, "draw", side_effect=way), self.assertRaises(Exception):
                studio._draw_phases("1girl", 5, "", (64, 96), lambda _m: None, None, None, **kw)

        draw(pause)
        draw(pause)
        self.assertEqual(pausekeep.state(used[0]), {"plan": 1}, "新しい回の一時停止が、前の回の途中を上書きした")
        self.assertEqual(pausekeep.state(used[1]), {"plan": 2})
        draw(finish)
        self.assertEqual({r["key"] for r in pausekeep.listing()}, set(used[:2]), "描き終えた新しい回が、前の回の途中を消した")
        draw(finish, resume=True, pause_key=used[0])   # 再開した回は、自分の記録だけを使って消す
        self.assertEqual(used[3], used[0])
        self.assertEqual([r["key"] for r in pausekeep.listing()], [used[1]])

    def test_new_single_draw_keeps_the_older_record(self):
        from atelier.app.window.jobs import Job
        from tests.test_draw import FakeWords

        studio = engine.Studio(FakeWords(), Painter(), self.d)
        first = Job(studio, "1girl", [5], size=(64, 96))._keep_paused(MemoryError())
        second = Job(studio, "1girl", [5], size=(96, 64))._keep_paused(MemoryError())
        self.assertNotEqual(first, second)
        self.assertEqual(pausekeep.info(first)["job"]["size"], [64, 96], "大きさの違う新しい回が、前の回の記録を上書きした")
        self.assertEqual(pausekeep.info(second)["job"]["size"], [96, 64])
        again = Job(studio, "1girl", [5], size=(64, 96))
        again.resume_key = first
        self.assertEqual(again._keep_paused(MemoryError()), first)   # 再開した回がまた止まったら、同じ記録を使う
        self.assertEqual(len(pausekeep.listing()), 2)


class BatchResumeRecordTest(KeepDir):
    """B-556: 一括生成の再開は、始められなかったら続きの記録を残し、始めた回の終わりで消す"""

    JOBS = [{"line": 1, "text": "a", "count": 3, "seed": 10, "negative": ""}]

    def window(self, draw):
        import types
        from atelier.app.window.files import FilesMixin
        from atelier.app.window.image_editing import ImageEditingMixin
        w = types.SimpleNamespace(works=[], studio=types.SimpleNamespace(painter=types.SimpleNamespace(), draw=draw), busy=lambda _w: False,
                                  activity=types.SimpleNamespace(begin=lambda *_a: None), notify=lambda *_a: None,
                                  task=types.SimpleNamespace(status=types.SimpleNamespace(emit=lambda _m: None)), _batch_done=None)
        w._run_task = lambda fn, _then: w.works.append(fn)
        w.batch_draw = types.MethodType(ImageEditingMixin.batch_draw, w)
        w.resume_paused = types.MethodType(FilesMixin.resume_paused, w)
        return w

    def setUp(self):
        super().setUp()
        self.k = pausekeep.key("batch", "前の回")
        pausekeep.save(self.k, "batch", "一括生成", {"jobs": self.JOBS, "start": 1, "done": ["/x/10.png"], "failed": []})

    def test_refused_start_keeps_the_record(self):
        w = self.window(None)
        w.batch_draw = lambda **_kw: False
        self.assertFalse(w.resume_paused(self.k))
        self.assertIsNotNone(pausekeep.info(self.k), "始められなかった再開が、一括生成の続きを消した")

    def test_finished_resume_clears_and_paused_resume_moves_on(self):
        drawn, fail = [], [12]

        def draw(_text, seed, on_status=None):
            if seed in fail:
                fail.remove(seed)
                raise MemoryError("足りない")
            drawn.append(seed)
            return "", f"/x/{seed}.png"
        w = self.window(draw)
        self.assertTrue(w.resume_paused(self.k))
        self.assertIsNotNone(pausekeep.info(self.k), "描く前に記録を消した")
        w.works.pop()(None)
        self.assertEqual([(r["key"], r["job"]["start"]) for r in pausekeep.listing()], [(self.k, 2)])
        self.assertTrue(w.resume_paused(self.k))
        w.works.pop()(None)
        self.assertEqual(drawn, [11, 12])
        self.assertEqual(pausekeep.listing(), [])

    def test_stopped_resume_is_not_kept(self):
        """緊急停止で止めた回は残さない（止めた物を勝手に続けない）"""
        def draw(*_a, **_kw):
            raise engine.Stopped("止めた")
        w = self.window(draw)
        self.assertTrue(w.resume_paused(self.k))
        self.assertTrue(w.works.pop()(None)["stopped"])
        self.assertEqual(pausekeep.listing(), [])

    def test_new_batch_with_the_same_list_keeps_the_record(self):
        def draw(_text, seed, on_status=None):
            raise MemoryError("足りない")
        w = self.window(draw)
        for _ in range(2):
            self.assertTrue(w.batch_draw(jobs=self.JOBS))
            w.works.pop()(None)
        self.assertEqual(len(pausekeep.listing()), 3)

    def pro_batch(self, count, broken=False):
        """Pro の count 枚の一括生成を 1 枚目の途中で一時停止し、再開して描き終える。工程は本物の phases.draw を通す。
        返すのは（再開の結果, 工程の回ごとの (再開か, 鍵), 止めたときの描きかけの鍵）"""
        from unittest import mock
        from atelier.ai import phase_tools as pt
        from tests.test_draw import FakeWords
        real, turns = phases.draw, []

        def draw(*a, **kw):
            turns.append((kw["resume"], kw["pause_key"]))
            C, _ = checks(False)   # 偽の検品は回数で組んであるので、枚ごとに作り直す
            return real(*a, **{**kw, "checks": C, "prefer_quality": False})
        studio = engine.Studio(FakeWords(), FailingPainter(3, MemoryError("足りない")), self.d)
        studio.way = "phases"
        w = self.window(None)
        w.studio = studio
        pausekeep.clear(self.k)
        with mock.patch.object(phases, "draw", side_effect=draw), mock.patch.object(phases, "THUMB_SHAPE", False), \
                mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            self.assertTrue(w.batch_draw(jobs=[{"line": 1, "text": "1girl", "count": count, "seed": 5, "negative": ""}]))
            res = w.works.pop()(None)
            self.assertEqual((res["paused"], res["failed"]), (0, []))
            self.assertEqual(sorted(r["kind"] for r in pausekeep.listing()), ["batch", "phases"])
            held = next(r["key"] for r in pausekeep.listing() if r["kind"] == "phases")
            if broken:
                (pausekeep.root() / f"{held}.pickle").write_bytes(b"broken")
            self.assertTrue(w.resume_paused(next(r["key"] for r in pausekeep.listing() if r["kind"] == "batch")))
            return w.works.pop()(None), turns, held

    def test_resumed_pro_batch_continues_and_clears_the_stage_record(self):
        """B-557: 一括生成の再開が、止めた枚を工程の途中から続け、描き終えたらその記録を残さない"""
        res, turns, held = self.pro_batch(2)
        self.assertEqual((len(res["done"]), res["failed"], res["paused"]), (2, [], None))
        self.assertEqual(turns[1], (True, held), "止めた枚を始めから描き直した")
        self.assertFalse(turns[2][0])   # 次の枚は新しく描く
        self.assertEqual(pausekeep.listing(), [], "描き終えた絵の「続きから」が残った")

    def test_resumed_pro_batch_with_an_unreadable_stage_record(self):
        """描きかけの記録が読めなければ、その枚を始めから描き、描き終えたら読めない記録も残さない"""
        res, turns, _held = self.pro_batch(1, broken=True)
        self.assertEqual((len(res["done"]), res["paused"]), (1, None))
        self.assertFalse(turns[1][0])
        self.assertEqual(pausekeep.listing(), [])

    def test_repaused_batch_keeps_the_stage_record_key(self):
        """再開した枚が、工程に入る前にまた止まっても、描きかけの記録の鍵を失わない。先の枚には持ち越さない"""
        fail = [10, 11]

        def draw(_text, seed, _negative):
            if seed in fail:
                fail.remove(seed)
                raise MemoryError("足りない")
            return f"/x/{seed}.png"
        batch.run(self.JOBS, draw, pause_key=self.k, prior={"held": "stage"})
        self.assertEqual(pausekeep.info(self.k)["job"]["held"], "stage")
        res = batch.run(self.JOBS, draw, pause_key=self.k, prior=pausekeep.info(self.k)["job"])
        self.assertEqual(res["paused"], 1)
        self.assertIsNone(pausekeep.info(self.k)["job"]["held"])
        self.assertIn("足りない", batch.summary(res))   # 止まった訳が分からないと、同じ所で止まり続けても手が打てない


class ResumeModelTest(KeepDir):
    def test_resume_with_unreadable_state_does_not_start_a_new_drawing(self):
        from tests.test_draw import FakeWords

        painter = Painter()
        studio = engine.Studio(FakeWords(), painter, self.d)
        key = "no-phase-state"
        pausekeep.save(key, "phases", "アタリ", {"model": painter.model, "text": "1girl", "seeds": [5]})
        with self.assertRaisesRegex(pausekeep.Paused, "工程が読めない") as raised:
            studio.resume_phases(key)

        self.assertEqual(raised.exception.key, key)
        self.assertIsNotNone(pausekeep.info(key))
        self.assertFalse(painter.calls)

    def test_resume_with_unavailable_saved_model_keeps_checkpoint(self):
        from unittest import mock
        from tests.test_draw import FakeWords

        studio = engine.Studio(FakeWords(), Painter(), self.d)
        key = "model-paused"
        pausekeep.save(key, "phases", "アタリ", {"model": "local/demo", "text": "1girl", "seeds": [5]}, {"plan": []})
        with mock.patch("atelier.models.first_setup.has_image", return_value=False), \
                self.assertRaisesRegex(pausekeep.Paused, "模型.*local/demo.*手元にありません") as raised:
            studio.resume_phases(key)

        self.assertEqual(raised.exception.key, key)
        self.assertEqual(pausekeep.state(key), {"plan": []})

    def test_resumed_phases_use_character_negative_and_lora_only_during_draw(self):
        from unittest import mock
        from tests.test_draw import FakeWords

        painter = Painter()
        painter.avoid, painter.lora = "original", ""
        studio = engine.Studio(FakeWords(), painter, self.d)
        studio.character = {"negative": "extra arms", "lora": "character.safetensors"}
        key = "character-paused"
        pausekeep.save(key, "phases", "アタリ", {"text": "1girl", "seeds": [5]}, {"plan": []})

        def resumed(*_args, **_kwargs):
            self.assertEqual(painter.avoid, "original, extra arms")
            self.assertEqual(painter.lora, "character.safetensors")
            raise TimeoutError("test pause")

        with mock.patch.object(studio, "_draw_phases", side_effect=resumed), self.assertRaises(TimeoutError):
            studio.resume_phases(key)
        self.assertEqual((painter.avoid, painter.lora), ("original", ""))

    def test_resume_temporarily_uses_the_saved_model_and_checkpoint_key(self):
        from unittest import mock
        from tests.test_draw import FakeWords

        current = Painter()
        studio = engine.Studio(FakeWords(), current, self.d)
        key = "a-different-checkpoint-key"
        pausekeep.save(key, "phases", "アタリ", {"model": "local/demo", "text": "1girl", "seeds": [5]}, {"plan": []})
        saved = mock.Mock(model="local/demo")

        def resumed(*_args, **kwargs):
            self.assertIs(studio.painter, saved)
            self.assertEqual(kwargs["pause_key"], key)
            self.assertTrue(kwargs["resume"])
            return "done", self.d / "result.png"

        with mock.patch("atelier.models.first_setup.has_image", return_value=True), \
                mock.patch.object(engine, "Painter", return_value=saved), \
                mock.patch.object(studio, "_draw_phases", side_effect=resumed):
            self.assertEqual(studio.resume_phases(key)[0], "done")

        self.assertIs(studio.painter, current)
        saved.unload.assert_called_once()


if __name__ == "__main__":
    unittest.main()
