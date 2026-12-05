"""本物の模型の台（precise-real・precise-fast）が、アプリと同じ思考の模型で頼みの一部かを判断して測るか。
台には言葉の模型が入っておらず、頼んだ制服の部品（スカート・上着）が、アプリでは判断される所で、
全部「頼んでいない物」として数えられていた（B-178、本物の回 47524766270 の直しの記録 12 件が全部「思考の模型が無い」）"""
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def _steps(name: str, job: str) -> list[dict]:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))["jobs"][job]["steps"]


class WorkflowThinkerTest(unittest.TestCase):
    def test_both_benches_fetch_the_app_default_words_model_into_llm_home_with_a_cache(self):
        for name, job in (("precise-real.yml", "precise-real"), ("precise-fast.yml", "precise-fast")):
            with self.subTest(name):
                steps = _steps(name, job)
                bench = next(i for i, s in enumerate(steps) if "atelier.bench.phase_bench" in str(s.get("run", ""))
                             and "--" not in str(s.get("run", "")))
                fetch = [i for i, s in enumerate(steps) if "phase_bench --fetch-words" in str(s.get("run", ""))]
                self.assertEqual(len(fetch), 1, f"{name}: 思考の模型を取る段が無い")
                self.assertLess(fetch[0], bench, f"{name}: 思考の模型を、描く前に取っていない")
                # 置き場はアプリと同じ決まり（LLM_HOME）で、描く段と同じ所
                self.assertEqual(steps[fetch[0]]["env"]["LLM_HOME"], steps[bench]["env"]["LLM_HOME"])
                caches = [s for s in steps[:fetch[0]] if str(s.get("uses", "")).startswith("actions/cache")]
                self.assertEqual(len(caches), 1, f"{name}: 思考の模型の取得が cache に入っていない")
                self.assertIn("llm/gguf", caches[0]["with"]["path"])
                # どの模型かは workflow に書き込まず、アプリのコードから決めた名前を cache の鍵にする
                self.assertIn("steps.words.outputs.file", caches[0]["with"]["key"])
                self.assertTrue(any(s.get("id") == "words" and "phase_bench --words-model" in str(s.get("run", ""))
                                    for s in steps[:fetch[0]]), f"{name}: 模型をコードで決める段が無い")


class WordsModelTest(unittest.TestCase):
    def test_words_model_is_what_a_new_user_gets(self):
        """初めての設定（first_setup の chosen）と乗り換え（upgrade_models）が使う、推奨の一覧の点のいちばん高い物"""
        from atelier.bench import phase_bench
        from atelier.models.catalog import offered_words
        self.assertEqual(phase_bench.words_model(), offered_words()[0])

    def test_fetch_words_puts_the_model_where_the_app_finds_it(self):
        from atelier.bench import phase_bench
        from atelier.files import paths
        m = phase_bench.words_model()
        got = []
        with TemporaryDirectory() as d, mock.patch.object(paths, "GGUF", Path(d) / "gguf"), \
                mock.patch.object(phase_bench, "_remote_size", lambda url: 4), \
                mock.patch("atelier.files.fetch_file.fetch_resumable",
                           lambda url, dest, total=0, **k: (got.append(url), Path(dest).write_bytes(b"GGUF"))):
            path = phase_bench.fetch_words()
            self.assertEqual(path, Path(d) / "gguf" / m.file)
            self.assertTrue(path.is_file())
            self.assertEqual(got, [m.url])
            phase_bench.fetch_words()   # 取ってあれば取り直さない（cache から戻した回）
            self.assertEqual(got, [m.url])


class FakeModel:
    def __init__(self, path, replies):
        self.path, self.replies = Path(path), list(replies)

    def ready(self):
        return True

    def ask(self, *a, **k):
        return self.replies.pop(0)


