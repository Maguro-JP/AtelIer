"""おまかせの 2 段の構図（atelier/ai/omakase.py の _compose_two）は、親の処理に読んである絵の模型を降ろしてから段を始める。

2 段は構図と仕上げの模型を別の処理で読む（atelier/ai/two_stage.py の run_stages）。前の頼みで読んだ模型（構図の模型、
直しで読んだ手の模型など）を親が持ったままだと、数 GB の模型を置いたまま子の処理が段の模型を読むことになり、
メモリが足りずに落ちるか極端に遅くなる。1 つの道の 2 段（engine.Studio._draw_two）は段の前に painter.unload() を
呼んでいるので、おまかせも同じ順にする。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image

from atelier.ai import engine, omakase
from atelier.ai import two_stage as twostage
from tests.test_omakase import BAD_HAND, COMPOSE, HANDS, OK, FakeStudio, checker, model

FLUX = model("a/flux", "anime illustration, strong prompt adherence", family="flux2", score=90)


class LoadingPainter:
    """engine.Painter の代わり。描くと読んだことにし、unload で降ろす（loaded() は本物と同じ形）"""

    upscale = 1.5

    def __init__(self, repo, steps=20, guidance=None):
        self.model, self.avoid, self.stop, self.holds = repo, "", False, False

    def loaded(self):
        return self.holds

    def paint(self, prompt, seed, size=None, **kw):
        self.holds = True
        return Image.new("RGB", size or (64, 64), (200, 200, 200))

    def redraw(self, prompt, seed, image, mask, strength=0.5, **kw):
        self.holds = True
        return Image.new("RGB", image.size, (10, 10, 10))

    def unload(self):
        self.holds = False


class OmakaseTwoStageUnloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ATELIER_HOME": self.tmp.name})
        self.env.start()
        self.fin = mock.patch.object(omakase, "finishers", return_value=None)   # 仕上げの部品は読まない（模型の出し入れだけを見る）
        self.fin.start()
        self.staged = []   # 段が始まった時に親の描き手が持っていた物: (模型の名前, 読んだままか)

    def tearDown(self):
        self.fin.stop()
        self.env.stop()
        self.tmp.cleanup()

    def stages(self, st):
        """run_stages の代わり。子の処理が段の模型を読み始める時に、親の描き手が模型を持っているかを staged に残す"""
        def run_stages(sentence, tags, seed, comp, render, size, keep, variant, say=None, stopped=None, negative=""):
            self.staged.append((st.painter.model, st.painter.loaded()))
            keep.mkdir(parents=True, exist_ok=True)
            out = keep / "3-finish.png"
            Image.new("RGB", size).save(out)
            return out
        return mock.patch.object(twostage, "run_stages", run_stages)

    def test_compose_two_unloads_every_part_of_the_real_painter_before_stages_start(self):
        st = FakeStudio(Path(self.tmp.name))
        st.painter = engine.Painter("x/now")
        st.painter._pipe = st.painter._inpaint = object()   # 描く部品と直しの部品を読んだまま残っている模型
        self.assertTrue(st.painter.loaded())
        with self.stages(st):
            image, _tags = omakase._compose_two(st, "騎士の女の子", 1, (FLUX, COMPOSE), (64, 96), lambda s: None)
        self.assertEqual(self.staged, [("x/now", False)])
        self.assertEqual(image.size, (64, 96))

    def test_model_loaded_by_previous_request_is_not_held_while_stages_run(self):
        st = FakeStudio(Path(self.tmp.name))
        st.painter = LoadingPainter("x/now")
        with mock.patch.object(engine, "Painter", LoadingPainter), self.stages(st):
            # 1 回目: 1 つの模型で描き、手の崩れを検品が返す。読んだ模型（構図か直しの模型）が studio.painter に残る
            omakase.draw(st, "騎士の女の子", 1, lambda s: None, have=[COMPOSE, HANDS], check=checker([BAD_HAND, OK]),
                         size=(128, 192))
            held = st.painter.model
            self.assertTrue(st.painter.loaded(), "1 回目の頼みのあとに模型が読まれたまま残る、という前提が崩れている")
            self.assertEqual(self.staged, [])
            # 2 回目: 2 段の部品がそろい、最初の構図を 2 段で描く
            st._two_stage_models = lambda base, ref, say: (FLUX, COMPOSE)
            with mock.patch("random.Random.random", lambda self: 0.0):
                omakase.draw(st, "騎士の女の子", 2, lambda s: None, have=[COMPOSE, HANDS], check=checker([OK]),
                             size=(128, 192))
        self.assertEqual(self.staged, [(held, False)])


if __name__ == "__main__":
    unittest.main()
