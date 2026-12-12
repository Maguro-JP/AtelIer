"""筆と消しゴムの動きの試験（描く・色塗り・加工・修正・消すの全部の見せ方）。

決まり: 筆も消しゴムも 1 つだけで同時に描かない・消さない。動きは絵の面と線に沿わせる。大きい面から先に描く。
消すときは大きい消しゴムで塊ごとに近い順にこすり、上から 1 行ずつ走る動き（走査）にしない。
前の作りは、色塗りと加工で 160 か所以上が同じコマに現れ、消す所も 20 か所以上が同時に消えていた。
比べの数字（PREV_*）は前の作り（0.1.42）を同じ場面で測った値。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter  # noqa: E402

TICK = 0.033   # 再生の 1 コマ（Player.TICK_MS）
# 前の作り（0.1.42）の、刻みごとの筆先の道のり（元の画素）と筆先の半径の最大
PREV_PATH = {"描く": 8404, "色塗り": 25949, "加工": 33778, "修正": 1849, "消す": 9434, "薄く消す": 6344}
PREV_ERASER_R = 5.3


def scenes():
    W = 512
    line = Image.new("RGB", (W, W), "white")
    d = ImageDraw.Draw(line)
    d.ellipse((120, 60, 390, 330), outline="black", width=5)
    d.rectangle((150, 330, 360, 500), outline="black", width=5)
    for x in (200, 300):
        d.ellipse((x - 18, 170, x + 18, 206), outline="black", width=3)
    d.arc((210, 230, 300, 290), 0, 180, fill="black", width=3)
    d.line((60, 480, 470, 480), fill="black", width=2)
    col = line.copy()
    d = ImageDraw.Draw(col)
    ImageDraw.floodfill(col, (255, 120), (240, 205, 180))
    ImageDraw.floodfill(col, (255, 420), (60, 90, 170))
    ImageDraw.floodfill(col, (20, 20), (200, 225, 245))
    d.ellipse((182, 170, 218, 206), fill=(90, 50, 30), outline="black", width=3)
    d.ellipse((282, 170, 318, 206), fill=(90, 50, 30), outline="black", width=3)
    proc = ImageEnhance.Color(col.filter(ImageFilter.GaussianBlur(3))).enhance(1.6)   # 加工（ぼかしと色の調整）
    proc = Image.blend(proc, Image.new("RGB", (W, W), (255, 200, 150)), 0.15)
    fix = col.copy()   # 修正（囲んだ目の所だけを消して描き直す）
    d = ImageDraw.Draw(fix)
    d.rectangle((180, 160, 330, 215), fill=(240, 205, 180))
    d.arc((185, 175, 225, 200), 200, 340, fill="black", width=3)
    d.arc((285, 175, 325, 200), 200, 340, fill="black", width=3)
    erase_b = col.copy()
    d = ImageDraw.Draw(erase_b)
    for i in range(6):
        d.line((40 + i * 70, 40, 90 + i * 70, 470), fill="black", width=9)
    faint = line.copy()   # 薄い線（明るい灰色）を消す
    d = ImageDraw.Draw(faint)
    for i in range(5):
        d.rectangle((60 + i * 85, 60, 110 + i * 85, 300), fill=(225, 225, 225))
    return {"描く": (None, line), "色塗り": (line, col), "加工": (col, proc), "修正": (col, fix),
            "消す": (erase_b, col), "薄く消す": (faint, line)}


def brushes(p, new, ta, tb):
    """その刻みで新しく出た画素のうち、筆先の通り道（刻みの中の 6 点）から筆の半径より遠い物の塊の数 + 1"""
    from scipy import ndimage
    pts = []
    for f in np.linspace(0, 1, 6):
        tp = p.tip(min(ta + (tb - ta) * f, 0.99999))
        if tp:
            pts.append((tp[0] * p.scale, tp[1] * p.scale, tp[2] * p.scale))
    if not pts:
        return 1
    ys, xs = np.nonzero(new)
    d = np.min([np.hypot(xs - x, ys - y) - r for x, y, r in pts], axis=0)
    far = np.zeros_like(new)
    far[ys[d > 6], xs[d > 6]] = True
    return 1 + (ndimage.label(ndimage.binary_dilation(far, iterations=2))[1] if far.any() else 0)


def run(before, after):
    from atelier.paint import brush_reveal as br
    p = br.Plan(before, after)
    n = max(2, int(p.seconds / TICK))
    prev = p.t <= 0
    most, rows, ticks = 0, 0, 0
    last_row = None
    for i in range(1, n + 1):
        t = i / n
        cur = p.t <= t
        new = cur & ~prev
        prev = cur
        if new.any():
            ticks += 1
            most = max(most, brushes(p, new, (i - 1) / n, t))
            ys, xs = np.nonzero(new)
            # 1 行だけが横に出たコマ（走査の印）。線をなぞる筆は横の線で当たり前に 1 行になるので、面と消しゴムだけを見る
            # 細く横に長い面（線の縁など）を長さの向きに塗るのは形に沿った動きなので、1 行の帯が
            # 前のコマのすぐ下（1〜2 行下）へ進んだときだけを走査と数える
            if (p.tip_kind(t - 0.5 / n) != "line" and ys.max() - ys.min() <= 1 and xs.max() - xs.min() >= 8):
                if last_row is not None and 1 <= ys.min() - last_row <= 2:
                    rows += 1
                last_row = int(ys.min())
            else:
                last_row = None
    tips = [p.tip(i / n) for i in range(n)]
    a = np.array([(q[0], q[1]) for q in tips if q])
    path = float(np.hypot(*np.diff(a, axis=0).T).sum()) if len(a) > 1 else 0.0
    er = [p.tip(i / n)[2] for i in range(n) if p.tip(i / n) and p.tip_kind(i / n) == "erase"]
    return p, most, rows / max(1, ticks), path, er


class BrushMotionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = {k: run(*v) for k, v in scenes().items()}

    def test_one_brush_at_a_time(self):
        for k, (p, most, *_r) in self.res.items():
            self.assertLessEqual(most, 1, f"{k}: 同じコマに {most} か所が同時に現れた")

    def test_strokes_do_not_overlap_in_time(self):
        for k, (p, *_r) in self.res.items():
            for (a0, a1, _), (b0, b1, _) in zip(p.strokes, p.strokes[1:]):
                self.assertLessEqual(a1, b0 + 1e-9, f"{k}: ストロークが時刻で重なっている")

    def test_not_a_row_scan(self):
        for k, (p, most, rows, *_r) in self.res.items():
            self.assertLess(rows, 0.05, f"{k}: 1 行ずつ走るコマが {rows:.0%}")

    def test_eraser_is_big_and_single(self):
        for k in ("消す", "薄く消す", "修正"):
            er = self.res[k][4]
            self.assertTrue(er, f"{k}: 消しゴムが動いていない")
            self.assertGreater(min(er), PREV_ERASER_R * 3, f"{k}: 消しゴムが小さい")

    def test_path_is_shorter_than_before(self):
        for k, (p, most, rows, path, er) in self.res.items():
            self.assertLess(path, PREV_PATH[k], f"{k}: 筆先の道のり {path:.0f} が前の {PREV_PATH[k]} 以上")

    def test_length_comes_from_strokes_not_a_cap(self):
        """長さは手数で決まる。上限で縮めない（縮めると描き進んでいる途中で筆が急に速くなった）"""
        from atelier.paint import brush_reveal as br
        for k, (p, *_r) in self.res.items():
            self.assertAlmostEqual(p.seconds, max(br.SECONDS, p.natural), places=6, msg=k)
        self.assertFalse(hasattr(br, "SECONDS_MAX"))

    def test_big_faces_before_details(self):
        p = self.res["色塗り"][0]
        # 人の描き方の順: 消す → 形（長い線）→ 大きな面 → 細部の線 → 細かい所
        names = [n for n in ("erase", "outline", "fill", "line", "detail") if n in p.stage]
        for x, y in zip(names, names[1:]):
            self.assertLessEqual(p.stage[x][1], p.stage[y][0] + 1e-9, (x, y))

    def test_fill_strokes_follow_the_face(self):
        """面の往復は塊の長い向きに沿う。縦に長い面は縦に往復する（横に走らない）"""
        from atelier.paint import brush_reveal as br
        after = Image.new("RGB", (300, 300), "white")
        ImageDraw.Draw(after).rectangle((130, 20, 170, 280), fill=(200, 60, 60))
        p = br.Plan(None, after)
        f0, f1 = p.stage["fill"]
        pts = [p.tip(f0 + (f1 - f0) * i / 40) for i in range(1, 40)]
        a = np.array([(q[0], q[1]) for q in pts if q])
        self.assertGreater(np.abs(np.diff(a[:, 1])).sum(), 3 * np.abs(np.diff(a[:, 0])).sum())


    def test_direct_color_plan_takes_pigment_from_each_connected_patch(self):
        from atelier.paint import brush_reveal as br

        after = Image.new("RGB", (340, 280), "white")
        red, blue = (197, 39, 49), (41, 105, 220)
        draw = ImageDraw.Draw(after)
        draw.polygon([(20, 20), (185, 20), (185, 60), (65, 60),
                      (65, 201), (20, 201)], fill=red)
        draw.rectangle((210, 30, 315, 202), fill=blue)
        draw.rectangle((115, 235, 130, 252), fill=red)
        plan = br.Plan(None, after, group_colors=True)
        colors = [color for color in plan.pigments.values() if max(color) - min(color) > 30]
        self.assertEqual(set(colors), {red, blue})
        self.assertGreater(colors.count(red), 1)
        switches = sum(a != b for a, b in zip(colors, colors[1:]))
        self.assertLessEqual(switches, 2)


def outside_band(p, n_sub=12):
    """全部のコマで、出た画素のうち、そのコマの間の筆先の通り道（筆の丸の帯）の外にある画素の数を数える。
    筆先が通る前の所が 1 画素でも出たら、点や升を順に埋めるプリンターの動きになる"""
    n = max(2, int(p.seconds / TICK))
    prev = p.t <= 0
    bad = total = 0
    hh, ww = p.t.shape
    yy, xx = np.mgrid[0:hh, 0:ww]
    for i in range(1, n + 1):
        t = i / n
        cur = p.t <= t
        new = cur & ~prev
        prev = cur
        if not new.any():
            continue
        ys, xs = np.nonzero(new)
        best = np.full(len(ys), np.inf)
        # そのコマの間の筆先: 等間隔の点と、コマの間にある筆先の点の全部（短いストロークも取りこぼさない）
        times = [(i - 1) / n + f / n for f in np.linspace(0, 1, n_sub)]
        times += [tt for tt in p._ttimes if (i - 1) / n <= tt <= t]
        for tq in times:
            tp = p.tip(min(tq, 0.99999))
            if tp:
                d = np.hypot(xs - tp[0] * p.scale, ys - tp[1] * p.scale) - tp[2] * p.scale
                best = np.minimum(best, d)
        bad += int((best > 1.5).sum())
        total += len(ys)
    return bad, total


class BandTest(unittest.TestCase):
    """コマの差分で、出た画素が筆先のまわりの帯の中だけにあること（全部の場面・全部のコマ）"""

    def test_nothing_appears_outside_the_brush(self):
        from atelier.paint import brush_reveal as br
        for k, (b, a) in scenes().items():
            p = br.Plan(b, a)
            bad, total = outside_band(p)
            self.assertEqual(bad, 0, f"{k}: 帯の外に {bad}/{total} 画素が出た")


class HumanOrderTest(unittest.TestCase):
    """工程が変わるときの見せ方。全部消して描き直さない、大きい物から描く、線はつながった 1 本で描く
    （利用者の指摘: アタリの線がブツブツ。全部消して書き直してる。デカい物から描かせろ）"""

    @staticmethod
    def sketch(shift=0, ink=0, width=3):
        im = Image.new("RGB", (300, 300), "white")
        d = ImageDraw.Draw(im)
        c = (ink, ink, ink)
        o = shift
        d.ellipse((40 + o, 30 + o, 260 + o, 280 + o), outline=c, width=width)        # 大きな外形
        d.line((60 + o, 150 + o, 240 + o, 150 + o), fill=c, width=width)
        for x in (110, 180):                                                        # 細部（目）
            d.ellipse((x + o, 110 + o, x + 12 + o, 122 + o), outline=c, width=2)
        for i in range(5):                                                          # 細部（短い毛筋）
            d.line((120 + i * 12 + o, 60 + o, 126 + i * 12 + o, 72 + o), fill=c, width=1)
        return im

    def test_redrawn_lines_are_not_erased_first(self):
        """薄いアタリを、少しずれた濃い線で引き直す工程。前の線を全部消してから描き直さない"""
        from atelier.paint import brush_reveal as br
        before = self.sketch(shift=0, ink=170)
        after = self.sketch(shift=2, ink=0)
        p = br.Plan(before, after)
        dark_before = int((np.asarray(before.convert("L").resize(p.size)) < 220).sum())
        erased = int(p.erase.sum())
        self.assertLess(erased, 0.1 * dark_before, f"前の線 {dark_before} 画素のうち {erased} 画素を消しゴムで消している")
        self.assertEqual([k for _, _, k in p.strokes].count("erase"), 0)

    def test_edge_eraser_path_stays_on_the_canvas(self):
        from atelier.paint.brush_reveal import Plan

        before = Image.new("RGB", (300, 300), "white")
        after = before.copy()
        ImageDraw.Draw(before).line((0, 0, 0, 290), fill="black", width=2)
        plan = Plan(before, after)
        self.assertIn("erase", plan.stage)
        self.assertTrue(all(0 <= x < 300 and 0 <= y < 300 for _, x, y in plan.tips))
        self.assertEqual(plan.frame(1).tobytes(), after.tobytes())

    def test_shifted_sketch_keeps_matching_lines_until_replaced(self):
        from atelier.paint.brush_reveal import Plan

        before = self.sketch(ink=165, width=3)
        after = self.sketch(shift=6, ink=55, width=3)
        ImageDraw.Draw(before).line((16, 30, 16, 70), fill=0, width=2)
        plan = Plan(before, after)
        self.assertGreater(plan.erase[30:71, 14:19].sum(), 0)
        self.assertLess(plan.erase[:, 35:].sum(), 100)
        self.assertEqual(plan.frame(1).tobytes(), after.tobytes())

    def test_slightly_darker_paper_is_not_painted_like_a_background(self):
        from atelier.paint.brush_reveal import Plan

        before = Image.new("RGB", (512, 512), "white")
        after = Image.new("RGB", before.size, (232, 232, 232))
        ImageDraw.Draw(after).ellipse((182, 182, 330, 330), outline=(20, 20, 20), width=4)
        plan = Plan(before, after)

        self.assertTrue(plan.strokes)
        self.assertNotIn("fill", plan.stage)
        self.assertTrue(all(175 <= x / plan.scale <= 337 and 175 <= y / plan.scale <= 337 for _, x, y in plan.tips))
        self.assertEqual(plan.frame(1).tobytes(), after.tobytes())

    def test_adjacent_small_colors_are_painted_in_separate_strokes(self):
        from atelier.paint.brush_reveal import Plan

        after = Image.new("RGB", (180, 180), "white")
        draw = ImageDraw.Draw(after)
        draw.rectangle((75, 80, 81, 90), fill=(240, 165, 105))
        draw.rectangle((82, 80, 88, 90), fill=(140, 205, 235))
        plan = Plan(None, after)
        red = plan.t[80:91, 75:82]
        blue = plan.t[80:91, 82:89]
        self.assertTrue(red.max() < blue.min() or blue.max() < red.min())

    def test_lighter_repaint_uses_separate_paints_instead_of_one_eraser(self):
        from atelier.paint.brush_reveal import Plan

        cases = (
            (42, 40, "white", (236, 173, 96), (140, 205, 235)),
            (10, 12, "white", (236, 173, 96), (140, 205, 235)),
            (42, 40, (220, 220, 230), (208, 220, 211), (237, 217, 228)),
        )
        for half, height, paper, left_color, right_color in cases:
            with self.subTest(half=half, height=height, paper=paper):
                before = Image.new("RGB", (180, 180), paper)
                after = before.copy()
                left, top = 46, 70
                mid, right, bottom = left + half, left + 2 * half, top + height
                ImageDraw.Draw(before).rectangle((left, top, right - 1, bottom - 1), fill=(49, 65, 70))
                draw = ImageDraw.Draw(after)
                draw.rectangle((left, top, mid - 1, bottom - 1), fill=left_color)
                draw.rectangle((mid, top, right - 1, bottom - 1), fill=right_color)

                plan = Plan(before, after)
                first = plan.t[top:bottom, left:mid]
                second = plan.t[top:bottom, mid:right]
                self.assertNotIn("erase", plan.stage)
                self.assertTrue(first.max() < second.min() or second.max() < first.min())
                self.assertEqual(plan.frame(1).tobytes(), after.tobytes())

    def test_brush_center_stays_on_a_long_thin_color_region(self):
        from atelier.paint.brush_reveal import Plan

        image = Image.new("RGB", (300, 300), "white")
        ImageDraw.Draw(image).rectangle((21, 100, 278, 103), fill=(240, 165, 105))
        plan = Plan(None, image)
        points = [(x, y) for t, x, y in plan.tips if plan.is_drawing(t)]

        self.assertGreater(len(points), 10)
        self.assertTrue(all(20.5 <= x <= 278.5 and 99.5 <= y <= 103.5 for x, y in points))

    def test_narrow_accent_waits_for_its_own_color(self):
        from atelier.paint.brush_reveal import Plan

        after = Image.new("RGB", (240, 240), "white")
        draw = ImageDraw.Draw(after)
        draw.rectangle((45, 55, 140, 180), fill=(236, 173, 96))
        draw.rectangle((85, 60, 86, 165), fill=(128, 205, 209))
        plan = Plan(None, after)

        orange, blue = np.asarray(after)[..., 0] == 236, np.asarray(after)[..., 0] == 128
        self.assertLess(plan.lift[orange].max(), plan.t[blue].min())
        self.assertEqual(plan.frame(1).tobytes(), after.tobytes())

    def test_brush_spends_more_time_on_entry_and_release(self):
        from atelier.paint import brush_reveal as br
        entry = br._ease(0.2) - br._ease(0.0)
        middle = br._ease(0.6) - br._ease(0.4)
        release = br._ease(1.0) - br._ease(0.8)
        self.assertGreater(entry, middle)
        self.assertGreater(release, middle)

    def test_big_shapes_come_before_details(self):
        """大きな外形の線を先に、目や毛筋のような細部を後に描く"""
        from atelier.paint import brush_reveal as br
        p = br.Plan(None, self.sketch())
        big = np.zeros(p.size[::-1], bool)
        ImageDraw.Draw(im := Image.new("L", (300, 300), 0)).ellipse((40, 30, 260, 280), outline=255, width=3)
        big = np.asarray(im.resize(p.size)) > 0
        eyes = Image.new("L", (300, 300), 0)
        for x in (110, 180):
            ImageDraw.Draw(eyes).ellipse((x, 110, x + 12, 122), outline=255, width=2)
        small = np.asarray(eyes.resize(p.size)) > 0
        tb = p.t[big & p.line]
        ts = p.t[small & np.isfinite(p.t)]
        self.assertTrue(len(tb) and len(ts))
        self.assertLess(float(np.max(tb)), float(np.min(ts)), "細部（目）が外形より先に出ている")

    def test_a_line_is_drawn_as_one_connected_stroke(self):
        """1 本の線は、つながった 1 本のストロークでなぞる。途中のコマで、出ている所が切れ切れの点々にならない"""
        from scipy import ndimage

        from atelier.paint import brush_reveal as br
        im = Image.new("RGB", (300, 300), "white")
        ImageDraw.Draw(im).arc((30, 30, 270, 270), 200, 340, fill="black", width=3)
        p = br.Plan(None, im)
        lines = [s_ for s_ in p.strokes if s_[2] == "line"]
        self.assertLessEqual(len(lines), 2, f"1 本の線を {len(lines)} 本に割って描いている")
        a0, a1 = lines[0][0], lines[-1][1]
        dark = np.asarray(im.convert("L").resize(p.size)) < 128
        for f in (0.2, 0.4, 0.6, 0.8):
            shown = dark & (p.t <= a0 + (a1 - a0) * f)
            n = ndimage.label(ndimage.binary_dilation(shown, iterations=1))[1]
            self.assertEqual(n, 1, f"{f:.0%} の所で線が {n} 切れに出ている")

    def test_face_lines_joined_to_outline_come_later(self):
        """外形の線とつながった顔の線（目）も、外形から切り離して後に描く"""
        from atelier.paint import brush_reveal as br
        im = Image.new("RGB", (300, 300), "white")
        d = ImageDraw.Draw(im)
        d.ellipse((40, 30, 260, 280), outline="black", width=3)
        d.line((60, 110, 110, 116), fill="black", width=3)          # 外形から目へつながる線
        d.ellipse((110, 104, 140, 128), outline="black", width=3)   # 目
        p = br.Plan(None, im)
        ring = Image.new("L", (300, 300), 0)
        ImageDraw.Draw(ring).ellipse((40, 30, 260, 280), outline=255, width=3)
        eye = Image.new("L", (300, 300), 0)
        ImageDraw.Draw(eye).ellipse((116, 104, 140, 128), outline=255, width=3)
        ring_m = (np.asarray(ring.resize(p.size)) > 0) & p.line
        eye_m = (np.asarray(eye.resize(p.size)) > 0) & np.isfinite(p.t)
        self.assertLess(float(np.max(p.t[ring_m])), float(np.min(p.t[eye_m])), "目が外形と一緒に先に出ている")


class PlacedResultRevealTest(unittest.TestCase):
    """Pro モードで描いている回の結果を置く所（put_result の reveal）は筆の見せ方を通る。
    加工・修正・AI モードの結果は筆を通さず、置いたらそのまま出る（筆で魅せるのは Pro モードだけ）"""

    def test_destroying_the_canvas_disposes_of_the_replay_timer(self):
        from PySide6.QtCore import QCoreApplication, QEvent
        from shiboken6 import isValid

        from atelier.paint.brush_reveal import Player
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app

        qapp = app()
        canvas = Canvas()
        player = Player(canvas)
        player.show(None, Image.new("RGB", (80, 80), "orange"), keep=True)
        canvas.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        self.assertFalse(isValid(canvas))
        self.assertFalse(isValid(player.timer))
        qapp.processEvents()

    def test_delayed_phase_frame_finishes_one_stroke_before_starting_the_next(self):
        from types import SimpleNamespace
        from atelier.paint.brush_reveal import Player

        plan = SimpleNamespace(_stroke_starts=[0.1, 0.3], strokes=[(0.1, 0.2, "line"), (0.3, 0.4, "line")])
        player = SimpleNamespace(plan=plan)
        self.assertEqual(Player._phase_frame_end(player, 0.15, 0.36), 0.2)
        self.assertEqual(Player._phase_frame_end(player, 0.2, 0.36), 0.3)
        self.assertEqual(Player._phase_frame_end(player, 0.3, 0.49), 0.4)
        self.assertEqual(Player._phase_frame_end(player, 0.4, 1.0), 1.0)

    def test_queued_stage_does_not_expose_a_later_stage_between_strokes(self):
        from unittest import mock

        from atelier.paint.brush_reveal import Player
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app

        qapp = app()
        canvas = Canvas()
        player = Player(canvas)
        self.addCleanup(canvas.close)
        self.addCleanup(player.finish)
        first = Image.new("RGB", (32, 32), "orange")
        second = Image.new("RGB", (32, 32), "green")
        third = Image.new("RGB", (32, 32), "blue")
        updates = []
        canvas.changed.connect(lambda: updates.append(player.active()))
        with mock.patch("atelier.paint.brush_reveal.threading.Thread.start"):
            player.show(None, first, keep=True)
            player.show(first, second, keep=True)
            player.show(second, third, keep=True)
            with mock.patch.object(player, "_overlay", wraps=player._overlay) as overlay:
                player._advance()
                overlay.assert_called_once_with(first)

        self.assertTrue(player.active())
        self.assertEqual(updates, [])
        self.assertIs(player.final, second)
        self.assertIs(player.visible(), third)
        qapp.processEvents()

    def test_direct_pigment_does_not_repaint_a_neighboring_color(self):
        from atelier.paint.brush_reveal import Plan, Player
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app

        qapp = app()
        canvas = Canvas()
        self.addCleanup(canvas.close)
        player = Player(canvas)
        self.addCleanup(player.finish)
        target = Image.new("RGB", (160, 120), "white")
        draw = ImageDraw.Draw(target)
        red, blue = (205, 30, 35), (36, 55, 212)
        draw.rectangle((15, 10, 79, 109), fill=red)
        draw.rectangle((80, 10, 144, 109), fill=blue)
        plan = player.plan = Plan(None, target, group_colors=True)
        player.tool = "brush"
        player.seconds = plan.seconds
        player._paint_into = lambda _image: None

        red_starts = min(i for i, pigment in plan.pigments.items() if pigment == red)
        for a, b, _ in plan.strokes[:red_starts]:
            player._paint(a, b)
        prior = player._art["cover"].copy()
        painted = prior[..., 3] > 0
        self.assertGreater(int(painted.sum()), 1000)
        for a, b, _ in plan.strokes[red_starts:]:
            player._paint(a, b)
        current = player._art["cover"]
        np.testing.assert_array_equal(current[painted], prior[painted])
        self.assertGreater(int((current[..., 3] > 0).sum()), int(painted.sum()) + 1000)
        qapp.processEvents()

    def test_ordered_rough_stage_is_drawn_before_the_finished_layer(self):
        from unittest import mock
        from atelier.paint.brush_reveal import Player
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app

        qapp = app()
        canvas = Canvas()
        player = Player(canvas)
        self.addCleanup(canvas.close)
        self.addCleanup(player.finish)
        rough = Image.new("RGB", (32, 32), "orange")
        finished = Image.new("RGB", (32, 32), "blue")
        with mock.patch("atelier.paint.brush_reveal.threading.Thread.start"):
            player.show(None, rough, keep=True)
            player.show(rough, finished, ordered=True)
            self.assertIs(player.final, rough)
            player._advance()
            self.assertIs(player.final, finished)
        qapp.processEvents()

    def test_new_canvas_clears_the_old_preview_and_pen(self):
        from unittest import mock

        from atelier.paint.brush_reveal import Player
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app

        qapp = app()
        canvas = Canvas()
        player = Player(canvas)
        self.addCleanup(canvas.close)
        self.addCleanup(player.finish)
        with mock.patch("atelier.paint.brush_reveal.threading.Thread.start"):
            player.show(None, Image.new("RGB", (80, 80), "orange"), keep=True)
            player._tip((20, 20, 3))
            canvas.new_canvas(40, 40)

        self.assertFalse(player.active())
        self.assertFalse(player.tip_item.isVisible())
        self.assertFalse(canvas.overlay.isVisible())
        self.assertIsNone(player.visible())
        qapp.processEvents()

    def test_put_result_moves_the_brush_only_for_a_pro_turn(self):
        """加工・修正・AI モードの結果（reveal なし）は筆を通さず、置いたらそのまま出る。
        Pro モードで描いている回の結果（reveal。窓の place が立てる）は、置く前の絵から筆で描き込んで見せ、置いた絵で終わる"""
        import time
        from tempfile import TemporaryDirectory

        from tests.test_uifix import app, spin
        from tests.test_works import window
        with TemporaryDirectory() as d:
            w = window(d)
            try:
                b, a = scenes()["加工"]
                pb, pa = Path(d) / "b.png", Path(d) / "a.png"
                b.save(pb)
                a.save(pa)
                self.assertTrue(w.put_result(str(pb), "元の絵"))
                player = getattr(w, "_phase_player", None)
                self.assertFalse(player is not None and player.active(), "Pro モードの回ではない結果を筆で見せている")
                self.assertFalse(w.canvas.overlay.isVisible(), "置いた結果が重ね絵の下に隠れている")
                self.assertEqual(w.canvas.layers[-1].name, "元の絵")
                self.assertTrue(w.put_result(str(pa), "Pro モードの回の結果", reveal=True))
                player = w._phase_player
                self.assertTrue(player.active())
                t0 = time.time()
                while time.time() - t0 < 20 and player.plan is None:   # 裏の計算は、ほかの試験の糸と並ぶと遅れる
                    app().processEvents()
                    time.sleep(0.02)
                self.assertIsNotNone(player.plan)
                self.assertFalse(player.plan.empty())
                self.assertEqual(player.plan.frame(1).tobytes(), player.final.convert("RGB").tobytes())
            finally:
                w.hide()
                w.deleteLater()
                spin()

    def test_menu_fix_tool_shows_the_result_at_once(self):
        """「整える・揃える・消す」→「囲んだ物を消す」をメニューから押すと、置いた結果を筆を通さずにそのまま出す
        （加工の結果。筆で魅せるのは Pro モードで描いている回だけ）"""
        from tempfile import TemporaryDirectory

        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        from PySide6.QtWidgets import QMenu

        from atelier.ai import fix_menu
        from tests.test_uifix import spin
        from tests.test_works import window
        with TemporaryDirectory() as d:
            w = window(d)
            old_output = w.settings.get("output_dir")
            w.settings.set("output_dir", d)
            try:
                pb = Path(d) / "b.png"
                scenes()["加工"][0].save(pb)
                w.put_result(str(pb), "元の絵")
                layers = len(w.canvas.layers)
                cw, ch = w.canvas.size_px()
                path = QPainterPath()
                path.addEllipse(QRectF(cw * 0.35, ch * 0.3, cw * 0.3, cw * 0.2))
                w.canvas.redpen.add_shape(path)
                m = QMenu()
                fix_menu.fill_tools(w, m)
                next(a for a in m.actions() if a.text() == "囲んだ物を消す").trigger()
                player = getattr(w, "_phase_player", None)
                self.assertFalse(player is not None and player.active(), "加工の結果を筆で見せている")
                self.assertFalse(w.canvas.overlay.isVisible(), "置いた結果が重ね絵の下に隠れている")
                self.assertEqual(len(w.canvas.layers), layers + 1)   # 結果は一番上の新しいレイヤーに置かれている
                self.assertEqual(w.canvas.layers[-1].name, "囲んだ物を消す")
            finally:
                w.settings.set("output_dir", old_output)
                w.hide()
                w.deleteLater()
                spin()

    def test_visible_brush_radius_matches_canvas_scale(self):
        from tempfile import TemporaryDirectory

        from tests.test_uifix import spin
        from tests.test_works import window
        from atelier.paint.brush_reveal import Player
        with TemporaryDirectory() as d:
            w = window(d)
            pl = Player(w.canvas)
            try:
                w.canvas.resetTransform()
                w.canvas.scale(2, 2)
                pl.final = Image.new("RGB", w.canvas.size_px(), "white")
                pl._tip((50, 50, 30))
                self.assertEqual(pl.tip_item.rect().width(), 120)
                pl._tip((50, 50, 30), drawing=False)
                self.assertEqual(pl.tip_item.brush().color().alpha(), 0)
            finally:
                pl.finish()
                w.hide()
                w.deleteLater()
                spin()

    def test_hidden_window_skips_frames_but_keeps_time(self):
        """窓が隠れているときは毎コマの絵を作らず、時間だけ進める（見えない絵の計算を省く）"""
        from tempfile import TemporaryDirectory
        from unittest import mock

        from tests.test_uifix import spin
        from tests.test_works import window
        from atelier.paint.brush_reveal import Plan, Player
        with TemporaryDirectory() as d:
            w = window(d)
            pl = Player(w.canvas)
            try:
                before = Image.new("RGB", (64, 64), "white")
                after = before.copy()
                ImageDraw.Draw(after).line((8, 16, 48, 16), fill="black", width=3)
                plan = Plan(before, after)
                plan.fill()
                pl.plan, pl.t, pl.seconds, pl.final = plan, 0.1, 2.0, after
                pl.timer.start()
                with mock.patch.object(pl, "_on_screen", return_value=False), \
                        mock.patch.object(pl, "_overlay") as over, mock.patch.object(plan, "frame", wraps=plan.frame) as fr:
                    pl._tick()
                    self.assertGreater(pl.t, 0.1)
                    over.assert_not_called()
                    fr.assert_not_called()
                with mock.patch.object(pl, "_on_screen", return_value=True), mock.patch.object(pl, "_overlay") as over:
                    pl._tick()
                    over.assert_called_once()
                w.hide()
                self.assertFalse(pl._on_screen())
            finally:
                pl.finish()
                w.hide()
                w.deleteLater()
                spin()

    def test_real_eraser_leaves_an_adjoining_shifted_line_visible(self):
        from atelier.paint.brush_reveal import Plan, Player
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app

        qapp = app()
        canvas = Canvas()
        player = Player(canvas)
        try:
            before = Image.new("RGB", (180, 180), "white")
            after = before.copy()
            draw = ImageDraw.Draw(before)
            draw.line((92, 35, 92, 145), fill=(55, 55, 55))
            draw.line((94, 35, 94, 145), fill=(55, 55, 55), width=2)
            ImageDraw.Draw(after).line((99, 35, 99, 145), fill=(55, 55, 55), width=2)
            plan = Plan(before, after)
            player.plan, player.seconds = plan, plan.seconds
            self.assertTrue(plan.erase[90, 92])
            self.assertFalse(plan.erase[90, 94])
            frame = player._paint(0.0, plan.stage["erase"][1] - 0.0001)
            self.assertGreater(frame.pixelColor(92, 90).red(), 55)
            self.assertEqual(frame.pixelColor(94, 90).red(), 55)
        finally:
            canvas.close()
            canvas.deleteLater()
            qapp.processEvents()

    def test_real_brush_leaves_the_far_side_of_a_bend_until_reached(self):
        from atelier.paint.brush_reveal import Plan, Player
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app

        qapp = app()
        canvas = Canvas()
        player = Player(canvas)
        try:
            before = Image.new("RGB", (300, 300), "white")
            after = before.copy()
            ImageDraw.Draw(after).line([(150, 10), (150, 280), (157, 280), (157, 10)], fill="black", width=5)
            plan = Plan(before, after)
            player.plan, player.seconds = plan, plan.seconds
            start, end, _ = plan.strokes[0]
            middle = (start + end) / 2
            y, x = np.nonzero((plan.lift == np.float32(end)) & (plan.t > middle + 0.05 / plan.seconds))
            self.assertTrue(len(y))
            waiting = list(zip(x.tolist(), y.tolist()))
            frame = player._paint(start, middle)
            self.assertTrue(all(frame.pixelColor(x, y).red() == 255 for x, y in waiting))
            pause = (end + plan.strokes[1][0]) / 2
            frame = player._paint(middle, pause)
            self.assertTrue(all(frame.pixelColor(x, y).getRgb()[:3] == after.getpixel((x, y)) for x, y in waiting))
        finally:
            canvas.close()
            canvas.deleteLater()
            qapp.processEvents()

    def test_real_brush_keeps_the_next_color_off_the_paper(self):
        from atelier.paint.brush_reveal import Plan, Player
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app

        qapp = app()
        canvas = Canvas()
        player = Player(canvas)
        try:
            before = Image.new("RGB", (180, 180), "white")
            after = before.copy()
            draw = ImageDraw.Draw(after)
            draw.rectangle((83, 90, 89, 104), fill=(240, 165, 105))
            draw.rectangle((90, 90, 96, 104), fill=(140, 205, 235))
            plan = Plan(before, after)
            player.plan, player.seconds = plan, plan.seconds
            start, end, _ = plan.strokes[0]
            future = (plan.lift > np.float32(end)) & np.isfinite(plan.lift)
            self.assertTrue(future.any())
            middle = (start + end) / 2
            frame = player._paint(start, middle)
            active_y, active_x = np.nonzero(plan.lift == np.float32(end))
            future_y, future_x = np.nonzero(future)
            self.assertTrue(any(frame.pixelColor(int(x), int(y)).red() < 255 for y, x in zip(active_y, active_x)))
            self.assertTrue(all(frame.pixelColor(int(x), int(y)).red() == 255 for y, x in zip(future_y, future_x)))
            next_start, next_end, _ = plan.strokes[1]
            pause = (end + next_start) / 2
            frame = player._paint(middle, pause)
            self.assertTrue(all(frame.pixelColor(int(x), int(y)).red() == 255 for y, x in zip(future_y, future_x)))
            frame = player._paint(pause, (next_start + next_end) / 2)
            self.assertTrue(any(frame.pixelColor(int(x), int(y)).red() < 255 for y, x in zip(future_y, future_x)))
        finally:
            canvas.close()
            canvas.deleteLater()
            qapp.processEvents()

    def test_direct_phase_ink_survives_completion_on_the_layer(self):
        from PySide6.QtGui import QColor
        from atelier.app.window.results_and_progress import ResultsAndProgressMixin
        from atelier.paint.brush_reveal import Player
        from atelier.paint.canvas import Canvas, blank
        from tests.test_uifix import app
        from types import SimpleNamespace

        app()
        canvas = Canvas()
        self.addCleanup(canvas.deleteLater)
        canvas.new_canvas(40, 40)
        layer = canvas.layers[-1]
        player = Player(canvas)
        target = Image.new("RGB", (40, 40), "blue")
        write = ResultsAndProgressMixin._stroke_layer_writer(SimpleNamespace(canvas=canvas), layer)

        class Replay:
            paper = blank(40, 40)
            frames = 0

            def frame(self):
                if self.frames:
                    raise StopIteration
                self.frames += 1
                ink = blank(40, 40)
                ink.setPixelColor(10, 10, QColor("red"))
                return ink, None

        player.show(None, target, replay=Replay(), paint_into=write)
        self.assertNotEqual(layer.image.pixelColor(10, 10).name(), "#ff0000")
        player._tick()
        self.assertEqual(layer.image.pixelColor(10, 10).name(), "#ff0000")
        player._tick()
        self.assertEqual(layer.image.pixelColor(10, 10).name(), "#ff0000")
        self.assertNotEqual(layer.image.pixelColor(30, 30).name(), "#0000ff")

    def test_pro_color_without_a_brush_mark_does_not_reveal_the_target(self):
        from unittest.mock import patch
        from PySide6.QtCore import QRectF
        from atelier.paint.brush_reveal import Plan, Player
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app

        app()
        canvas = Canvas()
        self.addCleanup(canvas.deleteLater)
        player = Player(canvas)
        before = Image.new("RGB", (120, 120), "white")
        after = before.copy()
        ImageDraw.Draw(after).rectangle((35, 30, 85, 90), fill="#a73b31")
        plan = Plan(before, after)
        player.plan, player.seconds, player.tool = plan, plan.seconds, "brush"
        calls = []

        def no_ink(*args, **kwargs):
            calls.append(kwargs["color"].name())
            return QRectF(), 0.0

        with patch.object(player, "stamp_path", side_effect=no_ink):
            frame = player._paint(0.0, 1.0)
        self.assertIn("#a73b31", calls)
        self.assertEqual(frame.pixelColor(59, 59).name(), "#ffffff")

    def test_brush_radius_does_not_draw_outside_the_paper(self):
        from PySide6.QtCore import QPointF

        from atelier.paint.brush_reveal import Player
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app

        qapp = app()
        canvas = Canvas()
        canvas.resize(370, 370)
        canvas.new_canvas(100, 100)
        canvas.show()
        qapp.processEvents()
        canvas.setSceneRect(0, 0, 100, 100)
        canvas.resetTransform()
        canvas.scale(2, 2)
        qapp.processEvents()
        player = Player(canvas)
        try:
            off_paper = canvas.mapFromScene(QPointF(-10, 50))
            on_paper = canvas.mapFromScene(QPointF(10, 50))
            before = canvas.viewport().grab().toImage()
            self.assertTrue(before.rect().contains(off_paper))
            self.assertTrue(before.rect().contains(on_paper))
            player._tip((0, 50, 15))
            after = canvas.viewport().grab().toImage()
            self.assertNotEqual(after.pixelColor(on_paper), before.pixelColor(on_paper))
            self.assertEqual(after.pixelColor(off_paper), before.pixelColor(off_paper))
        finally:
            player._tip(None)
            canvas.close()
            canvas.deleteLater()
            qapp.processEvents()

    def test_unchanged_stage_does_not_drop_the_next_picture(self):
        import time
        from tempfile import TemporaryDirectory

        from tests.test_uifix import app, spin
        from tests.test_works import window
        from atelier.paint.brush_reveal import Player
        with TemporaryDirectory() as d:
            w = window(d)
            pl = Player(w.canvas)
            try:
                before = Image.new("RGB", (64, 64), "white")
                after = before.copy()
                ImageDraw.Draw(after).line((8, 16, 48, 16), fill="black", width=3)
                pl.show(before, before, keep=True)
                pl.show(before, after, keep=True)
                for _ in range(100):
                    if pl.final is after or not pl.active():
                        break
                    app().processEvents()
                    time.sleep(0.01)
                self.assertIs(pl.final, after)
                self.assertTrue(pl.active())
            finally:
                pl.finish()
                w.hide()
                w.deleteLater()
                spin()

    def test_stale_worker_cannot_displace_the_new_brush_plan(self):
        from collections import deque
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch

        from atelier.paint import brush_reveal as br
        from tests.test_uifix import spin
        from tests.test_works import window

        prepared = []
        before = Image.new("RGB", (64, 64), "white")
        first, second = before.copy(), before.copy()
        ImageDraw.Draw(first).line((10, 10, 48, 10), fill="black", width=3)
        ImageDraw.Draw(second).line((10, 48, 48, 48), fill="black", width=3)

        def defer(*, target, daemon):
            prepared.append(target)
            return SimpleNamespace(start=lambda: None)

        class Mailbox(deque):
            def append(self, value):
                if value[0] == first_token:
                    # 古い糸が結果を入れる直前に、新しい移りの計算まで終わる。
                    player.finish()
                    player.show(before, second, keep=True)
                    prepared.pop(0)()
                super().append(value)

        with TemporaryDirectory() as d:
            w = window(d)
            with patch.object(br, "deque", Mailbox), patch.object(br.threading, "Thread", side_effect=defer):
                player = br.Player(w.canvas)
                try:
                    player.show(before, first, keep=True)
                    first_token = player.token
                    prepared.pop(0)()
                    player._tick()
                    self.assertIs(player.final, second)
                    self.assertIsNotNone(player.plan)
                finally:
                    player.finish()
                    w.hide()
                    w.deleteLater()
                    spin()

    def test_next_picture_waits_until_the_brush_finishes(self):
        """見せている途中に次の絵が届いても、今の移りを飛ばさずに描き切ってから続けて見せる"""
        import time
        from tempfile import TemporaryDirectory

        from tests.test_uifix import app, spin
        from tests.test_works import window
        from atelier.paint.brush_reveal import Player
        with TemporaryDirectory() as d:
            w = window(d)
            try:
                b, a = scenes()["修正"]
                pl = Player(w.canvas)
                pl.show(b, a, keep=True)
                for _ in range(300):
                    app().processEvents()
                    if pl.plan is not None and pl.t > 0.05:
                        break
                    time.sleep(0.01)
                first = pl.plan
                pl.show(a, b, keep=True)   # 途中で次の絵が届く
                self.assertIs(pl.plan, first)   # 今の移りはそのまま続く
                self.assertTrue(pl.active())
                t0 = time.time()
                while pl.plan is first and time.time() - t0 < 30:
                    app().processEvents()
                    time.sleep(0.005)
                self.assertGreaterEqual(time.time() - t0, 0.5)   # 飛ばさずに最後まで描いた
                self.assertTrue(pl.active())   # 続けて次の絵を描いている
                self.assertIs(pl.final, b)
                pl.finish()
            finally:
                w.hide()
                w.deleteLater()
                spin()


if __name__ == "__main__":
    unittest.main()
