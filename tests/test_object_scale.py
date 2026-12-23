"""物の大きさが、人物の大きさと遠近に矛盾しないかの確かめと、アタリでの直し"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

from atelier.ai import object_scale, trace_lines  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_atari_limbs import GOOD  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402

M = object_scale.metre(GOOD)   # この人物の奥行きでの 1 メートルの画素


def box(middle, bottom, size):
    return (middle - size * M / 2, bottom - size * M, middle + size * M / 2, bottom)


class ObjectScaleTest(unittest.TestCase):
    def names(self, things, **kw):
        return [(t["label"], t["ratio"] > 1) for t in object_scale.disagreements(things, GOOD, **kw)]

    def test_a_held_cup_must_fit_the_hand(self):
        x, y = GOOD["left_wrist"]
        self.assertEqual(self.names([("cup", box(x, y + 2, 0.12))]), [])
        self.assertEqual(self.names([("cup", box(x, y + 10, 0.9))]), [("cup", False)])
        self.assertEqual(self.names([("sports ball", box(x, y + 1, 0.015))]), [("sports ball", True)])

    def test_things_on_the_ground_shrink_toward_the_eye_level(self):
        """目の高さと足の間の、真ん中の高さに置いた車は、人物の半分の大きさに写る"""
        eye, feet = 20, GOOD["left_ankle"][1]
        halfway = (eye + feet) / 2
        self.assertEqual(self.names([("car", box(10, halfway, 4.0 / 2))], eye_row=eye), [])
        self.assertEqual(self.names([("car", box(10, halfway, 0.6 / 2))], eye_row=eye), [("car", True)])

    def test_without_an_eye_level_only_too_big_is_said_of_far_things(self):
        self.assertEqual(self.names([("dog", box(5, 60, 0.05))]), [])          # 遠くの犬が小さいのは正しい
        self.assertEqual(self.names([("dog", box(5, 80, 3.0))]), [("dog", False)])
        self.assertEqual(self.names([("dog", box(5, 95, 3.0))]), [])            # 人物より手前。大きく写ってよい

    def test_sizes_the_user_asked_for_are_left_alone(self):
        x, y = GOOD["left_wrist"]
        self.assertEqual(self.names([("cup", box(x, y + 10, 0.9))], prompt="1girl, holding giant cup"), [])

    def test_atari_mends_the_size_before_any_line_is_drawn(self):
        x, y = GOOD["left_wrist"]
        state = {"redraws": 0, "traced": []}

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                state["redraws"] += "normal-sized cup" in prompt
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def points(image):
                return {"readable": True, "points": dict(GOOD)}

            @staticmethod
            def things(image):
                return {"readable": True, "things": [("cup", box(x, y + 8, 0.12 if state["redraws"] >= 2 else 0.6))]}

        real = trace_lines.paths

        def paths(*args, **kw):
            state["traced"].append(state["redraws"])
            return real(*args, **kw)

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(trace_lines, "paths", side_effect=paths):
            pro_stop.draw(Painter(), "1girl, holding cup", 7, (64, 96), Path(d) / "s", checks=Checks, prefer_quality=True,
                          pause_key="atari-scale", say=said.append)
        self.assertEqual(state["redraws"], 2, [s for s in said if "カップ" in s])
        self.assertTrue(state["traced"])
        self.assertEqual(set(state["traced"]), {2}, "直す前の絵の線をなぞっている")


if __name__ == "__main__":
    unittest.main()
