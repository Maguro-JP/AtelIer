"""Plus の清書が、生成した絵に描かれている枠の線を持つこと（B-275）。

前は、描かれた線が 5 本より少ない絵（四角と丸の輪郭だけの絵など）で、線をなぞらずに面の境の粗い線だけをなぞった。
枠の線は清書に入らず、その外と内に別の線が 1 本ずつ出て、塗りで枠の線が初めから無かったように見えた。

確かめること（手本は、枠の線で囲んだ四角と丸。幅 4 画素は小さな絵と実寸の両方、細い幅 2・3 画素は実寸の両方）:
- 枠の線の暗い画素のうち、清書の線が無い所が 5% 以下（直す前は 240×320 で 79%、832×1216 で 93%、1024×1536 で 99%）
- 清書の線の画素が、枠の線から 3 画素より離れた所に無い（直す前は 832×1216 で 19,977 画素。5% と 3 画素は私の推測の線）
  細い枠の線は、なぞる線が線の真ん中からずれた所と、隣の面との明るさの差が小さい所（丸の枠）で色の境の線とみなされ、1024×1536 の
  幅 2 画素では右と下の辺が薄い 1 画素の線になった（清書に無い画素 42%、離れた墨 1,076 画素）
  抜いた線の縁のにじみは絵の短い辺に合わせて広がるので、1024×1536 の幅 2 画素だけは 3 画素ではなく 3 × 1024/832 画素で測る
- 枠の線が 5 本以上ある絵（線の絵をそのまま清書にする経路）でも、細い枠の線が清書に残る（直す前は 832×1216 の幅 2 画素で 23% が無い）
- 隣の面と明るさの近い色の枠の線（青緑と赤の面の茶色の枠、幅 2 画素）も、実寸の両方で清書に残る（直す前は全部、2 回目の直しでは
  1024×1536 で 43% が無い）
- 枠の線を残す直しで、絵の細部が清書から消えない。見本の絵（人物のコートのボタン・胸のボタン・手の輪郭、動物の瞳）の囲みの中の墨が、
  直す前の画素数の 9 割以上ある（2 回目の直しでは、なぞる線を 1 画素ほど動かしただけで 151 → 21、628 → 168 画素に減り、
  黒いボタンと瞳が薄い灰色の輪だけになった）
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


# 見本の絵の細部の囲みと、直す前の清書にあった墨（明るさ 150 未満）の画素数
DETAILS = (
    ("library/feedback/phases/2026-11-14/schoolgirl/schoolgirl-phases-s7.jpg", None,
     (((528, 440, 548, 468), 151), ((452, 546, 472, 570), 150), ((486, 325, 500, 380), 274))),
    ("library/feedback/stylize/2026-10-19/axolotl-real/axolotl-real-base-s1.jpg", (1248, 832),
     (((866, 340, 908, 374), 628),)),
)


def framed(size, width=4, outlines=((22, 59, 63), (97, 39, 43))):
    s = size[0] / 240
    im = Image.new("RGB", size, "ivory")
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([round(v * s) for v in (30, 70, 145, 222)], round(16 * s), fill=(38, 125, 127),
                        outline=outlines[0], width=width)
    d.ellipse([round(v * s) for v in (158, 170, 218, 235)], fill=(181, 63, 45), outline=outlines[1], width=width)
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

    def test_thin_frame_lines_at_full_size(self):
        for size in ((832, 1216), (1024, 1536)):
            for width in (2, 3):
                with self.subTest(size=size, width=width):
                    guide = framed(size, width)
                    line = luma(guide) < 70
                    ink = luma(clean_ink(guide)) < 200
                    self.assertLessEqual(int((line & ~ink).sum()) / int(line.sum()), .05)
                    reach = 3 * size[0] / 832 if width == 2 else 3
                    away = ink & (ndimage.distance_transform_edt(~line) > reach)
                    self.assertEqual(int(away.sum()), 0)

    def test_frame_line_as_light_as_the_area_beside_it(self):
        brown = (120, 90, 70)
        for size in ((832, 1216), (1024, 1536)):
            with self.subTest(size=size):
                guide = framed(size, 2, (brown, brown))
                line = (np.asarray(guide) == brown).all(axis=2)
                self.assertGreater(int(line.sum()), 4000)
                ink = luma(clean_ink(guide)) < 200
                self.assertLessEqual(int((line & ~ink).sum()) / int(line.sum()), .05)

    def test_small_dark_details_stay_in_the_clean_ink(self):
        for path, size, details in DETAILS:
            guide = Image.open(ROOT / path).convert("RGB")
            if size:
                guide = guide.resize(size, Image.Resampling.LANCZOS)
            ink = luma(clean_ink(guide)) < 150
            for (x0, y0, x1, y1), before in details:
                with self.subTest(path=path, box=(x0, y0, x1, y1)):
                    self.assertGreaterEqual(int(ink[y0:y1, x0:x1].sum()), .9 * before)

    def test_many_thin_frame_lines(self):
        w, h = size = (832, 1216)
        guide = Image.new("RGB", size, "ivory")
        d = ImageDraw.Draw(guide)
        fills = ((38, 125, 127), (181, 63, 45), (230, 190, 60), (90, 90, 160))
        for i in range(3):
            for j in range(4):
                d.rectangle([w * (.05 + .32 * i), h * (.05 + .24 * j), w * (.3 + .32 * i), h * (.22 + .24 * j)],
                            fill=fills[(i + j) % 4], outline=(30, 30, 40), width=2)
        line = luma(guide) < 40
        ink = luma(clean_ink(guide)) < 200
        self.assertLessEqual(int((line & ~ink).sum()) / int(line.sum()), .05)

    def test_border_without_a_drawn_line_is_still_traced(self):
        ink = luma(clean_ink(figure())) < 230
        # 服とスカートの境（y=260）は線の無い色の境。真ん中の 80 画素の幅で、上下 6 画素の内に線がある
        band = ink[254:267, 80:160].any(axis=0)
        self.assertGreater(float(band.mean()), .9)


if __name__ == "__main__":
    unittest.main()
