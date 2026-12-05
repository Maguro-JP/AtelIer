"""下塗りで線画の線を崩さない（線は塗りの上、塗りは線の内側）を、画風を問わずに偽の描き手で確かめる。

下塗りは線の絵に初めて色を付ける工程で、ここで線画の線を崩さないのは画風を問わない利用者の決まり。
線を強調しない画風（普通の頼み・水彩・厚塗り）でも、下塗りで色が埋めた線画の線は塗りの上に戻し、
戻せずに線を崩した下塗りは採らずに土台（同じ構図の色の絵）を下塗りにする。
色で線が消えてよいのは、下塗りより後の工程（光源から後）で、線を強調しない画風のときだけ（tests/test_lines_as_sketch.py）。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_line_keep import LinePainter, outlines, run  # noqa: E402

# 線を強調する語の無い頼み（普通・厚塗り）と、線を強調する頼み。下塗りではどれも線画の線を崩さない。
# 画材の指定（水彩など）は線画・清書の線そのものを画材の線に替えるので、ここでは画材を指定しない頼みで見る
PROMPTS = ("1girl, red dress", "厚塗り、女の子", "1girl, manga, red dress")


def cover_lines(image):
    """線画の線の所を、いちばん近い線でない所の色で埋めた絵（色の絵が線を塗りつぶした下塗り）"""
    a = np.asarray(image.convert("RGB"))
    on_line = np.asarray(pt.luminance(outlines(image.size)) < 128)
    _d, (iy, ix) = ndimage.distance_transform_edt(on_line, return_indices=True)
    return Image.fromarray(a[iy, ix])


class CoveringBasePainter(LinePainter):
    """下塗りの描き重ねが、土台の色の絵の線を色で塗りつぶして返す描き手"""

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        if strength == phases.BASE_OVER:
            self.log.append(("refine", seed, strength, prompt))
            return cover_lines(image)
        return super().refine(prompt, seed, image, strength, on_step, on_preview)


def base_row(got):
    rows = [r for r in got["phases"] if r.get("phase") == "下塗り"]
    return rows[-1] if rows else None


class BaseCoatKeepsLinesTest(unittest.TestCase):
    def test_lost_lines_come_back_over_the_color(self):
        """色の絵が埋めた線画の線は、画風を問わず下塗りで塗りの上に戻す（線は塗りの上）"""
        for prompt in PROMPTS:
            with self.subTest(prompt=prompt):
                said = []
                got = run(CoveringBasePainter(), said, prompt=prompt)
                row = base_row(got)
                self.assertIsNotNone(row, [r.get("phase") for r in got["phases"]])
                nums = row.get("numbers") or {}
                self.assertGreater(nums.get("line_lost_color", 0.0), 0.3)   # 色の絵は線を埋めていた
                self.assertLess(nums.get("line_lost", 1.0), 0.05, nums)        # 下塗りの出力では線が塗りの上に戻っている
                self.assertGreater(nums.get("line_kept", 0.0), 0.9, nums)

    def test_base_coat_that_breaks_lines_is_not_taken(self):
        """線を戻せずに線画の線を崩した下塗りは、画風を問わず採らず、土台（線のある色の絵）を下塗りにする"""
        for prompt in PROMPTS:
            with self.subTest(prompt=prompt):
                said = []
                got = run(CoveringBasePainter(), said, [mock.patch.object(pt, "restore_lost_lines", lambda color, line: color),
                                                        mock.patch.object(pt, "over_lines", lambda color, line: color)],
                          prompt=prompt)
                row = base_row(got)
                self.assertIsNotNone(row)
                self.assertTrue(row.get("line_back"), [m for m in said if "下塗り" in m][:5])
                self.assertTrue(any("「下塗り」で線画の線が消えたので" in m for m in said), [m for m in said if "線画の線" in m][:5])
                self.assertGreater(pt.line_kept(outlines(), got["image"]), 0.9)


if __name__ == "__main__":
    unittest.main()
