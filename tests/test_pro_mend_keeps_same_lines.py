"""Pro の線画・清書の直しの回が、描けている線を消さないことを、窓の道具の立て方で最後まで描いて数える（B-820）。

裏が直した線の絵は、形の変わっていない線も 1〜2 画素ずれて届く。前は、そのずれを「消えた線」とみて紙の色の太い線で覆い、同じ線を
引き直した。覆う線を全部置いてから引いたので、768×1152 の清書で顔・髪・手の線がまとめて消えたコマがあった。
確かめること: 揺れただけの線は途中のコマでも見えたまま。消えた線は覆われ、動いた線は引き直される。直す線が 2 本以上あっても、
1 本を消したらすぐ描き、次の線はそのあとに消す。何回直しても揺れは積もらない。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 見るのは途中のコマに見えている線で、速さではない

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

SIZE = (832, 1216)
KEEP = [300, 380, 460]     # 揺れただけの線（縦の位置）
MOVED = [600, 700, 800]    # 12 画素動いた線
GONE = 900                 # 直しの絵に無い線
LOST_MOST = 0.02           # 見えていてよいはずの線の画素のうち、途中のコマで消えていてよい割合（筆の縁の揺れ。私の推測）


def line(y, width=5.0):
    pts = [(200.0 + 10 * i, float(y), 1.0) for i in range(41)]
    return {"tool": "gpen", "color": (20, 20, 20), "width": width, "points": pts, "what": "line"}


def picture(lines):
    from atelier.paint import stroke_render
    return stroke_render.render(lines, SIZE).convert("RGB")


def seen(canvas):
    from atelier.app.window.image_convert import qimage_to_pil
    return np.asarray(qimage_to_pil(canvas.flatten()).convert("L")) < 128


class MendKeepsSameLinesTest(unittest.TestCase):
    def draw(self, win, img, lines, previous, rounds, watch=None, strokes=True):
        from atelier.paint import tool_player as tp
        tag = {"phase": "清書", "no": 1, "need": 5, "total": 1, "layer": "清書", "tool": "gpen", **({"strokes": lines} if strokes else {})}
        index, job = win._tool_prepare(img, "清書", "gpen", parts_tag=tag, previous=previous, rounds=rounds)
        p = tp.ToolPlayer(win.canvas, threaded=False)
        p.paced = False
        p.start(job, index)
        while p.active():
            p.step(0.05)
            if watch is not None:
                watch()
        self.assertFalse(p.error, p.error)

    def check(self, strokes):
        from tests.test_pro_draw_with_tools import make_canvas
        from tests.test_pro_line_mend_real_size import window
        canvas = make_canvas(*SIZE)
        win = window(canvas)
        first = [line(y) for y in [*KEEP, *MOVED, GONE]]
        second = [line(y + 1.5) for y in KEEP] + [line(y + 12) for y in MOVED]
        a, b = picture(first), picture(second)
        self.draw(win, a, first, None, 0, strokes=strokes)
        start = seen(canvas)
        kept = np.zeros_like(start)
        kept[:min(MOVED) - 40] = start[:min(MOVED) - 40]
        self.assertGreater(int(kept.sum()), 3000, "見本の線が見えていない")
        worst = [0]
        half = int(start[MOVED[0] - 6:MOVED[0] + 7].sum()) // 2
        most = [0]

        def watch():
            now = seen(canvas)
            worst[0] = max(worst[0], int((kept & ~now).sum()))
            # 前の位置にも今の位置にも見えていない線の本数
            most[0] = max(most[0], sum(int(now[y - 6:y + 19].sum()) < half for y in MOVED))
        self.draw(win, b, second, a, 1, watch, strokes)
        self.assertLessEqual(worst[0] / int(kept.sum()), LOST_MOST,
                             f"揺れただけの線を途中で消した（{worst[0]} 画素。描けていた線 {int(kept.sum())} 画素）")
        self.assertLessEqual(most[0], 1, f"動いた線を {most[0]} 本まとめて消してから描いた（1 本ずつ消してすぐ描く）")
        end = seen(canvas)
        self.assertLess(int(end[GONE - 6:GONE + 7].sum()), 8, "直しの絵に無い線が残った")
        for y in MOVED:
            self.assertLess(int(end[y - 6:y + 6, 210:590].sum()), 8, f"動いた線の前の位置（{y}）の線が残った")
            self.assertGreater(int(end[y + 6:y + 19].sum()), 1500, f"動いた線（{y + 12}）が引けていない")
        return win, canvas, b, end

    def test_with_strokes(self):
        self.check(True)

    def test_without_strokes(self):
        self.check(False)

    def test_small_shifts_do_not_pile_up(self):
        """1.5 画素ずつ同じ向きにずれる直しが続いたら、描いてある線から離れた回に引き直す（届いた絵どうしだけを比べると見落とす）"""
        from tests.test_pro_draw_with_tools import make_canvas
        from tests.test_pro_line_mend_real_size import window
        canvas = make_canvas(*SIZE)
        win = window(canvas)
        previous = None
        for i in range(5):
            lines = [line(600 + 1.5 * i), line(700)]
            img = picture(lines)
            self.draw(win, img, lines, previous, i)
            previous = img
        at = np.nonzero(seen(canvas)[580:640, 400])[0] + 580
        self.assertLessEqual(abs(float(at.mean()) - 606.0), 2.6, "少しずつ動いた線を、いつまでも引き直さない")
        self.assertLessEqual(len(at), 9, "前の位置の線が残って 2 重になった")


class SameLineTest(unittest.TestCase):
    def test_closed_gap_is_a_real_change(self):
        """線のすき間がつながった直しは、幅が揺れの幅より狭くても直す所に数える"""
        from atelier.paint.line_same import real_change
        was = np.zeros((1216, 832), bool)
        was[600:604, 200:400] = True
        was[600:604, 403:600] = True
        now = was.copy()
        now[600:604, 400:403] = True
        self.assertTrue(real_change(was, now)[600:604, 400:403].all())
        self.assertEqual(int(real_change(now, was).sum()), 12)

    def test_small_picture_keeps_every_change(self):
        from atelier.paint.line_same import real_change
        was = np.zeros((160, 160), bool)
        was[80:83, 20:140] = True
        now = np.roll(was, 1, axis=0)
        np.testing.assert_array_equal(real_change(was, now), was ^ now)

    def test_settled_picture_is_the_drawn_one(self):
        from atelier.paint.line_same import settle
        a, b = picture([line(600), line(700)]), picture([line(601.5), line(720)])
        got = np.asarray(Image.fromarray(settle(a, b)).convert("L"))
        np.testing.assert_array_equal(got[560:640], np.asarray(a.convert("L"))[560:640])
        np.testing.assert_array_equal(got[680:740], np.asarray(b.convert("L"))[680:740])


if __name__ == "__main__":
    unittest.main()
