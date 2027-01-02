"""Pro で AI が道具で描く様子（ToolPlayer）の筆の速さが、工程の始めから終わりまで一定かを確かめる（利用者の報告「途中から急加速する」）。

前は、描き足しの回ごとに速さ（pace）を「工程の目安（PHASE_SECONDS）の残り」から決め直していた。初めの描き込みで目安を
使い切ると、残りが ROUND_SECONDS（2 秒）しか無いことになり、描き足しの回を 2 秒に詰めた。実寸のラフ画では、初めの回の
速さ 1.0 から描き足しの回で 3〜23 倍、線の多いラフ画では 2.8 倍から 86 倍に跳ね、後半だけ早送りに見えた。
今は工程の初めの回で決めた速さを、その工程の最後（描き足し・色ごとの整え・画素合わせ）まで変えない。時間を理由に後半を速めない。

ここでは窓と同じ速め方（paced）の ToolPlayer を試験のコマ（DT 秒）で進め、1 コマで筆が進んだ「人の手の速さでの秒」を
実の秒で割った速さを数える。前半のコマと後半のコマの速さの平均の比が 0.6〜1.6 に収まることを見る。
筆が止まる間も数える。道具の時計の上では、筆が 1 コマも進まないコマが続かない（工程の中で筆が止まるのは、裏で描き足しを
作る計算の間だけで、その秒は plan_seconds に残る。画面では 1 秒を過ぎたら止まっている理由を帯に出す。ToolQueue.on_wait）。
"""
import os
import random
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402

DT = 0.016


def rough(n, w, h, seed=1):
    """n 本の折れ線の鉛筆のラフ画（描き足しの回が出る程度に線が交わる）"""
    r = random.Random(seed)
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    for _ in range(n):
        x, y = r.randrange(20, w - w // 4), r.randrange(20, h - h // 4)
        pts = [(x, y)]
        for _ in range(4):
            x += r.randrange(-w // 12, w // 6)
            y += r.randrange(-h // 12, h // 6)
            pts.append((x, y))
        d.line(pts, fill=(40, 40, 40), width=3)
    return im


def play(n, w, h):
    """窓と同じ速め方で 1 工程を描き終えるまで進める。返りは (コマごとの筆の速さ, 回ごとの pace, ストローク数, 回ごとの計算の秒)"""
    from tests.test_pro_draw_with_tools import make_canvas
    from atelier.paint import tool_player as tp
    p = tp.ToolPlayer(make_canvas(w, h), threaded=False)
    p.paced = True   # 窓の順番待ち（ToolQueue）と同じ
    speeds = []
    advance = p._advance

    def spy(budget):
        advance(budget)
        speeds.append((budget - p._left) / DT)   # このコマで進んだ人の手の速さでの秒 ÷ 実の秒
    p._advance = spy
    p.start(tp.ToolJob(rough(n, w, h), "line", "pencil"), 1)
    frames = 0
    while p.active() and frames < 200000:
        p.step(DT)
        frames += 1
    assert not p.active(), "描き終えていない"
    return speeds, list(p.paces), p.strokes_done, list(p.plan_seconds)


class ConstantBrushPace(unittest.TestCase):
    def test_brush_speed_does_not_jump_in_the_second_half(self):
        speeds, paces, strokes, plans = play(13, 768, 1152)   # 実寸のラフ画（初めの回は 40 本ほど）
        drawn = [s for s in speeds if s > 0]
        half = len(drawn) // 2
        first = sum(drawn[:half]) / half
        second = sum(drawn[half:]) / (len(drawn) - half)
        ratio = second / first
        print(f"\nストローク {strokes}、回 {len(paces)}、速さ {paces}、前半 {first:.2f}、後半 {second:.2f}、比 {ratio:.2f}",
              file=sys.stderr)
        longest = run = 0
        for v in speeds:
            run = run + 1 if v <= 0 else 0
            longest = max(longest, run)
        print(f"筆が進まないコマの最長 {longest} コマ、描き足しを作る計算の最長 {max(plans):.2f} 秒（{len(plans)} 回）", file=sys.stderr)
        self.assertGreater(len(paces), 1, "描き足しの回が出ていない（後半の速さを試せていない）")
        self.assertLessEqual(longest, 1, "道具の時計の上で筆が止まっている")
        self.assertTrue(0.6 <= ratio <= 1.6, f"後半の筆の速さが前半の {ratio:.2f} 倍: {paces}")
        # 回ごとの速さも、工程の初めの回で決めたまま変えない（前は 1.0 から 23 倍まで回ごとに跳ねた）
        self.assertEqual(len(set(paces)), 1, paces)

    def test_a_long_stop_tells_why(self):
        """筆が WAIT_TELL_S より長く止まったら止まっている理由を知らせ、動き出したら None を知らせる。短い止まりは知らせない"""
        import time
        from unittest import mock
        from tests.test_pro_draw_with_tools import make_canvas
        from atelier.paint.tool_queue import ToolQueue
        q = ToolQueue(make_canvas(64, 64), threaded=False)
        told = []
        q.on_wait = told.append
        q.current, q.player.phase = "ラフ画", "wait"
        clock = [10.0]
        with mock.patch.object(time, "monotonic", lambda: clock[0]):
            q._tell_wait()
            clock[0] += 0.5
            q._tell_wait()
            self.assertEqual(told, [], "短い止まりで帯を書き換えた")
            clock[0] += 0.6
            q._tell_wait()
            self.assertEqual(len(told), 1)
            self.assertEqual(told[0], q.wait_reason())
            self.assertTrue(told[0])
            q.player.phase = "draw"
            q._tell_wait()
            self.assertEqual(told[-1], None)
        q.current, q.player.phase = None, "idle"


class BrushWaitsForTheBack(unittest.TestCase):
    def draw_while(self, seconds):
        """裏の計算が seconds 秒続く間に 1 工程を描かせ、描き終えた秒と、止まって見えた一番長い秒を返す"""
        from tests.test_pro_draw_with_tools import make_canvas
        from atelier.paint import tool_player as tp
        from atelier.paint.tool_queue import ToolQueue
        from atelier.paint.canvas import Layer, blank
        canvas = make_canvas(256, 384)
        q, t, last, still = ToolQueue(canvas, threaded=False), 0.0, None, [0.0, 0.0]

        def prepare():
            canvas.layers.append(Layer("線画", blank(256, 384)))
            canvas.rebuild()
            return len(canvas.layers) - 1, tp.ToolJob(rough(13, 256, 384), "line", "pen")
        q.back_left = lambda: (seconds - t, True) if t < seconds else None
        q.add("線画", prepare)
        while q.active() and t < 2000:
            q.step(DT)
            t += DT
            at = (q.player.pos, q.player.t, q.player.strokes_done, q.player.rest_t)
            still[0] = still[0] + DT if at == last else 0.0
            still[1], last = max(still), at
        self.assertFalse(q.active(), "描き終えていない")
        return t, still[1]

    def test_brush_keeps_moving_until_the_back_is_done(self):
        """裏の計算が長い間、筆は描き終えて止まらず、残りをその間に配って描き続ける。短ければ、いつもの速さで描く"""
        plain, _ = self.draw_while(0.0)
        long, still = self.draw_while(plain * 3)
        self.assertGreater(long, plain * 2.4, "裏の計算が終わるずっと前に描き終えて止まった")
        self.assertLess(long, plain * 3.8, "裏の計算が終わっても遅いままだった")
        self.assertLess(still, 1.0, "描いている途中で筆が止まった")

if __name__ == "__main__":
    unittest.main()
