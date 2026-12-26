"""Pro の線画の直し（崩れた手の囲みを描き直した線画）が窓に届いたら、窓の筆は最新の手本に従って線画を直す。

線画は清書の前段階で、形・数の崩れは線画で直しきる（利用者の設計）。前は線の工程で消しゴムを使わず、レイヤーに描いた線を
全部守ったので、手本から消えた 6 本目の指の線が窓の絵に残った（直しの手本は描き足すだけだった）。そのあと消しゴムで消す形に
したが、前の工程が描いた線画のレイヤーの画素まで消した（tests/test_pro_eraser_keeps_work.py）。
確かめること: 1 回目の手本にある余分な線（6 本目の指）が、直しの手本（余分な線が無い）を筆で描いたあと、見えている絵から
消えている。線画のレイヤーの画素は 1 画素も変えない（直しはすぐ上の「線画（直し）」に描く）。直していない所の線は見えたまま。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

W, H = 160, 160
SEEN = 24   # 紙の白（255）からこれより暗い画素を、見える線とみる。覆う線の柔らかい縁が残す 1 桁の薄さは数えない（私の推測）


def sample(extra: bool):
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.line((20, 40, 140, 40), fill=(20, 20, 20), width=3)      # 直していない線（残す）
    d.line((20, 120, 140, 120), fill=(20, 20, 20), width=3)
    if extra:
        d.line((80, 70, 80, 100), fill=(20, 20, 20), width=3)   # 6 本目の指（直しの手本では消える）
    return im


class ProLineMendOnCanvasTest(unittest.TestCase):
    def test_line_art_mend_erases_the_removed_finger(self):
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        from atelier.app.window.pro_tool_draw import ProToolDrawMixin
        from atelier.app.window.results_and_progress import ResultsAndProgressMixin
        from atelier.paint import tool_player as tp
        from tests.test_pro_draw_with_tools import make_canvas

        canvas = make_canvas(W, H)

        class Win(ProToolDrawMixin):
            # 描く前からあるレイヤーの覚えは、本物の窓の物をそのまま使う
            _pro_know_prior = ResultsAndProgressMixin._pro_know_prior
            _pro_watch = ResultsAndProgressMixin._pro_watch

            def __init__(self):
                self.canvas = canvas
                self.live = {}

            def _pro_live(self):
                return self.live

            def _retire_sketches(self, kind, live, **kw):
                return []

        win = Win()

        def play(img, previous, rounds):
            index, job = win._tool_prepare(img, "線画", "pen", parts_tag={"draft_line": True}, previous=previous, rounds=rounds)
            p = tp.ToolPlayer(canvas, threaded=False)
            p.start(job, index)
            frames = 0
            while p.active() and frames < 200000:
                p.step(0.05)
                frames += 1
            self.assertFalse(p.active(), "描き終えていない")
            layer = np.asarray(qimage_to_pil_rgba(win.live["線画"].image)).copy()
            seen = 255 - np.asarray(qimage_to_pil(canvas.flatten()).convert("RGB")).min(axis=2).astype(int)
            return layer, seen

        first, seen1 = play(sample(True), None, 0)
        finger = seen1[72:98, 76:85]
        self.assertGreater(int((finger > SEEN).sum()), 20, "1 回目に 6 本目の指を描いていない")
        kept_before = int((seen1[36:45, 30:130] > SEEN).sum())
        after, seen2 = play(sample(False), sample(True), 1)
        left = int((seen2[72:98, 76:85] > SEEN).sum())
        print(f"\n6 本目の指の見える画素: 1 回目 {int((finger > SEEN).sum())}、直しのあと {left}"
              f"（残った濃さの最大 {int(seen2[72:98, 76:85].max())}/255）", file=sys.stderr)
        self.assertLessEqual(left, 2, "手本から消えた線が見えている絵に残った")
        self.assertEqual(int((after != first).any(axis=2).sum()), 0, "前の工程が描いた線画のレイヤーの画素を変えた")
        self.assertIn("線画（直し）", win.live, "直しのレイヤーが立っていない")
        self.assertGreaterEqual(int((seen2[36:45, 30:130] > SEEN).sum()), kept_before, "直していない所の線を消した")

if __name__ == "__main__":
    unittest.main()
