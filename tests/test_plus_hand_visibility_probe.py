"""Retain positive evidence about visible fingers in an automatic local repair."""
import unittest
from unittest.mock import patch

from PIL import Image
from atelier.ai.plus_pipeline import _improves, inspect


class PlusHandVisibilityTest(unittest.TestCase):
    def review(self, count, bad):
        # Stabilize the untouched raised hand and ask that the lower one
        # remain intact. The two test reports differ only within its region.
        open_hand = dict(box=(25, 60, 145, 175), seen=True, bad=[],
                         measure={"fingers": {"count": 4}})
        low_hand = dict(box=(250, 460, 345, 550), seen=True, bad=bad,
                        measure={"fingers": {"count": count}})
        with patch("atelier.qc.request_check.check", return_value={"readable": True}), \
             patch("atelier.ai.two_stage.keypoints", return_value={
                 "right_elbow": (77, 320), "right_wrist": (80, 150),
                 "left_elbow": (302, 360), "left_wrist": (302, 480),
             }), patch("atelier.qc.hand_check.check", return_value={
                 "readable": True, "hands": [open_hand, low_hand],
             }):
            return inspect(Image.new("RGB", (384, 576)), "raised right palm")

    def test_clean_report_must_not_hide_four_previously_readable_fingers(self):
        before = self.review(4, ["palm ratio"])
        nominally_clean = self.review(None, [])
        self.assertFalse(_improves(before, nominally_clean, before.defects[0]))

    def test_fixed_proportions_can_preserve_four_visible_fingers(self):
        before = self.review(4, ["palm ratio"])
        after = self.review(4, [])
        self.assertTrue(_improves(before, after, before.defects[0]))

    def test_five_non_thumb_fingers_can_be_repaired_to_four(self):
        before = self.review(5, ["too many fingers"])
        after = self.review(4, [])
        self.assertTrue(_improves(before, after, before.defects[0]))

    def test_detector_without_a_before_count_does_not_invent_one(self):
        before = self.review(None, ["palm ratio"])
        after = self.review(None, [])
        self.assertTrue(_improves(before, after, before.defects[0]))

    def test_lower_count_cannot_pass_even_if_text_warning_goes_missing(self):
        before = self.review(4, ["palm ratio"])
        after = self.review(3, [])
        self.assertFalse(_improves(before, after, before.defects[0]))
