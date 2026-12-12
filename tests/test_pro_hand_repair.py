"""Pro finishes a measured ghost-finger repair without clearing other failures."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from atelier.ai import phase_dirt
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class ProHandRepairTest(unittest.TestCase):
    def test_pro_finish_repairs_only_a_measured_ghost_gap_then_rechecks(self):
        from PIL import Image
        from atelier.ai import hand_tools
        from tests.test_phases import CLEAN_HAND

        ghost = "指の間に薄い指がある（1 本。余分な指が透けて描かれている）"
        untouched = "指を数えられない（重なって隠れている）"
        box, other = [8, 16, 24, 32], [40, 18, 55, 33]
        fixed = set()
        repaired_position = (18, 22)

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                found = image.getpixel(repaired_position) in fixed
                first = [] if found else [ghost]
                return dict(CLEAN_HAND, readable=True,
                            bad=([f"手 1: {ghost}"] if first else []) + [f"手 2: {untouched}"],
                            hands=[{"box": box, "angle": 16, "bad": first, "seen": True},
                                   {"box": other, "angle": -12, "bad": [untouched], "seen": True}])

        def repair(img, coords, angle):
            self.assertEqual((coords, angle), (box, 16))
            out = img.copy()
            color = tuple((c + 127) % 256 for c in img.getpixel(repaired_position))
            out.putpixel(repaired_position, color)
            fixed.add(color)
            mask = Image.new("L", img.size)
            mask.putpixel(repaired_position, 255)
            return out, mask

        def allow(before, after, **kw):
            return after if after is not None else before, [], {}

        with TemporaryDirectory() as d, patch.object(phase_dirt, "admit", side_effect=allow), \
                patch.object(hand_tools, "repair_guide_ghosts", side_effect=lambda image, report, *args: (image, report, 0)), \
                patch.object(hand_tools, "clear_ghost_finger", side_effect=repair) as action:
            got = pro_stop.draw(Rec(), "1girl, red scarf, cel shading", 7, (64, 96), Path(d), checks=Checks,
                              prefer_quality=True)
        action.assert_called_once()
        final = next(r for r in got["history"] if r["phase"] == "仕上げ")
        self.assertTrue(any(m["item"] == "手" and m["changed"] and m["outside"] == 0 for m in final["mends"]))
        self.assertTrue(any(s["kind"] == "recheck" and s["item"] == "手" for s in got["plan"]))
        self.assertFalse(any(ghost in f for f in got["left"]), got["left"])
        self.assertTrue(any(untouched in f for f in got["left"]), got["left"])
        self.assertFalse(got["complete"])
