"""線と髪を、絵の大きさのまま読むことを確かめる試験。

前は figure_ink が長い辺 480 画素、hair_strokes が長い辺 320 画素に縮めて読み、元の大きさへ引き伸ばしていた。
大きい絵ほど縮める倍率が大きくなり、線の位置は数画素ずれ、髪の縁は階段になった。
ここでは設定画の剣士（library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg）を元の画素のまま切り出し、
絵の線（phase_tools.lines_from の濃い所）とどれだけ重なるかを数える。
直す前は 線の一致率（F1）0.727、髪の外の縁が線の上にある割合 0.904・線までの平均 2.29 画素。
直した後は 0.926、0.926・1.84 画素。
Pro の線画の道（trace_lines.paths）も、前は長い辺 1024 画素に縮めて測っていた。正面と横の人物の全身（長い辺 2000 画素）で
線の一致率は 0.793・0.788、縮めずに測ると 0.870・0.885。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import figure_ink, hair_strokes, trace_lines  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402

SHEET = ROOT / "library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg"
SIDE = (975, 230, 1490, 1250)    # 横向きの人物の上半分（白い枠の中）
FRONT = (215, 230, 770, 1250)    # 正面の人物の上半分（髪の塊が肌と色で分かれる）
FIGURES = {"正面": (120, 200, 720, 2200), "横": (960, 200, 1560, 2200)}   # 人物の全身（長い辺 2000 画素）
TOLERANCE = 2                    # 線が重なったとみる距離（画素）


def crop(box):
    return Image.open(SHEET).convert("RGB").crop(box)


def ink_of(image):
    return np.asarray(pt.lines_from(image).convert("L")) < 128


def line_f1(image, paths):
    """なぞった道と絵の線（ink_of）の一致率（F1。TOLERANCE 画素の内を重なったとみる）"""
    from scipy.ndimage import distance_transform_edt
    from skimage.morphology import skeletonize

    truth = ink_of(image)
    canvas = Image.new("L", image.size, 0)
    draw = ImageDraw.Draw(canvas)
    for path in paths:
        draw.line([tuple(p[:2]) for p in path], fill=255, width=1)
    drawn = np.asarray(canvas) > 0
    precision = float((distance_transform_edt(~truth)[drawn] <= TOLERANCE).mean())
    recall = float((distance_transform_edt(~drawn)[skeletonize(truth)] <= TOLERANCE).mean())
    return 2 * precision * recall / (precision + recall)


@unittest.skipUnless(SHEET.exists(), "設定画の剣士の絵が無い")
class LineResolutionTest(unittest.TestCase):
    def test_pen_lines_follow_the_picture_lines_at_full_size(self):
        from scipy.ndimage import distance_transform_edt
        from skimage.morphology import skeletonize

        image = crop(SIDE)
        truth = ink_of(image)
        paths, _ = figure_ink.paths(image, image)
        canvas = Image.new("L", image.size, 0)
        draw = ImageDraw.Draw(canvas)
        for path in paths:
            draw.line([tuple(p) for p in path], fill=255, width=1)
        drawn = np.asarray(canvas) > 0
        precision = float((distance_transform_edt(~truth)[drawn] <= TOLERANCE).mean())
        recall = float((distance_transform_edt(~drawn)[skeletonize(truth)] <= TOLERANCE).mean())
        f1 = 2 * precision * recall / (precision + recall)
        # 480 画素に縮めて読んだときは 0.727（線の位置が 2 倍の刻みでずれ、間引きの許しも 2 倍だった）
        self.assertGreaterEqual(f1, 0.85, f"線の一致率 {f1:.3f}（重なり {precision:.3f}、拾えた線 {recall:.3f}）")

    def test_trace_lines_follow_the_picture_lines_at_full_size(self):
        for name, box in FIGURES.items():
            image = crop(box)
            paths, _ = trace_lines.paths(image)
            f1 = line_f1(image, paths)
            # 長い辺 1024 画素に縮めて測ったときは 正面 0.793・横 0.788
            self.assertGreaterEqual(f1, 0.84, f"{name}: 線の一致率 {f1:.3f}")

    def test_hair_edge_sits_on_the_outline_at_full_size(self):
        from scipy.ndimage import binary_dilation, binary_erosion, distance_transform_edt

        image = crop(FRONT)
        truth = ink_of(image)
        hair = hair_strokes.mask(image)
        self.assertIsNotNone(hair, "髪が読めない")
        self.assertEqual(hair.shape, (image.height, image.width))
        edge = hair & ~binary_erosion(hair)
        paper = np.asarray(image.convert("L")) >= 235
        outer = edge & binary_dilation(paper, iterations=7)   # 背景に面した外の縁だけ（髪と額の境には線が無い）
        distance = distance_transform_edt(~truth)[outer]
        on_line = float((distance <= 5).mean())   # 5 は線の太さ（4 画素）と 1 画素
        # 320 画素に縮めて読んだときは 0.904・2.29 画素（引き伸ばした階段の角が線から外れた）
        self.assertGreaterEqual(on_line, 0.915, f"髪の外の縁が線の上にある割合 {on_line:.3f}")
        self.assertLessEqual(float(distance.mean()), 2.05, f"髪の外の縁から線までの平均 {distance.mean():.2f} 画素")


if __name__ == "__main__":
    unittest.main()
