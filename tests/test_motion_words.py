"""動きの言葉（waving など）は、タグの模型では読めない。「描かれていない」とも「描けた」とも扱わず、
体の点で測れる物は測り、測れない物は「この検品は読めていません」として出す（precise-real run 46222795049）"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402


class MotionCheckTest(unittest.TestCase):
    def test_raised_wrist_is_waving(self):
        pts = {"left_shoulder": (40, 30), "right_shoulder": (60, 30), "left_wrist": (30, 10), "right_wrist": (70, 50)}
        self.assertTrue(phases.motion_check("waving", pts))

    def test_lowered_wrists_are_not_waving(self):
        pts = {"left_shoulder": (40, 30), "right_shoulder": (60, 30), "left_wrist": (30, 60), "right_wrist": (70, 60)}
        self.assertFalse(phases.motion_check("waving", pts))

    def test_unmeasurable_motion(self):
        self.assertIsNone(phases.motion_check("running", {"left_wrist": (1, 1), "left_shoulder": (1, 2)}))
        self.assertIsNone(phases.motion_check("waving", {}))


class MotionInPhasesTest(unittest.TestCase):
    def _run(self, points):
        from tests import test_phases as tp
        C = tp.hand_only_checks(bad_times=0)

        def request(image, prompt):
            return {"readable": True, "missing": ["waving"], "extra": [], "people": [], "body": []}

        def pts(image):
            return {"readable": True, "points": dict(points)}
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(C, "request", staticmethod(request)), mock.patch.object(C, "points", staticmethod(pts)):
            got = phases.draw(tp.Painter(), "1girl, waving", 5, (64, 96), Path(d) / "k", checks=C, say=said.append)
        flaws = [f for r in got["history"] for f in r.get("found", [])]
        return got, said, flaws

    def test_waving_measured_by_the_wrists_is_not_a_flaw(self):
        _got, _said, flaws = self._run({"left_shoulder": (25, 26), "right_shoulder": (38, 26), "left_wrist": (20, 10)})
        self.assertFalse(any("waving" in f for f in flaws), flaws)

    def test_unmeasurable_waving_is_told_as_unread_not_passed(self):
        _got, said, flaws = self._run({})
        self.assertFalse(any("waving" in f for f in flaws), flaws)
        self.assertEqual(sum("この検品は読めていません（動きの言葉: waving" in m for m in said), 1, said[-5:])


if __name__ == "__main__":
    unittest.main()
