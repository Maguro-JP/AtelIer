"""A rejected stage does not turn into a finished Pro result."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import ImageDraw

from atelier.ai import finish_recipes, phase_dirt, phase_tools, phases
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec


class ProductionRecoveryTest(unittest.TestCase):
    def draw_job(self, bad_attempts):
        bad = (124, 17, 83)
        seen = []

        class Checks(Clean):
            @staticmethod
            def request(image, prompt):
                missing = ["apple"] if image.getpixel((16, 20)) == bad else []
                return {"readable": True, "missing": missing, "extra": [], "read": {}}

        def finish(op, image, source, **kw):
            if op.key != "edges":
                return image, [], "not needed"
            seen.append(kw.get("conservative", 0))
            if len(seen) > bad_attempts:
                return image, [], "not needed"
            out = image.copy()
            ImageDraw.Draw(out).rectangle((12, 15, 21, 25), fill=bad)
            return out, [object()], None

        def allow(before, after, **kw):
            return after if after is not None else before, [], {}

        with TemporaryDirectory() as d, patch.object(finish_recipes, "render_pass", side_effect=finish), \
                patch.object(phase_tools,"lines",return_value={"readable":True,"gap":.02,"max_gap":.01}), \
                patch.object(phase_dirt, "admit", side_effect=allow), patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            got = phases.draw(Rec(), "red apple, oil painting", 7, (64, 96), Path(d) / "stage",
                              checks=Checks, prefer_quality=True, pause_key="pro-recovery")
            saved = pause_keep.state("pro-recovery")
        return got, seen, saved

    def test_bad_detail_returns_to_detail_instead_of_starting_final_check(self):
        got, seen, saved = self.draw_job(2)
        self.assertEqual(seen, [0, 1, 2])
        self.assertEqual(got["backs"], 2)
        rows = [row for row in got["history"] if row["phase"] == "ディテール"]
        self.assertEqual([r["recovery"]["target"] for r in rows if "recovery" in r],
                         ["ディテール", "ディテール"])
        self.assertFalse(any(r["phase"] == "仕上げ" for r in got["history"][:got["history"].index(rows[-1])]))
        self.assertIsNone(saved)

    def test_no_further_finish_if_all_available_methods_fail(self):
        got, seen, saved = self.draw_job(5)
        self.assertEqual(seen, [0, 1, 2])
        self.assertFalse(got["complete"])
        self.assertEqual(got["asked"]["phase"], "ディテール")
        self.assertEqual(saved["st"]["phase_recovery"]["ディテール"], 2)
        self.assertFalse(any(s["name"].startswith("仕上げ／") and s["status"] == "done" for s in got["plan"]))

    def test_engine_describes_blocked_underpaint_as_unfinished(self):
        from atelier.ai.engine import Studio
        from atelier.bench.phase_bench import Words

        with TemporaryDirectory() as d:
            studio = Studio(Words(), Rec(), Path(d))
            messages = []
            result = {
                "phases": [], "history": [], "total": 11, "checked": True,
                "left": ["斑点が残っています"], "complete": False, "image": object(),
                "asked": {"phase": "下塗り", "item": "斑点"},
            }
            with patch.object(phases, "draw", return_value=result), \
                    patch.object(studio, "_save", return_value=Path(d) / "preview.png") as save, \
                    patch.object(pause_keep, "save_preview", return_value=Path(d) / "preview.png") as preview, \
                 patch.object(studio, "_inspect"):
                studio._draw_phases("red apple", 7, "", (64, 96), messages.append, None, None)
            self.assertTrue(any("下塗り" in m and "未完成" in m for m in messages), messages)
            self.assertFalse(any("最後の工程まで描きました" in m for m in messages), messages)
            self.assertFalse(studio.last_passed)
            save.assert_not_called()
            preview.assert_called_once()
