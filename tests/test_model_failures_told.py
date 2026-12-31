"""模型を取る・読む・描く途中の失敗が、黙って消えたり、取れた物まで失敗に見えたりしないことの試験（帳簿 B-887）。"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402


class ModelFailuresToldTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_missing_sketch_part_does_not_stop_the_word_model(self):
        from atelier.models import first_setup as fs
        SKETCH = fs.SKETCH
        import huggingface_hub
        family = next(iter(SKETCH))
        model = SimpleNamespace(name="試験", hub="a/b", repo="a/b", gb=1.0, files={}, file="", family=family, variant=None)

        def download(repo, **_k):
            if repo == SKETCH[family][0]:
                raise OSError("届かない")
            return str(self.root)
        got = []
        fetcher = fs.Fetcher()
        fetcher.finished.connect(got.append)
        with mock.patch.object(huggingface_hub, "snapshot_download", download), mock.patch.object(fs, "ensure_shared"), \
                mock.patch.object(fs, "engine_ready", lambda: True), mock.patch.object(fs, "check_room"), \
                mock.patch.object(fs, "HUB", self.root), mock.patch.object(fetcher, "_words") as words:
            fetcher._run(model, SimpleNamespace(repo="c/d"), False, False)
        words.assert_called_once()
        self.assertEqual(got, [""])   # 本体は取れている
        self.assertEqual(len(fetcher.qc_failed), 1)
        self.assertIn("ラフから描く部品", fetcher.qc_failed[0])

    def test_a_file_that_is_not_gguf_is_not_a_word_model(self):
        import sys
        from atelier.ai import engine
        p = self.root / "a.gguf"
        painter = SimpleNamespace(ready=lambda: True, model="試験")
        parts = {n: sys.modules.get(n) or SimpleNamespace() for n in ("torch", "diffusers", "llama_cpp")}
        for data, ok in ((b"", False), (b"<html>", False), (b"GGUF\x03", True)):
            p.write_bytes(data)
            self.assertEqual(engine.Words(p).readable(), ok)
            with mock.patch.dict(sys.modules, parts):   # 部品は入っている物として、言葉の模型のファイルだけを見る
                self.assertEqual(engine.check(painter, engine.Words(p))["words"], ok, data)

    def test_stopped_pictures_do_not_replace_each_other(self):
        from atelier.ai import engine
        from atelier.files import storage
        p = engine.Painter.__new__(engine.Painter)
        p.partial_dir, p._last_latents = self.root, SimpleNamespace(ndim=4, shape=(1, 4, 8, 8))
        with mock.patch.object(engine, "latent_preview", lambda *a, **k: Image.new("RGB", (8, 8))):
            first, second = (p._save_partial((64, 64), SimpleNamespace(family="sdxl")) for _ in range(2))
        self.assertNotEqual(first, second)
        self.assertTrue(first.is_file() and second.is_file())
        self.assertTrue(storage.is_unfinished(first, {}) and storage.is_unfinished(second, {}))

    def test_little_memory_before_decoding_splits_the_work(self):
        from atelier.ai.engine import Painter
        for level, calls in (("ok", 0), ("near", 1), ("danger", 1)):
            p = Painter.__new__(Painter)
            p._watch, p.on_note, vae = SimpleNamespace(level=level), None, mock.Mock()
            p._ease_decode(vae)
            self.assertEqual(vae.enable_tiling.call_count, calls)

    def test_a_stage_that_fails_tells_why(self):
        from atelier.ai import two_stage
        with self.assertRaises(RuntimeError) as e:
            two_stage._stage("構図", ["compose", "a", "数でない", "m", "8", "8", str(self.root / "c.png")])
        self.assertIn("構図の段が止まりました", str(e.exception))
        self.assertIn("ValueError", str(e.exception))

    def test_the_time_lapse_never_goes_back_to_white_paper(self):
        from atelier.paint import timelapse
        rec = timelapse.Recorder()
        rec.begin_job()
        rec.add(Image.new("RGB", (32, 32), (60, 0, 0)))
        self.assertEqual(rec.end_job(Image.new("RGB", (32, 32), "blue")), "preview")
        self.assertEqual(len(rec.frames), 2)

    def test_thinning_keeps_where_the_job_began(self):
        from atelier.paint import timelapse
        rec = timelapse.Recorder()
        with mock.patch.object(timelapse, "MAX_FRAMES", 10):
            for k in range(9):
                rec.add(Image.new("RGB", (8, 8), (k, 0, 0)))
            rec.begin_job()
            for k in range(3):   # 途中で間引かれる
                rec.add(Image.new("RGB", (8, 8), (0, 9 + k, 0)))
            self.assertEqual(rec.end_job(Image.new("RGB", (8, 8), "blue")), "preview")


if __name__ == "__main__":
    unittest.main()
