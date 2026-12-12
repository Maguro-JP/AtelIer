"""Pro の道具の再生で、コマの間が揃わなくてもペンの線が 1 コマごとに揃った長さで伸びるかを確かめる。

前は、画面のタイマーが実際に経った秒をそのまま筆に渡していた。コマの間が 16 と 31 ミリ秒で入れ替わったり、
ナビゲーターの描き直しで時々 80 ミリ秒止まったりすると、続く 2 コマの線の伸びが 2 倍以上違い、カクカク伸びて見えた。
ここでは ToolPlayer._tick を偽の時計で回し、次を見る。
- 続けて紙の上で伸びたコマどうしの長さの比（真ん中の値）が、コマの間が揺れても、揃っているときの 1.1 倍より小さい
  （揃っていても入り抜きの遅さとストロークの終わりで 1.3 ほどある。前は揺れると 1.8〜2.3 になった）
- 全体の秒が、コマの間が揃っているときとほぼ同じ（再生を延ばしていない）
- 描き上がったレイヤーの画素が、コマの間が揃っているときと同じ（動きの見せ方だけを変えた）
- タイマーが PreciseTimer（Windows で普通のタイマーを使うと 16 ミリ秒のコマが揃わない）
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def sample(w=240, h=240):
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.ellipse((30, 25, 210, 140), outline=(20, 20, 20), width=3)
    d.line((20, 215, 220, 160), fill=(20, 20, 20), width=3)
    return im


def play(gap):
    """gap(i) 秒ずつ進む偽の時計で _tick を回す。返りは (1 コマごとの線の伸び, 全体の秒, 描いたレイヤー)"""
    from tests.test_pro_draw_with_tools import make_canvas
    from atelier.paint import tool_player as tp
    c = make_canvas(240, 240)
    p = tp.ToolPlayer(c, threaded=False)
    p.rate = 4.0   # 試験を短くする（全部の操作を同じ倍率で速めるだけ）
    clock = [100.0]
    fed = []
    begin, to = c.tool_stroke_begin, c.tool_stroke_to

    def spy_begin(x, y, *a, **k):
        fed.extend([None, (x, y)])
        return begin(x, y, *a, **k)

    def spy_to(x, y, pr=1.0):
        fed.append((x, y))
        return to(x, y, pr)
    c.tool_stroke_begin, c.tool_stroke_to = spy_begin, spy_to
    lengths = []
    with mock.patch.object(tp.time, "monotonic", lambda: clock[0]):
        p.start(tp.ToolJob(sample(), "line", "pen"), 1)
        i = 0
        while p.active() and i < 60000:
            clock[0] += gap(i)
            i += 1
            fed.clear()
            p._tick()
            n, prev = 0.0, None
            for q in fed:
                if q is not None and prev is not None:
                    n += float(np.hypot(q[0] - prev[0], q[1] - prev[1]))
                prev = q
            lengths.append(n)
    return np.array(lengths), clock[0] - 100.0, tp.layer_rgba(c, 1).copy(), p


def neighbour_ratio(lengths):
    r = [max(a, b) / min(a, b) for a, b in zip(lengths, lengths[1:]) if a > 0 and b > 0]
    return float(np.median(r))


class SmoothPenFramesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.even = play(lambda i: 0.016)

    def test_timer_is_precise(self):
        from PySide6.QtCore import Qt
        *_, p = self.even
        self.assertEqual(Qt.PreciseTimer, p.timer.timerType())

    def check(self, gap, name):
        lengths, wall, img, p = play(gap)
        e_len, e_wall, e_img, e_p = self.even
        ratio = neighbour_ratio(lengths)
        print(f"\n{name}: 続くコマの伸びの比 {ratio:.2f}（揃ったコマ {neighbour_ratio(e_len):.2f}）、"
              f"秒 {wall:.2f}（揃ったコマ {e_wall:.2f}）", file=sys.stderr)
        self.assertLess(ratio, 1.1 * neighbour_ratio(e_len), f"{name}: コマの間の揺れが線の伸びに出ている")
        self.assertLess(abs(wall - e_wall), 0.03 * e_wall, f"{name}: 再生の長さが変わった")
        self.assertEqual(e_p.strokes_done, p.strokes_done)
        self.assertEqual(int((e_img != img).any(axis=2).sum()), 0, f"{name}: 描き上がりの画素が変わった")

    def test_alternating_frames(self):
        # Windows の普通のタイマーで 16 ミリ秒を頼んだときの形（15.6 と 31.2 ミリ秒。私の推測）
        self.check(lambda i: 0.0156 if i % 2 else 0.0312, "16 と 31 ミリ秒の交互")

    def test_hitch_every_fifth_frame(self):
        # 5 コマごとに 1 回、画面の描き直しで 86 ミリ秒止まる
        self.check(lambda i: 0.086 if i % 5 == 4 else 0.016, "5 コマごとの 86 ミリ秒")


if __name__ == "__main__":
    unittest.main()
