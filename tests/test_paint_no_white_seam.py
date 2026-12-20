"""塗りの手本が、外の線の上に白い筋を置かないこと（B-363、#385）。

塗りの手本は線の下を面の色で埋める（pro_layers.without_lines と fill_under_lines）。前は紙の白（各色 250 以上）だけを紙とみたので、
紙と線の境目のぼけ（(236,234,227) のような白に近い色）が「色のある隣」に選ばれ、しかも紙の側と面の側から同じ回に埋めたため、
外の線の外寄りの半分が白に近い色で埋まった。塗りは不透明なので、描いた外の線の上に白い筋が現れ、仕上げのあとも残った
（Pro・Plus の窓で、手本の人物の絵 240×320 の塗りの段の終わりに、白い筋が Pro 132 画素・Plus 14 画素）。

確かめること（手本は、外の線で囲んだ色の面だけの、ぼけのある人物の絵。線はどれも色の面に接している）:
- 塗りの手本（layer_target の塗り）で、手本が線で下の見え方（描いた線）も紙でない画素に、紙のような明るい色（明るさ 225 以上で色味 24 以下）が 0 画素
- 線の芯を埋める fill_under_lines でも、線の画素に紙のような明るい色が 0 画素
- 清書の線が手本の外の線の外寄りの縁まで届かない（線の芯だけを描いた）とき、塗りを重ねた見え方で、人物の外の縁から 3 画素までの
  手本が紙でない画素に、紙の白（各色 245 以上）が 0 画素（前は、剣士 540×1000 の Plus の塗りの段で 4,912 画素が紙の白のまま残った）
- Plus の色の段の外の縁を埋める reach_rim は、埋めた画素のどれにも同じ色の隣がある（離れた 1 画素の色の点を作らない。
  作ると、Plus の塗りの筆がその点へ筆を上げずに跳んだ）
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.paint import pro_layers as pro  # noqa: E402
from tests.test_plus_fill_gaps import figure  # noqa: E402


def light(img):
    p = np.asarray(img.convert("RGB"), np.int16)
    return (p @ np.array([299, 587, 114]) // 1000 >= 225) & (p.max(axis=2) - p.min(axis=2) <= 24)


def inked(guide):
    """清書の見え方の代わり: 手本の線（明るさ 128 より暗い画素）だけを紙の上に残した絵"""
    a = np.asarray(guide.convert("RGB")).copy()
    a[np.asarray(guide.convert("L")) >= 128] = (250, 248, 240)
    return Image.fromarray(a)


def white_on_lines(guide, painted, below=None):
    """手本で線（明るさ 128 より暗い）の画素のうち、下の見え方で紙でないのに、塗りの手本で紙のような明るい色になった画素の数"""
    g = np.asarray(guide.convert("L"), np.int16)
    drawn = ~light(below) if below is not None else True
    return int(((g < 128) & drawn & light(painted)).sum())


class PaintTargetNoWhiteSeamTest(unittest.TestCase):
    def test_paint_target_fills_outline_with_face_color(self):
        guide = figure()
        below = inked(guide)
        target = pro.layer_target("塗り", guide, below, None)
        self.assertEqual(white_on_lines(guide, target, below), 0)

    def test_fill_under_lines_fills_outline_with_face_color(self):
        guide = figure()
        ink = np.asarray(guide.convert("L")) < 128
        got = pro.fill_under_lines(guide, ink)
        self.assertEqual(white_on_lines(guide, got), 0)

    def test_paint_reaches_outer_rim_past_drawn_line(self):
        from scipy import ndimage
        guide = figure()
        g = np.asarray(guide.convert("RGB"))
        a = g.copy()
        a[np.asarray(guide.convert("L")) >= 80] = (255, 255, 255)   # 線の芯だけを描いた清書
        below = Image.fromarray(a)
        target = pro.layer_target("塗り", guide, below, None)
        shown = below.convert("RGBA")
        shown.alpha_composite(pro.paint_layer(target, below, exact=True))
        sheet = g.min(axis=2) >= 235
        lab, _ = ndimage.label(sheet)
        edge = np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])
        rim = ~sheet & (ndimage.distance_transform_edt(~np.isin(lab, edge[edge > 0])) <= 3)
        self.assertGreater(int(rim.sum()), 0)
        white = np.asarray(shown.convert("RGB")).min(axis=2) >= 245
        self.assertEqual(int((rim & white).sum()), 0)

    def test_reach_rim_leaves_no_lone_dots(self):
        guide = figure()
        g = np.asarray(guide.convert("RGB"))
        fill = g.copy()
        fill[np.asarray(guide.convert("L")) < 200] = 255     # 外の線と、線のそばの小さな色の粒を紙にした塗りの段の絵
        fill[60:62, 60:62] = (10, 200, 30)                   # 広い面から離れた小さな色の粒
        got = np.asarray(pro.reach_rim(Image.fromarray(fill), guide)).astype(np.int64)
        changed = (got != fill).any(axis=2)
        self.assertGreater(int(changed.sum()), 0)
        key = (got[..., 0] << 16) | (got[..., 1] << 8) | got[..., 2]
        pad = np.pad(key, 1, constant_values=-1)
        h, w = key.shape
        same = sum((pad[1 + dy:1 + dy + h, 1 + dx:1 + dx + w] == key).astype(int)
                   for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx)
        self.assertEqual(int((changed & (same == 0)).sum()), 0)


if __name__ == "__main__":
    unittest.main()
