"""ラフ画を、描き終わりの絵（模型の絵）の輪郭から鉛筆で描くこと（rough_strokes.outline_plan）。

前のラフ画は、体の点と塊から台形・筒・弧の「人形」と中心の線・動きの線を描き、絵の設計図として読めなかった。
目印を測る・線を作るのに数秒、窓で描き終えるのに 10〜30 秒かかった。ここでは本物の人物の絵 3 枚で、
線が絵の輪郭に重なること、目安の線が無いこと、作る秒と窓で描くコマの数が上限の内にあることを確かめる。
"""
import sys
import time
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import rough_strokes, stroke_shapes  # noqa: E402

PICTURES = [ROOT / "tests/fixtures/yukionna.png", ROOT / "tests/fixtures/people/base-female.png",
            ROOT / "tests/fixtures/people/anime-ideal-female.png"]
OVERLAP_LEAST = 0.75   # ラフ画の墨のうち、絵の輪郭の近く（長い辺の 1.5%）に乗る割合の下限（直した版は 0.82〜0.99）
STROKE_ON_LEAST = 0.25  # 1 本の線の点のうち、絵の輪郭の近くにある割合の下限（直した版の一番低い線は 0.33。輪郭の無い所に引く中心の線は 0 に近い）
PLAN_MOST_S = 3.0      # 線を作って筆で描く秒の上限（直した版は 1 枚 0.3〜0.8 秒。前の版は目印と線だけで 3.6〜7.1 秒）
FRAMES_MOST = 600      # 窓で描き終えるコマの数の上限（1 コマ 16 ミリ秒で 10 秒。直した版は 197〜419、前の版は 419〜1290）


def picture_edges(raw):
    """絵の輪郭（赤・緑・青のどれかの境目）。outline_plan とは別の測り方にする（同じ関数で測ると、作った線と必ず重なる）"""
    from skimage import feature
    a = np.asarray(raw.convert("RGB"), np.float32)
    out = np.zeros(a.shape[:2], bool)
    for c in range(3):
        out |= feature.canny(a[..., c], sigma=2.0, low_threshold=0.8, high_threshold=0.95, use_quantiles=True)
    return out


class RoughOutlineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rough_strokes.outline_plan(Image.open(PICTURES[0]).convert("RGB"))   # 部品の読み込み（1 回目だけ）を秒に入れない
        cls.got = []
        for path in PICTURES:
            raw = Image.open(path).convert("RGB")
            t = time.perf_counter()
            strokes, info = rough_strokes.outline_plan(raw)
            from atelier.paint import stroke_render
            pic = stroke_render.render(strokes, raw.size)
            cls.got.append((path.name, raw, strokes, info, pic, time.perf_counter() - t))

    def test_lines_lie_on_the_outlines_of_the_picture(self):
        from scipy import ndimage
        for name, raw, strokes, _info, pic, _s in self.got:
            ink = np.asarray(pic.convert("L")) < 200
            self.assertGreater(int(ink.sum()), 0, name)
            near = ndimage.binary_dilation(picture_edges(raw), iterations=max(2, round(0.015 * max(raw.size))))
            share = float((ink & near).sum() / ink.sum())
            self.assertGreater(share, OVERLAP_LEAST, (name, round(share, 3)))

    def test_no_center_or_guide_lines(self):
        from scipy import ndimage
        for name, raw, strokes, _info, _pic, _s in self.got:
            self.assertTrue(strokes, name)
            self.assertEqual({s["what"] for s in strokes}, {"輪郭"}, name)
            self.assertEqual(stroke_shapes.shape_only(strokes), strokes, name)   # 目安の線（is_guide）が 1 本も無い
            # 中心の線・目安の線は、絵の輪郭の無い所に引く線。どの 1 本も、点の半分より多くが絵の輪郭の近くにあること
            near = ndimage.binary_dilation(picture_edges(raw), iterations=max(2, round(0.015 * max(raw.size))))
            h, w = near.shape
            for k, s in enumerate(strokes):
                on = [near[min(h - 1, int(p[1])), min(w - 1, int(p[0]))] for p in s["points"]]
                self.assertGreater(sum(on) / len(on), STROKE_ON_LEAST, (name, k))

    def test_time_and_strokes_stay_within_limits(self):
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QApplication
        from atelier.paint.stroke_render import Replay
        QApplication.instance() or QApplication([])   # QImage と筆の部品に要る
        for name, raw, strokes, _info, _pic, seconds in self.got:
            self.assertLess(seconds, PLAN_MOST_S, name)
            self.assertLessEqual(len(strokes), rough_strokes.OUTLINE_MOST, name)
            counts = {}
            for quick in (True, False):
                paper = QImage(raw.width, raw.height, QImage.Format_ARGB32_Premultiplied)
                paper.fill(0xFFFFFFFF)
                replay, n = Replay(strokes, raw.size, paper, 1.0, transparent=True, quick=quick), 0
                try:
                    while True:
                        replay.frame()
                        n += 1
                except StopIteration:
                    counts[quick] = n
            self.assertLess(counts[True], FRAMES_MOST, name)
            self.assertLess(counts[True] * 3, counts[False], name)   # ラフ画の筆はほかの線の工程の 3 倍より速く描き終える


if __name__ == "__main__":
    unittest.main()
