"""Pro の線の工程（ラフ画・アタリ・線画・清書）で、紙に付けて線を引く速さが、道具ごとの人の手の速さ（ToolPlayer.LINE_SPEED 倍）を
超えないかを確かめる（#418。前の上限 tool_motion.PRO_SPEED の 4 倍では、鉛筆が 600 mm/秒で走り、線の伸びを追えなかった）
（利用者の報告「ラフ画、高速すぎて描いてない」「線画と清書、最初速すぎて描いてるように見えない」）。

前は工程の目安の秒に収める倍率（ToolPlayer の pace）を、移る・間を置く時間にも線を引く時間にも同じく掛けた。実寸の
swordswoman-front.png では、ラフ画の pace が 60.7、線画が 17.2 になり、ラフ画の線は 1 コマに最大 413 画素（人の手の 61 倍）、
1 コマに最大 16 本進み、線が一瞬で出た。今は線を引く時間だけは LINE_SPEED 倍より縮めない（ToolPlayer._paper_seconds）。
ここでは窓と同じ速め方（paced）の ToolPlayer を試験のコマで進め、コマごとに道具が紙の上で進んだ道のりを数える。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DT = 0.016


def play(tool, n, w, h):
    """窓と同じ速め方で 1 工程を描き終えるまで進める。返りは (コマごとの紙の上の道のり, pace, 描いた本数, 操作の数, 人の手の 1 コマの道のり)"""
    from tests.test_pro_draw_with_tools import make_canvas
    from tests.test_tool_pace_constant import rough
    from atelier.paint import tool_motion
    from atelier.paint import tool_player as tp
    p = tp.ToolPlayer(make_canvas(w, h), threaded=False)
    p.paced = True   # 窓の順番待ち（ToolQueue）と同じ
    moved = [0.0]
    feed = p._feed

    def spy(s):
        if p.op is not None and p.op.length > 0:
            moved[0] += max(0.0, s - p.s_prev)
        feed(s)
    p._feed = spy
    p.start(tp.ToolJob(rough(n, w, h), "line", tool), 1)
    per_frame, frames = [], 0
    while p.active() and frames < 400000:
        moved[0] = 0.0
        p.step(DT)
        per_frame.append(moved[0])
        frames += 1
    assert not p.active(), "描き終えていない"
    human = tool_motion.TOOLS[tool].speed_px(tool_motion.px_per_mm((w, h))) * DT
    return per_frame, max(p.paces), p.strokes_done, p.ops_given, human


class PaperSpeedCap(unittest.TestCase):
    def test_lines_never_run_faster_than_hand_speed(self):
        from atelier.paint.tool_player import ToolPlayer
        cap = ToolPlayer.LINE_SPEED
        self.assertLessEqual(cap, 1.0, "線の工程の上限が人の手の速さより速い（#418）")
        for tool, n in (("pencil", 60), ("pen", 40)):
            with self.subTest(tool=tool):
                per_frame, pace, strokes, ops, human = play(tool, n, 768, 1152)
                top = max(per_frame)
                print(f"\n{tool}: pace {pace:.2f}、1 コマの道のりの最大 {top:.1f} 画素（人の手の {top / human:.2f} 倍）、"
                      f"コマ {len(per_frame)}、ストローク {strokes}", file=sys.stderr)
                # 目安に収めるために速めた工程で試す（pace が上限のままでは、上限を試せていない）
                self.assertGreater(pace, cap * 1.5)
                self.assertLessEqual(top, human * cap * 1.0001,
                                     f"線が 1 コマに人の手の {top / human:.1f} 倍進んだ")
                # 遅くしすぎもしない（線を引くコマは LINE_SPEED 倍の速さで進む）
                self.assertGreater(top, human * cap * 0.9)
                self.assertEqual(ops, strokes, "受け取った操作を全部描いていない")


if __name__ == "__main__":
    unittest.main()
