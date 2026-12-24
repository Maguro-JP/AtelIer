"""複数枚を描く途中で一時停止したとき、再開の範囲が止まった枚から先だけになるかを見る（#524）。

前は再開の範囲を描けた枚数から数えたので、先に 1 枚が描けずに飛ばされていると、保存済みの枚まで再開の範囲に入り、
再開で同じ種をもう一度描いていた。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402


class PauseRangeTest(unittest.TestCase):
    def setUp(self):
        from atelier.files import pause_keep as pausekeep
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        pausekeep.ROOT = Path(d.name) / "paused"
        self.addCleanup(setattr, pausekeep, "ROOT", None)

    def run_job(self, outcomes):
        """outcomes は種ごとの結果。"ok" は描けた枚、"fail" は描けなかった枚、"pause" はメモリ・時間の打ち切り"""
        from atelier.app.window.jobs import Job
        from atelier.files import pause_keep as pausekeep
        job = Job(Studio(FakeWords(), FakePainter(), Path(".")), "騎士", list(outcomes))
        drawn, failed = [], []
        job.one.connect(lambda p, path: drawn.append(int(path)))
        job.failed.connect(failed.append)

        def draw_one(seed):
            kind = outcomes[seed]
            if kind == "fail":
                raise RuntimeError("描けない枚")
            if kind == "pause":
                raise pausekeep.Paused("メモリが足りず一時停止しました")
            job.one.emit("p", str(seed))
        job._draw_one = draw_one
        job._run_job()
        return job, drawn, failed

    def test_resume_starts_at_paused_seed_not_saved_one(self):
        from atelier.files import pause_keep as pausekeep
        job, drawn, failed = self.run_job({101: "fail", 102: "ok", 103: "pause", 104: "ok"})
        self.assertEqual(drawn, [102])
        self.assertTrue(failed and "一時停止" in failed[0], failed)
        kept = pausekeep.info(job.paused)["job"]
        self.assertEqual(kept["seeds"], [103, 104], "保存済みの 102 を再開の範囲に入れている")
        self.assertEqual(kept.get("failed"), [101], "先に描けなかった 101 を、保存済みと分けて残していない")

    def pro_job(self, seeds, outcomes, **kw):
        """Pro で seeds を描く 1 回分。outcomes は種ごとの結果で、"pause" はその枚の工程の記録を残して止まる。返すのは仕事と、描き方の記録"""
        from unittest.mock import patch
        from atelier.ai import phases
        from atelier.app.window.jobs import Job
        from atelier.files import pause_keep as pausekeep
        from PIL import Image
        studio = Studio(FakeWords(), FakePainter(), pausekeep.ROOT.parent)
        studio.way = "phases"
        job = Job(studio, "騎士", seeds, size=(64, 96), **kw)
        ran, real = [], phases.draw

        def draw(*a, **k):
            seed = a[2]
            ran.append((seed, k["resume"], k["pause_key"]))
            if k["resume"]:
                return real(*a, **k)
            if outcomes[seed] == "pause":
                pausekeep.save(k["pause_key"], "phases", f"種 {seed} の途中", k["pause_job"], {"plan": {}, "st": {}})
                raise pausekeep.Paused("一時停止しました", k["pause_key"])
            return {"image": Image.new("RGB", (64, 96), "white"), "phases": [], "plan": [], "left": [], "checked": True, "complete": True,
                    "asked": None, "total": 1, "need": 1, "fixes": 0, "backs": 0, "remaining": [], "base": {}, "final_check": {},
                    "history": [], "gate": [], "final_severity": None}
        failed = []
        job.failed.connect(failed.append)
        with patch.object(phases, "draw", draw):
            job._run_job()
        return job, ran, failed

    def test_pro_pause_keeps_the_images_not_started_yet(self):
        """B-691: Pro で複数枚を描く途中で止まると、止まった枚の工程の記録だけが残り、まだ描いていない枚が消えた"""
        from atelier.files import pause_keep as pausekeep
        job, ran, _ = self.pro_job([101, 102, 103, 104], {101: "ok", 102: "pause"})
        self.assertEqual([seed for seed, *_ in ran], [101, 102])
        self.assertEqual(pausekeep.info(job.paused)["kind"], "phases")
        rows = pausekeep.listing()
        self.assertEqual([(r["kind"], r["job"]["seeds"]) for r in rows], [("phases", [102]), ("draw", [103, 104])],
                         "止まった枚を先に出し、残りの枚も続きに残す")

    def test_the_kept_images_remember_the_rough_and_the_reference(self):
        """B-693: ラフ・参考画像を元にした回の続きの記録に元の絵が入らず、再開した枚がラフを無視した別の絵になった"""
        from atelier.files import pause_keep as pausekeep
        from PIL import Image
        rough, look = Image.new("RGB", (64, 96), "red"), Image.new("RGB", (32, 32), "blue")
        self.pro_job([1, 2, 3], {1: "ok", 2: "pause"}, base=rough, strength=0.5, reference=look, ref_scale=0.3)
        rest = next(r for r in pausekeep.listing() if r["kind"] == "draw")
        self.assertEqual(rest["job"]["seeds"], [3])
        self.assertEqual((rest["job"]["given"], rest["job"]["strength"], rest["job"]["ref_scale"]), (["base", "reference"], 0.5, 0.3))
        kept = pausekeep.state(rest["key"])
        self.assertEqual((kept["base"].tobytes(), kept["reference"].tobytes()), (rough.tobytes(), look.tobytes()))

    def test_pro_resumes_images_that_have_no_stage_record(self):
        """B-692: 工程に入る前に止まった回・残りの枚の記録は、Pro で再開しても「工程が読めない」と断られ、いつまでも描けなかった"""
        from atelier.files import pause_keep as pausekeep
        for outcomes, left in (({103: "ok", 104: "ok"}, []), ({103: "pause"}, [("phases", [103]), ("draw", [104])]),
                               ({103: "ok", 104: "pause"}, [("phases", [104])])):
            with self.subTest(outcomes=outcomes):
                for r in pausekeep.listing():
                    pausekeep.clear(r["key"])
                pausekeep.save("rest", "draw", "残り", {"text": "騎士", "seeds": [103, 104], "size": [64, 96]})
                from unittest.mock import patch
                from atelier.app.window import jobs
                real = jobs.Job.__init__

                def init(job, *a, **k):
                    real(job, *a, **k)
                    job.resume_key = "rest"   # 窓の resume_paused と同じ
                with patch.object(jobs.Job, "__init__", init):
                    _job, ran, failed = self.pro_job([103, 104], outcomes, resume=True)
                self.assertFalse(any(resume for _seed, resume, _k in ran), failed)
                self.assertEqual([(r["kind"], r["job"]["seeds"]) for r in pausekeep.listing()], left)

    def test_resume_without_failures_is_unchanged(self):
        from atelier.files import pause_keep as pausekeep
        job, drawn, _ = self.run_job({101: "ok", 102: "pause", 103: "ok"})
        self.assertEqual(drawn, [101])
        kept = pausekeep.info(job.paused)["job"]
        self.assertEqual(kept["seeds"], [102, 103])
        self.assertNotIn("failed", kept)


if __name__ == "__main__":
    unittest.main()
