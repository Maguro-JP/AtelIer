"""Diagnostics keep rejected candidates separate from the Pro canvas and history."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from atelier.ai import phases, scene_strokes
from atelier.bench.phase_bench import rejected_underpaint_log
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec


class RejectedUnderpaintLogTest(unittest.TestCase):
    def test_bench_keeps_real_candidates_without_changing_the_restored_ink(self):
        color = (221, 35, 41)

        class ShapeCheck(Clean):
            @staticmethod
            def request(image, prompt):
                missing = ["apple"] if image.getpixel((18, 36)) == color else []
                return {"readable": True, "missing": missing, "extra": [], "read": {}}

        def fill(_image, size, **_):
            return Image.new("RGB", size, color), 1

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=fill), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            root = Path(d)
            qa = root / "qa"
            kwargs = dict(checks=ShapeCheck, prefer_quality=True)
            baseline = phases.draw(Rec(), "red apple", 7, (64, 96), root / "normal", **kwargs)
            self.assertFalse(qa.exists())
            measured = phases.draw(Rec(), "red apple", 7, (64, 96), root / "capture",
                                   qa_rejected_underpaint=rejected_underpaint_log(qa), **kwargs)
            self.assertEqual(measured["asked"]["phase"], "下塗り")
            self.assertFalse(measured["complete"])
            self.assertEqual(baseline["image"].tobytes(), measured["image"].tobytes())
            for index in range(1, 4):
                stem = f"reject-{index:02d}"
                report = json.loads((qa / f"{stem}.json").read_text(encoding="utf-8"))
                self.assertEqual(report["variant"], index - 1)
                self.assertFalse(report["accepted"])
                self.assertTrue(report["reasons"])
                for suffix in ("composite", "flat"):
                    with Image.open(qa / f"{stem}-{suffix}.png") as image:
                        self.assertEqual(image.getpixel((18, 36)), color)
            with Image.open(qa / "accepted-ink.png") as ink:
                self.assertEqual(ink.tobytes(), measured["image"].tobytes())
            self.assertTrue((qa / "reference.png").is_file())
            self.assertFalse(any(qa.name in str(r.get("image", "")) for r in measured["phases"]))
