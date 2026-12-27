"""新しい Pro（AtelIer Dev）: 完成した絵から全工程の絵を作る計算と、その窓の入口（段 1）、窓の筆で最後まで描く所（段 2）。"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def picture():
    """なだらかに明るさの変わる壁と、縁のはっきりした物と、粒のある絵"""
    y, x = np.mgrid[0:192, 0:160].astype(np.float32)
    wall = np.stack([200 - y * 0.4, 170 - y * 0.35 + x * 0.1, 140 - y * 0.2], -1)
    image = Image.fromarray(np.clip(wall, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(image)
    draw.ellipse((40, 50, 110, 130), fill=(190, 40, 50), outline=(40, 10, 20), width=3)
    draw.rectangle((20, 135, 140, 175), fill=(50, 70, 120), outline=(10, 15, 30), width=3)
    a = np.asarray(image.filter(ImageFilter.GaussianBlur(0.6))).astype(int) + np.random.default_rng(1).integers(-3, 4, (192, 160, 1))
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def setUpModule():
    """網の重みを取りに行かない。ここで見るのは、網の無いときの読み方（網の読みは test_dev_model_lines と line-models の Actions）"""
    from atelier.dev.pro_flow import line_net
    without = mock.patch.object(line_net, "widen", side_effect=OSError("網は使わない"))
    without.start()
    unittest.addModuleCleanup(without.stop)


class Stages(unittest.TestCase):
    def test_layers_stack_to_the_picture_without_any_model(self):
        """全工程のレイヤーが描く順にそろい、重ねると完成した絵と 1 画素も違わない。測る模型も描く模型も呼ばない"""
        from atelier.ai import part_labels, pro_design, two_stage
        from atelier.dev.pro_flow import stages
        base = picture()
        used = mock.Mock(side_effect=AssertionError("模型を呼んだ"))
        with mock.patch.object(two_stage, "_vitpose", used), mock.patch.object(part_labels, "seg", used):
            got = stages.build(base, person=False)
        used.assert_not_called()
        self.assertEqual([s.name for s in got], [p.name for p in pro_design.PHASES])
        see = Image.new("RGB", base.size, "white")
        for stage in got:
            if stage.name in [p.name for p in pro_design.COLORS]:
                see = stages.over(see, stage.image)
        self.assertEqual(int(np.abs(np.asarray(see).astype(int) - np.asarray(base)).max()), 0)
        self.assertEqual(see.tobytes(), got[-1].seen.tobytes())

    def test_undercoat_has_no_steps_on_a_soft_wall_and_keeps_edges(self):
        """なだらかな壁に色の段（帯）を作らず、物の縁の色の差は残す"""
        from atelier.dev.pro_flow import stages
        base = np.asarray(picture())
        under = stages.undercoat(base, np.zeros(base.shape[:2], bool)).astype(int)
        wall = under[5:45, 5:155]
        step = max(np.abs(np.diff(wall, axis=0)).max(), np.abs(np.diff(wall, axis=1)).max())
        self.assertLessEqual(step, 3)
        self.assertLess(np.abs(under[90, 75] - base[90, 75]).max(), 12)
        self.assertLess(np.abs(under[90, 20] - base[90, 20]).max(), 12)

    def test_bright_light_keeps_its_color_before_the_finish(self):
        """明るい灯りの黄色を、明暗とハイライトで白く抜かない（白い膜を濃く掛けると、元から明るい所ほど色が抜ける）"""
        from skimage.color import rgb2lab
        from atelier.dev.pro_flow import stages
        y, x = np.mgrid[0:120, 0:160].astype(np.float32)
        glow = np.exp(-((x - 80) ** 2 + (y - 50) ** 2) / 900)[..., None]
        lamp = np.clip(np.array([200, 140, 70]) * (1 - glow) + np.array([255, 250, 190]) * glow, 0, 255).astype(np.uint8)
        base = Image.fromarray(lamp)
        steps = stages._colors(base, np.zeros(lamp.shape[:2], bool), Image.new("RGB", base.size, "white"), (), lambda: None)
        seen = [np.asarray(see) for _layer, see in steps]

        def chroma(a):
            return float(np.hypot(*np.moveaxis(rgb2lab(a / 255.0)[..., 1:], 2, 0))[glow[..., 0] > 0.3].mean())
        want = chroma(lamp)
        for name, see in (("明暗", seen[3]), ("ハイライト", seen[4])):
            self.assertGreater(chroma(see), 0.9 * want, name)

    def test_small_soft_tint_stays_in_every_color_stage(self):
        """手のひらや頬のような、小さくなだらかな赤みが、下塗りからハイライトまで残る（影と明暗は色みを持たない膜なので、
        下塗りで周りと混ざると、仕上げまで灰色がかって見える）"""
        from skimage.color import rgb2lab
        from atelier.dev.pro_flow import stages
        y, x = np.mgrid[0:120, 0:120].astype(np.float32)
        blush = np.exp(-((x - 60) ** 2 + (y - 60) ** 2) / (2 * 7 ** 2))[..., None]
        skin = np.clip(np.array([250, 226, 212]) * (1 - blush) + np.array([244, 186, 172]) * blush, 0, 255).astype(np.uint8)
        base = Image.fromarray(skin)
        steps = stages._colors(base, np.zeros(skin.shape[:2], bool), Image.new("RGB", base.size, "white"), (), lambda: None)

        def red(a):
            a = rgb2lab(np.asarray(a) / 255.0)[..., 1]
            return float(a[55:66, 55:66].mean() - a[:20, :20].mean())
        want = red(skin)
        for k, (_layer, see) in enumerate(steps):
            self.assertGreater(red(see), 0.8 * want, k)

    def test_shine_in_a_finger_is_not_a_line(self):
        """小さい手の線は輪郭だけ。指の中の照りの縁を、指の中を走る線として引かない"""
        from atelier.dev.pro_flow import fine_lines
        big = Image.new("RGB", (1600, 1600), (196, 140, 116))
        draw = ImageDraw.Draw(big)
        for k in range(3):
            draw.rounded_rectangle((560 + 170 * k, 460, 680 + 170 * k, 900), 60, fill=(246, 206, 190), outline=(120, 60, 50), width=8)
            draw.rounded_rectangle((640 + 170 * k, 520, 660 + 170 * k, 860), 10, fill=(255, 236, 228))
        base = big.resize((400, 400), Image.LANCZOS)
        paths, _major = fine_lines.limbs([], 0, base, [(125, 100, 270, 240)])
        self.assertTrue(paths)
        from atelier.ai import trace_lines
        spots = [q for p in paths for q in trace_lines._dense(p)]
        for k in range(3):
            left, right = 140 + 42.5 * k, 170 + 42.5 * k
            inside = [q for q in spots if left + 6 < q[0] < right - 6 and 135 < q[1] < 205]
            self.assertLess(len(inside), 10, k)
            sides = [q for q in spots if min(abs(q[0] - left), abs(q[0] - right)) < 4 and 135 < q[1] < 205]
            self.assertGreater(len(sides), 100, k)

    def test_a_line_passing_by_the_hand_is_not_broken(self):
        """手足の囲みを通り抜ける、手足でない線（床に落ちた影の縁）は、元の大きさで続けて読めていれば切らずに残す"""
        from atelier.ai import trace_lines
        from atelier.dev.pro_flow import fine_lines
        big = Image.new("RGB", (1600, 1600), (188, 180, 178))
        draw = ImageDraw.Draw(big)
        draw.rectangle((0, 960, 1600, 1600), fill=(168, 160, 160))
        draw.rounded_rectangle((560, 460, 680, 900), 60, fill=(246, 206, 190), outline=(120, 60, 50), width=8)
        base = big.resize((400, 400), Image.LANCZOS)
        line = [(40.0, 239.5), (360.0, 239.5)]
        with mock.patch.object(fine_lines, "_enlarged_paths", return_value=[   # 拡大した道では、影の縁が途中で切れている
                [(140.0, 120.0), (140.0, 220.0)], [(100.0, 239.5), (150.0, 239.5)], [(190.0, 239.5), (290.0, 239.5)]]):
            paths, _major = fine_lines.limbs([line], 1, base, [(110, 100, 270, 260)])
        along = [[q for q in trace_lines._dense(p) if abs(q[1] - 239.5) < 2] for p in paths]
        self.assertGreater(max(len(run) for run in along), 300)
        self.assertLess(sum(len(run) for run in along), 340)   # 同じ所を 2 本で引かない

    def test_stop_ends_the_reading_of_the_person(self):
        """止めるを押すと、人物と手足を読む途中でも終わる。読めなかった絵として先へ進まない"""
        from atelier.dev.pro_flow import read_parts

        class Stopped(Exception):
            pass
        calls = []

        def stop():
            calls.append(1)
            if len(calls) > 3:
                raise Stopped
        with mock.patch.object(read_parts, "_points", return_value=None), mock.patch.object(read_parts, "_labels", return_value=None), \
                mock.patch("atelier.dev.pro_flow.find_eyes.find", side_effect=lambda _p, s: [s() for _ in range(9)]):
            with self.assertRaises(Stopped):
                read_parts.read(picture(), stop)

    def test_a_whole_iris_ring_is_closed(self):
        """上まぶたに掛からない瞳の輪は、始めと終わりがつながる（1 こま分あいて、瞳の下が切れて見えた）"""
        import math
        from atelier.dev.pro_flow import fine_lines
        ring = [(50 + 20 * math.cos(a), 50 + 22 * math.sin(a), 0.45 if k in (0, 47) else 1.0)
                for k, a in enumerate(math.pi / 2 + 2 * math.pi * k / 48 for k in range(1, 49))]
        stroke = {"tool": "gpen", "color": (22, 22, 25), "width": 3.0, "what": "目・瞳", "points": ring}
        eye = {"iris": (50.0, 50.0, 20.0, 22.0)}
        got = fine_lines.with_pupils([stroke], [eye], Image.new("RGB", (100, 100), "white"))[0]["points"]
        self.assertEqual(got[0][:2], got[-1][:2])
        self.assertEqual({q[2] for q in got}, {1.0})   # つなぎ目だけ細くならない

    def test_unread_person_is_not_told_as_no_person(self):
        """体の点の模型が無く、目も読めない絵は、人物が写らない絵と決めずに、欠けるかもしれない物を伝える"""
        from atelier.dev.pro_flow import read_parts
        with mock.patch.object(read_parts, "_points", return_value=None), mock.patch.object(read_parts, "_labels", return_value=None):
            got = read_parts.read(picture())
        self.assertIsNone(got.person)
        self.assertTrue(got.lacking)
        with mock.patch.object(read_parts, "_points", return_value={}), mock.patch.object(read_parts, "_labels", return_value=None):
            got = read_parts.read(picture())
        self.assertIs(got.person, False)
        self.assertEqual(got.lacking, [])

    def test_tiny_picture_makes_every_stage(self):
        """影の斜線も入らない小さな絵でも、落ちずに全工程ができる"""
        from atelier.dev.pro_flow import stages
        base = picture().resize((16, 16))
        self.assertEqual(len(stages.build(base, person=False)), 11)


class Entry(unittest.TestCase):
    def test_entry_shows_only_with_dev_and_lists_every_stage(self):
        """Dev がオフなら項目が無く、開けない。オンで絵を選ぶと全工程が並び、キャンバスは変わらない"""
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from atelier.app import debug_log
        from atelier.app.settings import Settings
        from atelier.app.window import dev_entry
        from tests.test_brushtools import window
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
                mock.patch.object(debug_log, "folder", lambda: Path(tmp) / "logs"):
            w = window()
            w.closing_checked = True   # 閉じるときの「保存しますか」の窓で止まらない
            self.addCleanup(w.close)
            self.addCleanup(debug_log.configure, False)
            w.settings = Settings(QSettings(str(Path(tmp) / "s.ini"), QSettings.IniFormat))

            def entry(on):
                w.settings.set("debug", 1)
                w.settings.set("debug_dev", int(on))
                w.apply_debug_mode()
                return [a for a in w.setting_menu.actions() if a.text() == dev_entry.PRO_LABEL]
            self.assertEqual(entry(False), [])
            self.assertIsNone(dev_entry.open_pro(w))
            before = [layer.image.copy() for layer in w.canvas.layers]
            entry(True)[0].trigger()
            d = w._dev_pro_dialog
            path = Path(tmp) / "a.png"
            picture().save(path)
            d.start(str(path))
            end = time.monotonic() + 240
            while d._worker is not None and time.monotonic() < end:
                app.processEvents()
                time.sleep(0.01)
            self.assertEqual(d.strip.count(), 11, d.state.text())
            self.assertEqual([layer.image for layer in w.canvas.layers], before)
            d.start(str(path))   # 次の絵を作り始めたら、前の絵の工程を残さない
            self.assertEqual(d.strip.count(), 0)
            d.stop()
            self.assertEqual(entry(False), [])
            self.assertFalse(d.isVisible())


class Brush(unittest.TestCase):
    def paint(self, way, below, goal, core=None):
        from atelier.dev.pro_flow import brush
        job = brush.PatchJob(below, goal, np.zeros((*goal.size[::-1], 4), np.uint8), way, core=core)
        job.AHEAD_MAX = 10 ** 9
        job.begin()
        end = time.monotonic() + 120
        while not job._planned and time.monotonic() < end:
            time.sleep(0.01)
        self.assertIsNone(job._error)
        events = list(job._events)
        steps = 0
        while not job.done and steps < 10 ** 6:
            job.advance(1)
            steps += 1
        return job, events

    def test_a_coat_covers_the_paper_and_reaches_the_goal_in_one_pass(self):
        """下塗りの筆は、塗り漏れも帯も残さずに行き先の見え方へ着く。1 本の途中で色を替えない。濃さを下げる（消す）画素が無い"""
        from atelier.dev.pro_flow import coats
        goal = picture()
        job, events = self.paint("cover", Image.new("RGB", goal.size, "white"), goal)
        self.assertEqual(int(job._layer[..., 3].min()), 255)   # 紙の見える画素が無い
        d = np.abs(coats.seen(np.asarray(job.before), job._layer) - np.asarray(goal)).max(2)
        self.assertLess(d.mean(), 3.5)
        self.assertLess((d > 16).mean(), 0.002)
        color = None
        for event in events:
            if event[0] == "lift":
                color = None
                continue
            self.assertIn(color, (None, event[4][:3]))
            color = event[4][:3]
        layer = np.zeros_like(job._layer)
        for event in events:
            if event[0] == "move" and len(event[2]):
                mark = event[4][4]
                ys, xs = np.divmod(event[2], goal.width)
                power = mark.power[ys - mark.top, xs - mark.left]
                old = layer.reshape(-1, 4)[event[2], 3].copy()
                coats.lay(layer.reshape(-1, 4), event[2], mark.color, power)
                self.assertTrue((layer.reshape(-1, 4)[event[2], 3] >= old).all())

    def marks(self, events):
        """運びを筆の跡ごとに分けた (Mark, 通り道 (x, y, 半径)) の並び"""
        out = []
        for event in events:
            if event[0] == "lift":
                out.append(None)
            elif out[-1] is None:
                out[-1] = event[4][4], [event[1]]
            else:
                self.assertIs(event[4][4], out[-1][0])   # 筆を上げずに次の跡へ移らない
                out[-1][1].append(event[1])
        return [(mark, np.array(path)) for mark, path in out]

    def test_every_stroke_moves_farther_than_its_width_and_pressure_changes_the_width(self):
        """点（下ろしてから上げるまでの道のりが筆の太さより短い筆）で塗らない。太い所から細い先まで続く形は、筆圧で太さの変わる 1 本で塗る"""
        big = Image.new("RGB", (800, 640), (236, 214, 200))
        ImageDraw.Draw(big).polygon([(80, 80), (240, 120), (720, 560), (180, 260)], fill=(70, 40, 60))   # 太い根から細い先への毛束
        goal = big.resize((200, 160), Image.Resampling.LANCZOS)
        for way, start in (("cover", Image.new("RGB", goal.size, "white")), ("film", Image.new("RGB", goal.size, (236, 214, 200)))):
            with self.subTest(way=way):
                got = self.marks(self.paint(way, start, goal)[1])
                far = [np.hypot(*np.diff(p[:, :2], axis=0).T).sum() / (2 * np.median(p[:, 2])) for _m, p in got]
                self.assertLess(np.mean(np.array(far) < 1), 0.05)
                step = [np.abs(np.diff(p[:, 2])).max() / p[:, 2].max() for _m, p in got]
                self.assertLess(np.median(step), 0.75)
        lock = max((p for m, p in got if sum(m.color) < 300), key=lambda p: np.ptp(p[:, 0]))
        self.assertGreater(np.ptp(lock[:, 0]), 80)            # 1 本が、毛束の長さの半分より先まで続く
        self.assertGreater(lock[:, 2].max() / lock[:, 2].min(), 2)

    def test_a_shadow_is_painted_along_itself_and_never_over_the_lit_side(self):
        """影の膜の筆は、影の中だけを通る。影の無い所の上は通らない"""
        base = np.full((160, 200, 3), (210, 170, 150), np.uint8)
        shade = np.zeros((160, 200), bool)
        shade[30:130, 60:90] = True
        dark = np.where(shade[..., None], base * 0.6, base).astype(np.uint8)
        job, events = self.paint("light", Image.fromarray(base), Image.fromarray(dark))
        self.assertFalse((job._layer[..., 3] > 0)[~shade].any())
        paths = [path for _mark, path in self.marks(events)]
        for path in paths:
            x, y = np.rint(path[:, 0]).astype(int), np.rint(path[:, 1]).astype(int)
            self.assertTrue(shade[y, x].all())
        along = [np.abs(np.diff(p[:, :2], axis=0)).sum(0) for p in paths]
        self.assertGreater(sum(a[1] for a in along), 2 * sum(a[0] for a in along))   # 縦に長い影は、縦に塗る

    def test_shade_is_only_black_and_white_and_later_coats_leave_right_places_alone(self):
        """影と明暗は黒と白の濃さだけで置く。仕上げは、もう合っている所を塗り直さない"""
        base = np.asarray(picture())
        dark = base.astype(np.float32)
        dark[60:120, 30:120] *= 0.7
        job, _events = self.paint("light", Image.fromarray(base), Image.fromarray(dark.astype(np.uint8)))
        on = job._layer[..., 3] > 0
        self.assertTrue(on[70:110, 40:110].all())
        self.assertTrue((job._layer[on][:, :3] == 0).all())
        far = base.copy()
        far[20:40, 100:130] = (250, 240, 120)
        job, _events = self.paint("film", Image.fromarray(base), Image.fromarray(far))
        on = job._layer[..., 3] > 0
        self.assertTrue(on[22:38, 102:128].all())
        on[18:42, 98:132] = False
        self.assertFalse(on.any())

    def test_last_coat_keeps_a_vivid_red_and_leaves_no_steps(self):
        """仕上げのあと、鮮やかな赤が元の絵より鈍くならない（色を合わせたあとに黒を重ねると、鮮やかさが縮む）。なだらかな所に塗った縁の段を残さない"""
        from scipy import ndimage
        from atelier.dev.pro_flow import coats
        y, x = np.mgrid[0:96, 0:128].astype(np.float32)
        red = np.stack([160 - y * 0.3 - 60 * np.exp(-((x - 60) ** 2 + (y - 50) ** 2) / 900), 8 + x * 0.05, 26 + x * 0.05], -1)
        dull = np.stack([175 + 0 * x, 20 + 0 * x, 36 + 0 * x], -1)
        goal, now = (Image.fromarray(np.round(a).astype(np.uint8)) for a in (red, dull))
        job, _events = self.paint("film", now, goal)
        d = coats.seen(np.asarray(now), job._layer) - np.asarray(goal, np.float32)
        self.assertLess(np.abs(d).max(2).mean(), 2.7)
        soft = ndimage.uniform_filter(d, (3, 3, 0))
        self.assertLess(max(np.abs(np.diff(soft, axis=0)).max(), np.abs(np.diff(soft, axis=1)).max()), 3)

    def test_the_last_coat_does_not_dot_and_leaves_no_blotch_on_a_wall(self):
        """仕上げは、細かい揺れのある所を触れるだけの点の筆で拾わない（1 本で 4 画素以下しか塗らない筆が 3〜4 割あった）。
        なめらかな壁に広く続く 2〜3 の違いも、一部だけ塗ってしみのように残さない"""
        from scipy import ndimage
        from atelier.dev.pro_flow import coats
        y, x = np.mgrid[0:160, 0:200].astype(np.float32)
        rough = ndimage.gaussian_filter(np.random.default_rng(3).normal(0, 1, (160, 200)), 1)
        wall = np.stack([190 - x * 0.1, 140 - x * 0.1, 120 - y * 0.05], -1)
        goal = wall + (rough * 25 * (x > 110))[..., None]
        now = wall + (2.6 * np.sin(x / 9) * np.sin(y / 11) + rough * 8 * (x > 110))[..., None]
        now, goal = (Image.fromarray(np.clip(np.round(a), 0, 255).astype(np.uint8)) for a in (now, goal))
        job, events = self.paint("film", now, goal)
        strokes = [0]
        for event in events:
            if event[0] == "lift":
                strokes.append(0)
            else:
                strokes[-1] += len(event[2])
        self.assertGreater(len(strokes), 20)
        self.assertLess(np.mean(np.array(strokes) <= 4), 0.05)
        d = coats.seen(np.asarray(now), job._layer) - np.asarray(goal, np.float32)
        blotch = np.abs(ndimage.gaussian_filter(d, (3, 3, 0))).max(2)[8:-8, 8:90]
        self.assertLess(blotch.max(), 1.2)

    def test_a_small_red_part_is_not_dulled_by_the_colors_around_it(self):
        """違いの多くが青と黄の向きにある絵でも、小さい赤い布の色が鈍らない（決まった色の絵の具をそのまま重ねると、赤の向きがずれて
        緑が 4 残った。その場所の違いに合わせて混ぜる）"""
        from atelier.dev.pro_flow import coats
        y, x = np.mgrid[0:160, 0:200].astype(np.float32)
        now = np.stack([150 + x * 0.3, 150 + y * 0.2, 140 + 0 * x], -1)
        goal = now + np.stack([8 * np.sin(x / 25), 8 * np.sin(x / 25), -14 * np.sin(x / 25)], -1)
        cloth = np.s_[60:110, 70:130]
        now[cloth] = (178, 22, 44)
        goal[cloth] = (172, 8, 34)
        now, goal = (Image.fromarray(np.round(a).astype(np.uint8)) for a in (now, goal))
        job, _events = self.paint("film", now, goal)
        d = (coats.seen(np.asarray(now), job._layer) - np.asarray(goal, np.float32))[62:108, 72:128]
        self.assertLess(np.abs(d.mean((0, 1))).max(), 2)
        self.assertLess(np.percentile(np.abs(d).max(2), 95), 4)

    def test_top_up_mends_the_wrong_pixels_without_a_patch_outline(self):
        """描き足しは、違う画素を残さず合わせ、そのまわりに切り貼りの縁を作らない（鈍い所を四角く直すと、直した四角が見えた）"""
        from atelier.dev.pro_flow import brush, coats
        goal = np.full((90, 120, 3), (170, 10, 36), np.uint8)
        now = np.full((90, 120, 3), (176, 21, 42), np.uint8)
        now[40:43, 50:54] = (178, 34, 46)
        now[60, 90] = (178, 32, 46)
        far = np.abs(now.astype(int) - goal).max(2) > brush.FAR
        job, _events = self.paint("film", Image.fromarray(now), Image.fromarray(goal), core=far)
        got = coats.seen(now, job._layer)
        self.assertFalse((np.abs(got - goal).max(2) > brush.FAR).any())
        change = np.abs(got - now).max(2)
        change[far] = 0
        step = max(np.abs(np.diff(change, axis=0))[45:58].max(), np.abs(np.diff(change, axis=1))[:, 58:85].max())
        self.assertLess(step, 4)

    def test_layers_are_followed_after_undo_and_a_locked_stage_is_told(self):
        """止めて、元に戻してからやり直しても続きを描ける。レイヤーをロックされて描ききれなかった工程は、黙って出来たことにしない"""
        from PySide6.QtWidgets import QApplication
        from atelier.dev.pro_flow import brush, stages
        from atelier.dev.pro_flow.stages_window import StagesWindow
        from tests.test_brushtools import window
        app = QApplication.instance() or QApplication([])
        w = window()
        w.closing_checked = True
        self.addCleanup(w.close)
        w.PRO_TOOL_THREADED = False
        told = StagesWindow(w)
        run = brush.draw(w, stages.build(picture().resize((80, 96)), person=False), told._drawn)
        queue = w._pro_tool_queue

        def go(until):
            end = time.monotonic() + 200
            while queue.active() and not until() and time.monotonic() < end:
                queue.step(1 / 60)
                if queue.wait_reason():
                    time.sleep(0.002)
        go(lambda: queue.current == "影" and queue.player.job._laid > 20)
        w.stop()
        app.processEvents()
        w.canvas.undo()
        self.assertFalse(run.can_go_on())
        w.canvas.redo()
        self.assertTrue(run.can_go_on())
        run.live["影"].locked = True
        brush.go_on(w)
        go(lambda: False)
        self.assertEqual(list(run.unfinished()), ["影"])
        self.assertIn("描ききれなかった工程: 影", told.state.text())

    def test_the_brush_stops_when_its_layer_is_locked(self):
        """描いている途中でレイヤーをロックされたら、そこから先は 1 画素も置かず、次の工程へ進む"""
        from PySide6.QtWidgets import QApplication
        from atelier.dev.pro_flow import brush, stages
        from tests.test_brushtools import window
        QApplication.instance() or QApplication([])
        w = window()
        w.closing_checked = True
        self.addCleanup(w.close)
        w.PRO_TOOL_THREADED = False
        run = brush.draw(w, stages.build(picture().resize((80, 96)), person=False)[5:])
        queue = w._pro_tool_queue

        def go(until):
            end = time.monotonic() + 100
            while queue.active() and not until() and time.monotonic() < end:
                queue.step(1 / 60)
                if queue.wait_reason():
                    time.sleep(0.002)
        go(lambda: queue.current == "下塗り" and queue.player.job is not None and queue.player.job._laid > 500)
        run.live["塗り"].locked = True
        held = run._pixels(run.live["塗り"]).copy()
        self.assertTrue(0 < (held[..., 3] > 0).mean() < 1)
        go(lambda: run.settled)
        self.assertTrue((run._pixels(run.live["塗り"]) == held).all())
        self.assertEqual(list(run.unfinished()), ["下塗り"])
        w.stop()

    def start(self, steps):
        """steps を窓の筆で描き始める。返りは (窓, 工程の窓, Run, until が真になるまで進める関数)"""
        from PySide6.QtWidgets import QApplication
        from atelier.dev.pro_flow import brush
        from atelier.dev.pro_flow.stages_window import StagesWindow
        from tests.test_brushtools import window
        QApplication.instance() or QApplication([])
        w = window()
        w.closing_checked = True
        self.addCleanup(w.close)
        w.PRO_TOOL_THREADED = False
        told = StagesWindow(w)
        run = brush.draw(w, steps, told._drawn)
        queue = w._pro_tool_queue

        def go(until=lambda: False):
            end = time.monotonic() + 200
            while queue.active() and not until() and time.monotonic() < end:
                queue.step(1 / 60)
                if queue.wait_reason():
                    time.sleep(0.002)
        return w, told, run, go

    def test_a_line_stage_stops_when_locked_and_go_on_draws_the_rest(self):
        """線の道具も、レイヤーをロックされたら止まり、描ききれなかった工程として知らせる。続きは、引いていない線だけを同じ太さで引き、
        清書のあとで隠した下描きはまた隠す"""
        from atelier.dev.pro_flow import brush, stages
        steps = stages.build(picture().resize((80, 96)), person=False)
        w, told, run, go = self.start(steps)
        queue = w._pro_tool_queue
        go(lambda: queue.current == "アタリ" and queue.player.strokes_done >= 3 and queue.player.phase == "travel")
        run.live["アタリ"].locked = True
        held = run._pixels(run.live["アタリ"]).copy()
        go(lambda: queue.current != "アタリ")
        self.assertTrue((run._pixels(run.live["アタリ"]) == held).all())
        go()
        self.assertIn("描き終わりました", told.state.text())
        self.assertIn("描ききれなかった工程: アタリ", told.state.text())
        self.assertFalse(run.live["アタリ"].visible)
        others = {k: run._pixels(x).copy() for k, x in run.live.items() if k != "アタリ"}
        brush.go_on(w)   # ロックしたまま続きを押しても、また断られるだけで、引いていない線を忘れない
        go()
        self.assertEqual(list(run.unfinished()), ["アタリ"])
        run.live["アタリ"].locked = False
        self.assertIs(brush.go_on(w), run)
        go()
        self.assertEqual(run.unfinished(), {})
        self.assertFalse(run.can_go_on())
        self.assertIn("最後まで描きました", told.state.text())
        self.assertFalse(run.live["アタリ"].visible)
        for kind, before in others.items():
            self.assertTrue((run._pixels(run.live[kind]) == before).all(), kind)
        have = run._pixels(run.live["アタリ"]).astype(int)
        self.assertGreater((have[..., 3] > 0).sum(), 1.2 * (held[..., 3] > 0).sum())
        _w, _told, whole, go = self.start([s for s in steps if s.name == "アタリ"])   # 止めずに引いた線と同じになる（かすれた線で埋めない）
        go()
        self.assertLess(np.abs(whole._pixels(whole.live["アタリ"]).astype(int) - have).max(), 12)

    def test_a_refused_color_stage_is_recorded_and_go_on_fills_it(self):
        """色の工程の途中でロックするか隠すと、残りは最後まで描き、「止めました」とは言わない。待つ側はその工程の終わりで放す。
        続きは描ききれなかった工程を描き、上に描いた物を消さずに、元の絵へ合わせる"""
        from atelier.dev.pro_flow import brush, stages
        goal = picture().resize((80, 96))
        steps = stages.build(goal, person=False)[5:]
        names = [s.name for s in steps]
        for name, how in (("影", "locked"), ("影", "hidden"), ("下塗り", "locked")):
            with self.subTest(name=name, how=how):
                w, told, run, go = self.start(steps)
                queue, waits = w._pro_tool_queue, list(run.waiting)
                self.assertEqual(len(waits), len(steps))
                kind = next(s.layer for s in steps if s.name == name)
                go(lambda: queue.current == name and queue.player.job._laid > 20)
                layer = run.live[kind]
                layer.locked, layer.visible = how == "locked", how != "hidden"
                at = names.index(name)
                go(lambda: queue.current in names[at + 1:])
                self.assertTrue(waits[at].is_set())
                self.assertFalse(waits[-1].is_set())
                go()
                self.assertFalse(run.stopped())
                self.assertIn("描き終わりました", told.state.text())
                self.assertEqual(list(run.unfinished()), [name])
                before = {k: run._pixels(x)[..., 3].copy() for k, x in run.live.items()}
                layer.locked, layer.visible = False, True
                w.canvas.rebuild()
                self.assertIs(brush.go_on(w), run)
                go()
                self.assertEqual(run.unfinished(), {})
                self.assertFalse(run.can_go_on())
                self.assertIn("最後まで描きました", told.state.text())
                for k, alpha in before.items():
                    self.assertTrue((run._pixels(run.live[k])[..., 3] >= alpha).all(), k)
                if how == "locked":
                    self.assertGreater((run._pixels(layer)[..., 3] > 0).sum(), 1.5 * (before[kind] > 0).sum())
                d = np.abs(np.asarray(run._look(), int) - np.asarray(goal)).max(2)
                self.assertLess(d.mean(), 3)
                # 面の境に 1〜2 画素だけ残った違いは、一番細い筆の丸より小さい。点の筆で拾わず、残った数を隠さずに伝える
                self.assertLess((d > brush.FAR).mean(), 0.002)
                self.assertEqual(sum(px for n, _s, px in run.left() if n == "仕上げ"), int((d > brush.FAR).sum()))

    def test_window_paints_to_the_end_and_can_stop_go_on_and_undo(self):
        """窓の筆が構図ラフから仕上げまで描き、止めた所から続けられ、元に戻す 1 回で前の絵に戻る"""
        from PySide6.QtWidgets import QApplication
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.dev.pro_flow import brush, stages
        from tests.test_brushtools import window
        app = QApplication.instance() or QApplication([])
        w = window()
        w.closing_checked = True
        self.addCleanup(w.close)
        w.PRO_TOOL_THREADED = False
        goal = picture().resize((80, 96))
        before, size = w.canvas.flatten(), w.canvas.size_px()
        ends = []
        run = brush.draw(w, stages.build(goal, person=False), lambda run, stopped: ends.append(stopped))
        queue = w._pro_tool_queue

        def go(until):
            end = time.monotonic() + 200
            while queue.active() and not until() and time.monotonic() < end:
                queue.step(1 / 60)
                if queue.wait_reason():
                    time.sleep(0.002)
        self.assertEqual(queue.waiting(), 11 - (queue.current is not None))   # 画面の「あと N 工程」が工程の数と合う
        go(lambda: queue.current == "下塗り" and queue.player.job.progress() and queue.player.job.progress()[1] > 0.05)   # 紙を覆い終える前（覆うのは進みの初めの 1 割ほど）
        w.stop()
        self.assertEqual(ends, [True])
        self.assertFalse(queue.active())
        self.assertTrue(run.can_go_on())
        part = np.asarray(run._pixels(run.live["塗り"]))[..., 3].copy()
        self.assertTrue(0 < (part > 0).mean() < 1)
        self.assertIs(brush.go_on(w), run)
        go(lambda: False)
        self.assertEqual(ends, [True, False])
        self.assertEqual(queue.failures, [])
        self.assertFalse(run.can_go_on())
        self.assertTrue((run._pixels(run.live["塗り"])[..., 3] >= part).all())   # 続きは、描いた所を消さない
        got = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB")).astype(int)
        d = np.abs(got - np.asarray(goal)).max(2)
        self.assertLess(d.mean(), 3)
        self.assertEqual(sum(px for _n, _s, px in run.left() if _n == "仕上げ"), int((d > brush.FAR).sum()))   # 残った違いを隠さない
        w.canvas.undo()
        app.processEvents()
        self.assertEqual(w.canvas.size_px(), size)
        self.assertEqual(w.canvas.flatten(), before)


if __name__ == "__main__":
    unittest.main()
