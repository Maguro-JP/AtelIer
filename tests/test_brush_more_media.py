"""足した画材（atelier/paint/brush.py の PRESETS の後ろの 5 つ、docs/knowledge/tech/2026-12-15-more-media.md）が、
今の画材と違う重ね方をすることを、実際に線を描いて確かめる。

- 鉛筆（H）: 同じ所を何度なぞっても濃さが上限で止まる（鉛筆は重ねるほど濃くなる）
- 木炭: 上をなぞると、前に描いた粉が筆の進む向きへ引きずられる（鉛筆は引きずらない）
- パステル: 暗い色の上に明るい色が乗り（色鉛筆の掛け算は暗くなる）、紙の凹に下の色が残る（ペンキは均一に覆う）
- 筆ペン: 描き始めは濃く、長く引くと濃さを保ったまま途切れてかすれる（G ペンはかすれず、水彩は全体が薄まる）
- 練り消し: 1 回では半分ほどしか消えず、重ねるほど白くなる（消しゴムは 1 回で消える）
- 頼みの語と AI の工程の道具の名前から、足した画材を選べる。模型に渡す画材の読み（request_medium）は変えない
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from atelier.bench.paint_quality_bench import alpha_of, canvas, rgb_of  # noqa: E402
from atelier.paint import brush as br  # noqa: E402

LUM = np.array([0.299, 0.587, 0.114])
ADDED = ("鉛筆（H）", "木炭", "パステル", "筆ペン", "練り消し")


def hline(y, x0=40, x1=360, step=4):
    return [(float(x), float(y)) for x in range(x0, x1, step)]


def vline(x, y0=20, y1=280, step=4):
    return [(float(x), float(y)) for y in range(y0, y1, step)]


def layer(c):
    return c.layers[1].image


def repeated(name, times=3):
    c = canvas(400, 300)
    out = []
    for _ in range(times):
        c.draw_stroke(hline(150), "#202020", 24, name)
        out.append(float(alpha_of(layer(c))[144:157, 100:300].mean()))
    return out


def light_over_dark(name):
    c = canvas(400, 300)
    c.draw_stroke(hline(150, 20, 380), "#203060", 60, "ペンキ")
    c.draw_stroke(hline(150), "#f0e060", 30, name)
    lum = rgb_of(c.flatten())[142:159, 100:300] @ LUM
    return float(lum.mean()), float(lum.std())


def long_line(name):
    c = canvas(1400, 200)
    c.draw_stroke([(float(x), 100.0) for x in range(20, 1380, 4)], "#000000", 24, name)
    a = alpha_of(layer(c))
    return a[94:107, 100:300], a[94:107, 1100:1300]


class AddedMedia(unittest.TestCase):
    def test_hard_pencil_stops_getting_darker(self):
        hard, soft = repeated("鉛筆（H）"), repeated("鉛筆")
        self.assertLessEqual(max(hard), 0.43, f"鉛筆（H） {hard}")
        self.assertLess(hard[2] - hard[1], 0.02, f"3 回目でも濃くなっている {hard}")
        self.assertGreater(soft[2], 0.9, f"鉛筆は重ねるほど濃くなる {soft}")

    def test_charcoal_drags_earlier_powder(self):
        def drag(name):
            c = canvas(400, 300)
            c.draw_stroke(vline(150), "#101010", 20, name)
            c.draw_stroke(hline(150, 100, 320), "#d8d8d8", 30, name)
            lum = rgb_of(c.flatten())[140:161] @ LUM
            return float(lum[:, 260:300].mean() - lum[:, 162:182].mean())
        charcoal, pencil = drag("木炭"), drag("鉛筆")
        self.assertGreater(charcoal, pencil + 4, f"木炭 {charcoal:.1f}、鉛筆 {pencil:.1f}（線の右が暗くなった分）")

    def test_pastel_lightens_and_leaves_the_color_below_in_the_tooth(self):
        pastel, cpencil, paint = light_over_dark("パステル"), light_over_dark("色鉛筆"), light_over_dark("ペンキ")
        self.assertGreater(pastel[0], cpencil[0] + 60, f"パステル {pastel}、色鉛筆 {cpencil}（暗い上に明るい色が乗る）")
        self.assertGreater(pastel[1], paint[1] + 10, f"パステル {pastel}、ペンキ {paint}（紙の凹に下の色が残る）")

    def test_brush_pen_runs_dry_but_stays_black(self):
        head, tail = long_line("筆ペン")
        _gh, gtail = long_line("Gペン")
        _wh, wtail = long_line("水彩の筆")
        self.assertGreater(float(head.mean()), 0.9, "描き始めは墨が濃い")
        self.assertGreater(float((tail < 0.5).mean()), 0.1, "長く引くと途切れてかすれる")
        self.assertGreater(float((tail > 0.85).mean()), 0.03, "かすれても残る所は黒い")
        self.assertEqual(float((gtail < 0.5).mean()), 0.0, "G ペンはかすれない")
        self.assertEqual(float((wtail > 0.85).mean()), 0.0, "水彩は薄まる（黒く残る所が無い）")

    def test_brush_pen_starts_thin(self):
        c = canvas(400, 200)
        c.draw_stroke(hline(100, 40, 360), "#000000", 30, "筆ペン")
        width = (alpha_of(layer(c)) > 0.5).sum(axis=0)
        self.assertLess(width[44:50].mean(), width[200:260].mean() * 0.6, "入りは細い")

    def test_kneaded_eraser_lifts_half_per_pass(self):
        c = canvas(400, 300)
        c.draw_stroke(hline(150, 20, 380), "#000000", 60, "ペンキ")
        got = []
        for _ in range(2):
            c.draw_stroke(hline(150, 100, 300), "#000000", 30, "練り消し")
            got.append(float(alpha_of(layer(c))[146:155, 150:250].mean()))
        self.assertTrue(0.4 < got[0] < 0.6, f"1 回目 {got}")
        self.assertTrue(0.18 < got[1] < 0.32, f"2 回目 {got}")
        self.assertGreater(float(alpha_of(layer(c))[146:155, 330:370].mean()), 0.99, "なぞっていない所は消えない")

    def test_kneaded_eraser_can_be_undone(self):
        c = canvas(300, 200)
        c.draw_stroke(hline(100, 20, 280), "#000000", 40, "ペンキ")
        before = alpha_of(layer(c)).copy()
        c.draw_stroke(hline(100, 60, 240), "#000000", 30, "練り消し")
        self.assertLess(float(alpha_of(layer(c))[96:104, 100:200].mean()), 0.6)
        c.undo()
        self.assertTrue(np.array_equal(alpha_of(layer(c)), before))

    def test_ai_tool_path_draws_with_every_added_medium(self):
        # AI の道具の作業（tool_stroke_*）でも、名前で選んで描ける
        for name in ADDED:
            c = canvas(300, 200)
            c.draw_stroke(hline(100, 20, 280), "#000000", 40, "ペンキ")
            before = float(alpha_of(layer(c)).sum())
            c.current = 1
            c.tool_work_begin(layer=1)
            c.tool_stroke_begin(60, 100, name, (30, 30, 30), 20)
            for x in range(64, 240, 4):
                c.tool_stroke_to(x, 100 + (x % 16) - 8)
            c.tool_stroke_end()
            c.tool_work_end()
            after = float(alpha_of(layer(c)).sum())
            if name == "練り消し":
                self.assertLess(after, before * 0.95, name)
            else:
                rgb = rgb_of(c.flatten())
                self.assertGreater(float(np.abs(rgb[80:120, 70:230].astype(float) - 255).sum()), 0, name)


class AddedMediaNames(unittest.TestCase):
    def test_tool_names_reach_the_brush_panel_names(self):
        from atelier.paint import brush_reveal, stroke_render, tool_motion, tool_ops
        names = {b.name for b in br.PRESETS}
        for key in ("hard_pencil", "charcoal", "pastel", "brush_pen", "kneaded_eraser"):
            self.assertIn(tool_ops.BRUSH_OF[key], names, key)
            self.assertIn(key, tool_motion.TOOLS, key)
        for key in ("hard_pencil", "charcoal", "pastel", "brush_pen"):
            self.assertEqual(stroke_render.brush_for(key).name, tool_ops.BRUSH_OF[key], key)
            self.assertIn(brush_reveal.TOOL_STYLES[key].base, names, key)

    def test_request_words_pick_the_added_media(self):
        from atelier.ai import phases
        self.assertEqual(phases.request_tool_medium("木炭で描いた猫"), "charcoal")
        self.assertEqual(phases.request_tool_medium("1girl, charcoal drawing"), "charcoal")
        self.assertEqual(phases.request_tool_medium("パステルで描いた花"), "pastel")
        self.assertEqual(phases.request_tool_medium("筆ペンで描いた線画"), "brush_pen")
        self.assertEqual(phases.request_tool_medium("硬い鉛筆の下描き"), "hard_pencil")
        self.assertIsNone(phases.request_tool_medium("パステルカラーの服の女の子"))
        self.assertIsNone(phases.request_tool_medium("腕に入れ墨で模様のある男"))
        self.assertEqual(phases.request_tool_medium("水彩の風景"), "watercolor")   # 前からの画材は request_medium のまま
        self.assertEqual(phases.tool_of("線画", "charcoal"), "charcoal")
        self.assertEqual(phases.tool_of("影", "charcoal"), "brush")   # 色の工程は筆のまま

    def test_model_words_are_unchanged_for_the_added_media(self):
        # 足した画材は窓の筆だけを替える。模型に渡る画材の読みは前の版と同じ
        from atelier.ai import phases
        self.assertEqual(phases.request_medium("筆ペンで描いた線画"), "pen")
        self.assertEqual(phases.request_medium("硬い鉛筆の下描き"), "pencil")
        self.assertIsNone(phases.request_medium("木炭で描いた猫"))
        self.assertIsNone(phases.request_medium("パステルで描いた花"))

    def test_the_step_media_table_is_unchanged(self):
        from atelier.ai import phases
        self.assertEqual({k: phases.tool_of(k) for k in ("ラフ画", "アタリ", "線画", "清書", "影")},
                         {"ラフ画": "pencil", "アタリ": "color_pencil", "線画": "pen", "清書": "gpen", "影": "brush"})


if __name__ == "__main__":
    unittest.main()
