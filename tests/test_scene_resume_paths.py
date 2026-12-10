"""A Pro scene resumes the accepted drawing, not a new pixel trace."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw
from atelier.ai import phases, scene_strokes
from atelier.files import pause_keep
from tests.test_phase_tools import Clean


class SceneResumeGeometryTest(unittest.TestCase):
    def draw(self, pause=False, correction=False):
        ref = Image.new("RGB", (192, 256), "#9bbcdb")
        brush = ImageDraw.Draw(ref)
        brush.polygon([(0, 149), (38, 115), (69, 106), (133, 123), (192, 91), (192, 256), (0, 256)], "#5a7755")
        brush.polygon([(0, 214), (70, 160), (192, 199), (192, 256), (0, 256)], "#83994e")
        brush.polygon([(82, 181), (118, 201), (69, 256), (28, 256), (97, 202)], "#e7cbb1")
        calls = []
        ink = scene_strokes.ink

        class Painter:
            calls = 0

            def paint(self, *_args, **_options):
                self.calls += 1
                return ref.copy()

        def render(image, paths, tool, *, major_count):
            if pause and not calls and tool == "gpen":
                calls.append(None)
                raise TimeoutError("interrupted before inking")
            if tool == "gpen":
                calls.append((paths, major_count))
            return ink(image, paths, tool, major_count=major_count)

        with TemporaryDirectory() as folder, patch.object(scene_strokes, "ink", side_effect=render), \
                patch.object(pause_keep, "ROOT", Path(folder) / "paused"):
            painter = Painter()
            args = (painter, "landscape, hills and winding path, ink drawing", 7, ref.size, Path(folder) / "out")
            opts = dict(checks=Clean, only_draw=True, prefer_quality=True, pause_key="scene-test")
            if pause:
                with self.assertRaises(pause_keep.Paused) as stopped:
                    phases.draw(*args, **opts)
                self.assertIsInstance(stopped.exception.__cause__, TimeoutError)
                if correction:
                    saved = pause_keep.state("scene-test")
                    fixed = saved["st"]["image"].copy()
                    ImageDraw.Draw(fixed).ellipse((32, 46, 71, 80), fill="#111111")
                    saved["st"]["image"] = fixed
                    pause_keep.save("scene-test", "phases", "corrected ink", state=saved)
            result = phases.draw(*args, resume=pause, **opts)
            self.assertEqual(painter.calls, 1)
            self.assertIsNotNone(calls[-1])
            cleanup = next(row["image"] for row in result["phases"] if row["phase"] == "清書" and row.get("image"))
            return calls[-1], Image.open(cleanup).convert("RGB").tobytes()

    def test_pause_preserves_accepted_paths_and_cleanup_pixels(self):
        self.assertEqual(self.draw(), self.draw(pause=True))

    def test_correction_rejects_stale_accepted_paths(self):
        before = self.draw()[0]
        changed = self.draw(pause=True, correction=True)[0]
        self.assertNotEqual(before, changed)


if __name__ == "__main__":
    unittest.main()
