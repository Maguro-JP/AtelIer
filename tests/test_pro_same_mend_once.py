"""同じ絵に同じ純粋な操作（模型を使わない直し）を、捨てたあとでもう一度掛けない（B-783）。

純粋な操作は同じ絵から同じ絵しか作らない。前は、捨てた「目の色をそろえる」を同じ絵へ 3 回掛け、3 回とも同じ理由で捨てた。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from atelier.qc import picture_flaws  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402
from tests.test_pro_finish_loop import has_mark, put_mark  # noqa: E402


class SameMendOnceTest(unittest.TestCase):
    def test_a_thrown_away_eye_colour_mend_is_not_repeated_on_the_same_picture(self):
        tried, log = [], []

        class Checks(Clean):
            @staticmethod
            def request(image, prompt):
                got = Clean.request(image, prompt)
                return dict(got, duplicates=["red scarf"]) if has_mark(image) else got

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15)}}

        def colors(image, *args, **kw):
            w, h = image.size
            return {"readable": True, "bad": True, "diff": 90.0, "boxes": [[int(w * .4), int(h * .1), int(w * .5), int(h * .2)],
                                                               [int(w * .5), int(h * .1), int(w * .6), int(h * .2)]]}

        def match(image, *args, **kw):
            tried.append(image.tobytes())
            return put_mark(image), 40

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(picture_flaws, "eye_colors", colors), patch.object(pt, "match_eye_color", match):
            pro_stop.draw(Rec(), "1girl, solo, red scarf", 7, (96, 128), Path(d) / "s", checks=Checks,
                          prefer_quality=True, say=log.append)
        self.assertTrue(tried, "目の色の直しが 1 度も掛からず、確かめになっていない")
        self.assertEqual(len(tried), len(set(tried)), "捨てた直しを、同じ絵にもう一度掛けている")
        self.assertTrue(any("「目の色」は直りませんでした" in m for m in log), "直らなかった目の色を、残った崩れとして出していない")


if __name__ == "__main__":
    unittest.main()