def _fakes(d):
    return [mock.patch("atelier.ai.engine.Painter", lambda *a, **k: object()),
            mock.patch("huggingface_hub.snapshot_download", lambda *a, **k: None),
            mock.patch("atelier.qc.request_check._tagger", lambda *a, **k: None),
            mock.patch("atelier.qc.hand_check.ensure_models", lambda *a, **k: None),
            mock.patch("atelier.qc.hand_check.ensure_feet_model", lambda *a, **k: None),
            mock.patch("atelier.qc.parts.fetch", lambda *a, **k: None)]


class BenchRecordTest(unittest.TestCase):
    def test_bench_json_records_the_thinker_and_its_belong_answers(self):
        from atelier.ai import thinker
        from atelier.bench import phase_bench
        from atelier.qc import request_check

        class FakeStudio:
            def __init__(self, words, painter, out):
                self.out, self.last_phases, self.last_passed, self.last_asked = Path(out), None, False, None

            def draw(self, prompt, seed, on_status=None, size=None, on_preview=None):
                # Pro モードの検品が、頼んでいない物の候補を思考の模型に聞く（2 回目は形に合わない答え）
                request_check.judged_extras(prompt, ["skirt", "jacket", "cat"])
                request_check.judged_extras(prompt, ["blazer"])
                self.out.mkdir(parents=True, exist_ok=True)
                path = self.out / "got.png"
                Image.new("RGB", (8, 8), "white").save(path)
                return prompt, path

        model = FakeModel("/x/Qwen3.5-2B-Q4_K_M.gguf", ['["skirt", "jacket"]', "わかりません"])
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"BENCH_WAYS": "phases"}), \
                mock.patch("atelier.ai.engine.Studio", FakeStudio), \
                mock.patch.object(thinker, "_default_model", lambda: model), \
                mock.patch.object(phase_bench, "final_check", lambda *a, **k: {}):
            for p in _fakes(d):
                p.start()
            try:
                phase_bench.run(Path(d))
            finally:
                mock.patch.stopall()
            got = json.loads((Path(d) / "bench.json").read_text(encoding="utf-8"))["thinker"]
        self.assertEqual(got["model"], "Qwen3.5-2B-Q4_K_M.gguf")
        self.assertEqual(got["belong_asked"], 2)        # 頼みの一部かを聞いた回数
        self.assertEqual(got["belong_items"], 4)        # 聞いた物の数
        self.assertEqual(got["belong_yes"], 2)          # 一部と答えた数
        self.assertEqual(got["belong_undecided"], 1)    # 判断できなかった回数
        self.assertEqual(got["belong"][0]["belong"], ["jacket", "skirt"])

    def test_bench_json_counts_the_inventory_and_multiplicity_questions_too(self):
        """同じ request_check.check の中で、棚卸し（judge_inventory）と重複（judge_multiplicity）も思考の模型に
        頼みの一部かを聞いている。judge_belong だけを数えると、聞いた回数と判断できなかった回数が実際より少なくなった
        （回 47564902241 の same: 記録の判断できなかった回数 1、棚卸しの判断できなかった絵がもう 1 枚）"""
        from atelier.ai import thinker
        from atelier.bench import phase_bench
        from atelier.qc import request_check

        class Tagger:
            def inventory(self, tags, got):
                return ["chair", "shoes"]

        class FakeStudio:
            def __init__(self, words, painter, out):
                self.out, self.last_phases, self.last_passed, self.last_asked = Path(out), None, False, None

            def draw(self, prompt, seed, on_status=None, size=None, on_preview=None):
                request_check.judged_extras(prompt, ["skirt"])                        # 一部と答える
                request_check.inventory_of(Tagger(), prompt, {})                      # shoes を一部と答える
                request_check.inventory_of(Tagger(), prompt, {})                      # 形に合わない答え
                request_check.duplicates_of(Tagger(), prompt, {}, cands=["sword"])    # 一部でない
                self.out.mkdir(parents=True, exist_ok=True)
                path = self.out / "got.png"
                Image.new("RGB", (8, 8), "white").save(path)
                return prompt, path

        model = FakeModel("/x/Qwen3.5-2B-Q4_K_M.gguf", ['["skirt"]', '["shoes"]', "わかりません", "[]"])
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"BENCH_WAYS": "phases"}), \
                mock.patch("atelier.ai.engine.Studio", FakeStudio), \
                mock.patch.object(thinker, "_default_model", lambda: model), \
                mock.patch.object(phase_bench, "final_check", lambda *a, **k: {}):
            for p in _fakes(d):
                p.start()
            try:
                phase_bench.run(Path(d))
            finally:
                mock.patch.stopall()
            got = json.loads((Path(d) / "bench.json").read_text(encoding="utf-8"))["thinker"]
        self.assertEqual((got["belong_asked"], got["belong_items"], got["belong_yes"], got["belong_undecided"]), (1, 1, 1, 0))
        self.assertEqual((got["inventory_asked"], got["inventory_items"], got["inventory_yes"], got["inventory_undecided"]),
                         (2, 4, 1, 1))
        self.assertEqual(got["inventory"][0], {"items": ["chair", "shoes"], "belong": ["shoes"]})
        self.assertEqual((got["multiplicity_asked"], got["multiplicity_items"], got["multiplicity_yes"],
                          got["multiplicity_undecided"]), (1, 1, 0, 0))
        # 3 つの聞き方を合わせた数（頼みの一部かを聞いた回数・聞いた物・一部と答えた数・判断できなかった回数）
        self.assertEqual((got["asked"], got["items"], got["yes"], got["undecided"]), (4, 6, 2, 1))

    def test_bench_json_says_when_there_is_no_thinker(self):
        from atelier.ai import thinker
        from atelier.bench import phase_bench
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"BENCH_WAYS": "mends"}), \
                mock.patch.object(thinker, "_default_model", lambda: None), \
                mock.patch.object(phase_bench, "run_mends", lambda *a, **k: {"way": "mends", "rows": {}}):
            for p in _fakes(d):
                p.start()
            try:
                phase_bench.run(Path(d))
            finally:
                mock.patch.stopall()
            got = json.loads((Path(d) / "bench.json").read_text(encoding="utf-8"))["thinker"]
        self.assertIsNone(got["model"])
        self.assertEqual(got["belong_asked"], 0)

    def test_draws_way_runs_the_request_check_on_each_picture(self):
        """描く組（draws）は検品をしないので、頼みの一部かを一度も聞かなかった。工程ごとの絵と最後の絵に
        頼んだ物の検品だけを掛け、残った頼んでいない物と一部と判断された物を残す"""
        from atelier.ai import phases
        from atelier.bench import phase_bench
        from atelier.qc import request_check
        seen = []

        def fake_draw(painter, prompt, seed, size, keep, **k):
            Path(keep).mkdir(parents=True, exist_ok=True)
            img = Path(keep) / "03-アタリ.png"
            Image.new("RGB", (8, 8), "white").save(img)
            return {"phases": [{"phase": "アタリ", "seconds": 1.0, "image": str(img)}], "image": Image.new("RGB", (8, 8)),
                    "history": [], "left": []}

        def fake_check(path, prompt, fetch=False, model="auto"):
            seen.append(Path(path).name)
            return {"readable": True, "missing": [], "extra": ["cat"], "belong": ["skirt"], "judged": True,
                    "inventory": [], "inv_belong": ["smile"], "inv_judged": True}

        with TemporaryDirectory() as d, \
                mock.patch.object(phases, "draw", fake_draw), \
                mock.patch.object(request_check, "check", fake_check):
            got = phase_bench.run_draws(Path(d), mock.Mock(paint=lambda *a, **k: Image.new("RGB", (8, 8))), "1girl", 7, (8, 8))
        self.assertEqual(seen, ["03-アタリ.png", "final.png", "one.png"])
        self.assertEqual(got["request"][0], {"file": "03-アタリ.png", "readable": True, "extra": ["cat"], "belong": ["skirt"],
                                             "judged": True, "inventory": [], "inv_belong": ["smile"], "inv_judged": True,
                                             "missing": []})


if __name__ == "__main__":
    unittest.main()
