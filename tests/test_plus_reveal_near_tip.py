"""Plus の再生は、筆先が通った所だけを出す。筆先の触っていない離れた線・面を、同じコマに出さない（#165）。

0.1.155 の再生（plus_reveal の候補 9ef53d0）は、線を「なぞり経路から一番近い所」の順に、塗りを「色ごとの順位」で出していた。
約 119 画素離れた 2 本の線の片方だけになぞり経路を置くと、ペン先の動いていないもう一方の線が初めの 4 分の 1 のコマで 69 画素出て、
45 コマのうち 21 コマで左右の両方が同じコマに変わった。離れた 2 面の塗りも 45 コマのうち 5 コマで左右が同時に変わった。
今の再生（筆の丸の中だけを置く _dab）では、どちらも 0 コマ。描き終わりの絵は採用した絵と 1 画素も違わない。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

SIZE = (240, 160)
SPLIT = 120   # 左右の物の間の白紙の列


def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def frames(replay):
    """窓と同じ口（frame）で、最後まで (絵の RGB の配列, 筆先) を並べる"""
    from atelier.app.window.image_convert import qimage_to_pil
    out = []
    while True:
        try:
            q, tip = replay.frame()
        except StopIteration:
            return out
        out.append((np.asarray(qimage_to_pil(q).convert("RGB")).copy(), tip))


def both_sides(before, shown):
    """左の物と右の物が同じコマで変わったコマの数"""
    prev = np.asarray(before.convert("RGB"))
    n = 0
    for cur, _ in shown:
        ch = (cur != prev).any(axis=2)
        n += int(ch[:, :SPLIT].any() and ch[:, SPLIT:].any())
        prev = cur
    return n


class RevealNearTipTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app()

    def test_untraced_far_line_does_not_appear_with_the_traced_line(self):
        """2 本の縦線（119 画素離れる）のうち、左だけになぞり経路を置く。右の線は、左を引いている間に出ない"""
        from atelier.paint.plus_reveal import InkTraceReplay
        before = Image.new("RGB", SIZE, "white")
        after = before.copy()
        d = ImageDraw.Draw(after)
        d.line((40, 30, 40, 130), fill=(0, 0, 0), width=3)
        d.line((159, 30, 159, 130), fill=(0, 0, 0), width=3)
        strokes = [{"points": [(40, y, 1.5) for y in range(30, 131, 5)]}]
        shown = frames(InkTraceReplay(before, after, strokes, SIZE))
        self.assertGreater(len(shown), 4)
        # 左の線を引き終えるまで（左の画素が採用した絵とそろうまで）、右に 1 画素も出さない
        goal = np.asarray(after)[:, :SPLIT]
        for i, (cur, _) in enumerate(shown):
            if (cur[:, :SPLIT] == goal).all():
                break
            self.assertFalse((cur[:, SPLIT:] != 255).any(), f"{i} コマ目に、なぞっていない右の線が出た")
        self.assertEqual(both_sides(before, shown), 0)
        self.assertEqual(shown[-1][0].tobytes(), np.asarray(after).tobytes())

    def test_far_paint_areas_do_not_change_in_the_same_frame(self):
        """白紙をはさんで離れた 2 面。1 コマで変わるのは筆のある側だけ"""
        from atelier.paint.plus_reveal import ColorReplay
        before = Image.new("RGB", SIZE, "white")
        after = before.copy()
        d = ImageDraw.Draw(after)
        d.rectangle((10, 40, 60, 120), fill=(200, 30, 30))
        d.rectangle((180, 40, 230, 120), fill=(200, 30, 30))
        for ahead in (False, True):
            with self.subTest(ahead=ahead):
                shown = frames(ColorReplay(before, after, ahead=ahead))
                self.assertGreater(len(shown), 4)
                self.assertEqual(both_sides(before, shown), 0, "離れた 2 面が同じコマで変わった")
                self.assertEqual(shown[-1][0].tobytes(), np.asarray(after).tobytes())


if __name__ == "__main__":
    unittest.main()
