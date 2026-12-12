"""Pro returns to the accepted ink when an underpaint removes a subject."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image
from atelier.ai import scene_strokes
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class ProUnderpaintRetryTest(unittest.TestCase):
    def run_with(self, fail_attempts):
        red = (221, 35, 41)
        good = (26, 157, 79)
        options = []
        log = []

        class ShapeCheck(Clean):
            @staticmethod
            def request(image, prompt):
                missing = ["apple"] if image.getpixel((18, 36)) == red else []
                return {"readable": True, "missing": missing, "extra": [], "read": {}}

        def fill(_reference, size, *, stop, parts=None, figure=False, **kw):
            options.append((bool(kw.get("protect_edges")), kw.get("ink_guide") is not None))
            return Image.new("RGB", size, red if len(options) <= fail_attempts else good), 1

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=fill), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k",
                                 checks=ShapeCheck, prefer_quality=True, say=log.append, pause_key="trial")
        return result, options, log

    def test_rejected_underpaint_is_repeated_before_running_later_stages(self):
        result, options, log = self.run_with(1)
        self.assertEqual(options, [(False, False), (True, False)], log[-30:])
        self.assertEqual(result["backs"], 1)
        base_draws = [i for i, s in enumerate(result["plan"]) if s["name"] == "下塗り／描く" and s["status"] != "dropped"]
        self.assertEqual(len(base_draws), 2)
        self.assertFalse(any(s["name"].startswith("影／") for s in result["plan"][:base_draws[-1]]))
        self.assertTrue(any(r.get("shape_back") for r in result["history"] if r["phase"] == "下塗り"))

    def test_first_correction_failure_adds_second_different_correction(self):
        result, options, log = self.run_with(2)
        self.assertEqual(options, [(False, False), (True, False), (True, True)], log[-30:])
        self.assertEqual(result["backs"], 2)
        self.assertIsNone(result["asked"])

    def test_exhausted_options_keep_retrying_until_the_underpaint_passes(self):
        """用意した直し方（2 つ）を使い切っても打ち切らず、検品を通るまで下塗りへ戻り続け、通ってから影へ進む。
        前は 2 回で止めて利用者に聞き、未完成で返した"""
        result, options, log = self.run_with(3)
        self.assertEqual(len(options), 4, log[-30:])
        self.assertEqual(options[:3], [(False, False), (True, False), (True, True)], log[-30:])
        self.assertIsNone(result["asked"])
        self.assertTrue(any(s["name"].startswith("影／") and s["status"] == "done" for s in result["plan"]))