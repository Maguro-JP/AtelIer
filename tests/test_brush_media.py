"""ブラシごとの画材の性質（atelier/paint/brush.py の PRESETS、docs/knowledge/tech/brush-media.md）を、実際に線を描いて確かめる。

- 水彩の筆: 1 本では透け（濃さに上限）、別の線を重ねた所が濃く、下の色が透けて掛け算で暗くなる。縁に色が溜まる。
  長く引くと水が減って薄くなる
- マーカー: 1 本の中は均一（自分の線と交わっても濃くならない）で、別の線が重なった所だけ濃い
- 鉛筆: 紙の目の白が線の中に残る
- 色鉛筆: 重ねた色は塗りつぶさず、下の色と混ざる
- Gペン: 筆圧が一定でも描き始めが細い（入り）。細いペン: 細い線の芯がペンより濃い。筆: 下の色を取り込む
- 各ブラシの線が画素の統計で互いに見分けられる
- 穂先の画像のあるブラシ（ペンキ・スプレー・ドライブラシ）が、キャンバスでも穂先で描く
- 馴染ませ: なぞると境目の色の差が小さくなる（人の入力・draw_stroke・AI の道具の経路のどれでも）。色は置かない。元に戻せる
"""
import math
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

BLUE, YELLOW = "#2a5bd0", "#f0c020"


def hline(y, x0=40, x1=360, step=4):
    return [(float(x), float(y)) for x in range(x0, x1, step)]


def vline(x, y0=20, y1=280, step=4):
    return [(float(x), float(y)) for y in range(y0, y1, step)]


def layer(c):
    return c.layers[1].image


