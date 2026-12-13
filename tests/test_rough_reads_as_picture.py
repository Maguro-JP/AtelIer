"""ラフ画が、何の絵かが分かる形になっていること（rough_strokes.pencil_plan、B-192）。

線は荒くてよく、整えなくてよい。そのかわり、人が鉛筆で描くラフのように、人物の姿・顔・髪・服の大きな形が
手本の絵と同じ所に描かれていること。手本は模型が描いた実寸の設定画（長い辺 3508 画素）から、正面と横の人物を
元の画素のまま切り出した絵にする（小さい合成の絵では、作業の大きさが粗すぎて形が潰れる不具合が見えなかった）。

測る物: 手本の主な輪郭（rough_strokes とは別の測り方で読んだ、つながった長さが長い辺の 2% 以上の境目）のうち、
ラフ画の見える線（灰色 200 より暗い所）が長い辺の 0.3% の内を通る割合。全体と、顔と髪のある上の 2 割を別に見る。
前の版（作業の大きさが長い辺 320 画素）は、横 0.57・正面 0.51、上の 2 割は横 0.76・正面 0.44 で、
顔も腕も 1 つの袋の形の縁になっていた。
"""
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import rough_strokes  # noqa: E402
from atelier.paint import stroke_render  # noqa: E402

SHEET = ROOT / "library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg"
FIGURES = {"正面": (120, 200, 720, 2200), "横": (960, 200, 1560, 2200)}   # 設定画の中の人物の枠（元の画素）
NEAR = 0.003         # ラフ画の線が輪郭の近くを通るとみる距離（長い辺の倍）
COVER_LEAST = 0.7    # 主な輪郭のうち、ラフ画の線が近くを通る割合の下限（直した版は 0.786〜0.789）
HEAD_LEAST = 0.75    # 上の 2 割（顔と髪）の下限（直した版は 0.817〜0.907）
INK = 200            # 見える線とみる灰色


def main_contours(raw):
    """手本の主な輪郭。rough_strokes の境目の読み方（Lab の 3 つの面、作業の大きさ）とは別に、元の大きさの灰色で読む"""
    from scipy import ndimage
    from skimage import feature
    L = max(raw.size)
    g = np.asarray(raw.convert("L"), np.float32)
    e = feature.canny(g, sigma=0.002 * L, low_threshold=0.8, high_threshold=0.9, use_quantiles=True)
    lab, n = ndimage.label(e, structure=np.ones((3, 3)))
    sizes = ndimage.sum(e, lab, range(1, n + 1))
    return np.isin(lab, 1 + np.nonzero(sizes >= 0.02 * L)[0])


def covered(raw, pic):
    """(全体の割合, 上の 2 割の割合)"""
    from scipy import ndimage
    ref = main_contours(raw)
    ink = np.asarray(pic.convert("L"), np.float32) < INK
    near = ndimage.distance_transform_edt(~ink) <= NEAR * max(raw.size)
    ys = np.nonzero(ref.any(axis=1))[0]
    head = ref.copy()
    head[ys[0] + int(0.2 * (ys[-1] - ys[0])):] = False
    return float(near[ref].mean()), float(near[head].mean())


class RoughReadsAsPictureTest(unittest.TestCase):
    def test_rough_follows_the_main_contours_of_a_full_size_picture(self):
        sheet = Image.open(SHEET).convert("RGB")
        for name, box in FIGURES.items():
            raw = sheet.crop(box)
            strokes, _info = rough_strokes.pencil_plan(raw)
            pic = stroke_render.render(strokes, raw.size)
            whole, head = covered(raw, pic)
            self.assertGreaterEqual(whole, COVER_LEAST, (name, round(whole, 3)))
            self.assertGreaterEqual(head, HEAD_LEAST, (name, round(head, 3)))


if __name__ == "__main__":
    unittest.main()
