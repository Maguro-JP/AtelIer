"""本物の模型の台（atelier/bench/phase_bench.py）が、Pro モードの回で窓へ渡る絵を数えて残すか。
台が on_preview を渡していなかったので、本物の回で筆が何分も動かなくても、記録に何も残らず見つからなかった"""
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image


class ShownTest(unittest.TestCase):
    def test_phases_run_records_what_reaches_the_window(self):
        from atelier.ai import phases
        from atelier.bench import phase_bench

        class FakeStudio:
            """本物の回の形: 途中の絵が何枚も届き、線画より前の工程の絵は届かず、崩れを残して終わる"""
            def __init__(self, words, painter, out):
                self.out, self.last_phases, self.last_passed, self.last_asked = Path(out), None, False, None

            def draw(self, prompt, seed, on_status=None, size=None, on_preview=None, on_base=None):
                if on_preview is not None:
                    for _ in range(12):
                        on_preview(Image.new("RGB", (8, 8)))   # 模型の途中の絵
                    base = Image.new("RGB", (8, 8))
                    base.info[phases.BASE_TAG] = True
                    on_preview(base)
                    for name in ("線画", "下塗り"):
                        img = Image.new("RGB", (8, 8))
                        img.info[phases.PHASE_TAG] = {"phase": name, "no": 1, "need": 2, "total": 1}
                        on_preview(img)
                self.out.mkdir(parents=True, exist_ok=True)
                path = self.out / "got.png"
                Image.new("RGB", (8, 8), "white").save(path)
                return prompt, path

        with TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"BENCH_WAYS": "phases"}), \
                mock.patch("atelier.ai.engine.Studio", FakeStudio), \
                mock.patch("atelier.ai.engine.Painter", lambda *a, **k: object()), \
                mock.patch("huggingface_hub.snapshot_download", lambda *a, **k: None), \
                mock.patch("atelier.qc.request_check._tagger", lambda *a, **k: None), \
                mock.patch("atelier.qc.hand_check.ensure_models", lambda *a, **k: None), \
                mock.patch("atelier.qc.hand_check.ensure_feet_model", lambda *a, **k: None), \
                mock.patch("atelier.qc.parts.fetch", lambda *a, **k: None), \
                mock.patch.object(phase_bench, "final_check", lambda *a, **k: {}):
            phase_bench.run(Path(d))
            row = json.loads((Path(d) / "bench.json").read_text(encoding="utf-8"))["runs"][0]
        shown = row["summary"]["shown"]
        self.assertEqual(shown["phases"], ["線画", "下塗り"])   # 窓が筆で置く工程の絵
        self.assertEqual(shown["previews"], 12)                 # 模型の途中の絵（土台の絵は窓が出さないので数えない）
        self.assertIsNotNone(shown["first_minutes"])


class DrawStatusTest(unittest.TestCase):
    def test_every_redraw_is_kept_even_when_it_is_not_taken(self):
        """検品が捨てた描き直しも残す。残らないと、手が直らない原因が絵か検品かを見分けられない"""
        import tempfile
        from pathlib import Path

        from PIL import Image

        from atelier.bench.continued import Timed

        class Painter:
            def redraw(self, prompt, seed, image, mask, on_step=None, strength=None):
                return image

        with tempfile.TemporaryDirectory() as d:
            painter = Timed(Painter(), Path(d) / "redraws")
            for strength in (.45, .5):
                painter.redraw("1girl", 7, Image.new("RGB", (32, 32)), None, strength=strength)
            self.assertEqual(["01-0.45.jpg", "02-0.5.jpg"], sorted(f.name for f in (Path(d) / "redraws").iterdir()))

    def test_fast_bench_marks_saved_picture_as_unverified_and_reports_missing_images(self):
        from atelier.ai import phases
        from atelier.bench import phase_bench

        image = Image.new("RGB", (16, 16), "white")

        class Painter:
            def paint(self, *args, **kwargs):
                return image

        recorded = {"image": image, "phases": [{"phase": "影", "image": None}],
                    "history": [], "left": [], "checked": True, "complete": True}
        with TemporaryDirectory() as directory, mock.patch.object(phases, "draw", return_value=recorded):
            report = phase_bench.run_draws(Path(directory), Painter(), "scenery", 41, image.size)
        self.assertFalse(report["checked"])
        self.assertFalse(report["complete"])
        self.assertEqual(report["phases_without_image"], ["影"])
        self.assertEqual(report["rows"][0]["phase"], "最後に保存した絵（完成未確認）")

    def test_final_check_reads_eye_colors_like_pro(self):
        """最後の目の色を、Pro の最終チェックと同じ物差しで読む。前は人物の印を受け取らない古い物差しを呼び、毎回「読めない」だった（B-751）"""
        from atelier.bench import phase_bench
        from atelier.person import hand_check, sanity
        from atelier.qc import request_check
        from tests.test_finish_nothing_to_measure import EYES, face

        clean = {"readable": True, "bad": [], "missing": [], "people": [], "read": {}}
        with TemporaryDirectory() as directory, \
                mock.patch.object(request_check, "check", return_value=clean), \
                mock.patch.object(hand_check, "check", return_value=clean), \
                mock.patch.object(sanity, "check", return_value=clean), \
                mock.patch.object(hand_check, "_keypoints", return_value=EYES):
            path = Path(directory) / "face.png"
            face(True, True).save(path)
            got = phase_bench.final_check(path, "1girl")
        self.assertTrue(got["eye_colors"].get("readable"), got["eye_colors"])
        self.assertFalse(got["eye_colors"]["bad"], got["eye_colors"])


if __name__ == "__main__":
    unittest.main()
