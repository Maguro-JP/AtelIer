"""開いたキャラクター（Studio.character）の設定の言葉が、精度の流れ（おまかせ・お気に入り）と 2 段の道でも模型に渡ること。

Studio は描く言葉の前に、利用者が書いたその人物の設定の言葉を置く（Studio._with_character）。前は 1 つの模型の道と
工程に分けて描く道だけがこれを通り、おまかせ・お気に入り・細かい頼み（atelier/ai/omakase.py）と 2 段（engine._draw_two、
omakase._compose_two）は頼みの訳だけを渡していた。参考画像の無い人物を開いて描くと、髪や目の色が模型に届かず別人になった。
描き手と 2 段の処理と検品だけを偽物にし、Studio.draw から本物の道を通す。人物を開いていないときは、言葉を足さないことも見る"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from atelier.ai import omakase  # noqa: E402
from atelier.ai import two_stage as ts  # noqa: E402
from atelier.ai.engine import Studio  # noqa: E402
from atelier.models import favorites as favmodels  # noqa: E402
from atelier.models.catalog import ImageModel  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402

CHARACTER = {"words": "silver hair, red eyes", "negative": "", "reference": None, "lora": ""}
TEXT = "1girl, standing"
OK = {"readable": True, "bad": [], "regions": []}


class CharacterWordsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = self.enterContext
        p(mock.patch.dict(os.environ, {"ATELIER_HOME": self.tmp.name, "ATELIER_CHECK": "off"}))
        from atelier.ai import engine
        engine.STOP.clear()

    def studio(self, character=CHARACTER):
        st = Studio(FakeWords(), FakePainter(), Path(self.tmp.name))
        st.character = dict(character) if character else None
        return st

    def precise(self, st):
        """精度の流れを本物の omakase.draw で通す。手元の模型は今の描き手と同じ 1 つだけにし、検品は通す"""
        here = ImageModel(st.painter.model, "Fake", "", "", 1.0, 20, 5.0, en="anime illustration", family="sdxl", score=70)
        p = self.enterContext
        p(mock.patch("atelier.ai.choose.installed_images", lambda: [here]))
        p(mock.patch.object(omakase, "_default_check", lambda image, prompt, **k: dict(OK)))
        p(mock.patch.object(Studio, "_two_stage_models", lambda self, *a, **k: None))
        said = []
        st.draw(TEXT, 1, on_status=said.append, size=(64, 96))
        self.assertTrue(any("段取り" in s for s in said), said)   # 精度の流れを通ったこと
        return [c[0] for c in st.painter.calls if c[0] != "redraw"]

    def test_omakase_passes_character_words(self):
        st = self.studio()
        st.image_auto = True
        paints = self.precise(st)
        self.assertTrue(paints)
        for prompt in paints:
            self.assertIn("silver hair", prompt)
            self.assertIn("red eyes", prompt)
            self.assertIn("1girl", prompt)

    def test_favorites_passes_character_words(self):
        st = self.studio()
        st.use_favorites = True
        self.assertEqual(st.image_mode(), favmodels.FAV)
        paints = self.precise(st)
        self.assertTrue(paints)
        for prompt in paints:
            self.assertIn("silver hair", prompt)
            self.assertIn("red eyes", prompt)

    def test_omakase_without_character_adds_nothing(self):
        st = self.studio(character=None)
        st.image_auto = True
        paints = self.precise(st)
        self.assertTrue(paints)
        for prompt in paints:
            self.assertNotIn("silver hair", prompt)

    def two_stage(self):
        """2 段の処理（別の処理で模型を動かす run_stages）だけを偽物にして、渡った言葉を覚える"""
        got = []

        def run_stages(sentence, tags, seed, comp, render, size, keep, variant, say=print, stopped=lambda: False, negative=""):
            got.append((sentence, tags))
            keep.mkdir(parents=True, exist_ok=True)
            out = keep / f"3-{variant['name']}-s{seed}.png"
            Image.new("RGB", (64, 64), "white").save(out)
            return out
        p = self.enterContext
        p(mock.patch.object(ts, "run_stages", run_stages))
        p(mock.patch.object(ts, "read_result", lambda keep, name: {"passed": True, "checked": True, "bad": [], "missing": []}))
        return got

    def test_draw_two_passes_character_words(self):
        got = self.two_stage()
        comp = SimpleNamespace(name="comp", repo="comp/repo")
        render = SimpleNamespace(name="render", repo="render/repo")
        self.enterContext(mock.patch.object(Studio, "_two_stage_models", lambda self, *a, **k: (comp, render)))
        st = self.studio()
        st.way = "two"
        said = []
        st.draw(TEXT, 1, on_status=said.append, size=(64, 64))
        self.assertTrue(any(s.startswith("2 段で描きます") for s in said), said)
        self.assertTrue(got)
        for sentence, tags in got:
            self.assertIn("silver hair", tags)
            self.assertIn("red eyes", tags)
            self.assertIn("silver hair", sentence)   # 構図の模型にも人物の言葉を渡す（1 つの模型の道は文で頼む世代にも足す）

    def test_omakase_compose_two_passes_character_words(self):
        got = self.two_stage()
        st = self.studio()
        comp = SimpleNamespace(name="comp", repo="comp/repo")
        render = SimpleNamespace(name="render", repo="render/repo")
        _image, tags = omakase._compose_two(st, TEXT, 1, (comp, render), (64, 64), lambda m: None)
        self.assertIn("silver hair", tags)
        self.assertTrue(got)
        sentence, sent_tags = got[0]
        self.assertIn("silver hair", sentence)
        self.assertIn("red eyes", sent_tags)

    def test_compose_two_without_character_adds_nothing(self):
        got = self.two_stage()
        st = self.studio(character=None)
        comp = SimpleNamespace(name="comp", repo="comp/repo")
        render = SimpleNamespace(name="render", repo="render/repo")
        omakase._compose_two(st, TEXT, 1, (comp, render), (64, 64), lambda m: None)
        sentence, tags = got[0]
        self.assertNotIn("silver hair", sentence)
        self.assertNotIn("silver hair", tags)


if __name__ == "__main__":
    unittest.main()
