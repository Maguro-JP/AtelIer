"""Pro の色の工程で、ストロークとストロークの間に筆を上げているか（前のストロークの終わりから次の始まりまでを細い線でつながない）を、
本物の窓の工程の立て方（_tool_prepare）と Canvas・ToolPlayer で数える試験。

利用者の報告は「塗りの最中にミミズが走っていることがある。筆を離しているか、入力が残っていないか」。確かめるのは次の 3 つ。
- 塗りの運び（human_paint.plan）が、ストロークの始めの前に必ず筆を上げる（"lift"）こと
- 筆を上げて運んでいるコマ（tip_state の紙に付いているかが外れている間）に、見え方の画素が 1 つも変わらないこと
- どのコマも、見え方（全部のレイヤーを重ねた絵）が変わった画素は、そのコマで筆が通った区切りの丸の中だけであること
  （tests/test_pro_paint_keeps_lines.py は描いているレイヤーだけを見る。ここは重ねた見え方を、塗り・影・直しの工程で見る）
手本は模型の絵に近づけるため、ぼかしと粒（±5）を入れる。
"""
import os
import sys
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 描く様子は高速モード（16 倍）で流す。見るのは筆の動き・レイヤー・出来た絵で、速さではない

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from tests import test_pro_draw_with_tools as T  # noqa: E402
from tests.test_pro_paint_keeps_lines import BOX, _flat, _lines  # noqa: E402


def _grainy(size, seed, shade=False):
    a = np.asarray(_flat(size).filter(ImageFilter.GaussianBlur(1.0))).astype(np.float32)
    if shade:
        a[:, size[0] // 2:] *= 0.7
    a += np.random.default_rng(seed).integers(-5, 6, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


class ProPaintLiftsBetweenStrokesTest(unittest.TestCase):
    setUp = T.ProWindowDrawsWithToolsTest.setUp
    _close = T.ProWindowDrawsWithToolsTest._close

    def _phase(self, target, kind, previous=None):
        """1 つの工程を描き、(ストロークの数, 上げずに始めたストロークの数, 上げている間に変わった画素, 筆の丸の外で変わった画素)"""
        from PySide6.QtGui import QImage
        from atelier.paint.tool_player import ToolPlayer
        w = self.w
        index, job = w._tool_prepare(target, kind, "brush", previous=previous)
        p = ToolPlayer(w.canvas, threaded=False)
        p.rate = 10.0
        p.start(job, index)
        width, height = w.canvas.size_px()
        yy, xx = np.mgrid[0:height, 0:width]

        def shown():
            # 1 画素を 4 バイトの 1 つの数として読む（色と濃さのどれが変わっても違う数になる）。RGB の絵に作り直して比べると、
            # この試験の時間の 8 割が変換と比べに掛かり、Actions の 1500 秒で終わらなかった
            q = w.canvas.flatten().convertToFormat(QImage.Format.Format_ARGB32)
            return np.frombuffer(q.constBits(), np.uint32).reshape(q.height(), q.bytesPerLine() // 4)[:, :q.width()].copy()
        prev = shown()
        lifted_paint = outside = 0
        was_up = True
        while p.active():
            strokes, waited, begun = job.strokes, job.wait_frames, job._started
            p.step(0.05)
            if p.active() and not job.dabs and (job.wait_frames > waited or not begun):
                time.sleep(0.01)   # 裏の計算を待つコマ。絵は次に進んだコマで、前に見たコマと比べる
                continue
            now = shown()
            changed = now != prev
            st = p.tip_state() if p.active() else None
            up = st is None or not st[5]
            if was_up and up and job.strokes == strokes:
                lifted_paint += int(changed.sum())   # 筆を上げたままのコマ
            inside = np.zeros_like(changed)
            for a, b, r in job.dabs:
                # 区切りの丸（半径 r + 1）は、両端を r + 1 だけ広げた四角の外へは出ないので、その四角の中だけを数える。
                # 前は 1 区切りごとに絵全体の画素を数え、1 回の試験が手元で 400〜700 秒かかり、重い機械では 1800 秒で切られた
                m = r + 2
                x0, x1 = max(0, int(np.floor(min(a[0], b[0]) - m))), min(width, int(np.ceil(max(a[0], b[0]) + m)) + 1)
                y0, y1 = max(0, int(np.floor(min(a[1], b[1]) - m))), min(height, int(np.ceil(max(a[1], b[1]) + m)) + 1)
                if x0 >= x1 or y0 >= y1:
                    continue
                sx, sy = xx[y0:y1, x0:x1], yy[y0:y1, x0:x1]
                dx, dy = b[0] - a[0], b[1] - a[1]
                n = dx * dx + dy * dy
                t = np.clip(((sx - a[0]) * dx + (sy - a[1]) * dy) / n, 0, 1) if n else 0.0
                inside[y0:y1, x0:x1] |= (sx - (a[0] + t * dx)) ** 2 + (sy - (a[1] + t * dy)) ** 2 <= (r + 1) ** 2
            outside += int((changed & ~inside).sum())
            prev, was_up = now, up
        self.assertIsNone(p.error)
        # 運びの並び: 筆を付けたまま進む 1 区切りは筆の半径より短い（human_paint._stroke_path の 0.9 倍）。
        # それより遠い所へ移る move の前には、必ず lift がある（上げずに次のストロークへ跳ぶと、間を線でつないで塗る）
        no_lift, prev_tip = 0, None
        for e in job._events:
            if e[0] == "lift":
                prev_tip = None
                continue
            tip = e[1]
            if prev_tip is not None and np.hypot(tip[0] - prev_tip[0], tip[1] - prev_tip[1]) > tip[2] + 1e-6:
                no_lift += 1
            prev_tip = tip
        return job.strokes, no_lift, lifted_paint, outside

    def test_brush_is_lifted_between_strokes(self):
        from atelier.app.window.image_convert import qimage_from_pil
        w = self.w
        size = w.canvas.size_px()
        line = _lines(size)
        w._tool_prepare(line.convert("RGB"), "清書", "gpen")
        w._run_layers()["清書"].image = qimage_from_pil(line)
        w.canvas.rebuild()
        again = _grainy(size, 3)
        ImageDraw.Draw(again).ellipse(BOX[0], fill=(230, 180, 150))
        for kind, target, previous in (("塗り", _grainy(size, 1), None),
                                       ("影", _grainy(size, 2, shade=True), None),
                                       ("塗り", again, _grainy(size, 1))):
            strokes, no_lift, lifted_paint, outside = self._phase(target, kind, previous)
            with self.subTest(kind=kind, mend=previous is not None):
                self.assertEqual((0, 0, 0), (no_lift, lifted_paint, outside),
                                 "上げずに始めたストローク、上げている間に変わった画素、筆の丸の外で変わった画素の数")
                self.assertGreater(strokes, 1)


if __name__ == "__main__":
    unittest.main()
