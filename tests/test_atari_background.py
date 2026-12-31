"""背景の遠近の食い違いを、アタリで、裏で元の絵の背景だけで直す"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402

from atelier.ai import phase_tools, trace_lines, vanish_point  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_atari_limbs import GOOD  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402

WORDS = "same vanishing point"


class AtariBackgroundTest(unittest.TestCase):
    def draw(self, prompt="1girl, street", needed=2):
        state = {"masks": [], "traced": []}
        figure = np.zeros((96, 64), np.uint8)
        figure[10:90, 20:44] = 4

        class Painter(Rec):
            def redraw(self, words, seed, image, mask, on_step=None, **kw):
                if WORDS in words:
                    state["masks"].append(np.asarray(mask.convert("L")) > 0)
                return super().redraw(words, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def points(image):
                return {"readable": True, "points": dict(GOOD)}

        real = trace_lines.paths

        def paths(*args, **kw):
            state["traced"].append(len(state["masks"]))
            return real(*args, **kw)

        # 遠近の測りは test_vanish_point で確かめる。ここでは、2 回目に描き直した背景で合ったことにして、流れを見る
        wrong = {"rows": (30, 60), "side": "lower", "lines": []}
        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(trace_lines, "paths", side_effect=paths), \
                patch.object(phase_tools, "parts", lambda im: np.asarray(figure) if im.size == (64, 96) else None), \
                patch.object(vanish_point, "measure", lambda *_a: {"point": (32, 30), "segments": [], "count": 6, "share": 0.8}), \
                patch.object(vanish_point, "contradiction", lambda *_a: None if len(state["masks"]) >= needed else wrong):
            self.got = pro_stop.draw(Painter(), prompt, 7, (64, 96), Path(d) / "s", checks=Checks, prefer_quality=True,
                          pause_key="atari-background", say=said.append)
        return state, figure, said

    def test_only_the_floor_behind_the_figure_is_redrawn_before_the_lines(self):
        state, figure, said = self.draw()
        self.assertEqual(len(state["masks"]), 2, [s for s in said if "遠近" in s])
        for mask in state["masks"]:
            self.assertFalse((mask & (figure > 0)).any(), "人物に筆が入る")
            self.assertFalse(mask[:30].any())
            self.assertTrue(mask[60:, :20].all())
        self.assertEqual(set(state["traced"]), {2}, "直す前の絵の線をなぞっている")

    def test_a_background_that_never_agrees_is_told_as_left(self):
        """遠近が合わないまま「元の絵のまま進みます」で終えない。手を替え切っても残れば、残った崩れに出す"""
        state, _figure, said = self.draw(needed=99)
        self.assertGreater(len(state["masks"]), 4)
        self.assertFalse([s for s in said if "元の絵のまま進みます" in s])
        self.assertTrue([f for f in self.got["left"] if "背景の遠近" in f], self.got["left"])
        self.assertFalse(self.got["complete"])

    def test_stairs_are_left_alone(self):
        self.assertEqual(self.draw("1girl, stairs")[0]["masks"], [])


if __name__ == "__main__":
    unittest.main()
