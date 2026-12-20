"""Pro の線画・清書で、窓の道具が描く側のストローク（印の strokes）の通りに引き、手本との差を短い切れ端で埋めないことを見る試験
（利用者の報告「点で描いて線がガタガタ」「ストロークが全然表現できてない」、B-400）。

手本の絵は、同じストロークを描く側の筆（stroke_render.render）で描いた物。窓は同じストロークを道具の操作（pro_layers.stroke_ops）にして
Canvas の道具の経路で引き、そのあと手本と比べて足りない所を描き足す（refine_ops.refine_lines）。前は次の 3 つで、手本と同じ線を
同じ所に引いても「足りない」が残り、描き足しが線の縁に沿って短い切れ端を何百本も重ねた（剣士の絵で線画 154 本に 314 本、清書 86 本に 232 本）。
- 操作の点が、道具の寄せる画素の真ん中（+0.5）の分だけ右下へずれた
- 太さを道具の実物の幅で切り、細いペンが 1.6 → 1 画素、鉛筆が 5 → 1.4 画素に細った
- 覆ったかの物差しが、手本の線の縁（筆の縁の半分ほどの濃さ）にも芯と同じ濃さを求めた
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 見るのは描き足しの本数と描いた線で、速さではない

import math  # noqa: E402

import numpy as np  # noqa: E402

SIZE = (200, 160)


def _strokes():
    """入りと抜きのある曲線（細いペン・G ペン・鉛筆）。斜め・横・縦の向きを混ぜる（ずれは向きで縁の画素の欠け方が変わる）"""
    from atelier.ai import stroke_shapes as ss
    out = []
    arc = [(30 + 140 * u, 60 + 40 * math.sin(math.pi * u)) for u in np.linspace(0, 1, 9)]
    out.append(ss.stroke("pen", (22, 22, 25), 1.8, ss.spline(arc), "輪郭", *SIZE, step=1.0, low=0.5, high=0.95))
    out.append(ss.stroke("pen", (48, 47, 52), 1.5, [(40, 120), (160, 128)], "線で入れる影", *SIZE, step=1.0))
    wave = [(100 + 12 * math.sin(v * 3), 20 + 120 * v) for v in np.linspace(0, 1, 9)]
    out.append(ss.stroke("gpen", (22, 22, 25), 3.0, ss.spline(wave), "輪郭", *SIZE, step=0.5, low=0.2, high=0.95))
    return out


def _play(strokes, tool):
    from atelier.paint import pro_layers as pro
    from atelier.paint import stroke_render
    from atelier.paint.tool_player import ToolJob, ToolPlayer
    from tests.test_pro_draw_with_tools import make_canvas
    sample = stroke_render.render(strokes, SIZE).convert("RGB")
    tag = {"phase": "清書", "layer": "清書", "tool": tool, "strokes": strokes}
    plan = pro.stroke_ops(tag, SIZE, SIZE, tool)
    canvas = make_canvas(*SIZE)
    begun = [0]
    real = canvas.tool_stroke_begin

    def begin(*a, **k):
        begun[0] += 1
        return real(*a, **k)
    canvas.tool_stroke_begin = begin
    p = ToolPlayer(canvas, threaded=False)
    p.paced = False
    p.start(ToolJob(sample, "line", tool, plan=plan, erase=False), canvas.current)
    n = 0
    while p.active() and n < 200000:
        p.step(0.05)
        n += 1
    assert not p.active(), "描き終えていない"
    return plan, begun[0] - len(plan)


class ProLineFollowsPlan(unittest.TestCase):
    def test_ops_keep_the_strokes_place_and_width(self):
        """操作の点は、道具が足す画素の真ん中の分を引いた所（窓の線が手本の線と同じ所に乗る）。太さは描く側の太さ"""
        from atelier.paint import pro_layers as pro
        from atelier.paint.tool_player import PIXEL_CENTER
        strokes = _strokes()
        ops = pro.stroke_ops({"layer": "清書", "strokes": strokes}, SIZE, SIZE, "gpen")
        for st, op in zip(strokes, ops):
            x, y, _p = st["points"][3]
            self.assertAlmostEqual(op.points[3][0] + PIXEL_CENTER, x, places=6)
            self.assertAlmostEqual(op.points[3][1] + PIXEL_CENTER, y, places=6)
            self.assertAlmostEqual(op.size, st["width"], places=6, msg=st["tool"])

    def test_window_draws_the_strokes_without_patching_fragments(self):
        """手本と同じストロークを窓で引いたあと、描き足しの短い切れ端がほとんど出ない（直す前は 3 本の線に十数本）"""
        plan, extra = _play(_strokes(), "gpen")
        print(f"\n描く側の線 {len(plan)} 本、描き足し {extra} 本", file=sys.stderr)
        self.assertLessEqual(extra, 1, f"描き足しが線に沿って切れ端を重ねた（{extra} 本）")


if __name__ == "__main__":
    unittest.main()
