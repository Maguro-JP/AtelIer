"""Pro pen shading is opt-in, and stroke assets survive cleanup and resume."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import ink_shadow, phase_dirt, phases, stroke_shapes as sh
from atelier.files import pause_keep
from atelier.paint import stroke_render
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class ProInkShadowTest(TestCase):
    def test_explicit_style_only(self):
        for prompt in ("manga, hatching", "線で陰影を入れる", "斜線で影を描く"):
            self.assertTrue(ink_shadow.requested(prompt))
        for prompt in ("plain ink", "ハッチングなし", "ink, no hatching", "hatching, without shadows", "bird hatchling"):
            self.assertFalse(ink_shadow.requested(prompt))

    def test_untouched_paper_and_existing_ink(self):
        image = Image.new("RGB", (96, 96), "white")
        ImageDraw.Draw(image).line((48, 10, 48, 70), fill=(120, 120, 120), width=5)
        hatch = sh.stroke("pen", (60, 60, 60), 2, [(10, 44), (80, 44)], "影", 96, 96, low=.5, high=.9)
        cut = ink_shadow.keep_clear([hatch], image)
        self.assertEqual(len(cut), 2)
        before = np.asarray(image)
        after = np.asarray(stroke_render.render(cut, image.size, paper=image))
        changed = (before != after).any(axis=2)
        self.assertTrue(changed[:, :40].any())
        self.assertTrue(changed[:, 56:].any())
        self.assertFalse(changed[before[:, :, 0] < 175].any())

    def test_plan_does_not_treat_a_flat_dark_coat_as_shadow(self):
        ink = Image.new("RGB", (120, 160), "white")
        src = Image.new("RGB", ink.size, "white")
        labels = np.zeros((160, 120), dtype="uint8")
        labels[30:130, 20:100] = 4
        pen = ImageDraw.Draw(src)
        pen.rectangle((20, 30, 99, 129), fill=(71, 71, 71))
        self.assertFalse(ink_shadow.plan(src, ink, labels))
        pen.polygon([(24, 60), (95, 80), (75, 122), (24, 110)], fill=(35, 35, 35))
        strokes = ink_shadow.plan(src, ink, labels)
        self.assertTrue(strokes)
        self.assertEqual({line["tool"] for line in strokes}, {"pen"})
        for line in strokes:
            for x, y, _ in line["points"]:
                self.assertEqual(labels[round(y), round(x)], 4)

    def test_pipeline_saves_and_replays_accepted_pen_shading(self):
        def fixture(ref, ink, labels):
            w, h = ink.size
            return [sh.stroke("pen", (45, 45, 45), 1.8, [(7, 38), (16, 38), (23, 38)],
                              "線で入れる影", w, h, low=.55, high=.9)]

        def interrupt_once(marks, contour_ink):
            if not interrupted:
                interrupted.append(True)
                raise RuntimeError("simulated cleanup interruption")
            return keep(marks, contour_ink)

        interrupted = []
        keep = ink_shadow.keep_clear
        with TemporaryDirectory() as work, patch.object(pause_keep, "ROOT", Path(work) / "paused"), \
                patch.object(ink_shadow, "plan_any", side_effect=fixture) as plan, \
                patch.object(ink_shadow, "keep_clear", side_effect=interrupt_once) as retain, \
                patch.object(phase_dirt, "admit", side_effect=lambda _before, after, **_: (after, [], {})):
            args = Rec(), "1girl, school uniform, hatching", 7, (64, 96), Path(work) / "drawing"
            options = dict(checks=Clean, prefer_quality=True, pause_key="shadow-resume")
            with self.assertRaises(pause_keep.Paused):
                phases.draw(*args, **options)
            saved = pause_keep.state("shadow-resume")
            self.assertTrue(saved["st"]["figure_ink_shadow"]["strokes"])
            self.assertEqual(plan.call_count, 1)
            got = pro_stop.draw(*args, **options, resume=True)
            phases_by_name = {r["phase"]: r for r in got["phases"]}
            self.assertEqual(plan.call_count, 1)
            self.assertGreaterEqual(retain.call_count, 1)
            for name in ("線画", "清書"):
                row = phases_by_name[name]
                self.assertGreater(row["numbers"].get("shadow_strokes", 0), 0, row)
                self.assertTrue(Path(row["image"]).is_file())
