"""A still image cannot prove motion, but its raised palm can confirm the pose."""
import math
import unittest
from unittest.mock import patch

from PIL import Image

from atelier.ai import phases
from atelier.qc import hand_check


class WavePoseTest(unittest.TestCase):
    points = {"left_shoulder": (485, 274), "right_shoulder": (337, 276),
              "left_wrist": (577, 285), "right_wrist": (326, 331),
              "left_elbow": (548, 419), "right_elbow": (323, 438)}

    def test_compares_each_wrist_to_its_own_shoulder(self):
        pts = {"left_shoulder": (80, 50), "right_shoulder": (45, 70),
               "left_wrist": (80, 80), "right_wrist": (45, 65)}
        self.assertTrue(phases.motion_check("waving", pts))
        del pts["right_shoulder"], pts["left_wrist"]
        # There is no corresponding shoulder/wrist pair.
        self.assertIsNone(phases.motion_check("waving", pts))

    def test_waving_can_use_a_measured_palm_above_the_shoulder(self):
        image = Image.new("RGB", (768, 1152))
        with patch.object(hand_check, "_palms_and_wrists", return_value=[((568, 259), (588, 216))]):
            self.assertTrue(phases.motion_check("waving", self.points, image=image))

    def test_palm_without_attachment_to_that_arm_is_not_evidence(self):
        image = Image.new("RGB", (768, 1152))
        for wrist, palm in (((120, 150), (130, 100)), ((568, 259), (588, 277)),
                            ((568, 259), (588, 269)), ((568, 259), (588, math.nan))):
            with self.subTest(wrist=wrist, palm=palm), patch.object(
                    hand_check, "_palms_and_wrists", return_value=[(wrist, palm)]):
                self.assertFalse(phases.motion_check("waving", self.points, image=image))

    def test_benchmark_checks_pose_without_discarding_bad_fingers(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from atelier.bench import phase_bench

        hand_failure = "手 1: 指を数えられない"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "final.png"
            Image.new("RGB", (768, 1152)).save(path)
            with patch("atelier.qc.request_check.check", return_value={"readable": True, "missing": ["waving"]}), \
                    patch("atelier.qc.sanity.check", return_value={"readable": True, "bad": []}), \
                    patch.object(hand_check, "check", return_value={"readable": True, "bad": [hand_failure]}), \
                    patch.object(hand_check, "_keypoints", return_value=self.points), \
                    patch.object(hand_check, "_palms_and_wrists", return_value=[((568, 259), (588, 216))]):
                got = phase_bench.final_check(path, "waving")
        self.assertEqual(got["bad"], [hand_failure])
