"""Plus tracing contract and safeguards."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from atelier.ai import phases, plus_trace
from atelier.app.settings import AI_MODE, PLUS, PRECISE, SELECT, studio_way
from atelier.bench.phase_bench import NoChecks


def sample():
    im = Image.new("RGB", (240, 280), "#f4ead4")
    d = ImageDraw.Draw(im)
    d.ellipse((46, 28, 192, 213), fill="#f4c3a0", outline="#48342c", width=3)
    d.ellipse((82, 100, 103, 110), fill="#594440")
    d.ellipse((138, 100, 150, 109), fill="#a76a61")
    d.arc((110, 142, 126, 151), 0, 175, fill="#ac6565", width=2)
    d.line([(180, 194), (200, 159), (213, 153), (221, 160), (216, 176), (213, 193)],
           fill="#57443c", width=2)
    return im


class FixturePainter:
    def __init__(self, image):
        self.image = image
        self.calls = []

    def paint(self, prompt, seed, **kwargs):
        self.calls.append((prompt, seed))
        return self.image.copy()

    def refine(self, *args, **kwargs):
        self.calls.append("refine")
        raise AssertionError("unexpected regeneration")


class PlusTest(unittest.TestCase):
    def test_four_mode_dispatch(self):
        self.assertEqual([studio_way(mode, "") for mode in (AI_MODE, SELECT, PRECISE, PLUS)],
                         ["auto", "auto", "phases", "plus"])

    def test_construction_uses_rough_scene_shape_and_centers(self):
        reference = Image.new("RGB", (240, 320), "#efdec3")
        painter = ImageDraw.Draw(reference)
        painter.ellipse((27, 110, 104, 225), fill="#26759a")
        painter.ellipse((133, 154, 206, 241), fill="#6a953f")
        layout = plus_trace.composition(reference)
        rough = plus_trace.construction_strokes(reference, layout, "rough")
        atari = plus_trace.construction_strokes(reference, layout, "atari")
        self.assertTrue(any(stroke["what"] == "塊の中心" for stroke in atari))
        from atelier.paint.stroke_render import render

        for strokes in (rough, atari):
            image = render(strokes, reference.size).convert("L")
            for box in ((20, 100, 113, 233), (126, 145, 212, 249)):
                self.assertLess(image.crop(box).getextrema()[0], 210)

    def test_plus_paint_can_match_the_saved_pixels(self):
        from atelier.paint.pro_layers import paint_layer

        below = Image.new("RGB", (2, 2), (245, 245, 245))
        picture = below.copy()
        picture.putpixel((1, 1), (244, 246, 245))
        paint = paint_layer(picture, below, exact=True)
        self.assertEqual(paint.getpixel((0, 0))[3], 0)
        self.assertEqual(Image.alpha_composite(below.convert("RGBA"), paint).convert("RGB").tobytes(),
                         picture.tobytes())

    def test_clean_keeps_small_eye_mouth_and_hand_features(self):
        reference = sample()
        paths = plus_trace.contours(reference)
        from atelier.paint.stroke_render import render

        for phase, tool in (("ink", "pen"), ("clean", "gpen")):
            ink = plus_trace.strokes(reference, paths, phase, tool)
            self.assertTrue(all(stroke["tool"] == tool for stroke in ink))
            im = render(ink, reference.size).convert("L")
            for box in ((78, 97, 107, 115), (134, 97, 154, 113), (106, 142, 130, 156), (198, 148, 224, 180)):
                self.assertLess(im.crop(box).getextrema()[0], 175, (phase, box))

    def test_cleanup_retraces_existing_brush_centres(self):
        from atelier.paint.stroke_render import render

        ink = Image.new("RGB", (100, 100), "white")
        ImageDraw.Draw(ink).line((15, 50, 85, 50), fill="black", width=9)
        old = render(plus_trace.strokes(ink, plus_trace.contours(ink), "clean", "gpen"), ink.size)
        paths = plus_trace.contours(ink, ink=True)
        clean = render(plus_trace.strokes(ink, paths, "clean", "gpen"), ink.size)
        self.assertGreater(old.getpixel((50, 50))[0], 220)
        self.assertLess(clean.getpixel((50, 50))[0], 150)
        self.assertGreater(clean.getpixel((50, 45))[0], 220)
        self.assertGreater(clean.getpixel((50, 55))[0], 220)

    def test_ink_starts_above_the_floor_and_finishes_each_stroke(self):
        reference = Image.new("RGB", (100, 100), "white")
        paths = [[(10, 90), (90, 90)], [(22, 40), (21, 20), (20, 10)]]
        for phase, tool in (("ink", "pen"), ("clean", "gpen")):
            top, floor = plus_trace.strokes(reference, paths, phase, tool)
            self.assertEqual(top["points"][0][:2], (20, 10))
            self.assertEqual(top["points"][-1][:2], (22, 40))
            self.assertEqual(floor["points"][0][:2], (10, 90))

    def test_faint_face_detail_does_not_enable_faint_background_texture(self):
        reference = Image.new("RGB", (120, 100), (200, 200, 200))
        draw = ImageDraw.Draw(reference)
        draw.line((49, 61, 70, 61), fill=(194, 194, 194), width=2)
        draw.line((7, 61, 28, 61), fill=(194, 194, 194), width=2)
        self.assertEqual(plus_trace.contours(reference), [])
        paths = plus_trace.contours(reference, face_points={
            "left_eye": (45, 42), "right_eye": (75, 42), "nose": (60, 52),
        })
        self.assertTrue(paths)
        self.assertTrue(all(x >= 45 for path in paths for x, _ in path))

    def test_early_count_checks_block_mismatch_and_record_unverified(self):
        from unittest.mock import patch

        prompt = "still life, one blue teapot and one green pear"
        self.assertEqual(plus_trace.requested_counts(prompt), [("blue teapot", 1), ("green pear", 1)])
        painter = FixturePainter(sample())
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                plus_trace, "object_counts", return_value={"blue teapot": 2}):
            keep = Path(tmp)
            with self.assertRaisesRegex(RuntimeError, "blue teapot"):
                phases.draw(painter, prompt, 19, painter.image.size, keep,
                            checks=NoChecks, prefer_quality=True, plus=True, thinker_model=None)
            import json

            record = json.loads((keep / "plus-source.json").read_text())
            self.assertEqual(record["object_counts"], {"blue teapot": 2})
            self.assertTrue(any("green pear" in value for value in record["unverified"]))
            self.assertFalse(list(keep.glob("*下塗り*")))

    def test_unread_scene_tags_are_recorded_without_blocking_an_observed_still_life(self):
        from unittest.mock import patch
        from atelier.ai import scene_strokes

        class SceneTagger(NoChecks):
            @staticmethod
            def request(_image, _prompt):
                return {"readable": True, "missing": ["still life", "scenery"],
                        "tag_missing": ["still life", "scenery"]}

        painter = FixturePainter(sample())
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                plus_trace, "object_counts", return_value={"blue teapot": 1, "green pear": 1}), patch.object(
                scene_strokes, "composition", wraps=scene_strokes.composition) as layout:
            got = phases.draw(painter, "still life, scenery, no humans, one blue teapot and one green pear", 19,
                              painter.image.size, Path(tmp), checks=SceneTagger, plus=True,
                              prefer_quality=True, only_draw=True, thinker_model=None)
        self.assertTrue(any(call.kwargs.get("detail") for call in layout.call_args_list))
        self.assertFalse(got["complete"])
        self.assertEqual(got["source_check"]["found"], [])
        self.assertEqual(set(got["source_check"]["unverified"]), {"still life", "scenery"})
        self.assertTrue(any(row["phase"] == "下塗り" for row in got["phases"]))

    def test_source_missing_blocks_color_and_keeps_record(self):
        class Missing(NoChecks):
            @staticmethod
            def request(_image, _prompt):
                return {"readable": True, "missing": ["pear"], "people": [], "body": []}

        painter = FixturePainter(sample())
        sources, previews = [], []
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(RuntimeError, "pear"):
            keep = Path(tmp)
            try:
                phases.draw(painter, "blue teapot, green pear", 19, painter.image.size, keep,
                            checks=Missing, prefer_quality=True, plus=True, thinker_model=None, pause_key="plus-test-source-rejected",
                            on_base=sources.append, on_preview=previews.append)
            finally:
                self.assertIn("pear", (keep / "plus-source.json").read_text())
                self.assertIn('"state": "blocked"', (keep / "progress.json").read_text())
                self.assertFalse(list(keep.glob("*下塗り*")))
                self.assertEqual(len(painter.calls), 1)
                self.assertEqual([im.tobytes() for im in sources], [painter.image.tobytes()])
                self.assertEqual(previews, [])

    def test_rejected_paint_does_not_publish_the_generated_source(self):
        import json
        from unittest.mock import patch
        from atelier.ai import scene_strokes

        reference = sample()
        candidate = Image.new("RGB", reference.size, "#4c91ad")
        painter = FixturePainter(reference)
        previews = []

        class DetectLoss(NoChecks):
            @staticmethod
            def request(image, prompt):
                missing = ["pear"] if image.getpixel((0, 0)) == (76, 145, 173) else []
                return {"readable": True, "missing": missing}

        with tempfile.TemporaryDirectory() as tmp, patch.object(
                scene_strokes, "flat_color", return_value=(candidate, 1)):
            keep = Path(tmp)
            with self.assertRaisesRegex(RuntimeError, "下塗り.*pear"):
                phases.draw(painter, "still life, scenery, pear, no humans", 19, reference.size, keep,
                            on_preview=previews.append, checks=DetectLoss, plus=True, prefer_quality=True,
                            thinker_model=None)
            self.assertEqual(json.loads((keep / "progress.json").read_text())["state"], "blocked")
            self.assertFalse(any(image.tobytes() == reference.tobytes() for image in previews))
            self.assertNotIn("下塗り", [image.info[phases.PHASE_TAG]["phase"] for image in previews])

    def test_pose_reports_wrong_side_and_unreadable(self):
        self.assertEqual(plus_trace.raised_side("右手を上げる"), "right")
        self.assertEqual(plus_trace.raised_side("raise the left hand"), "left")
        self.assertEqual(plus_trace.pose_result("right", {"right_wrist": (10, 31), "right_shoulder": (15, 20),
                                                        "right_elbow": (10, 25),
                                                        "left_wrist": (30, 0)}), "mismatch")
        self.assertEqual(plus_trace.pose_result("right", {"right_wrist": (274, 334),
                                                        "right_shoulder": (293, 262),
                                                        "right_elbow": (174, 343)}), "unverified")
        self.assertEqual(plus_trace.pose_result("right", {}), "unverified")

    def test_unreadable_finish_does_not_repeat_the_same_rejected_repair(self):
        from unittest.mock import patch
        from atelier.ai import phase_tools
        from atelier.qc import picture_flaws

        box = (3, 3, 8, 8)
        marker = (3, 3)
        painter = FixturePainter(sample())
        attempts = []

        def edge_streaks(image):
            repaired = image.convert("RGB").getpixel(marker) == (1, 2, 3)
            return {"readable": True, "share": 0.5, "boxes": [box] if repaired else [box, (8, 3, 13, 8)]}

        def smooth(image, _boxes):
            attempts.append(image.convert("RGB").getpixel(marker))
            self.assertLessEqual(len(attempts), phases.NO_PROGRESS)
            candidate = image.copy()
            candidate.putpixel(marker, (1, 2, 3))
            return candidate, 1

        with tempfile.TemporaryDirectory() as tmp, patch.object(picture_flaws, "edge_streaks", edge_streaks), patch.object(
                phase_tools, "smooth_streaks", smooth):
            result = phases.draw(painter, "still life, scenery, a vase, no humans", 19, painter.image.size,
                                 Path(tmp), checks=NoChecks, prefer_quality=True, plus=True, thinker_model=None)
        self.assertTrue(attempts)
        self.assertFalse(result["complete"])
        self.assertTrue(any("端に縦の筋" in item for item in result["unresolved"]))

    def test_stopped_plus_saves_visible_pixels_without_overwriting_previous_stop(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from atelier.app.window.ai_results import AiResultsMixin

        with tempfile.TemporaryDirectory() as tmp:
            window = SimpleNamespace(library=Mock(), library_panel=Mock(), job=None)
            studio = SimpleNamespace(out=Path(tmp), painter=None)
            first = Image.new("RGB", (12, 12), "#ff0000")
            second = Image.new("RGB", (12, 12), "#00ff00")
            with patch("atelier.app.window.ai_results.time.strftime", return_value="fixed"):
                for image in (first, second):
                    AiResultsMixin._keep_stopped(window, {"image": "missing.png"}, studio, visible=image)
            calls = window.library.add_work.call_args_list
            self.assertEqual(len(calls), 2)
            self.assertNotEqual(calls[0].args[0], calls[1].args[0])
            for call, expected in zip(calls, (first, second)):
                with Image.open(call.args[0]) as saved:
                    self.assertEqual(saved.tobytes(), expected.tobytes())
                self.assertTrue(call.args[1]["generated_underdrawing"])

    def test_rough_redo_reuses_the_generated_source(self):
        painter = FixturePainter(sample())
        rough_visits = []

        def confirm(_index, name, _image, _row):
            if name == "ラフ画":
                rough_visits.append(name)
                return phases.REDO if len(rough_visits) == 1 else None

        with tempfile.TemporaryDirectory() as tmp:
            phases.draw(painter, "portrait", 19, painter.image.size, Path(tmp),
                        checks=NoChecks, plus=True, prefer_quality=True, only_draw=True,
                        confirm=confirm, thinker_model=None)
        self.assertEqual(len(rough_visits), 2)
        self.assertEqual(painter.calls, [("portrait", 19)])

    def test_trace_records_one_foundation_and_five_brush_phases(self):
        from unittest.mock import patch
        from atelier.ai import scene_strokes

        painter = FixturePainter(sample())
        previews = []
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                plus_trace, "contours", wraps=plus_trace.contours) as trace, patch.object(
                scene_strokes, "composition", wraps=scene_strokes.composition) as layout:
            got = phases.draw(painter, "portrait", 19, painter.image.size, Path(tmp),
                              checks=NoChecks, plus=True, prefer_quality=True, only_draw=True,
                              on_preview=previews.append, thinker_model=None)
            atari = next(row for row in got["phases"] if row["phase"] == "アタリ")
            visible = next(im for im in previews if im.info[phases.PHASE_TAG]["phase"] == "アタリ")
            with Image.open(atari["image"]) as saved:
                self.assertEqual(saved.tobytes(), visible.tobytes())
        self.assertTrue(any(call.kwargs.get("ink") for call in trace.call_args_list))
        self.assertFalse(any(call.kwargs.get("detail") for call in layout.call_args_list))
        self.assertEqual(painter.calls, [("portrait", 19)])
        self.assertTrue(got["generated_underdrawing"])
        self.assertFalse(got["complete"])
        tags = {im.info[phases.PHASE_TAG]["phase"]: im.info[phases.PHASE_TAG] for im in previews}
        for label, tool in (("ラフ画", "pencil"), ("アタリ", "color_pencil"), ("線画", "pen"), ("清書", "gpen")):
            self.assertEqual(tags[label]["tool"], tool)
            self.assertTrue(tags[label]["strokes"])
        atari = next(row for row in got["phases"] if row["phase"] == "アタリ")
        self.assertTrue(atari["changed"])
        self.assertGreater(atari["diff"], 0)
        self.assertTrue(tags["下塗り"]["draw_on_layer"])
