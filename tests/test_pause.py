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

    def run_with(self, exc):
        # 偽の絵は線の輪郭の検品を通らないので、ほかの工程の試験と同じく輪郭は通す（通らない崩れは聞いて止まるため、再開を最後まで見られない）
        from unittest import mock
        from atelier.ai import phase_tools as pt
        p = mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})
        p.start()
        self.addCleanup(p.stop)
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
        got = phases.draw(painter, "1girl", 5, (64, 96), self.d / "k2", say=said2.append, checks=C, pause_key=k, resume=True)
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
        self.assertIsNone(pausekeep.info(k))   # 描き終えたら残した途中は消す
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

    def test_old_record_without_base_asks_before_redrawing(self):
        """前の版の一時停止の記録（土台の絵が無い）から再開すると、アタリから後は土台に直しを掛けるので続きからは描けない。
        黙って描き直さず、知らせて聞き、利用者が「構図から描き直す」を選んだときだけ白紙から描き直す。聞けないときは止める"""
        from unittest import mock
        from atelier.ai import phase_tools as pt
        from atelier.ai.engine import Stopped
        from atelier.ai.phase_plan import Plan
        p = mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})
        p.start()
        self.addCleanup(p.stop)
        C, _ = checks(False)
        painter = FailingPainter(3, membudget.MemoryDanger("危ない"))
        k = pausekeep.key("phases", "t", 5)
        with self.assertRaises(pausekeep.Paused):
            phases.draw(painter, "1girl", 5, (64, 96), self.d / "k", checks=C, pause_key=k, pause_job={"text": "t"})
        kept = pausekeep.state(k)
        self.assertGreaterEqual(Plan.load(phases.NAMES, phases.HIDDEN, kept["plan"]).current()["phase"], 2)
        kept["st"].pop("base", None)   # 前の版の記録には土台が無い
        pausekeep.save(k, "phases", "前の版", {"text": "t"}, kept)
        n0, log0 = painter.n_paint, len(painter.log)
        with self.assertRaises(Stopped):   # 聞けない（ask が無い）ときは、黙って描き直さずに止める
            phases.draw(painter, "1girl", 5, (64, 96), self.d / "k2", checks=C, pause_key=k, resume=True)
        self.assertEqual(painter.n_paint, n0)
        said = []
        got = phases.draw(painter, "1girl", 5, (64, 96), self.d / "k3", checks=C, pause_key=k, resume=True,
                          ask=lambda *a: phases.RESTART, say=said.append)
        self.assertTrue(any("土台の絵がありません" in m for m in said), said[:4])
        self.assertTrue(any("構図から描き直します" in m for m in said))
        scratch = [x for x in painter.log[log0:] if x[0] == "paint" and not x[3]]
        self.assertEqual(len(scratch), 1, painter.log)   # 白紙から描くのは、選んだ描き直しの 1 回だけ
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")

    def old_thumb_record(self, keep_raw=True, at="「サムネイル／確かめる", step=(1, "check")):
        """前の版の形にした、サムネイルの確かめで止まった一時停止の記録を作る。前の版は、サムネイルの間は土台の絵を
        st["base_raw"] に持ち（st["base"] は None。土台の検品はアタリの頭）、表のアタリには下描きの描く工程が無かった。
        keep_raw を偽にすると、土台の絵がどこにも無い記録（もっと前の版）にする。at と step で、止める工程を替える
        （at はその工程の中で出る知らせの頭、step は止まった工程の (工程の番号, 種類)）。返すのは (描き手, 検品, 鍵, 土台の絵)"""
        from unittest import mock
        from atelier.ai import phase_items as items
        from atelier.ai import phase_tools as pt
        from atelier.ai.phase_plan import Plan
        p = mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})
        p.start()
        self.addCleanup(p.stop)
        C, _ = checks(False)
        painter = Painter()
        k = pausekeep.key("phases", "old-thumb", 5)
        hit = []

        def say(m):   # 工程の中で打ち切る（検品の例外は「読めない」になるので、知らせの口で起こす）
            if not hit and m.startswith(at):
                hit.append(m)
                raise membudget.MemoryDanger("危ない")
        with self.assertRaises(pausekeep.Paused):
            phases.draw(painter, "1girl", 5, (64, 96), self.d / "k", say=say, checks=C, pause_key=k, pause_job={"text": "t"})
        kept = pausekeep.state(k)
        cur = Plan.load(phases.NAMES, phases.HIDDEN, kept["plan"]).current()
        self.assertEqual((cur["phase"], cur["kind"]), step)
        raw = kept["st"]["base"]["image"]
        kept["st"]["base"] = None
        if keep_raw:
            kept["st"]["base_raw"] = raw
        for key in ("rough", "edits", "drafted"):
            kept["st"].pop(key, None)
        kept["plan"]["steps"] = [s for s in kept["plan"]["steps"]
                                 if not (s["phase"] == 2 and (s.get("item") == items.DRAFT or s.get("item") in items.DRAFT_ITEMS))]
        pausekeep.save(k, "phases", "前の版", {"text": "t"}, kept)
        return painter, C, k, raw

    def test_old_record_paused_in_thumbnail_check_resumes_on_its_base(self):
        """前の版が「サムネイル／確かめる」で残した一時停止は、記録にある土台の絵（base_raw）を引き継いで、描き直さずに続きから描く。
        前は再開の頭の「土台の絵がありません」の見分け（アタリから後だけ）を通り抜け、サムネイルの確かめを通ったあと
        「アタリ／描く」で TypeError になって一時停止に戻り、2 回目の再開で、土台が記録にあるのに構図からの描き直しを聞いた。
        アタリから先は今の並びで積み直し、ラフから始めたアタリに下描きを 1 回描き重ねる"""
        from unittest import mock
        from atelier.ai import phase_tools as pt
        painter, C, k, raw = self.old_thumb_record()
        log0 = len(painter.log)
        said, asked = [], []
        with mock.patch.object(pt, "rough_from", wraps=pt.rough_from) as rough_from:
            got = phases.draw(painter, "1girl", 5, (64, 96), self.d / "k2", checks=C, pause_key=k, resume=True, say=said.append,
                              ask=lambda *a: asked.append(a) or phases.RESTART)
        self.assertEqual(asked, [])   # 構図からの描き直しを聞かない（土台の絵は記録にある）
        self.assertFalse(any("土台の絵がありません" in m for m in said), [m for m in said if "土台" in m])
        self.assertTrue(any("土台の絵を引き継ぎました" in m for m in said), said[:4])
        self.assertFalse([x for x in painter.log[log0:] if x[0] == "paint" and not x[3]], painter.log[log0:])   # 白紙から描き直さない
        # アタリのラフは、引き継いだ土台の絵そのものから抜く
        self.assertIn(raw.tobytes(), [c.args[0].tobytes() for c in rough_from.call_args_list])
        steps = [r["name"] for r in got["plan"]]
        self.assertEqual(steps.count("アタリ／描く 下描き"), 1, [s for s in steps if s.startswith("アタリ")])
        self.assertIn("アタリ／確かめる 下描きのずれ", steps)
        self.assertEqual([phases.NAMES.index(r["phase"]) for r in got["history"]], list(range(len(phases.PHASES))))
        self.assertIsNone(pausekeep.info(k))

    def test_old_record_paused_at_atari_entry_resumes_on_its_base(self):
        """前の版が「アタリ／描く」で残した一時停止（土台の絵は base_raw にあり、アタリはまだ描いていない）も、土台の絵を引き継いで
        続きから描く。前は土台の絵が記録にあるのに「土台の絵がありません」と出て、構図からの描き直しを聞いた
        （聞けなければ止まった）。アタリから先は今の並びで積み直し、下描きを 1 回描き重ねる"""
        painter, C, k, _raw = self.old_thumb_record(at="アタリのガイドは", step=(2, "draw"))
        log0 = len(painter.log)
        said = []
        got = phases.draw(painter, "1girl", 5, (64, 96), self.d / "k2", checks=C, pause_key=k, resume=True, say=said.append)
        self.assertFalse(any("土台の絵がありません" in m for m in said), [m for m in said if "土台" in m])
        self.assertTrue(any("土台の絵を引き継ぎました" in m for m in said), said[:4])
        self.assertFalse([x for x in painter.log[log0:] if x[0] == "paint" and not x[3]], painter.log[log0:])   # 白紙から描き直さない
        steps = [r["name"] for r in got["plan"]]
        self.assertEqual(steps.count("アタリ／描く 下描き"), 1, [s for s in steps if s.startswith("アタリ")])
        self.assertEqual(steps.count("アタリ／描く"), 1, [s for s in steps if s.startswith("アタリ")])   # 入り口を 2 度描かない
        self.assertEqual([phases.NAMES.index(r["phase"]) for r in got["history"]], list(range(len(phases.PHASES))))
        self.assertIsNone(pausekeep.info(k))

    def test_old_record_without_any_base_in_thumbnail_check_asks(self):
        """土台の絵がどこにも無い記録は、サムネイルの確かめで止まった物でも、再開の頭で知らせて聞く。
        前は見分けが「アタリから後」だけだったので、サムネイルの確かめを通ってからアタリの入り口で落ちた"""
        from atelier.ai.engine import Stopped
        painter, C, k, _raw = self.old_thumb_record(keep_raw=False)
        log0 = len(painter.log)
        with self.assertRaises(Stopped):   # 聞けない（ask が無い）ときは、黙って描き直さずに止める
            phases.draw(painter, "1girl", 5, (64, 96), self.d / "k2", checks=C, pause_key=k, resume=True)
        self.assertEqual(len(painter.log), log0)   # 止めるまでに何も描かない
        said = []
        got = phases.draw(painter, "1girl", 5, (64, 96), self.d / "k3", checks=C, pause_key=k, resume=True,
                          ask=lambda *a: phases.RESTART, say=said.append)
        self.assertTrue(any("土台の絵がありません" in m for m in said), said[:4])
        scratch = [x for x in painter.log[log0:] if x[0] == "paint" and not x[3]]
        self.assertEqual(len(scratch), 1, painter.log[log0:])   # 白紙から描くのは、選んだ描き直しの 1 回だけ
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")

    def test_memory_danger_pauses_and_resumes_same_phase(self):
        self.run_with(membudget.MemoryDanger("危ない"))

    def test_timeout_pauses_and_resumes_same_phase(self):
        self.run_with(TimeoutError("時間切れ"))

    def test_atari_resumes_from_the_saved_thumbnail(self):
        """アタリの下描きで一時停止したら、再開しても同じラフに描き重ねる（一時停止をまたいで別の絵から描き直さない）。
        下描きを描き重ねるのは、サムネイルで土台から抜いたラフに、アタリの直し（土台の囲みの中・変形）を入れた「直し終えたラフ」。
        直しが入っていればサムネイルそのものとは違うので、一時停止の控えに残したラフと、止まる前に渡した絵とで比べる"""
        from unittest import mock
        from atelier.ai import phase_tools as pt

        class AtariPainter(Painter):
            paused = False
            before = None   # 止まる前の下描きに渡した絵

            def refine(self, prompt, seed, image, **kwargs):
                if not self.paused:
                    self.paused = True
                    self.before = image.tobytes()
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
            rough = kept["st"]["rough"]
            log0 = len(painter.log)
            with mock.patch.object(painter, "refine", wraps=painter.refine) as refine:
                phases.draw(*args, checks=c, pause_key=key, resume=True)

        self.assertEqual(refine.call_args_list[0].args[2].tobytes(), rough.tobytes())   # 控えのラフから描き重ねる
        self.assertEqual(refine.call_args_list[0].args[2].tobytes(), painter.before)    # 止まる前と同じ絵
        self.assertFalse([x for x in painter.log[log0:] if x[0] == "paint" and not x[3]], painter.log[log0:])   # 白紙から描き直さない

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
        from tests.test_atari_first import base_checks
        from tests.test_draw import FakeWords
        from tests.test_phases import CLEAN_HAND
        from tests.test_uifix import app

        class AtariPainter(Painter):
            def __init__(self):
                super().__init__()
                self.roughs = []

            def refine(self, prompt, seed, image, **_kwargs):
                self.roughs.append(image.tobytes())
                if len(self.roughs) == 1:
                    raise TimeoutError("アタリの処理が時間切れ")
                return image.copy()

        def wait_for_job():
            end = time.monotonic() + 25
            while w.thread is not None and time.monotonic() < end:
                a.processEvents()
                time.sleep(0.01)
            self.assertIsNone(w.thread)

        painter = AtariPainter()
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
            C = base_checks(lambda _im: dict(CLEAN_HAND))
            with ExitStack() as patches:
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
            self.assertEqual(painter.roughs[1], thumb)
            self.assertEqual(pausekeep.listing(), [])
        finally:
            w.settings.set("draw_way", original[0])
            w.settings.set("phase_confirm", original[1])
            w.dirty = False
            w.close()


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