class BrushMedia(unittest.TestCase):
    def test_watercolor_glazes_and_caps_one_stroke(self):
        c = canvas(400, 300)
        c.draw_stroke(hline(150), BLUE, 30, "水彩の筆")
        one = alpha_of(layer(c))
        self.assertLess(one.max(), 0.95, "1 本の水彩の線は透ける（濃さに上限がある）")
        c.draw_stroke(vline(200), BLUE, 30, "水彩の筆")
        two = alpha_of(layer(c))
        self.assertGreater(two[150, 200], one[150, 200] + 0.15, "別の線を重ねた所は 1 本より濃い")

    def test_watercolor_lets_the_color_below_show(self):
        c = canvas(400, 300)
        c.draw_stroke(hline(100), YELLOW, 30, "水彩の筆")
        c.draw_stroke(vline(200), BLUE, 30, "水彩の筆")
        rgb = rgb_of(c.flatten())
        lum = rgb @ np.array([0.299, 0.587, 0.114])
        over, blue_only, yellow_only = rgb[100, 200], rgb[200, 200], rgb[100, 100]
        self.assertLess(lum[100, 200], min(lum[200, 200], lum[100, 100]) - 10, "重ねた所は掛け算で両方より暗い")
        # 下の黄が透ける: 青だけの所より青の成分が大きく減る（黄は青の光を吸う）
        self.assertLess(over[2], blue_only[2] - 40, (over, blue_only, yellow_only))

    def test_watercolor_pools_at_the_edge(self):
        c = canvas(400, 300)
        c.draw_stroke(hline(150, 60, 340), BLUE, 60, "水彩の筆")
        col = alpha_of(layer(c))[:, 200]
        inside = np.nonzero(col > 0.05)[0]
        center = col[150]
        rim = max(col[inside[0]:inside[0] + 10].max(), col[inside[-1] - 9:inside[-1] + 1].max())
        self.assertGreater(rim, center + 0.08, f"縁 {rim:.2f} が中 {center:.2f} より濃い")

    def test_watercolor_runs_dry_along_a_long_stroke(self):
        c = canvas(1600, 200)
        c.draw_stroke(hline(100, 20, 1580), BLUE, 20, "水彩の筆")
        band = alpha_of(layer(c))[90:111]
        start, end = band[:, 60:200].mean(), band[:, 1400:1540].mean()
        self.assertLess(end, start * 0.75, f"描き始め {start:.3f}、終わり {end:.3f}")

    def test_marker_is_even_inside_and_darker_where_strokes_cross(self):
        c = canvas(400, 300)
        # 1 本で自分と交わる線（行って戻る）
        loop = hline(80, 40, 300) + [(300.0, 80 + k) for k in range(4, 40, 4)] + list(reversed(hline(120, 40, 300)))[:-1] + \
            [(150.0, 120 - k) for k in range(4, 80, 4)]
        c.draw_stroke(loop, BLUE, 20, "マーカー")
        a = alpha_of(layer(c))
        self.assertLess(abs(a[80, 150] - a[80, 250]), 0.02, "1 本の中で自分と交わっても濃くならない")
        body = a[76:85, 60:290]
        self.assertLess(body.std(), 0.03, "1 本の中が均一")
        c.draw_stroke(vline(250, 20, 200), BLUE, 20, "マーカー")
        b = alpha_of(layer(c))
        self.assertGreater(b[80, 250], a[80, 250] + 0.15, "別の線が重なった所だけ濃い")

    def test_pencil_keeps_paper_white_inside_the_line(self):
        light = {}
        for name in ("鉛筆", "ペン"):
            c = canvas(400, 300)
            c.draw_stroke(hline(150), "#000000", 24, name)
            a = alpha_of(layer(c))[144:157, 60:340]
            light[name] = float((a < a.max() * 0.8).mean())
        self.assertGreater(light["鉛筆"], 0.1, f"鉛筆の線の中に紙の目の白い所が残る {light}")
        self.assertLess(light["ペン"], 0.01, f"比べ: ペンの線の中は塗りつぶされる {light}")

    def test_colored_pencil_mixes_instead_of_covering(self):
        c = canvas(400, 300)
        c.draw_stroke(hline(100), YELLOW, 30, "色鉛筆")
        c.draw_stroke(vline(200), BLUE, 30, "色鉛筆")
        rgb = rgb_of(c.flatten())
        over = rgb[92:109, 192:209].reshape(-1, 3).mean(axis=0)
        blue_only = rgb[192:209, 192:209].reshape(-1, 3).mean(axis=0)
        self.assertLess(over[2], blue_only[2] - 40, "下の黄と混ざって、青だけとは違う色になる（塗りつぶさない）")
        c2 = canvas(400, 300)   # 比べ: ペンキは覆う
        c2.draw_stroke(hline(100), YELLOW, 30, "ペンキ")
        c2.draw_stroke(vline(200), BLUE, 30, "ペンキ")
        rgb2 = rgb_of(c2.flatten())
        self.assertLess(np.abs(rgb2[100, 200] - rgb2[200, 200]).max(), 4, "ペンキは下の色を覆い隠す")

    def test_gpen_starts_thin_even_at_constant_pressure(self):
        c = canvas(400, 300)
        c.draw_stroke(hline(150, 40, 360, 2), "#000000", 20, "Gペン")
        a = alpha_of(layer(c))
        width = (a > 0.5).sum(axis=0)
        self.assertLess(width[44], width[200] * 0.6, f"入り {width[44]}、真ん中 {width[200]}")
        c2 = canvas(400, 300)
        c2.draw_stroke(hline(150, 40, 360, 2), "#000000", 20, "ペン")
        w2 = (alpha_of(layer(c2)) > 0.5).sum(axis=0)
        self.assertLessEqual(abs(int(w2[60]) - int(w2[200])), 1, "ペンは均一")

    def test_fine_pen_keeps_thin_line_dark(self):
        cores = {}
        for name in ("細いペン", "ペン"):
            c = canvas(400, 300)
            c.draw_stroke(hline(150.3, 40, 360, 2), "#000000", 1, name)
            cores[name] = float(alpha_of(layer(c))[140:160, 60:340].max(axis=0).mean())
        self.assertGreater(cores["細いペン"], cores["ペン"] + 0.1, cores)

    def test_brush_picks_up_the_color_below(self):
        def tail(name):
            c = canvas(400, 300)
            c.draw_stroke(hline(150, 20, 380), YELLOW, 40, "ペンキ")
            c.draw_stroke(hline(150, 40, 360), BLUE, 20, name)
            return rgb_of(c.flatten())[146:155, 300:340].reshape(-1, 3).mean(axis=0)
        mixed, plain = tail("筆"), tail("ペン")
        self.assertGreater(mixed[0] + mixed[1], plain[0] + plain[1] + 40, f"筆 {mixed}、ペン {plain}")

    def test_every_brush_line_is_distinguishable(self):
        feats = {}
        # 色を置かない道具（消しゴム・馴染ませ・練り消し）は線を描かないので比べない
        for name in [b.name for b in br.PRESETS if b.name != "消しゴム" and b.mix <= 0 and b.blend != "erase"]:
            c = canvas(700, 200)
            pts = [(30.0 + k, 100 + 40 * math.sin(k / 50)) for k in range(0, 640, 3)]
            prs = [0.2 + 0.8 * math.sin(math.pi * j / (len(pts) - 1)) for j in range(len(pts))]
            c.draw_stroke(pts, "#000000", 24, name, prs)
            a = alpha_of(layer(c))
            on = a[a > 0.02]
            width = (a > 0.3).sum(axis=0)[40:650]
            feats[name] = np.array([on.mean(), on.std(), float((a > 0.02).mean()) * 10, float((a > 0.9).mean()) * 10,
                                    width.std() / max(1.0, width.mean()), float((on < 0.3).mean())])
        names = list(feats)
        for i, n in enumerate(names):
            for m in names[i + 1:]:
                d = float(np.abs(feats[n] - feats[m]).max())
                self.assertGreater(d, 0.02, f"{n} と {m} の線が見分けにくい（差 {d:.3f}）")

    def test_canvas_brushes_keep_their_tip_images(self):
        c = canvas(100, 100)
        for name in ("ペンキ", "スプレー", "ドライブラシ"):
            self.assertIsNotNone(c.brushes[name].tip, name)

    def test_every_brush_has_a_short_role_for_the_tooltip(self):
        for b in br.PRESETS:
            self.assertTrue(b.role, b.name)
            self.assertLessEqual(len(b.role.splitlines()), 2, b.name)

    def test_eraser_is_unchanged(self):
        e = next(b for b in br.PRESETS if b.name == "消しゴム")
        self.assertEqual((e.hardness, e.flow, e.spacing, e.size_pressure, e.min_size, e.blend, e.wash),
                         (0.85, 1.0, 0.08, False, 1.0, "normal", False))


