"""測る台（atelier/bench/phase_bench.py）の BENCH_THINKER の分かれ道。模型は使わず、取得は偽物で確かめる。

確かめること: BENCH_THINKER が無いときは何もしない（今までの台と同じ）。あるときは、初めての起動と同じ取得（Fetcher.run）を
目録の推奨で点の一番高い言葉の模型で呼び、そのあと thinker._default_model() が取った模型を返す（thinker を差し替えない）。
判断を包んで数える仕組みが、判断できた回と判断できなかった回を分けて数える。
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402

TMP = tempfile.mkdtemp()
# 設定の置き場を一時の場所に向ける（利用者の設定を読まない・書かない）。Linux の既定の形は ini なので setPath が効く
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, TMP)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, TMP)

from atelier.ai import engine, thinker  # noqa: E402
from atelier.bench import phase_bench  # noqa: E402
from atelier.files import paths  # noqa: E402
from atelier.models import first_setup  # noqa: E402
from atelier.models.catalog import offered_words  # noqa: E402


class FakeFetcher:
    """初めての起動の Fetcher の代わり。呼ばれた模型を覚え、模型のファイルを置き場に作る"""
    made = []

    def __init__(self, where: Path):
        from PySide6.QtCore import QObject, Signal

        class Sig(QObject):
            progress = Signal(str, int)
            finished = Signal(str)
        self.sig = Sig()
        self.progress, self.finished = self.sig.progress, self.sig.finished
        self.where = where

    def run(self, image, words, update=False, qc=True):
        FakeFetcher.made.append((image, words, qc))
        (self.where / words.file).write_bytes(b"gguf")
        self.finished.emit("")


class UseThinker(unittest.TestCase):
    def setUp(self):
        engine._LOADED.clear()
        FakeFetcher.made = []
        self.gguf = Path(tempfile.mkdtemp(dir=TMP))
        store = QSettings(str(Path(TMP) / f"s{id(self)}.ini"), QSettings.IniFormat)
        from atelier.app.settings import Settings
        self.settings = Settings(store)
        self.patches = [mock.patch.object(paths, "llm_dirs", lambda: [self.gguf]),
                        mock.patch.object(first_setup, "llm_target", lambda: self.gguf),
                        mock.patch.object(first_setup, "llm_lib_ready", lambda: True),
                        mock.patch.object(first_setup, "Fetcher", lambda: FakeFetcher(self.gguf)),
                        mock.patch.object(engine.Words, "ask", lambda self_, *a, **k: "OK")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_without_flag_does_nothing(self):
        self.assertIsNone(phase_bench.use_thinker(self.settings, env={"ATELIER_FETCH": "1"}))
        self.assertEqual(FakeFetcher.made, [])
        self.assertIsNone(thinker._default_model())   # 模型が無いので、今までの台と同じく判断できない

    def test_with_flag_fetches_default_and_thinker_uses_it(self):
        info = phase_bench.use_thinker(self.settings, env={"BENCH_THINKER": "1", "ATELIER_FETCH": "1"})
        best = offered_words()[0]
        self.assertEqual(len(FakeFetcher.made), 1)
        image, words, qc = FakeFetcher.made[0]
        self.assertIsNone(image)
        self.assertEqual(words.file, best.file)
        self.assertTrue(info["ready"], info)
        self.assertEqual((info["model"], info["file"]), (best.name, best.file))
        w = thinker._default_model()
        self.assertIsNotNone(w)
        self.assertEqual(Path(w.path), self.gguf / best.file)
        self.assertEqual(self.settings.store.value("words_model"), str(self.gguf / best.file))

    def test_with_flag_but_no_fetch_does_not_download(self):
        info = phase_bench.use_thinker(self.settings, env={"BENCH_THINKER": "1"})
        self.assertEqual(FakeFetcher.made, [])
        self.assertFalse(info["ready"])
        self.assertIn("ATELIER_FETCH", info["error"])


class CountThinker(unittest.TestCase):
    def setUp(self):
        self.keep = {n: getattr(thinker, n) for n in phase_bench.THINKER_JUDGES}

    def tearDown(self):
        for n, f in self.keep.items():
            setattr(thinker, n, f)

    def test_counts_judged_none_and_empty(self):
        class Model:
            def ask(self, *a, **k):
                return '["skirt"]'
        calls = {}
        phase_bench.count_thinker(calls)
        phase_bench.count_thinker(calls)   # 2 回包んでも 1 回だけ数える
        self.assertEqual(thinker.judge_belong("school uniform", ["skirt", "bag"], model=Model()), {"skirt"})
        self.assertIsNone(thinker.judge_belong("school uniform", ["skirt"], model=None))
        self.assertEqual(thinker.judge_belong("school uniform", [], model=Model()), set())
        row = calls["judge_belong"]
        self.assertEqual((row["calls"], row["judged"], row["none"], row["empty"], row["errors"]), (3, 1, 1, 1, 0))


class DrawsInOneRun(unittest.TestCase):
    def test_run_draws_opens_one_run_like_the_app(self):
        # 台の draws・pixels も、アプリ（Studio._draw_phases）と同じく 1 回の描画の間だけ判断を覚える道で描く
        from atelier.ai import phases
        seen = []

        def draw(*a, **k):
            seen.append(thinker.run_depth())
            raise RuntimeError("ここで止める")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(phases, "draw", draw):
            with self.assertRaises(RuntimeError):
                phase_bench.run_draws(Path(d), object(), "1girl", 1, (64, 96), "pixels")
        self.assertEqual(seen, [1])
        self.assertEqual(thinker.run_depth(), 0)


if __name__ == "__main__":
    unittest.main()
