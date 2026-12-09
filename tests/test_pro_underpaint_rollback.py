"""Rejected Pro pigment must not replace the accepted ink in a paused drawing."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import ImageDraw

from atelier.ai import phase_dirt, phase_tools as pt, phases, scene_strokes
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec


class ProUnderpaintRollbackTest(unittest.TestCase):
    def test_rejected_shape_keeps_last_accepted_ink(self):
        self.check_rollback("shape_back")

    def test_rejected_line_loss_keeps_last_accepted_ink(self):
        self.check_rollback("line_back")

    def check_rollback(self, marker):
        bad = (189, 77, 185)
        checked_ink = []

        def corrupted(image):
            pixels = np.asarray(image.crop((24, 34, 40, 55)))
            return (pixels == bad).all(axis=2).sum() > 30

        class Checks(Clean):
            @staticmethod
            def request(image, prompt):
                missing = ["red apple"] if marker == "shape_back" and corrupted(image) else []
                return {"readable": True, "missing": missing, "extra": [], "read": {}}

        def flat(reference, size, **kwargs):
            out = reference.resize(size).convert("RGB")
            ImageDraw.Draw(out).rectangle((24, 34, 39, 54), fill=bad)
            return out, 2

        def confirm(_i, phase, image, _row):
            if phase == "清書":
                checked_ink.append(image.copy())

        def allow(before, after, **_):
            return after if after is not None else before, [], {}

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=flat), \
                patch.object(phase_dirt, "admit", side_effect=allow), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(pt, "line_kept", side_effect=lambda _ink, current:
                             0.0 if marker == "line_back" and corrupted(current) else 1.0):
            got = phases.draw(Rec(), "red apple, cel shading", 7, (64, 96), Path(d) / "stage",
                              checks=Checks, prefer_quality=True, pause_key="underpaint-rejected", confirm=confirm)
            saved = pause_keep.state("underpaint-rejected")
            self.assertEqual(got["asked"]["phase"], "下塗り")
            self.assertEqual(got["backs"], 2)
            rejected = [r for r in got["history"] if r["phase"] == "下塗り" and marker in r]
            self.assertEqual(len(rejected), 3)
            self.assertFalse(got["complete"])
            self.assertEqual(len(checked_ink), 1)
            self.assertEqual(saved["st"]["image"].tobytes(), checked_ink[0].tobytes())
            self.assertNotIn("下塗り", saved["st"]["layers"])
            self.assertEqual(got["image"].tobytes(), checked_ink[0].tobytes())
