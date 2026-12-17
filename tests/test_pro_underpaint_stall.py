"""同じ崩れが続く下塗りは保留し、再開で直るまでは影へ進まない。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from atelier.ai import scene_strokes
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class ProUnderpaintStallTest(unittest.TestCase):
    def test_same_flaw_pauses_underpaint_and_retries_before_shadow(self):
        red = (221, 35, 41)
        options, log = [], []
        corrected = (210, 39, 47)

        class ShapeCheck(Clean):
            @staticmethod
            def request(image, prompt):
                missing = ["apple"] if image.getpixel((18, 36)) == red else []
                return {"readable": True, "missing": missing, "extra": [], "read": {}}

        def fill(_reference, size, *, stop, parts=None, figure=False, **kw):
            options.append((bool(kw.get("protect_edges")), kw.get("ink_guide") is not None))
            if len(options) > 20:
                raise AssertionError("下塗りの描き直しが終わりません")
            return Image.new("RGB", size, red if len(options) <= 4 else corrected), 1

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=fill), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            keep = Path(d) / "k"
            with self.assertRaises(pause_keep.Paused) as paused:
                pro_stop.draw(Rec(), "red apple", 7, (64, 96), keep,
                              checks=ShapeCheck, prefer_quality=True, say=log.append, pause_key="stall")
            self.assertEqual(paused.exception.key, "stall")
            self.assertEqual(options, [(False, False), (True, False), (True, True), (True, True)], log[-20:])
            self.assertFalse(any("「影／" in m for m in log))
            report = json.loads((keep / "progress.json").read_text(encoding="utf-8"))
            self.assertEqual((report["state"], report["phase"]), ("paused", "下塗り"))
            self.assertTrue(Path(report["image"]).is_file())
            saved = pause_keep.state("stall")
            self.assertIsNotNone(saved)
            position = saved["plan"]["pos"]
            self.assertEqual(saved["plan"]["steps"][position]["status"], "todo")
            log.clear()
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), keep,
                                   checks=ShapeCheck, prefer_quality=True, say=log.append,
                                   pause_key="stall", resume=True)
            steps = [m for m in log if m.startswith("工程 ")]
            self.assertIn("「下塗り／確かめる ", steps[0])
            paint_at = next(i for i, m in enumerate(steps) if "「下塗り／描く」" in m)
            shadow_at = next(i for i, m in enumerate(steps) if "「影／描く」" in m)
            self.assertLess(paint_at, shadow_at)
            self.assertFalse(any(any(k in m for k in ("「ラフ画／", "「アタリ／", "「線画／", "「清書／"))
                                 for m in steps[:shadow_at]))
            self.assertEqual(len(options), 5)
        self.assertTrue(any(s["name"].startswith("影／") and s["status"] == "done" for s in result["plan"]), log[-20:])


if __name__ == "__main__":
    unittest.main()
