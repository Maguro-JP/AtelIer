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


def play(tool, n, w, h, pace_x=None, line_x=None):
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
    job = tp.ToolJob(rough(n, w, h), "line", tool, pace_x=pace_x)
    job.line_x = line_x
    p.start(job, 1)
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
    def setUp(self):
        from atelier.paint import tool_motion
        self._fast, tool_motion.FAST = tool_motion.FAST, False   # 速さを測る試験は、高速モード（ATELIER_FAST）でも表の倍率で流す

    def tearDown(self):
        from atelier.paint import tool_motion
        tool_motion.FAST = self._fast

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

    def test_lines_follow_the_stage_and_round_table(self):
        """Pro の速さの表（tool_motion.PRO_FIRST と round_ratio）の回数を受けた線の工程は、紙に付けて進む速さの上限と下限が、どちらも
        人の手の LINE_SPEED × tool_motion.line_ratio 倍（表の値そのまま。初回 2 倍、直しは 1 回ごとに 2 倍ずつ。
        2026-12-20 の利用者の指定で線の工程も例外にしない）になる。速めても 1 コマに進む道のりは決めた速さを超えない（跳ばない）"""
        from atelier.paint import tool_motion
        from atelier.paint.tool_player import ToolPlayer
        for kind, rounds, ratio in (("線画", 0, 2.0), ("線画", 1, 4.0), ("線画", 2, 8.0), ("線画", 3, 16.0)):
            self.assertEqual(tool_motion.line_ratio(kind, rounds), ratio)
            cap = ToolPlayer.LINE_SPEED * ratio
            with self.subTest(kind=kind, rounds=rounds):
                per_frame, pace, strokes, ops, human = play("pen", 40, 768, 1152, pace_x=tool_motion.stage_speed(kind, rounds),
                                                            line_x=ratio)
                top = max(per_frame)
                print(f"\n{kind} {rounds} 回目（線は人の手の {ratio:g} 倍）: 1 コマの道のりの最大 {top:.1f} 画素"
                      f"（人の手の {top / human:.2f} 倍）、コマ {len(per_frame)}（{len(per_frame) * DT:.1f} 秒）", file=sys.stderr)
                self.assertLessEqual(top, human * cap * 1.0001, f"線が 1 コマに人の手の {top / human:.2f} 倍進んだ")
                self.assertGreater(top, human * cap * 0.9, "線が表の速さより遅い")
                self.assertEqual(ops, strokes, "受け取った操作を全部描いていない")

    def test_window_counts_repairs_per_stage(self):
        """窓は、同じ工程の絵がその絵の中で届いた数で初回・直しの 1 回目・直しの n 回目を見分け、描き始めるときに回数を渡す。
        2 枚目の絵（_put_pro_final のあと）は初回から数え直す"""
        w, img = window_stub()
        for phase in ("アタリ", "線画", "塗り", "塗り", "塗り", "線画"):
            w.tool_draw_phase(img, {"phase": phase, "layer": phase})
        for _name, make in w.queue.got:
            make()
        self.assertEqual(w.rounds, [("アタリ", 0), ("線画", 0), ("塗り", 0), ("塗り", 1), ("塗り", 2), ("線画", 1)])
        w._pro_rounds = {}   # _put_pro_final が次の絵の前に行う数え直し
        w.queue.got.clear()
        w.rounds.clear()
        w.tool_draw_phase(img, {"phase": "塗り", "layer": "塗り"})
        w.queue.got[0][1]()
        self.assertEqual(w.rounds, [("塗り", 0)])

    def test_fast_mode_raises_every_stage_and_off_returns_to_the_table(self):
        """設定のデバッグの「高速モード」（tool_motion.FAST）がオンなら、Pro・Plus のどの工程と直しも FAST_SPEED（16 倍）で描き、
        線の工程も 1 コマに進む道のりが人の手の 16 倍まで上がる（それを超えて跳ばない）。オフなら、初回が Pro 2 倍・Plus 4 倍で、直しは 1 回ごとに 2 倍ずつ速くなる"""
        import numpy as np
        from PIL import Image
        from atelier.paint import tool_motion
        from atelier.paint.replay_job import ReplayJob
        from atelier.paint.tool_player import ToolPlayer
        size = (540, 1952)
        hand = tool_motion.TOOLS["brush"].speed_px(tool_motion.px_per_mm(size)) / 60.0

        def brush(x):
            job = ReplayJob(Image.new("RGB", size, "white"), Image.new("RGB", size, "gray"),
                            np.zeros((size[1], size[0], 4), np.uint8), pace_x=x)
            job._start_speed()
            return job.speed / hand

        try:
            tool_motion.FAST = True
            for kind in ("構図ラフ", "線画", "塗り", "仕上げ"):
                for rounds in (0, 1, 2, 5):
                    self.assertEqual(tool_motion.stage_speed(kind, rounds), max(16.0, 2.0 * 2 ** rounds))
                    self.assertEqual(tool_motion.stage_speed(kind, rounds, plus=True), max(16.0, 4.0 * 2 ** rounds))
                    self.assertEqual(tool_motion.line_ratio(kind, rounds), max(16.0, 2.0 * 2 ** rounds))
            self.assertAlmostEqual(brush(tool_motion.stage_speed("塗り", 0)), 16.0)
            self.assertAlmostEqual(brush(None), 16.0, msg="窓が速さを入れない頼みが高速モードで速くならない")
            per_frame, pace, strokes, ops, human = play("pen", 40, 768, 1152, pace_x=16.0, line_x=tool_motion.line_ratio("線画", 0))
            top = max(per_frame)
            print(f"\n高速モードの線画: 1 コマの道のりの最大 {top:.1f} 画素（人の手の {top / human:.2f} 倍）、"
                  f"コマ {len(per_frame)}（{len(per_frame) * DT:.1f} 秒）", file=sys.stderr)
            self.assertLessEqual(top, human * ToolPlayer.LINE_SPEED * 16.0 * 1.0001, "高速モードの線が 16 倍を超えて跳んだ")
            self.assertGreater(top, human * ToolPlayer.LINE_SPEED * 16.0 * 0.9, "高速モードの線が 16 倍まで上がらない")
            self.assertEqual(ops, strokes, "高速モードで受け取った操作を全部描いていない")
        finally:
            tool_motion.FAST = False
        self.assertEqual([tool_motion.stage_speed("塗り", r) for r in range(6)], [2.0, 4.0, 8.0, 16.0, 32.0, 64.0])
        self.assertEqual([tool_motion.stage_speed("塗り", r, plus=True) for r in range(5)], [4.0, 8.0, 16.0, 32.0, 64.0])
        self.assertEqual([tool_motion.line_ratio("線画", r) for r in (0, 1, 2)], [2.0, 4.0, 8.0])
        self.assertAlmostEqual(brush(tool_motion.stage_speed("塗り", 1)), 4.0)
        self.assertAlmostEqual(brush(None), tool_motion.PRO_SPEED)


def window_stub():
    """tool_draw_phase だけを動かす窓（描き始めの _tool_prepare に渡る回数を控える）"""
    from PIL import Image
    from atelier.app.window.pro_tool_draw import ProToolDrawMixin

    class Queue:
        def __init__(self):
            self.got, self.failures = [], []

        def add(self, name, make):
            self.got.append((name, make))

    class Button:
        def setEnabled(self, _on):
            pass

    class Win(ProToolDrawMixin):
        def __init__(self):
            self.queue, self.stop_button, self.rounds = Queue(), Button(), []

        def _pro_live(self):
            return {}

        def _tool_queue(self):
            return self.queue

        def _tool_prepare(self, img, kind, tool, **kw):
            self.rounds.append((kind, kw.get("rounds")))

    return Win(), Image.new("RGB", (64, 64), "white")

if __name__ == "__main__":
    unittest.main()
