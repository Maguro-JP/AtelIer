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

    def test_resume_without_failures_is_unchanged(self):
        from atelier.files import pause_keep as pausekeep
        job, drawn, _ = self.run_job({101: "ok", 102: "pause", 103: "ok"})
        self.assertEqual(drawn, [101])
        kept = pausekeep.info(job.paused)["job"]
        self.assertEqual(kept["seeds"], [102, 103])
        self.assertNotIn("failed", kept)


if __name__ == "__main__":
    unittest.main()
