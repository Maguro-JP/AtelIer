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
PLAN_MOST_S = 15.0     # 線を作って筆で描く秒の上限。止まったように遅くなる直しだけを止める（作業の大きさを長い辺 320 から 1100 画素に
                       # 上げた版は 1 枚 2〜6 秒。320 の版は 0.3〜0.8 秒だったが、実寸の絵で形が潰れた。B-193）
FRAMES_MOST = 900      # 窓で描き終えるコマの数の上限（stroke_render.QUICK_FRAMES の 1.5 倍。線の数は上限を外したので、窓の筆の道のりの調整で収まるかを見る。test_rough_pencil_drawing と同じ）
MAIN_COVER_LEAST = 0.8  # 手本の主な輪郭を覆う割合の下限（直した版は 0.837〜0.995）
STRAY_MOST = 0.06      # 手本の境目から離れた墨の割合の上限（直した版は 0〜0.041）


def picture_edges(raw, high=0.95):
    """絵の輪郭（赤・緑・青のどれかの境目）。outline_plan とは別の測り方にする（同じ関数で測ると、作った線と必ず重なる）"""
    from skimage import feature
    a = np.asarray(raw.convert("RGB"), np.float32)
    out = np.zeros(a.shape[:2], bool)
    for c in range(3):
        out |= feature.canny(a[..., c], sigma=2.0, low_threshold=0.8, high_threshold=high, use_quantiles=True)
    return out


GUIDE_EDGE_HIGH = 0.85   # 1 本ずつの線が輪郭の上にあるかを見る境目の強さの分位。外形は光の当たる淡い縁（白い髪の外側）でも
                         # 途切れさせないので、0.95 の強い境目だけでは本物の淡い輪郭の上の外形を目安の線と読み違えた（B-193）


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
            near = ndimage.binary_dilation(picture_edges(raw, GUIDE_EDGE_HIGH), iterations=max(2, round(0.015 * max(raw.size))))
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

    def test_big_forms_first_and_light_searching_lines(self):
        """絵師のラフの描き方: 一番大きな形（主役の外形）から描き、形の大きさは描く順に小さくなる。大きい形には
        少しずらした 2 本目の軽い線が重なる。短い切れ端（細部）は描かない"""
        for name, raw, strokes, info, _pic, _s in self.got:
            sizes = info["form_size"]
            self.assertEqual(len(sizes), len(strokes), name)
            self.assertGreater(info["silhouette"], 0, name)
            self.assertEqual(sizes, sorted(sizes, reverse=True), name)   # 形の大きさは描く順に小さくなる
            self.assertEqual(sizes[0], max(sizes), name)   # 1 本目は一番大きな形（外形）の線
            self.assertGreater(info["second_passes"], 0, name)
            least = rough_strokes.INNER_LEAST * max(raw.size)
            short = [k for k, s in enumerate(strokes) if stroke_shapes.length(s) < least * 0.95]
            self.assertEqual(short, [], name)
            # 2 本目の線は 1 本目より軽い（筆圧の一番強い所が低い）
            highs = sorted({round(max(q[2] for q in s["points"]), 2) for s in strokes})
            self.assertLessEqual(highs[0], rough_strokes.SECOND_PRESSURE[1] + 0.01, name)

    def test_main_outlines_are_covered_and_nothing_is_added(self):
        """手本の主な輪郭（つながった長さが長い辺の 8% 以上の境目）を覆い、手本の境目から離れた所に墨を置かない
        （直した版の数字: 覆う割合 0.84〜1.00、離れた墨は墨の 0〜4.1%）"""
        from scipy import ndimage
        for name, raw, _strokes, _info, pic, _s in self.got:
            L = max(raw.size)
            edges = picture_edges(raw)
            lab, n = ndimage.label(edges, structure=np.ones((3, 3)))
            sizes = ndimage.sum(edges, lab, range(1, n + 1))
            keep = np.zeros(n + 1, bool)
            keep[1:] = sizes >= 0.08 * L
            main = keep[lab]
            ink = np.asarray(pic.convert("L")) < 200
            tol = max(2, round(0.015 * L))
            cover = float((main & ndimage.binary_dilation(ink, iterations=tol)).sum() / main.sum())
            self.assertGreater(cover, MAIN_COVER_LEAST, (name, round(cover, 3)))
            stray = float((ink & ~ndimage.binary_dilation(edges, iterations=tol)).sum() / ink.sum())
            self.assertLess(stray, STRAY_MOST, (name, round(stray, 3)))


if __name__ == "__main__":
    unittest.main()
