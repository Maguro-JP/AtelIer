"""下塗りで色の上に残すのは清書の線だけで、清書の塗りつぶした暗い面（影・黒い塊）は乗せない（線は塗りの上、塗りは線の内側）を、
偽の描き手で確かめる。

線を強調しない画風では、線は下絵として扱い、色で消えてよい。下塗りで線画の線を崩さないために線を色の上に残すが、
清書の塗りつぶした面まで乗せると、そこの色が黒く埋まる（「下塗り: 色が付いていない」）。面の色は色の絵が決める。
線を強調する画風（漫画など）の下塗りは、清書をそのまま乗せる（ここでは見ない）。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import ImageDraw  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_base_coat_keeps_lines import base_row  # noqa: E402
from tests.test_line_keep import SIZE, LinePainter, outlines, painted, run  # noqa: E402

PLAIN = ("1girl, red dress", "厚塗り、女の子")   # 線を強調しない頼み


def fill_box(size=SIZE):
    """清書の中の塗りつぶした暗い面の枠（土台では赤い服の所）"""
    w, h = size
    return (int(w * .3 + 8), int(h * .3), int(w * .7 - 8), int(h * .5))


def inked(size=SIZE):
    """線画に、塗りつぶした暗い面（服の影を黒で塗った所）を足した清書"""
    im = outlines(size)
    ImageDraw.Draw(im).rectangle(fill_box(size), fill=(0, 0, 0))
    return im


class FilledInkPainter(LinePainter):
    """線の工程で、線のほかに塗りつぶした暗い面のある線画を返す描き手（下塗りの描き重ねは土台をそのまま返す）"""

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        if strength == phases.BASE_OVER:
            return super().refine(prompt, seed, image, strength, on_step, on_preview)
        self.log.append(("refine", seed, strength, prompt))
        return inked(image.size)


def inside(image, box, pad=4):
    x0, y0, x1, y1 = box
    return np.asarray(pt.luminance(image.crop((x0 + pad, y0 + pad, x1 - pad, y1 - pad))), np.float32)


class BaseCoatFillNotInkedTest(unittest.TestCase):
    def test_fill_in_line_art_stays_color(self):
        """埋もれた線を塗りの上に戻すとき、清書の塗りつぶした面は戻さない。線は色の上に残す"""
        color = painted(SIZE)
        for prompt in PLAIN:
            with self.subTest(prompt=prompt):
                self.assertFalse(phases.wants_strong_lines(prompt))
                said = []
                got = run(FilledInkPainter(), said, prompt=prompt)
                self.assertIsNotNone(base_row(got), [r.get("phase") for r in got["phases"]])
                self.assertFalse(any("色が付いていない" in m for m in said + got["left"]), (said[-5:], got["left"]))
                img = got["image"]
                # 清書で黒く塗った面は、色の絵の色のまま（黒く埋まっていない）
                self.assertGreater(float(inside(img, fill_box()).mean()), 80.0,
                                   (float(inside(img, fill_box()).mean()), float(inside(color, fill_box()).mean())))
                self.assertGreater(pt.line_kept(outlines(), img), 0.9)   # 線は色の上に残っている


if __name__ == "__main__":
    unittest.main()
