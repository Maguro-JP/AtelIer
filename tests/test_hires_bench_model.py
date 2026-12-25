"""品質台（hires-bench）に渡した模型の名前が使えないとき、訳を言って止まること。

名前を確かめずに取りに行き、CI では模型の取得の例外の長い写しだけが残って、工程の側は「落ちたか、時間内に終わりませんでした」としか
言わなかった（Issue #706 の 28）。
"""
import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import huggingface_hub  # noqa: E402

from atelier.bench import continued, hires_bench  # noqa: E402


class ModelNameTest(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self.enterContext(mock.patch.object(huggingface_hub, "snapshot_download",
                                            side_effect=lambda repo, **_k: self.asked.append(repo)))

    def test_a_name_that_is_not_a_model_never_reaches_the_net(self):
        for name in ("None", "animagine", "", " owner/name", "owner/name/file.safetensors", "/no/such/model.safetensors", "owner/na me"):
            with self.subTest(name):
                with self.assertRaises(ValueError) as e:
                    hires_bench.fetch_painter(name)
                self.assertIn(f"「{name}」", str(e.exception))
                self.assertEqual(self.asked, [])

    def test_models_in_the_catalog_and_new_ones_are_still_fetched(self):
        """目録の全部の模型と、目録に無い Hugging Face の模型は、今まで通り取る"""
        from atelier.models.catalog import catalog_images, is_local
        for m in [m for m in catalog_images() if not is_local(m.repo)]:
            with self.subTest(m.repo):
                self.asked.clear()
                hires_bench.fetch_painter(m.repo)
                self.assertEqual(self.asked[0], m.hub)
        self.asked.clear()
        hires_bench.fetch_painter("some-owner/new_model-1.0")
        self.assertEqual(self.asked, ["some-owner/new_model-1.0"])

    def test_a_failed_fetch_names_the_model(self):
        with mock.patch.object(huggingface_hub, "snapshot_download", side_effect=OSError("401 Client Error")):
            with self.assertRaises(RuntimeError) as e:
                hires_bench.fetch_painter("some-owner/no-such-model")
        self.assertIn("some-owner/no-such-model", str(e.exception))
        self.assertIn("401 Client Error", str(e.exception))


class EndingTest(unittest.TestCase):
    """工程の終わり方の行に、台が落ちた訳を出す"""

    def said(self, out: Path) -> str:
        heard = io.StringIO()
        with contextlib.redirect_stdout(heard), mock.patch.dict(os.environ, {"GITHUB_OUTPUT": ""}):
            self.assertEqual(continued.main("state", out), 1)
        return heard.getvalue()

    def test_a_bad_name_is_told_at_the_end(self):
        """本物の経路（Actions と同じ起動の仕方）で、使えない名前の模型を渡す"""
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"BENCH_ENV": '{"BENCH_MODEL": "animagine"}', "BENCH_FAKE": ""}):
            self.assertNotEqual(continued.launch("hires_bench", Path(d)), 0)
            said = self.said(Path(d))
        self.assertIn("「animagine」", said)
        self.assertNotIn("時間内に", said)

    def test_no_record_of_the_end_is_not_called_a_timeout(self):
        """始まる前に落ちた回と、起動役ごと強制終了された回も、終わりの記録が無い。時間切れと決めつけない"""
        with TemporaryDirectory() as d:
            said = self.said(Path(d))
            self.assertIn("台は始まっていません", said)
            self.assertNotIn("時間内に", said)
            (Path(d) / "run.log").write_text("描いています\n", encoding="utf-8")
            said = self.said(Path(d))
        for words in ("終わりの記録がありません", "時間切れか", "強制終了", "描いています"):
            self.assertIn(words, said)


if __name__ == "__main__":
    unittest.main()
