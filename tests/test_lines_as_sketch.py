"""線は下絵として扱い、色で消えてよい。線を残し強めるのは、漫画やイラストなど線を強調する画風のときだけ（利用者の決まり）。

線を強調しない画風（phases.wants_strong_lines が偽）の頼みで、Pro モードの工程が次のことをしないかを、偽の描き手で確かめる。

- 光源から後の工程の出口の線の見張り（line_guard）が、色で線が消えた工程の出力を捨てて前の絵へ戻すこと
- 仕上げの透けの直し（pt.outline_legs）が、脚と背景の境に暗い輪郭線を描き足すこと

色で消えてよいのは線を色で覆うことだけで、線をぼかす・ずらす出力は、線を強調しない画風でも採らない
（前より汚い絵を次の工程へ渡さない、奇麗な線を後の工程で壊さない、ぼかしでごまかした絵は崩れ）。
下塗りで線画の線を崩さないことは、画風を問わない決まりで、tests/test_base_coat_keeps_lines.py が見る。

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
from PIL import Image, ImageFilter  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_base_coat_keeps_lines import cover_lines  # noqa: E402
from tests.test_line_keep import LinePainter, outlines, run  # noqa: E402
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


def blur_lines(image, lit, keep=None, subject=None):
    """影の工程の代わり: 絵をぼかす（線の墨が周りへ滲む）"""
    return image.filter(ImageFilter.GaussianBlur(3)), 1


def move_lines(image, lit, keep=None, subject=None):
    """影の工程の代わり: 線画の線を周りの色で埋め、斜めに 6 画素ずらした所へ引き直す（線がずれる。色の面は動かさない）"""
    a = np.asarray(cover_lines(image)).copy()
    on_line = np.asarray(pt.luminance(outlines(image.size)) < 128)
    a[np.roll(np.roll(on_line, 6, 0), 6, 1)] = (0, 0, 0)
    return Image.fromarray(a), 1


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

    def test_measures_tell_covered_lines_from_blurred_and_moved_lines(self):
        """線を色で覆った・面の色を替えた絵は、線のぼけ（pt.line_smear）とずれ（pt.line_moved）の境を超えない。
        ぼかした絵はぼけの境を、ずらした絵（すぐ外側へも、遠くへも）はずれの境を超える"""
        line, color = outlines(), LinePainter.base(outlines().size)
        lit = {}
        covered = {"色で覆う": cover_lines(color), "面の色ごと塗る": wipe_lines(color, lit)[0]}
        for name, im in covered.items():
            with self.subTest(name):
                self.assertLess(pt.line_kept(line, im), 0.6)
                self.assertLessEqual(pt.line_smear(line, color, im), phases.LINE_SMEAR_MOST)
                self.assertLessEqual(pt.line_moved(line, color, im), phases.LINE_MOVED_MOST)
        self.assertGreater(pt.line_smear(line, color, blur_lines(color, lit)[0]), phases.LINE_SMEAR_MOST)
        far = np.asarray(cover_lines(color)).copy()
        on_line = np.asarray(pt.luminance(line) < 128)
        far[np.roll(on_line, 20, 1)] = (0, 0, 0)
        for name, im in (("6 画素", move_lines(color, lit)[0]), ("20 画素", Image.fromarray(far))):
            with self.subTest(name):
                self.assertLess(pt.line_kept(line, im), 0.6)
                self.assertGreater(pt.line_moved(line, color, im), phases.LINE_MOVED_MOST)

    def test_shadow_that_blurs_or_moves_lines_is_not_taken(self):
        """線を強調しない画風でも、影が線をぼかした・ずらした出力は採らず、前の絵で進む（線を色で覆うのとは別の崩れ）"""
        for name, shade in (("ぼかす", blur_lines), ("ずらす", move_lines)):
            with self.subTest(shade=name):
                said = []
                got = run(LinePainter(), said, [mock.patch.object(pt, "shade_second", shade)], prompt=PLAIN[0])
                rows = [r for r in got["phases"] if r.get("phase") == "影"]
                self.assertTrue(rows, [r.get("phase") for r in got["phases"]])
                self.assertTrue(rows[-1].get("line_back"), [m for m in said if "影" in m][:8])
                self.assertTrue(any("「影」で線画の線が" in m for m in said), [m for m in said if "線画の線" in m][:5])
                self.assertGreater(pt.line_kept(outlines(), got["image"]), 0.9)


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