def two_colors():
    """上が赤、下が青で、y = 100 に境目のある絵"""
    c = canvas(300, 200)
    c.draw_stroke([(float(x), 60.0) for x in range(10, 290, 4)], "#d03030", 80, "ペンキ")
    c.draw_stroke([(float(x), 140.0) for x in range(10, 290, 4)], "#3050d0", 80, "ペンキ")
    return c


def boundary_jump(c):
    """境目のまわり（y 80〜120、x 110〜190）で、列ごとに縦の隣り合う画素の色の差（RGB の差の和）の一番大きい所の平均"""
    g = rgb_of(c.flatten())[80:121, 110:190]
    return float(np.abs(np.diff(g, axis=0)).sum(axis=2).max(axis=0).mean())


ZIGZAG = [(100.0 + 4 * i, 100.0 + (8 if i % 2 else -8)) for i in range(26)]


class Blend(unittest.TestCase):
    def test_person_stroke_softens_the_boundary_and_can_be_undone(self):
        from PySide6.QtCore import QPointF
        c = two_colors()
        before = boundary_jump(c)
        c.set_brush("馴染ませ")
        c.size = 40
        c._press(QPointF(*ZIGZAG[0]), 1.0)
        for q in ZIGZAG[1:]:
            c._brush_move(QPointF(*q))
        c._end_brush(QPointF(*ZIGZAG[-1]))
        c.last = None
        after = boundary_jump(c)
        self.assertLess(after, before * 0.3, f"境目の色の差 {before:.0f} → {after:.0f}")
        c.undo()
        self.assertEqual(boundary_jump(c), before, "元に戻すで戻る")

    def test_ai_tool_path_softens_the_boundary(self):
        from atelier.paint.tool_ops import Op
        op = Op("blend", (0, 0, 0), 40, ZIGZAG, [1.0] * len(ZIGZAG), kind="fill")
        self.assertEqual(op.brush, "馴染ませ")
        c = two_colors()
        before = boundary_jump(c)
        c.tool_work_begin(1)
        x, y, pr = op.at(0.0)
        c.tool_stroke_begin(x, y, op.brush, op.color, op.size, pr)   # tool_player と同じ呼び方
        for s in op.arc[1:]:
            c.tool_stroke_to(*op.at(float(s)))
        c.tool_stroke_end()
        c.tool_work_end()
        self.assertLess(boundary_jump(c), before * 0.3)

    def test_blend_lays_no_color_of_its_own(self):
        c = canvas(300, 200)
        c.draw_stroke([(float(x), 100.0) for x in range(10, 290, 4)], "#30a050", 200, "ペンキ")   # y 44〜156 を一様な緑に
        before = rgb_of(c.flatten())[70:131, 80:220].copy()
        c.draw_stroke(ZIGZAG, "#ff00ff", 40, "馴染ませ")   # 色を渡しても置かない
        after = rgb_of(c.flatten())[70:131, 80:220]
        self.assertLess(float(np.abs(after - before).max()), 3.0, "一様な所をなぞっても色は変わらない")


if __name__ == "__main__":
    unittest.main()
