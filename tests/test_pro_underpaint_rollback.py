"""Rejected Pro pigment must not replace the accepted ink while Pro returns to the underpaint.

崩れた下塗りは採らずに採用済みの清書へ戻し、下塗りの中で崩れの所を直してから先へ進む（保留にも、回数での打ち切りにもしない。B-396）"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import phase_dirt, phase_tools as pt, scene_strokes
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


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
            got = pro_stop.draw(Rec(), "red apple, cel shading", 7, (64, 96), Path(d) / "stage",
                                checks=Checks, prefer_quality=True, pause_key="underpaint-rejected", confirm=confirm)
            rejected = [r for r in got["history"] if r["phase"] == "下塗り" and marker in r]
            self.assertGreaterEqual(len(rejected), 1)
            self.assertGreaterEqual(got["backs"], 1)
            self.assertEqual(len(checked_ink), 1)
            for row in rejected:
                # 採らなかった下塗りの代わりに置いた絵は、採用済みの清書そのもの
                self.assertEqual(Image.open(row["image"]).convert("RGB").tobytes(),
                                 checked_ink[0].convert("RGB").tobytes())
            # 下塗りの中で崩れの所を直してから先へ進む（崩れた色は最後の絵に残らない）
            self.assertTrue(any(s["name"].startswith("影／") and s["status"] == "done" for s in got["plan"]), got["plan"][-3:])
            self.assertFalse(corrupted(got["image"].convert("RGB")))


if __name__ == "__main__":
    unittest.main()
