"""言葉の模型（思考の模型）の答え待ちに「止める」を押したとき、止める知らせ（Stopped）を握りつぶさないか。

緊急停止は、旗を見ない重い処理の糸へ Stopped を 1 回だけ投げ込む（engine.kill_thread）。
言葉の模型を呼ぶ所が「模型が落ちても描く流れを止めない」ために例外を全部捨てていたので、投げ込んだ Stopped まで捨て、
そのまま次の重い処理（絵の模型の読み込みなど）へ進んで、止まるまで長く待たされた。
模型が落ちたときに描く流れを止めないことは変えず、止める知らせだけは外へ通す"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai.engine import Stopped  # noqa: E402


class StoppingModel:
    """答える途中で「止める」を押された言葉の模型"""
    path = None

    def ask(self, *a, **k):
        raise Stopped()


class BrokenModel:
    """落ちる言葉の模型（今までどおり、描く流れは止めない）"""
    path = None

    def ask(self, *a, **k):
        raise RuntimeError("壊れた")


class ChooseImageTest(unittest.TestCase):
    def _have(self):
        from atelier.models.catalog import all_images, style
        anime = [m for m in all_images() if style(m) == "anime"]
        return anime[:2]

    def test_stop_while_words_model_picks(self):
        from atelier.ai.choose import choose_image
        words = StoppingModel()
        words.ready = lambda: True
        with self.assertRaises(Stopped):
            choose_image("女の子", "1girl", words, have=self._have())

    def test_broken_words_model_still_picks(self):
        from atelier.ai.choose import choose_image
        words = BrokenModel()
        words.ready = lambda: True
        m, _why = choose_image("女の子", "1girl", words, have=self._have())
        self.assertIsNotNone(m)


class ThinkerTest(unittest.TestCase):
    def test_stop_while_complement(self):
        from atelier.ai import thinker
        with self.assertRaises(Stopped):
            thinker.complement("1girl", "線画", "手", flaws=["指の数"], model=StoppingModel())

    def test_stop_while_judge_belong(self):
        from atelier.ai import thinker
        with self.assertRaises(Stopped):
            thinker.judge_belong("1girl, uniform", ["skirt"], model=StoppingModel())

    def test_stop_while_research(self):
        from atelier.ai import thinker
        with self.assertRaises(Stopped):
            thinker.research("自転車", model=StoppingModel())

    def test_broken_model_does_not_stop_flow(self):
        from atelier.ai import thinker
        self.assertEqual(thinker.complement("1girl", "線画", "手", flaws=["指の数"], model=BrokenModel())["source"], "none")
        self.assertIsNone(thinker.judge_belong("1girl", ["skirt"], model=BrokenModel()))
        self.assertEqual(thinker.research("自転車", model=BrokenModel())["checklist"], [])


class QcCallersTest(unittest.TestCase):
    """検品の呼び手（頼んだ物の検品・調べて検品する形）が、judge_belong・research の通した Stopped を捨てないか。
    精度優先の工程は requestcheck.check と subject_check.phase_flaws を通して思考の模型を呼ぶので、
    thinker だけが通しても、呼び手の「部品が無くても検品は止めない」except で捨てられると止まらない"""

    def _check(self, read, model):
        import types
        from unittest import mock
        from PIL import Image
        from atelier.qc import request_check as requestcheck
        sys.path.insert(0, str(ROOT / "tools" / "gen"))
        import tagger
        fake = types.SimpleNamespace(read=read, missing=lambda prompt, got: [], extras=tagger.extras)
        with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), \
                mock.patch.dict(sys.modules, {"onnxruntime": sys.modules.get("onnxruntime") or types.ModuleType("onnxruntime")}), \
                mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
            return requestcheck.check(Image.new("RGB", (8, 8), "white"), "1girl, solo, school uniform", model=model)

    def test_stop_while_judged_extras(self):
        from atelier.qc import request_check as requestcheck
        with self.assertRaises(Stopped):
            requestcheck.judged_extras("1girl, uniform", ["skirt"], model=StoppingModel())

    def test_stop_while_request_check_judges(self):
        with self.assertRaises(Stopped):
            self._check(lambda path, threshold=0.35: {"skirt": 0.9, "1girl": 0.9, "solo": 0.9}, StoppingModel())

    def test_stop_while_request_check_reads(self):
        def read(path, threshold=0.35):
            raise Stopped()   # tagger の読み込み中・読み取り中に投げ込まれた「止める」
        with self.assertRaises(Stopped):
            self._check(read, BrokenModel())

    def test_broken_judge_still_checks(self):
        res = self._check(lambda path, threshold=0.35: {"skirt": 0.9, "1girl": 0.9, "solo": 0.9}, BrokenModel())
        self.assertTrue(res["readable"])
        self.assertFalse(res["judged"])

    def _stopping_research(self, subject, ask_web=None, fetch=None):
        raise Stopped()

    def test_stop_while_checklist_for(self):
        import tempfile
        from atelier.qc import research_check
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(Stopped):
                research_check.checklist_for("penny-farthing", research=self._stopping_research, path=Path(d) / "s.json")

    def test_stop_while_phase_flaws_researches(self):
        import tempfile
        from unittest import mock
        from PIL import Image
        from atelier.qc import research_check, subject_check
        with tempfile.TemporaryDirectory() as d, mock.patch.object(research_check, "_store", lambda: Path(d) / "s.json"):
            with self.assertRaises(Stopped):
                subject_check.phase_flaws(Image.new("RGB", (64, 64), "white"), "hasselblad 500c/m",
                                          research=self._stopping_research)

    def test_broken_research_does_not_stop_flow(self):
        import tempfile
        from unittest import mock
        from PIL import Image
        from atelier.qc import research_check, subject_check

        def broken(subject, ask_web=None, fetch=None):
            raise RuntimeError("壊れた")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(research_check, "_store", lambda: Path(d) / "s.json"):
            self.assertIn("RuntimeError", research_check.checklist_for("x", research=broken)["note"])
            res = subject_check.phase_flaws(Image.new("RGB", (64, 64), "white"), "hasselblad 500c/m", research=broken)
        self.assertTrue(res["missing_parts"])


if __name__ == "__main__":
    unittest.main()
