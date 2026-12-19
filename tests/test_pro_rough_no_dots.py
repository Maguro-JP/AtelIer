"""Pro のラフ画の描く様子が、鉛筆で線を 1 本ずつ引く動きで、点を並べて打つ動きにならないことを止める試験
（利用者の報告「Pro / また点で描いてる」「ラフ画の質は良くなったのに動きが違う」、2026-12-15）。

ラフ画は、描く側のストローク（rough_strokes.pencil_plan）を初めの回にそのまま引き、そのあと手本と比べて足りない所を短い印で
描き足す回（refine_lines）が続く。描き足しの印は筆の太さほどの点のような物が多い。0.1.355 で窓の速め方（ToolPlayer.pace）を
人の手の tool_motion.PRO_SPEED 倍に固定したら、上げて移る・間を置く時間が縮まなくなり、描き足しの点が 1 コマに 1 つずつ並んで
工程の 8 割を占めた（192 画素の高さで、線を引く回が 1,158 コマ、点を打つ回が 5,478 コマ）。
紙に付けて線を引く速さの上限（PRO_SPEED 倍、tests/test_tool_paper_speed_cap.py）は保ったまま、線の工程では移る・間・点の
時間を工程の目安に収まるよう縮める（0.1.349 の形）。ここでは窓と同じ速め方（paced）で、描き足しの回のコマが線を引く回の
コマの 3 倍を超えないこと（直す前は 4.7 倍、直した後は 2.4 倍。3 倍は私の推測）と、描き上がりの画素が速め方で変わらないことを見る。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

DT = 0.016
H = 192


def rough_job():
    from atelier.ai import rough_strokes
    from atelier.paint import pro_layers as pro
    from atelier.paint import stroke_render
    from atelier.paint.tool_ops import PENCIL_COLOR
    from atelier.paint.tool_player import ToolJob
    src = Image.open(Path(__file__).resolve().parent / "fixtures" / "swordswoman-front.png").convert("RGB")
    src = src.resize((H * 2 // 3, H))
    strokes, _info = rough_strokes.pencil_plan(src, tidy=False)   # Pro のラフ画と同じ引数（phases.py の rough_kw）
    sample = stroke_render.render(strokes, src.size).convert("RGB")
    tag = {"phase": "ラフ画", "layer": "ラフ画", "tool": "pencil", "strokes": strokes}
    plan = pro.stroke_ops(tag, src.size, src.size, "pencil", color=PENCIL_COLOR)
    return src.size, ToolJob(sample, "line", "pencil", color=PENCIL_COLOR, erase=False, plan=plan), len(plan)


def play(paced: bool):
    """窓の順番待ちと同じ形で 1 工程を描き終えるまで進める。返りは (初めの回のコマ, 描き足しの回のコマ, 描き足しの印の数, 描いた画素)"""
    from tests.test_pro_draw_with_tools import make_canvas
    from atelier.app.window.image_convert import qimage_to_pil_rgba
    from atelier.paint import tool_player as tp
    size, job, n_plan = rough_job()
    canvas = make_canvas(*size)
    p = tp.ToolPlayer(canvas, threaded=False)
    p.paced = paced
    p.start(job, canvas.current)
    frames = {"plan": 0, "refine": 0}
    begun = [0]
    real = canvas.tool_stroke_begin

    def begin(*a, **k):
        begun[0] += 1
        return real(*a, **k)
    canvas.tool_stroke_begin = begin
    n = 0
    while p.active() and n < 400000:
        p.step(DT)
        n += 1
        if p.round == 0 and begun[0] <= n_plan:
            frames["plan"] += 1
        else:
            frames["refine"] += 1
    assert not p.active(), "描き終えていない"
    img = np.asarray(qimage_to_pil_rgba(canvas.layers[canvas.current].image))[..., 3].copy()
    return frames["plan"], frames["refine"], begun[0] - n_plan, img


class ProRoughDoesNotDot(unittest.TestCase):
    def test_refine_dots_do_not_take_over_the_rough(self):
        plan, refine, marks, _img = play(paced=True)
        print(f"\nラフ画: 線を引く回 {plan} コマ、描き足しの回 {refine} コマ（印 {marks} 本）、倍 {refine / max(1, plan):.2f}",
              file=sys.stderr)
        self.assertGreater(marks, 0, "描き足しの回が無い（点を打つ回を試せていない）")
        self.assertLessEqual(refine, 3 * plan,
                             f"描き足しの点が工程を占めた（線を引く回 {plan} コマ、点を打つ回 {refine} コマ）")

    def test_pace_does_not_change_the_finished_rough(self):
        # 速め方は時間だけを変え、描き上がりの線（画素）は変えない。描き足しの線は描いた線に 1 画素重ねて引く（refine_ops.JOIN_PX、#420）ので、
        # コマの区切りで筆の点の並びがずれ、重なった所の濃さが丸めで 2 まで違う（剣士の絵で 1 画素、251 と 249）。それより大きい差は許さない
        *_a, fast = play(paced=True)
        *_b, slow = play(paced=False)
        self.assertLessEqual(int(np.abs(fast.astype(int) - slow.astype(int)).max()), 2)


if __name__ == "__main__":
    unittest.main()
