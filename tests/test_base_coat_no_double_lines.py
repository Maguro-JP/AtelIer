"""下塗りで線画の線を二重にしない（下塗りで線画の線を崩さない・奇麗な線を後の工程で壊さない）を、偽の描き手で確かめる。

下塗りの描き重ね（土台の色の絵に描き重ねる）が、線画の線を消してその数画素隣に線を描き直すことがある。
そのまま色の絵が埋めた線だけを戻す（restore_lost_lines）と、ずれた線の隣に清書の線が並んで二重になる
（本物の模型の下塗りでも出た。docs/knowledge/line-keep.md の pr1201b）。線をずらした下塗りは採らず、
描き重ねる前の色の絵（土台。線は清書と同じ所にある）を下塗りにする。線を崩さない決まりは画風を問わないので、どの頼みでも同じ。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_base_coat_keeps_lines import PROMPTS, base_row, cover_lines  # noqa: E402
from tests.test_line_keep import SIZE, LinePainter, outlines, run  # noqa: E402

SHIFT = 3   # 下塗りの描き重ねが線を描き直す、清書からのずれ（縦横とも。本物の模型では数画素ずれた）


def _on_line(size=SIZE):
    return np.asarray(pt.luminance(outlines(size)) < 128)


def _shifted(size=SIZE):
    return np.roll(np.roll(_on_line(size), SHIFT, 0), SHIFT, 1)


class ShiftingBasePainter(LinePainter):
    """下塗りの描き重ねが、土台の線を色で塗りつぶし、清書から SHIFT 画素ずれた所に線を描き直して返す描き手"""

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        if strength == phases.BASE_OVER:
            self.log.append(("refine", seed, strength, prompt))
            a = np.asarray(cover_lines(image)).copy()
            a[_shifted(image.size)] = (0, 0, 0)
            return Image.fromarray(a)
        return super().refine(prompt, seed, image, strength, on_step, on_preview)


def doubled(image):
    """清書の線から離れた、ずれた線の所にある暗い画素の数（清書の線と並んでいれば二重の線）"""
    dark = np.asarray(pt.luminance(image)) < 80
    near_true = ndimage.binary_dilation(_on_line(image.size), iterations=1)
    near_shift = ndimage.binary_dilation(_shifted(image.size), iterations=1)
    return int((dark & near_shift & ~near_true).sum())


class BaseCoatNoDoubleLinesTest(unittest.TestCase):
    def test_base_coat_that_moved_lines_is_not_doubled(self):
        """下塗りの描き重ねが線をずらしたら、埋もれた線を戻して二重にせず、土台を下塗りにする（どの画風でも）"""
        for prompt in PROMPTS:
            with self.subTest(prompt=prompt):
                # 比べる相手: 線をずらさない下塗り（土台をそのまま返す）で描いた最後の絵。清書の線は土台の線より太い所があり
                # （線の強弱）、ずれた線の所にも少し掛かるので、その分は二重の線に数えない
                ref = doubled(run(LinePainter(), [], prompt=prompt)["image"])
                said = []
                got = run(ShiftingBasePainter(), said, prompt=prompt)
                row = base_row(got)
                self.assertIsNotNone(row, [r.get("phase") for r in got["phases"]])
                # 最後の絵に、清書の線と並んだずれた線が増えていない
                self.assertLessEqual(doubled(got["image"]), ref + 30,
                                     (doubled(got["image"]), ref, [m for m in said if "下塗り" in m][:5]))
                self.assertGreater(pt.line_kept(outlines(), got["image"]), 0.9)   # 清書の線は同じ所に残っている
                self.assertTrue(any("下塗り" in m and "線がずれた" in m for m in said), [m for m in said if "下塗り" in m][:5])

    def test_base_coat_that_only_covered_lines_still_gets_them_back(self):
        """線を色で覆っただけの下塗り（ずらしていない）は、ずれと読まず、埋もれた線を塗りの上に戻して採る"""
        from tests.test_base_coat_keeps_lines import CoveringBasePainter
        for prompt in PROMPTS:
            with self.subTest(prompt=prompt):
                said = []
                got = run(CoveringBasePainter(), said, prompt=prompt)
                nums = base_row(got).get("numbers") or {}
                self.assertLessEqual(nums.get("line_moved_color", 1.0), phases.LINE_MOVED_MOST, nums)
                self.assertFalse(any("線がずれた" in m for m in said), [m for m in said if "下塗り" in m][:5])
                self.assertLess(nums.get("line_lost", 1.0), 0.05, nums)


if __name__ == "__main__":
    unittest.main()
