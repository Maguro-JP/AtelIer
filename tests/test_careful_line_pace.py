"""線画と清書は 1 本ずつ丁寧に引く（利用者の指摘「線画を適当に速く描きすぎ」）。ラフ画とアタリは速くてよい。

- 道具で描く Pro の窓（ToolPlayer）: 細いペン（線画）と G ペン（清書）の線の工程は、1 工程の目安が TOOL_SECONDS（ほかは
  PHASE_SECONDS、塗りから仕上げは COLOR_SECONDS）で、線と線の間に CAREFUL_REST の間を置く。同じ操作を、鉛筆（ラフ画）より長い秒で描く
- 筆の再生（stroke_render.Replay）: careful の線画は、1 コマの道のりが半分で、線の間のコマが多い（騎士の実寸の線画で
  37.2 秒 → 80.0 秒）
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_tool_player_smooth_frames import sample  # noqa: E402


class CarefulLinePace(unittest.TestCase):
    def test_line_phases_take_longer_than_the_rough(self):
        from tests.test_pro_draw_with_tools import make_canvas
        from atelier.paint import tool_player as tp

        seconds = {}
        for tool in ("pencil", "pen", "gpen"):
            p = tp.ToolPlayer(make_canvas(240, 240), threaded=False)
            p.job = tp.ToolJob(sample(), "line", tool)
            seconds[tool] = p.phase_seconds()
            self.assertEqual(p._rest(0), 0.0)
            rests = [p._rest(n) for n in range(1, 40)]
            if tool == "pencil":
                self.assertEqual(set(rests), {0.0})
            else:
                lo, hi = tp.ToolPlayer.CAREFUL_REST
                self.assertTrue(all(lo <= r <= hi for r in rests), rests)
                self.assertGreater(len(set(rests)), 3)   # 毎回同じ間にしない
        self.assertEqual(seconds["pencil"], tp.ToolPlayer.PHASE_SECONDS)
        self.assertEqual(seconds["pen"], tp.ToolPlayer.TOOL_SECONDS["pen"])
        self.assertEqual(seconds["gpen"], tp.ToolPlayer.TOOL_SECONDS["gpen"])
        # 線画も鉛筆のラフ画よりは丁寧に引く（線画を適当に速く描きすぎない）
        self.assertGreater(seconds["pen"], 2 * tp.ToolPlayer.PHASE_SECONDS)

    def test_line_art_time_goes_to_clean_ink_and_colors(self):
        """線画は細部まで描き込まず、浮いた時間を清書と塗りから仕上げまでに回す（利用者の指摘「線画はペンだけだから細部まで確り
        描く必要は無い。時間を取られるよりは、清書以降に時間をあげてほしい」）。目安の合計は前（線画と清書が 75 秒ずつ、
        塗りから仕上げまでの 5 工程が 20 秒ずつ）と同じ"""
        from tests.test_pro_draw_with_tools import make_canvas
        from atelier.paint import tool_player as tp

        p = tp.ToolPlayer(make_canvas(240, 240), threaded=False)
        got = {}
        for name, kind, tool in (("線画", "line", "pen"), ("清書", "line", "gpen"), ("塗り", "fill", "brush")):
            p.job = tp.ToolJob(sample(), kind, tool)
            got[name] = p.phase_seconds()
        self.assertLess(got["線画"], tp.ToolPlayer.CAREFUL_SECONDS, got)
        self.assertGreater(got["清書"], tp.ToolPlayer.CAREFUL_SECONDS, got)
        self.assertGreater(got["塗り"], tp.ToolPlayer.PHASE_SECONDS, got)
        self.assertAlmostEqual(got["線画"] + got["清書"] + 5 * got["塗り"],
                               2 * tp.ToolPlayer.CAREFUL_SECONDS + 5 * tp.ToolPlayer.PHASE_SECONDS, places=6)

    def test_replay_of_line_art_is_slower(self):
        from PySide6.QtGui import QGuiApplication, QImage
        from atelier.paint import stroke_render

        QGuiApplication.instance() or QGuiApplication([])
        strokes = [{"tool": "pen", "width": 2.0, "color": (20, 20, 20),
                    "points": [(20.0 + k * 4, 30.0 + 50 * i, 1.0) for k in range(60)]} for i in range(5)]
        frames = {}
        for careful in (False, True):
            paper = QImage(300, 300, QImage.Format_ARGB32_Premultiplied)
            paper.fill(0xffffffff)
            r = stroke_render.Replay(strokes, (300, 300), paper, 1.0, transparent=True, careful=careful)
            n = 0
            try:
                while True:
                    r.frame()
                    n += 1
            except StopIteration:
                pass
            frames[careful] = n
        self.assertGreaterEqual(frames[True], 1.8 * frames[False], frames)


if __name__ == "__main__":
    unittest.main()
