"""A measured hand defect is repaired before it reaches Pro's pen."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from atelier.ai import hand_tools, phase_dirt, trace_lines
from tests.test_phase_tools import Clean, Rec
from tests.test_phases import CLEAN_HAND
from tests import pro_stop


class ProAtariHandGuideTest(unittest.TestCase):
    def test_pen_receives_only_a_verified_guide_repair(self):
        box = [8, 16, 24, 32]
        target = (18, 22)
        ghost = "指の間に薄い指がある（1 本）"
        other = "指を数えられない（重なって隠れている）"
        repaired = (13, 19, 23)
        source = []
        references = []
        real_paths = trace_lines.paths

        class Painter(Rec):
            def paint(self, *args, **kwargs):
                image = super().paint(*args, **kwargs)
                source.append(image)
                return image

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                original = bool(source) and image.tobytes() == source[0].tobytes()
                fixed = image.getpixel(target) == repaired
                flaws = [ghost] if original and not fixed else []
                return dict(CLEAN_HAND, readable=True,
                            bad=[f"手 1: {x}" for x in flaws] + [f"手 2: {other}"],
                            hands=[{"box": box, "angle": 16, "bad": flaws, "seen": True},
                                   {"box": [42, 16, 58, 32], "angle": 0, "bad": [other], "seen": True}])

        def repair(image, coords, angle):
            self.assertEqual((coords, angle), (box, 16))
            out = image.copy()
            out.putpixel(target, repaired)
            mask = Image.new("L", image.size)
            mask.putpixel(target, 255)
            return out, mask

        def paths(reference, *args, **kwargs):
            # 線画は元絵（補修した手の跡の絵）の線を trace_lines で 1 本ずつなぞる（0.1.239 から）。
            # 線画は bridge=False で呼ぶ（trace_lines.paths）ので、引数はそのまま本物に渡す
            references.append(reference)
            return real_paths(reference, *args, **kwargs)

        with TemporaryDirectory() as d, patch.object(phase_dirt, "admit", side_effect=lambda before, after, **_: (after, [], {})), \
                patch.object(hand_tools, "clear_ghost_finger", side_effect=repair) as action, \
                patch.object(trace_lines, "paths", side_effect=paths):
            got = pro_stop.draw(Painter(), "1girl, red scarf, cel shading", 7, (64, 96), Path(d),
                              checks=Checks, prefer_quality=True)
        action.assert_called_once()
        self.assertEqual(len(source), 1, "Pro must not regenerate the guide")
        self.assertNotEqual(source[0].getpixel(target), repaired)
        self.assertTrue(any(ref.getpixel(target) == repaired for ref in references))
        self.assertTrue(any(other in f for f in got["left"]), got["left"])
        self.assertFalse(got["complete"])

    def test_guard_rejects_unreadable_lost_or_newly_broken_hands_and_mask_leaks(self):
        image = Image.new("RGB", (64, 64), "white")
        fixed = image.copy()
        fixed.putpixel((12, 14), (200, 200, 200))
        mask = Image.new("L", image.size)
        mask.putpixel((12, 14), 255)
        ghost = "指の間に薄い指がある"
        target = dict(box=[8, 8, 28, 28], angle=0, bad=[ghost], seen=True)
        other = dict(box=[37, 8, 57, 28], angle=0, bad=[], seen=True)
        report = dict(readable=True, bad=[f"手 1: {ghost}"], hands=[target, other])
        clean = {**target, "bad": []}
        good = dict(readable=True, bad=[], hands=[clean, other])
        for label, candidate_report in {
            "unreadable": {**good, "readable": False},
            "lost other hand": {**good, "hands": [clean]},
            "still detected": {**good, "hands": [target, other]},
            "moved target": {**good, "hands": [{**clean, "box": [8, 32, 28, 52]}, other]},
            "new flaw": {**good, "bad": ["手 2: 指を数えられない"]},
        }.items():
            with self.subTest(label), patch.object(hand_tools, "clear_ghost_finger", return_value=(fixed, mask)):
                self.assertEqual(hand_tools.repair_guide_ghosts(
                    image, report, lambda _: candidate_report, lambda *_: True), (image, report, 0))
        with patch.object(hand_tools, "clear_ghost_finger", return_value=(fixed, Image.new("L", image.size))):
            self.assertEqual(hand_tools.repair_guide_ghosts(
                image, report, lambda _: good, lambda *_: True), (image, report, 0))
        with patch.object(hand_tools, "clear_ghost_finger", return_value=(fixed, mask)):
            self.assertEqual(hand_tools.repair_guide_ghosts(
                image, report, lambda _: good, lambda *_: False), (image, report, 0))
            self.assertEqual(hand_tools.repair_guide_ghosts(
                image, report, lambda _: good, lambda *_: True), (fixed, good, 1))
