"""黒い髪のつやの粒を、線画の線で囲まない（B-493）"""
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from atelier.ai import phase_tools, trace_lines  # noqa: E402

# 毛の筋で下がぎざぎざになった、つやの帯 3 つ
SPOTS = [[(x + a, y) for a, y in ((0, 150), (52, 147), (54, 176), (45, 158), (36, 178), (27, 158), (17, 177), (9, 159), (2, 172))] for x in (180, 254, 328)]


def head():
    """黒い髪の頭。額の上につやの粒が並び、前髪の間に肌が見え、目がある。返すのは絵と部位分けの番号"""
    im, parts = Image.new("RGB", (600, 600), (235, 235, 240)), Image.new("L", (600, 600), 0)
    d, p = ImageDraw.Draw(im), ImageDraw.Draw(parts)
    d.ellipse((130, 60, 470, 480), fill=(30, 25, 35))
    p.ellipse((130, 60, 470, 480), fill=2)
    face = [(200, 260), (400, 260), (400, 400), (300, 470), (200, 400)]
    d.polygon(face, fill=(250, 222, 205))
    p.polygon(face, fill=11)
    bang = [(285, 262), (300, 215), (315, 262)]   # 髪に囲まれた、前髪の間の肌
    d.polygon(bang, fill=(250, 222, 205))
    p.polygon(bang, fill=11)
    for x in (250, 350):
        d.ellipse((x - 16, 320, x + 16, 350), fill=(40, 30, 40))
        d.ellipse((x - 6, 324, x + 2, 332), fill="white")
    for band in SPOTS:
        d.polygon(band, fill=(150, 140, 165))
    return im.filter(ImageFilter.GaussianBlur(0.7)), np.asarray(parts)


def drawn(lines):
    im = Image.new("L", (600, 600), 0)
    for line in lines:
        ImageDraw.Draw(im).line([tuple(q[:2]) for q in line], fill=1, width=1)
    return np.asarray(im)


class HairGlossTest(unittest.TestCase):
    def test_the_gloss_has_no_lines_and_the_rest_is_kept(self):
        im, parts = head()
        with mock.patch.object(phase_tools, "parts_known", lambda _im: None):
            before = drawn(trace_lines.paths(im)[0])
        with mock.patch.object(phase_tools, "parts_known", lambda _im: parts):
            after = drawn(trace_lines.paths(im)[0])
        band = (slice(142, 183), slice(174, 390))
        self.assertGreater(int(before[band].sum()), 100)   # 直す前は、粒を 1 つずつ囲んだ
        self.assertLessEqual(int(after[band].sum()), 5)
        rest = np.ones(before.shape, bool)
        rest[band] = False
        self.assertGreaterEqual(int((after & rest).sum()), 0.98 * int((before & rest).sum()))   # 輪郭・前髪の間・目の線は減らさない


if __name__ == "__main__":
    unittest.main()
