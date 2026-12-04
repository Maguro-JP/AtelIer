"""線は下絵として扱い、色で消えてよい。線を残し強めるのは、漫画やイラストなど線を強調する画風のときだけ（利用者の決まり）。

線を強調しない画風（phases.wants_strong_lines が偽）の頼みで、Pro モードの工程が次のことをしないかを、偽の描き手で確かめる。

- 線画から後の工程の出口の線の見張り（line_guard）が、色で線が消えた工程の出力を捨てて前の絵へ戻すこと
- 仕上げの透けの直し（pt.outline_legs）が、脚と背景の境に暗い輪郭線を描き足すこと

線を強調する画風での動き（線の消えた出力を採らない、透けた脚の輪郭を戻す）は、tests/test_line_keep.py と
tests/test_see_through_fix.py が漫画の頼みで見る。
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_line_keep import LinePainter, run  # noqa: E402
from tests.test_phases import ScenePainter  # noqa: E402
from tests.test_see_through_fix import make_checks, scene  # noqa: E402

# 線を強調する語の無い頼み。厚塗り・水彩は線を色に沈める画風
PLAIN = ("1girl, red dress", "watercolor painting, 1girl, red scarf", "厚塗り、女の子")


def wipe_lines(image, lit, keep=None, subject=None):
    """影の工程の代わり: 線を周りの色で塗りつぶす（色が線を覆う塗り方）"""
    a = np.asarray(image.convert("RGB")).copy()
    dark = pt.luminance(image) < 80
    a[dark] = (200, 60, 60)
    return Image.fromarray(a), int(dark.sum())


class ColorMayCoverLinesTest(unittest.TestCase):
    def test_prompts_do_not_stress_lines(self):
        for p in PLAIN:
            self.assertFalse(phases.wants_strong_lines(p), p)

    def test_shadow_that_covers_lines_is_taken(self):
        """線を強調しない画風では、影が線を色で覆っても、その工程の出力を捨てずに進む（線は下絵で、色で消えてよい）"""
        said = []
        got = run(LinePainter(), said, [mock.patch.object(pt, "shade_second", wipe_lines)], prompt=PLAIN[0])
        self.assertFalse(any("線画の線が消えたので" in m for m in said), [m for m in said if "線画の線" in m][:5])
        shade = [r for r in got["phases"] if r.get("phase") == "影"]
        self.assertTrue(shade, [r.get("phase") for r in got["phases"]])
        self.assertFalse([r for r in got["phases"] if r.get("line_back")], "線の消えた出力を捨てて前の絵へ戻した工程がある")
        # 線の残る割合は測って記録だけする（精度を数字で追うため）。影の出口では線が色に沈んでいる
        self.assertLess(shade[-1]["numbers"]["line_kept"], 0.6)


def run_see_through(prompt, said):
    """透けた脚の場面を最後まで描く（tests/test_see_through_fix.py の run_flow と同じ場面と検品）"""
    class P(ScenePainter):
        pass
    P.scene = staticmethod(lambda size: scene(size)[0])
    with tempfile.TemporaryDirectory() as d, \
            mock.patch.object(phases, "THUMB_SHAPE", False), \
            mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}), \
            mock.patch.object(pt, "parts", side_effect=lambda image: scene(image.size)[1]), \
            mock.patch.object(pt, "outline_legs", wraps=pt.outline_legs) as outline:
        got = phases.draw(P(), prompt, 5, (64, 96), Path(d) / "k", say=said.append, checks=make_checks())
    return got, outline.call_count


class NoOutlineAddedTest(unittest.TestCase):
    def test_see_through_does_not_draw_leg_outline(self):
        """線を強調しない画風では、透けた脚に暗い輪郭線を描き足さない。透けは知らせて、残った崩れにする（完成にしない）"""
        for prompt in PLAIN[1:]:
            with self.subTest(prompt=prompt):
                said = []
                got, outlined = run_see_through(prompt, said)
                self.assertEqual(len(got["phases"]), len(phases.PHASES))   # 止まらずに最後まで進む
                self.assertEqual(outlined, 0, [m for m in said if "輪郭" in m][:5])
                self.assertFalse([m for row in got["history"] for m in row["mends"] if m["item"] == "透け"])
                self.assertTrue(any("透け" in x for x in got["left"]), got["left"])
                self.assertTrue(any("線を強調しない画風" in m for m in said), [m for m in said if "透け" in m][:5])
                self.assertFalse(got["complete"])


if __name__ == "__main__":
    unittest.main()
