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
    """画像を読む思考の模型の偽物。判断の問いには verdicts を順に返し、直し方の問いには fix を返す"""

    def __init__(self, verdicts=("wrong", "wrong", "ok", "ok"), fix="five fingers, separated ring and pinky fingers"):
        self.verdicts, self.fix = list(verdicts), fix
        self.calls = []

    def ready(self):
        return True

    def ask(self, images, text, max_tokens=160, timeout=300):
        self.calls.append(text)
        if text.startswith(look_mend.FIX_SYSTEM):
            return json.dumps({"wrong": "six fingers", "fix": self.fix, "strength": 0.5})
        v = self.verdicts.pop(0) if self.verdicts else "unknown"
        return json.dumps({"seen": ["a hand"], "verdict": v, "certainty": 0.9, "against": "left_right", "why": "x"})


def mask_box():
    m = Image.new("L", (64, 96), 0)
    ImageDraw.Draw(m).rectangle([10, 10, 30, 30], fill=255)
    return m


class LookTest(unittest.TestCase):
    def test_wrong_gives_checked_fix_words(self):
        im = Image.new("RGB", (64, 96), "white")
        got = look_mend.look(FakeVision(fix="five fingers, a dog, beach, separated fingers"), im, mask_box(), "1girl, waving", "手")
        self.assertEqual(got["verdict"], "wrong")   # 2 回とも wrong でそろった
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


class AgreementTest(unittest.TestCase):
    def test_disagreeing_answers_are_unknown(self):
        """そのままの絵と左右反転の絵で答えがそろわなければ、判らない（模型が自分で言う確かさは使わない）"""
        im = Image.new("RGB", (64, 96), "white")
        got = look_mend.recheck(FakeVision(verdicts=("ok", "wrong")), im, mask_box(), "1girl", "手")
        self.assertEqual(got["verdict"], "unknown")
        self.assertEqual(got["answers"], ["ok", "wrong"])

    def test_agreeing_answers_are_used(self):
        im = Image.new("RGB", (64, 96), "white")
        self.assertEqual(look_mend.recheck(FakeVision(verdicts=("ok", "ok")), im, mask_box(), "1girl", "手")["verdict"], "ok")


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
            phases.draw(painter, "1girl, waving", 5, (64, 96), Path(d) / "k", checks=tp.hand_only_checks(bad_times=1),
                        say=said.append, thinker_model=None if vision is None else "auto")
        return prompts, said

    def test_hand_is_redrawn_with_the_seen_fix_and_checked_again(self):
        prompts, said = self._run(FakeVision(verdicts=("wrong", "wrong", "ok", "ok")))
        self.assertTrue(any("separated ring and pinky fingers" in p for p in prompts), prompts)
        self.assertTrue(any("崩れが消えた" in m for m in said), said[-10:])

    def test_flaw_is_redrawn_even_if_the_model_says_correct(self):
        """思考の模型が崩れていないと言っても、検品の崩れは直す（描き直すかどうかを模型の判断で決めない）"""
        prompts, _said = self._run(FakeVision(verdicts=("ok", "ok", "ok", "ok")))
        self.assertTrue(prompts)

    def test_unknown_after_repair_is_told(self):
        _prompts, said = self._run(FakeVision(verdicts=("wrong", "wrong", "ok", "wrong")))
        self.assertTrue(any("判らないまま" in m for m in said), said[-10:])

class PlaceTest(unittest.TestCase):
    """囲みの無い崩れ（数の違い、描かれていない物）の場所を、升の名前で 2 回聞いて決める"""

    class Ask:
        def __init__(self, replies):
            self.replies = list(replies)

        def ready(self):
            return True

        def ask(self, images, text, **kw):
            return self.replies.pop(0)

    def test_agreed_cell_becomes_a_box(self):
        from PIL import Image
        im = Image.new("RGB", (400, 400))
        # そのままで B2、反転の絵では左右が入れ替わって C2
        got = look_mend.place(self.Ask(['{"action": "remove", "cells": ["B2", "A1"]}', '{"action": "remove", "cells": ["C2"]}']),
                              im, "3 apples", "数が違う")
        self.assertEqual(got["action"], "remove")
        self.assertEqual([b for b, _t in got["boxes"]], [(100, 100, 200, 200)])

    def test_disagreeing_places_are_unknown(self):
        from PIL import Image
        im = Image.new("RGB", (400, 400))
        got = look_mend.place(self.Ask(['{"action": "add", "cells": ["A1"]}', '{"action": "add", "cells": ["A1"]}']),
                              im, "a logo", "描かれていない: logo")
        self.assertEqual(got["boxes"], [])
        self.assertIn("判らない", got["note"])

    def test_no_model_gives_no_box(self):
        from PIL import Image
        self.assertEqual(look_mend.place(None, Image.new("RGB", (40, 40)), "x", "y")["boxes"], [])


if __name__ == "__main__":
    unittest.main()
