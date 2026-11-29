"""思考の模型に崩れの囲みの絵を見せて、直し方を教えさせ、直したあとに確かめさせる（atelier/ai/look_mend.py）"""
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import look_mend, phases, thinker  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402


class FakeVision:
    """画像を読む思考の模型の偽物。判断の答えと直し方の答えを順に返す"""

    def __init__(self, verdict="wrong", fix="five fingers, separated ring and pinky fingers", after="ok"):
        self.verdict, self.fix, self.after = verdict, fix, after
        self.calls = []

    def ready(self):
        return True

    def ask(self, images, text, max_tokens=160, timeout=300):
        self.calls.append(text)
        if text.startswith(look_mend.FIX_SYSTEM):
            return json.dumps({"wrong": "six fingers", "fix": self.fix, "strength": 0.5})
        verdict = self.verdict if sum(1 for c in self.calls if not c.startswith(look_mend.FIX_SYSTEM)) == 1 else self.after
        return json.dumps({"seen": ["a hand"], "verdict": verdict, "certainty": 0.9, "against": "left_right", "why": "x"})


def mask_box():
    m = Image.new("L", (64, 96), 0)
    ImageDraw.Draw(m).rectangle([10, 10, 30, 30], fill=255)
    return m


class LookTest(unittest.TestCase):
    def test_wrong_gives_checked_fix_words(self):
        im = Image.new("RGB", (64, 96), "white")
        got = look_mend.look(FakeVision(fix="five fingers, a dog, beach, separated fingers"), im, mask_box(), "1girl, waving", "手")
        self.assertEqual(got["verdict"], "wrong")
        self.assertIn("five fingers", got["words"])
        self.assertIn("separated fingers", got["words"])
        self.assertNotIn("dog", got["words"])     # 頼みに無い動物は捨てる
        self.assertNotIn("beach", got["words"])   # 頼みと違う場所は捨てる

    def test_no_vision_is_unknown(self):
        im = Image.new("RGB", (64, 96), "white")
        got = look_mend.look(None, im, mask_box(), "1girl", "手")
        self.assertEqual(got["verdict"], "unknown")
        self.assertTrue(look_mend.unresolved(got))

    def test_strength_is_clamped(self):
        self.assertEqual(look_mend.parse_fix('{"fix": "a", "strength": 0.99}')["strength"], look_mend.FIX_STRENGTH[1])


class LookInPhasesTest(unittest.TestCase):
    def _run(self, vision):
        from tests import test_phases as tp
        painter = tp.Painter()
        prompts = []
        real = painter.redraw

        def spy(prompt, seed, image, mask, **kw):
            prompts.append(prompt)
            return real(prompt, seed, image, mask, **kw)
        painter.redraw = spy
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(thinker, "Vision", lambda: vision):
            got = phases.draw(painter, "1girl, waving", 5, (64, 96), Path(d) / "k", checks=tp.hand_only_checks(bad_times=1),
                              say=said.append, thinker_model=None if vision is None else "auto")
        return got, prompts, said

    def test_wrong_hand_is_redrawn_with_the_seen_fix_and_checked_again(self):
        v = FakeVision(verdict="wrong", after="ok")
        _got, prompts, said = self._run(v)
        self.assertTrue(any("separated ring and pinky fingers" in p for p in prompts), prompts)
        self.assertTrue(any("崩れが消えた" in m for m in said), said[-10:])

    def test_hand_seen_as_correct_is_not_redrawn(self):
        """検品が崩れと読んでも、思考の模型が囲みの絵を見て崩れていないと確かに見た手は描き直さない（正しい手を壊さない）"""
        v = FakeVision(verdict="ok")
        _got, prompts, said = self._run(v)
        self.assertEqual(prompts, [])
        self.assertTrue(any("見方の食い違い" in m for m in said), said[-10:])


if __name__ == "__main__":
    unittest.main()
