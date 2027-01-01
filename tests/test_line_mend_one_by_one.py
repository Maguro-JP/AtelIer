"""線の直しは「1 本消す → すぐそこを引く → 次の 1 本」で進む。先に全部消してから描き直さない（B-820）。

Pro は窓の道具の立て方（_tool_prepare と ToolPlayer）で最後まで描き、コマごとに、消えたまま引き直していない間違いの線と、
途中で消えた正しい線の画素を数える。Plus は筆の運び（brush_reveal.Plan）の順を見る。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 見るのは途中のコマの画素と順で、速さではない

import numpy as np  # noqa: E402

SIZE = (416, 608)
INK, PAPER = 128, 170   # 線が見えている明るさと、消えて見える明るさ


def line(y, width=5.0, x0=40, x1=380):
    return {"tool": "gpen", "color": (20, 20, 20), "width": width, "what": "line",
            "points": [(float(x), float(y), 1.0) for x in range(x0, x1 + 1, 10)]}


def picture(lines):
    from atelier.paint import stroke_render
    return stroke_render.render(lines, SIZE).convert("RGB")


def shown(canvas):
    from atelier.app.window.image_convert import qimage_to_pil
    return np.asarray(qimage_to_pil(canvas.flatten()).convert("L")).astype(int)


class ProMendTest(unittest.TestCase):
    FIRST = [line(y) for y in range(60, 560, 60)]
    # 4 本が 10 画素動き、1 本は消え、1 本は太くなり、残りはそのまま
    SECOND = [line(70), line(120), line(190), line(240, 8.0), line(310), line(430), line(480), line(540)]

    def mend(self, strokes):
        from atelier.paint import tool_player as tp
        from scipy.ndimage import distance_transform_edt
        from tests.test_pro_draw_with_tools import make_canvas
        from tests.test_pro_line_mend_real_size import window
        canvas = make_canvas(*SIZE)
        win = window(canvas)
        previous, frames = None, []
        for n, lines in enumerate((self.FIRST, self.SECOND)):
            img = picture(lines)
            tag = {"phase": "清書", "no": 1, "need": 5, "total": 1, "layer": "清書", "tool": "gpen", **({"strokes": lines} if strokes else {})}
            last = previous
            index, job = win._tool_prepare(img, "清書", "gpen", parts_tag=tag, previous=previous, rounds=n)
            before, previous = shown(canvas), img
            player = tp.ToolPlayer(canvas, threaded=False)
            player.start(job, index)
            while player.active():
                player.step(0.02)
                if n:
                    frames.append(shown(canvas))
            self.assertFalse(player.error, player.error)
        goal = np.asarray(img.convert("L")).astype(int)
        was, want = before < INK, goal < INK
        # 直す線は、前の絵にあって直しの絵に無い線だけ。初回のなぞりが縁を 1 画素太く引いた所は、直しの頼みに入らない
        gone, new = was & (goal >= PAPER) & (np.asarray(last.convert("L")) < INK), want & (before >= PAPER)
        far, (iy, ix) = distance_transform_edt(~new, return_indices=True)
        gy, gx = np.nonzero(gone & (far <= 24))   # 引き直す線のある間違い（消えるだけの線を除く）
        self.assertGreater(len(gy), 4000, "見本に、動いた線が無い")
        waiting = max(int(((f[gy, gx] >= PAPER) & (f[iy[gy, gx], ix[gy, gx]] >= PAPER)).sum()) for f in frames)
        lost = max(int((was & want & (f >= PAPER)).sum()) for f in frames)
        return waiting / len(gy), lost, (gone & (frames[-1] < PAPER)).sum() / gone.sum(), (new & (frames[-1] >= PAPER)).sum() / new.sum()

    def check(self, strokes):
        waiting, lost, left, lacking = self.mend(strokes)
        print(f"\n消えたまま引き直していない線 {waiting:.1%}、途中で消えた正しい線 {lost} 画素、残った間違い {left:.1%}、足りない線 {lacking:.1%}",
              file=sys.stderr)
        self.assertLess(waiting, 0.25, "動いた 4 本のうち 1 本ぶんより多くを、引き直す前に消した")
        self.assertEqual(lost, 0, "合っている線が、直している間に消えた")
        self.assertLess(left, 0.02, "間違えた線が残った")
        self.assertLess(lacking, 0.05, "正しい線が描けていない")

    def test_with_strokes(self):
        self.check(True)

    def test_without_strokes(self):
        self.check(False)


class OrderTest(unittest.TestCase):
    @staticmethod
    def op(y, x0=0.0, x1=600.0, kind="line", color=(0, 0, 0), size=4.0):
        from atelier.paint.tool_ops import Op
        return Op("pen", color, size, [(x0, y), (x1, y)], [1.0, 1.0], kind)

    def test_a_long_line_is_mended_piece_by_piece(self):
        """長い線の覆いは、初めにまとめて置かず、覆いの切れ目（長くても PIECE）ごとに、覆ってすぐ引く。道は 1 画素も減らない"""
        from atelier.paint.mend_order import PIECE, woven
        covers = [self.op(92.0, a, a + 60.0, color=(255, 255, 255)) for a in (0.0, 150.0, 300.0)] + [self.op(10.0, color=(255, 255, 255))]
        got = woven(covers, [self.op(100.0), self.op(20.0)])
        white = [o.color == (255, 255, 255) for o in got]
        self.assertFalse(any(a and b for a, b in zip(white, white[1:])), "覆う線が続いた")
        for flag, whole in ((True, 780.0), (False, 1200.0)):
            self.assertAlmostEqual(sum(o.length for o, w in zip(got, white) if w is flag), whole, places=3)
        self.assertLessEqual(max(o.length for o, w in zip(got, white) if w), PIECE + 10)

    def test_the_eraser_rubs_just_before_the_line_it_touches(self):
        """描き足しの回の消しゴムも、先に全部消さない。引いた線をあとから消さない"""
        from atelier.paint.mend_order import beside
        rubs = [self.op(y, kind="erase", size=6.0) for y in (102.0, 202.0, 340.0)]
        got = beside(rubs, [self.op(100.0), self.op(200.0), self.op(300.0)])
        self.assertEqual([o.kind for o in got], ["erase", "line"] * 3)
        self.assertEqual([float(o.points[0][1]) for o in got], [102.0, 100.0, 202.0, 200.0, 340.0, 300.0])


class PlusLinesTest(unittest.TestCase):
    def test_line_art_is_not_rubbed_out_first(self):
        """Plus の線の絵から線の絵への移りも、全部こすって消してから描かない"""
        from atelier.paint.brush_reveal import Plan
        plan = Plan(picture([line(y) for y in range(60, 560, 80)]), picture([line(y) for y in range(100, 560, 80)]))
        kinds = [k for *_t, k in plan.strokes]
        self.assertGreater(kinds.count("erase"), 3, "見本に、消す線が無い")
        first = plan.strokes[next(i for i, k in enumerate(kinds) if k != "erase")][0]
        rubbed = float((plan.t[plan.erase] <= first).mean())
        self.assertLess(rubbed, 0.34, "初めの線を引く前に、消す線の多くを消した")


if __name__ == "__main__":
    unittest.main()
