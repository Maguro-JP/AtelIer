"""Plus の清書が、生成した絵に描かれている枠の線を持つこと（B-275）。

前は、描かれた線が 5 本より少ない絵（四角と丸の輪郭だけの絵など）で、線をなぞらずに面の境の粗い線だけをなぞった。
枠の線は清書に入らず、その外と内に別の線が 1 本ずつ出て、塗りで枠の線が初めから無かったように見えた。

確かめること（手本は、幅 4 画素の枠の線で囲んだ四角と丸。小さな絵と実寸の両方）:
- 枠の線の暗い画素のうち、清書の線が無い所が 5% 以下（直す前は 240×320 で 79%、832×1216 で 93%、1024×1536 で 99%）
- 清書の線の画素が、枠の線から 3 画素より離れた所に無い（直す前は 832×1216 で 19,977 画素。5% と 3 画素は私の推測の線）
- 線の無い面の境（人物の絵の、線無しで隣り合う服とスカートの境）は、描かれた線をなぞるようにしても清書に残る
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage  # noqa: E402

from atelier.ai import plus_pipeline  # noqa: E402
from tests.test_plus_fill_gaps import figure  # noqa: E402


def framed(size, width=4):
    s = size[0] / 240
    im = Image.new("RGB", size, "ivory")
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([round(v * s) for v in (30, 70, 145, 222)], round(16 * s), fill=(38, 125, 127),
                        outline=(22, 59, 63), width=width)
    d.ellipse([round(v * s) for v in (158, 170, 218, 235)], fill=(181, 63, 45), outline=(97, 39, 43), width=width)
    return im


def luma(im):
    return np.asarray(im.convert("L"), np.int16)


def clean_ink(guide):
    return next(frame for frame, _ops, layer, _tool in plus_pipeline.trace_progress(guide) if layer == "清書")


class PlusInkHoldsDrawnLinesTest(unittest.TestCase):
    def test_frame_lines_are_in_the_clean_ink_and_not_beside_it(self):
        for size in ((240, 320), (832, 1216), (1024, 1536)):
            with self.subTest(size=size):
                guide = framed(size)
                line = luma(guide) < 70
                ink = luma(clean_ink(guide)) < 200
                self.assertLessEqual(int((line & ~ink).sum()) / int(line.sum()), .05)
                away = ink & (ndimage.distance_transform_edt(~line) > 3)
                self.assertEqual(int(away.sum()), 0)

    def test_border_without_a_drawn_line_is_still_traced(self):
        ink = luma(clean_ink(figure())) < 230
        # 服とスカートの境（y=260）は線の無い色の境。真ん中の 80 画素の幅で、上下 6 画素の内に線がある
        band = ink[254:267, 80:160].any(axis=0)
        self.assertGreater(float(band.mean()), .9)


if __name__ == "__main__":
    unittest.main()
