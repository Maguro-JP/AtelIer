"""絵の模型を替えた描き手が、利用者の選んだ自分の作風の LoRA と強さを引き継ぐか。

アプリが描き手に LoRA を入れるのは、設定から Studio を作るときと LoRA の欄を変えたときだけ。
模型を替える所（Studio._swap_painter、おまかせの模型替え、draw_anyway の「別の模型」、Omakase._painter）が
禁止ワードだけを写していたので、おまかせ・お気に入りで 1 回でも模型が替わると、欄には LoRA が選ばれたまま
LoRA の無い描き手で描いていた。人物の LoRA も、描く途中で替えた描き手には入らなかった"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from atelier.ai import engine  # noqa: E402
from atelier.ai.engine import Studio  # noqa: E402
from test_draw import FakePainter, FakeWords  # noqa: E402

USER_LORA, CHARA_LORA = "/x/mystyle.safetensors", "/x/chara.safetensors"


def two_models():
    """LoRA をそのまま重ねられる、同じ画風の模型 2 つ"""
    from atelier.models.catalog import all_images, style
    return [m for m in all_images() if style(m) == "anime"][:2]


class Painter(FakePainter):
    """本物の Painter と同じ初期値を持つ偽の描き手。描いたときの LoRA を覚える"""

    while_painting = None   # 描いている間に起きること（利用者が LoRA の欄を選び直す）を試験が入れる

    def __init__(self, model="fake", *a, **k):
        super().__init__()
        self.model, self.avoid, self.lora, self.lora_scale = model, "", "", 0.8
        self.painted_with = []

    def paint(self, prompt, seed, on_step=None, **kw):
        self.painted_with.append((self.lora, self.lora_scale))
        if self.while_painting:
            self.while_painting()
        return super().paint(prompt, seed, on_step=on_step, **kw)


class SwapKeepsLoraTest(unittest.TestCase):
    def test_swap_painter_keeps_lora_and_scale(self):
        a, b = two_models()
        with TemporaryDirectory() as d:
            s = Studio(FakeWords(), engine.Painter(a.repo), Path(d))
            s.painter.avoid, s.painter.lora, s.painter.lora_scale = "bad hands", USER_LORA, 1.2
            s._swap_painter(b)
            self.assertEqual(s.painter.model, b.repo)
            self.assertEqual((s.painter.avoid, s.painter.lora, s.painter.lora_scale), ("bad hands", USER_LORA, 1.2))

    def test_omakase_painter_keeps_lora_and_scale(self):
        from atelier.ai.omakase import Omakase
        a, b = two_models()
        with TemporaryDirectory() as d:
            s = Studio(FakeWords(), engine.Painter(a.repo), Path(d))
            s.painter.avoid, s.painter.lora, s.painter.lora_scale = "bad hands", USER_LORA, 1.2
            p = Omakase(s, [a, b])._painter(b)
            self.assertIs(p, s.painter)
            self.assertEqual(p.model, b.repo)
            self.assertEqual((p.avoid, p.lora, p.lora_scale), ("bad hands", USER_LORA, 1.2))

    def _auto_swap(self, s, b):
        """おまかせで頼みに合う模型として b を選ばせて描く"""
        a = two_models()[0]
        with mock.patch("atelier.ai.choose.installed_images", lambda: [a, b]), \
                mock.patch("atelier.ai.choose.choose_image", lambda *x, **k: (b, "試し")), \
                mock.patch.object(engine, "Painter", lambda repo, steps, guidance=None: Painter(repo)):
            s.draw("女の子", 1)

    def test_auto_swap_draws_with_user_lora(self):
        a, b = two_models()
        with TemporaryDirectory() as d:
            s = Studio(FakeWords(), Painter(a.repo), Path(d))
            s.way, s.image_auto = "one", True
            s.painter.lora, s.painter.lora_scale = USER_LORA, 1.2
            self._auto_swap(s, b)
            self.assertEqual(s.painter.model, b.repo)   # おまかせで替わった
            self.assertEqual(s.painter.painted_with, [(USER_LORA, 1.2)])
            self.assertEqual((s.painter.lora, s.painter.lora_scale), (USER_LORA, 1.2))

    def test_draw_anyway_other_model_keeps_lora(self):
        a, b = two_models()
        with TemporaryDirectory() as d:
            s = Studio(FakeWords(), Painter(a.repo), Path(d))
            s.painter.avoid, s.painter.lora, s.painter.lora_scale = "bad hands", USER_LORA, 1.2

            def draw(text, seed, on_status=None, **kw):
                if s.painter.model == a.repo:
                    raise RuntimeError("この模型では描けません")
                return "1girl", Path(d) / "x.png"

            with mock.patch("atelier.ai.choose.installed_images", lambda: [a, b]), \
                    mock.patch.object(engine, "Painter", lambda repo, steps, guidance=None: Painter(repo)), \
                    mock.patch.object(s, "draw", draw):
                s.draw_anyway("女の子", 1)
            self.assertEqual(s.painter.model, b.repo)   # 「別の模型」で替わった
            self.assertEqual((s.painter.avoid, s.painter.lora, s.painter.lora_scale), ("bad hands", USER_LORA, 1.2))

    def test_character_lora_reaches_swapped_painter_and_does_not_stay(self):
        a, b = two_models()
        with TemporaryDirectory() as d:
            s = Studio(FakeWords(), Painter(a.repo), Path(d))
            s.way, s.image_auto = "one", True
            s.character = {"lora": CHARA_LORA}   # 描き手に LoRA を選んでいないので、人物の LoRA を重ねる
            self._auto_swap(s, b)
            self.assertEqual(s.painter.model, b.repo)
            self.assertEqual(s.painter.painted_with, [(CHARA_LORA, 0.8)])
            self.assertEqual(s.painter.lora, "")   # 人物の LoRA はこの 1 回だけ。次の頼みに残さない

    def test_user_lora_wins_over_character_lora_after_swap(self):
        a, b = two_models()
        with TemporaryDirectory() as d:
            s = Studio(FakeWords(), Painter(a.repo), Path(d))
            s.way, s.image_auto = "one", True
            s.painter.lora = USER_LORA
            s.character = {"lora": CHARA_LORA}   # 描き手に LoRA を選んでいるので、人物の LoRA は重ねない
            self._auto_swap(s, b)
            self.assertEqual(s.painter.painted_with, [(USER_LORA, 0.8)])
            self.assertEqual(s.painter.lora, USER_LORA)

    def test_lora_picked_while_drawing_stays_on_swapped_painter(self):
        """人物の LoRA を戻すときに、描く途中に利用者が LoRA の欄で選び直した値まで消さない"""
        a, b = two_models()
        with TemporaryDirectory() as d:
            s = Studio(FakeWords(), Painter(a.repo), Path(d))
            s.way, s.image_auto = "one", True
            s.character = {"lora": CHARA_LORA}

            def pick():   # LoRA の欄（ModelsMixin._lora_changed）は、描いている間も今の studio.painter に選んだ値を入れる
                s.painter.lora = USER_LORA

            with mock.patch.object(Painter, "while_painting", staticmethod(pick)):
                self._auto_swap(s, b)
            self.assertEqual(s.painter.model, b.repo)
            self.assertEqual(s.painter.painted_with, [(CHARA_LORA, 0.8)])   # 選び直す前に描き始めた 1 回は人物の LoRA
            self.assertEqual(s.painter.lora, USER_LORA)


if __name__ == "__main__":
    unittest.main()
