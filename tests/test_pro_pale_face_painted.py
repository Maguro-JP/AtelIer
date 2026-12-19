"""塗り（下塗り）の工程が、白に近い固有色の面（白い肩当て、白い服）を紙の白のまま残さないこと（B-369）。

塗りの手本（pro_layers.layer_target の塗り）は、手本が紙でないのに固有色の絵が紙のような明るい色（明るさ 225 以上で色味 24 以下）に
まとめた画素を、下の見え方のままにする（B-363。描いた外の線の上に紙の色を置かないため）。この決まりが、線だけでなく、固有色そのものが
白に近い面（光の側が紙に近い白で、影の側が灰がかった桃色の肩当て）にも掛かり、面の丸ごとが下の見え方（紙の白）のまま残った。
Pro の窓で模型の設定画の人物（540×1000）を描くと、塗りの段の終わりに、人物の外の縁から 3 画素より内で手本に色があるのに紙の白の画素が
3,217（うち肩当ての 1 か所で 2,888）あった。仕上げの工程が手本に合わせ切るまで、影・明暗・ハイライトの段の間も白い穴に見えた。

確かめること（手本は、外の線で囲んだ人物に、光の側が紙に近い白の肩当てを足した、ぼけのある絵。紙は窓と同じ白）:
- 塗りの手本で、肩当ての面（手本が紙のような色でない画素）が紙の白（各色 250 以上。塗りの筆が何も置かない色）になる画素が 0
- 描いた線（下の見え方）の上は、前と同じく紙のような色を置かない（B-363 の試験 tests/test_paint_no_white_seam.py が見る）
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.paint import pro_layers as pro  # noqa: E402
from tests.test_plus_fill_gaps import FILLS, LINE  # noqa: E402

PAPER = (255, 255, 255)
PAD = (155, 180, 195, 230)   # 肩当て（240×320 の絵の座標）


def figure(size=(240, 320), s=4):
    """4 倍で描いて縮めた人物。肩当ては光の側が紙に近い白、半分から下が灰がかった桃色、一番下が影の色"""
    im = Image.new("RGB", (size[0] * s, size[1] * s), PAPER)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((60 * s, 170 * s, 180 * s, 300 * s), 20 * s, fill=FILLS[0], outline=LINE, width=3 * s)
    d.ellipse((75 * s, 60 * s, 165 * s, 175 * s), fill=FILLS[1], outline=LINE, width=3 * s)
    box = tuple(v * s for v in PAD)
    d.ellipse(box, fill=(254, 245, 243))
    d.chord(box, 0, 180, fill=(236, 212, 210))
    d.chord(box, 45, 135, fill=(205, 182, 188))
    d.arc(box, 0, 360, fill=LINE, width=3 * s)
    return im.resize(size, Image.LANCZOS)


def pad_face(guide):
    """肩当ての楕円の、線から 4 画素より内で、手本が紙のような色でない画素"""
    h, w = guide.height, guide.width
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = (PAD[0] + PAD[2]) / 2, (PAD[1] + PAD[3]) / 2
    rx, ry = (PAD[2] - PAD[0]) / 2 - 4, (PAD[3] - PAD[1]) / 2 - 4
    inside = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1
    return inside & ~pro._paper_like(np.asarray(guide, np.int16))


class PaleFacePaintedTest(unittest.TestCase):
    def test_pale_face_is_not_left_as_paper(self):
        guide = figure()
        face = pad_face(guide)
        self.assertGreater(int(face.sum()), 200, "肩当ての面が小さい（試せていない）")
        target = np.asarray(pro.layer_target("塗り", guide, Image.new("RGB", guide.size, PAPER), None), np.int16)
        left = int((face & (target.min(axis=2) >= 250)).sum())
        self.assertEqual(left, 0, f"肩当ての面の {left} 画素が、塗りの手本で紙の白のまま")


if __name__ == "__main__":
    unittest.main()
