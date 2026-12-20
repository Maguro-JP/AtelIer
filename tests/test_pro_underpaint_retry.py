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

    def test_rejected_underpaint_is_repaired_before_running_later_stages(self):
        """崩れた下塗りは、影より前に下塗りの中で直す。塗り分けは初めから細かい塗り分け（縁を守り清書の線で分ける）の 1 回で、
        同じ塗り分けをやり直さずに崩れの所を直す直し方へ移る（同じ手本と清書からは同じ絵しか出ない）"""
        for fail_attempts in (1, 2, 3):
            result, options, log = self.run_with(fail_attempts)
            self.assertEqual(options, [(True, True)], log[-30:])
            self.assertGreaterEqual(result["backs"], 1)
            self.assertIsNone(result["asked"])
            base_draws = [i for i, s in enumerate(result["plan"]) if s["name"] == "下塗り／描く" and s["status"] != "dropped"]
            self.assertGreaterEqual(len(base_draws), 2)
            self.assertFalse(any(s["name"].startswith("影／") for s in result["plan"][:base_draws[-1]]))
            self.assertTrue(any(r.get("shape_back") for r in result["history"] if r["phase"] == "下塗り"))
            self.assertTrue(any(s["name"].startswith("影／") and s["status"] == "done" for s in result["plan"]))


if __name__ == "__main__":
    unittest.main()
