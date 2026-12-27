"""線を読む模型の濃さの図から、なぞれるストロークを作る所の試験（模型は使わず、形の分かっている図を渡す）"""
import unittest

import numpy as np
from PIL import Image

from atelier.dev.pro_flow import (eye_shape, figure_edge, line_borders, line_eyes, line_paths, line_pens, line_rule, line_sort, line_support,
                                  model_lines, pencil_tone, read_lines, shade_lines)


def ring(size=480, radius=160, gap=False):
    """細い丸の線の濃さ（0〜1）。gap なら右側を少しだけ薄くする（切れ目の間にも濃さは残る）"""
    y, x = np.mgrid[:size, :size] - size / 2 + 0.5
    d = np.exp(-((np.hypot(x, y) - radius) / 3) ** 2).astype(np.float32)
    if gap:
        d[(x > 0) & (np.abs(y) < 14)] *= 0.12
    return d


def drawn(dark):
    """濃さの図を、灰色の紙に描いた線の絵にする"""
    return Image.fromarray(np.uint8(np.repeat((210 - 170 * dark)[..., None], 3, 2)))


ALL = np.ones((480, 480), np.float32)


class ModelLines(unittest.TestCase):
    def test_a_ring_with_a_faint_part_is_one_smooth_line_on_the_centre(self):
        paths = model_lines.trace_furrows(drawn(ring(gap=True)), ALL)
        self.assertEqual(len(paths), 1)
        p = paths[0][0]
        self.assertLess(np.abs(np.hypot(*(p - 239.5).T) - 160).max(), 0.5)
        self.assertGreater(np.hypot(*np.diff(p, axis=0).T).sum(), 0.98 * 2 * np.pi * 160)

    def test_no_line_on_blank_paper(self):
        self.assertEqual(model_lines.trace_furrows(drawn(0 * ALL), ALL, 0 * ALL), [])
        self.assertEqual(shade_lines.shadow_lines(Image.new("RGB", (120, 90), "white"), [], 2), [])

    def test_a_line_only_the_models_read_is_drawn_on_its_centre(self):
        # 光る物の縁。暗い筋は無いが、模型の図には輪が出ている
        read = ring()
        read[:, 24:32] = 1   # 絵の縁の線は、模型が読んでも引かない
        read[100:380, 236:244] = 1   # 絵に何も無い所の線も引かない
        y, x = np.mgrid[:480, :480] - 239.5
        light = drawn(0.3 * (np.hypot(x, y) < 160))
        paths = model_lines.trace_furrows(light, ALL, read)
        self.assertEqual(len(paths), 1)
        self.assertLess(np.abs(np.hypot(*(paths[0][0] - 239.5).T) - 160).max(), 0.5)

    def test_strokes_thin_out_at_both_ends(self):
        d = np.zeros((480, 480), np.float32)
        d[236:244, 60:420] = 1
        made = line_pens.strokes(model_lines.trace_furrows(drawn(d), ALL), Image.new("RGB", (120, 120), "white"), 4)
        self.assertEqual(len(made), 1)
        press = [q[2] for q in made[0]["points"]]
        self.assertLess(max(press[0], press[-1]), 0.5 * max(press))

    def test_a_clear_mouth_near_hair_stays_and_a_faint_scrap_goes(self):
        y, x = np.mgrid[:480, :480]
        dark = np.exp(-((x - 200) / 3.0) ** 2) + np.exp(-((x - 300) / 3.0) ** 2)
        for row, deep in ((160, 1.0), (320, 0.15)):
            dark += deep * np.exp(-((y - row) / 3.0) ** 2) * (np.abs(x - 250) < 27)
        paths = model_lines.trace_furrows(drawn(np.clip(dark, 0, 1).astype(np.float32)), ALL)
        rows = sorted(round(float(p[:, 0].mean())) for p, _b in paths if 215 < p[:, 1].mean() < 285)
        self.assertEqual(rows, [160])
        # 目の点から見て鼻と口のある所の短い線は、薄くても残す
        mouth = line_eyes.nose_and_mouth({"right_eye": (47, 60), "left_eye": (77, 60)}, 4)
        self.assertLess(np.hypot(*(mouth[0] - (320, 250))), mouth[1])
        paths = model_lines.trace_furrows(drawn(np.clip(dark, 0, 1).astype(np.float32)), ALL, face=mouth)
        self.assertTrue([p for p, _b in paths if abs(p[:, 0].mean() - 320) < 3 and abs(p[:, 1].mean() - 250) < 8])

    def test_a_small_nose_dark_in_the_middle_stays(self):
        """点のような鼻は、端が薄くて全体の濃さの真ん中が低くても残す"""
        y, x = np.mgrid[:480, :480]
        deep = np.where((x == 250) & (abs(y - 320) < 12), np.maximum(0.2, 1.4 * np.exp(-((y - 320) / 5.0) ** 2)), 0).astype(np.float32)
        none = np.zeros_like(deep)
        mouth = line_eyes.nose_and_mouth({"right_eye": (47, 60), "left_eye": (77, 60)}, 4)
        for face, left in ((mouth, 1), (None, 0)):   # 同じ点でも、顔の外では切れ端として外す
            self.assertEqual(len(model_lines._follow(deep, none, none, deep > 0, deep, deep, 0.38, 0.13, 5.0, 2.0, face)), left)

    def test_a_furrow_the_models_did_not_read_is_not_drawn(self):
        self.assertEqual(model_lines.trace_furrows(drawn(ring()), 0 * ALL), [])

    def test_a_black_eye_is_filled_and_keeps_its_light(self):
        y, x = np.mgrid[:1200, :1200]
        a = np.full((1200, 1200, 3), 190, np.uint8)
        a[np.hypot(x - 240, y - 240) < 48] = 4
        a[np.hypot(x - 222, y - 222) < 9] = 250
        dark = eye_shape.black_dots(Image.fromarray(a), 4)
        self.assertTrue(dark[260, 260])
        self.assertFalse(dark[222, 222] or dark[100, 100])
        a[:480, :480][np.hypot(x - 222, y - 222)[:480, :480] < 9] = 4   # 中に光の無い黒い丸は、耳や暗いすき間かもしれないので塗らない
        self.assertFalse(eye_shape.black_dots(Image.fromarray(a), 4).any())

    def test_a_soft_edge_of_a_thing_is_one_line_and_a_shade_on_a_limb_is_not(self):
        from scipy import ndimage as nd
        a = np.full((960, 960, 3), (150.0, 120, 95))
        a[160:640, 160:800] = (245, 215, 165)   # ぼけた光の窓。暗い筋も、網の図の線も無い
        a[700:900, 300:600] = (245, 215, 200)   # 肌の色の足
        a[700:900, 440:600] = (215, 170, 150)   # 足の中の影
        a = Image.fromarray(np.uint8(nd.gaussian_filter(a, (6, 6, 0))))
        paths = model_lines.trace_furrows(a, np.ones((960, 960), np.float32), np.zeros((960, 960), np.float32), person=True)
        at = np.concatenate([p for p, _b in paths])
        for y in (160, 640):   # 窓の上と下の辺が、端から端まである
            on = at[np.abs(at[:, 0] - y) < 8, 1]
            self.assertTrue(len(on) and np.ptp(on) > 0.85 * 640, y)
        self.assertFalse(((np.abs(at[:, 1] - 440) < 10) & (at[:, 0] > 720) & (at[:, 0] < 880)).any())

    def test_three_line_stages_share_one_shape_and_add_nothing(self):
        # 目が 2 つあり、切れ目の薄い輪郭が 1 本につながった絵。線画・清書・ラフは、描いてある所から離れない
        from scipy import ndimage as nd
        dark = ring(960, 400, gap=True)
        big = np.asarray(drawn(dark)).copy()
        y, x = np.mgrid[:960, :960]
        eyes = [(320, 440), (640, 440)]
        for cx, cy in eyes:
            big[np.hypot(x - cx, y - cy) < 40] = 6
            dark[np.hypot(x - cx, y - cy) < 40] = 1
        big = Image.fromarray(big)
        got = read_lines.from_map(big.resize((240, 240), 4), big, np.asarray(Image.fromarray(dark).resize((480, 480), 4)),
                                  {"left_eye": (160, 110), "right_eye": (80, 110)}, True)
        far = nd.distance_transform_edt(dark < 0.05)
        for name, made in (("清書", got.clean), ("線画", got.pen), ("描き込みラフ", got.rough)):
            at = np.array([q[:2] for s in made for q in s["points"]]) * 4
            self.assertLess(far[at[:, 1].astype(int).clip(0, 959), at[:, 0].astype(int).clip(0, 959)].max() / 4, 2.5, name)
            for cx, cy in eyes:
                self.assertTrue((np.hypot(*(at - (cx, cy)).T) < 48).any(), name)
        self.assertEqual([[q[:2] for q in s["points"]] for s in got.pen], [[q[:2] for q in s["points"]] for s in got.clean])
        rim = [s for s in got.clean if s["what"] != "まつ毛"]
        self.assertGreater(max(np.hypot(*np.diff([q[:2] for q in s["points"]], axis=0).T).sum() for s in rim), 0.95 * 2 * np.pi * 100)

    def test_a_wrong_weight_is_not_used_and_the_picture_is_still_made(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from atelier.dev.pro_flow import line_net, stages
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "from.bin"
            fake.write_bytes(b"other")
            with self.assertRaises(ValueError):
                line_net.take(fake.as_uri(), Path(d) / "w.pth", line_net.SHA)
            self.assertEqual([f.name for f in Path(d).iterdir()], ["from.bin"])   # 違う物を残さない
            from atelier.files import pause_keep
            gone = (Path(d) / "none.bin").as_uri()
            with mock.patch.object(pause_keep, "ROOT", Path(d) / "paused"), mock.patch("time.sleep"), self.assertRaises(Exception):
                line_net.take(gone, Path(d) / "w.pth", line_net.SHA)
            self.assertFalse(list(Path(d).glob("paused/*")))   # 頼んでいない取得を「再開」に並べない
            lacking = []
            picture = drawn(ring()).resize((160, 160), 1)
            with mock.patch.object(line_net, "widen", lambda _p: line_net.take(fake.as_uri(), Path(d) / "c.pth", line_net.WIDEN_SHA)):
                got = stages.build(picture, person=False, lacking=lacking)
        self.assertEqual(len(lacking), 1)
        self.assertEqual(got[-1].seen.tobytes(), picture.tobytes())
        self.assertTrue(got[4].strokes)


def path(*points):
    """折れ線の道（4 倍の絵の画素）と、その濃さと太さ"""
    p = line_paths.resample(np.array(points, float))
    return p, np.tile([1.0, 6.0], (len(p), 1))


class FinishedLines(unittest.TestCase):
    """選んだ線を、人が清書した線にそろえる所"""

    def test_a_straight_edge_is_one_line_but_nothing_is_drawn_where_nothing_is_seen(self):
        lab = np.full((200, 300, 3), (80, 0, 0), np.float32)
        lab[100:, :200] = (30, 0, 0)   # 左から 200 画素まで続く棚の縁。その先には何も無い
        pieces = [path((398, 40), (398, 300)), path((399, 380), (398, 700)), path((398, 1000), (398, 1100))]
        body = np.zeros((200, 300), bool)
        got = sorted(line_rule.rule(pieces, lab), key=lambda v: v[0][:, 1].min())
        self.assertEqual(len(got), 2)
        self.assertLess(got[0][0][:, 1].min(), 20)
        self.assertLess(abs(got[0][0][:, 1].max() - 800), 24)
        body[:, 120:160] = True   # 人物の後ろを通る線は、人物の手前で止まる
        ruled = max(line_rule.rule(pieces, lab, body=body), key=lambda v: len(v[0]))[0]
        self.assertFalse(((ruled[:, 1] > 490) & (ruled[:, 1] < 630)).any())

    def test_a_gap_in_the_outline_of_a_figure_is_closed(self):
        y, x = np.mgrid[:200, :200] - 99.5
        body = np.hypot(y, x) < 60
        lab = np.where(body[..., None], (20, 0, 0), (45, 0, 0)).astype(np.float32)
        turn = np.linspace(0.6, 2 * np.pi - 0.6, 1500)   # 右側が抜けた丸
        ring = np.stack([99.5 + 60 * np.sin(turn), 99.5 + 60 * np.cos(turn)], 1) * 4 + 1.5
        paths = [(ring, np.tile([1.0, 6.0], (len(ring), 1)))]
        more = figure_edge.with_rim(paths, body, lab)[1:]
        self.assertEqual(len(more), 1)
        self.assertLess(np.abs(np.hypot(*(more[0][0] / 4 - 99.8).T) - 60).max(), 2.5)
        self.assertGreater(np.ptp(more[0][0][:, 0]) / 4, 55)
        self.assertEqual(len(figure_edge.with_rim(paths, body, 0 * lab)), 1)   # 色の変わらない所には足さない

    @staticmethod
    def brow_face():
        """肌の上の 2 つの眉と目。右の眉の外側の半分には、前髪の縦の筋がかかる"""
        from PIL import ImageDraw
        sheet = Image.new("RGB", (800, 800), (250, 225, 205))
        pen = ImageDraw.Draw(sheet)
        for x in (280, 520):
            pen.arc((x - 90, 290, x + 90, 410), 215, 325, fill=(110, 70, 55), width=12)
            pen.arc((x - 45, 370, x + 45, 450), 190, 350, fill=(20, 15, 20), width=10)
        for x in range(540, 640, 20):
            pen.line((x, 100, x + 12, 420), fill=(150, 110, 90), width=4)
        return sheet.resize((200, 200), 4), {"right_eye": (70, 103), "left_eye": (130, 103)}

    def test_a_brow_is_read_as_one_smooth_line_even_under_the_hair(self):
        from atelier.dev.pro_flow import brow_lines, eye_shape
        picture, points = self.brow_face()
        black = np.asarray(picture.convert("L")) < 60
        got = brow_lines.read(picture, eye_shape.eyes_of(points), black)
        self.assertEqual(len(got), 2)
        for q, wide in got:
            self.assertGreater(np.ptp(q[:, 1]), 12)
            self.assertLess(np.abs(np.hypot((q[:, 0] - 87.5) / 14.0, (q[:, 1] - (70 if q[:, 1].mean() < 100 else 130)) / 21.5) - 1).max(), 0.35)
            self.assertLess(np.median(wide), 8)
        plain = Image.new("RGB", (200, 200), (250, 225, 205))
        self.assertEqual(brow_lines.read(plain, eye_shape.eyes_of(points), black), [])   # 眉の無い所には引かない

    def test_the_old_edges_of_a_read_brow_go_and_the_hair_across_it_stays(self):
        q = np.stack([np.full(60, 72.0), np.linspace(50, 90, 60)], 1)
        edge, hair = path((282, 210), (282, 350)), path((180, 300), (400, 300))
        got = line_eyes.without_brows([edge, hair], [(q, np.full(60, 3.0))], 4)
        self.assertEqual(len(got), 1)
        self.assertGreater(np.ptp(got[0][0][:, 0]), 200)
        stroke = line_eyes.brow_strokes([(q, np.full(60, 3.0))], 60)[0]
        press = [p[2] for p in stroke["points"]]
        self.assertLess(max(press[0], press[-1]), 0.4)
        self.assertGreater(stroke["width"], 2)

    def test_small_scraps_in_the_eye_go(self):
        picture = Image.new("RGB", (200, 200), (250, 225, 205))
        points = {"right_eye": (70, 100), "left_eye": (130, 100)}
        self.assertEqual(len(line_eyes.calm_eyes([path((400, 270), (400, 284)), path((370, 240), (360, 320))], picture, points, 4)), 1)

    def test_dots_of_a_nose_and_mouth_come_back_but_the_edge_of_a_shine_does_not(self):
        from PIL import ImageDraw
        sheet = Image.new("RGB", (800, 800), (250, 225, 205))
        pen = ImageDraw.Draw(sheet)
        for x in (385, 415):
            pen.ellipse((x - 6, 560, x + 6, 572), fill=(190, 140, 125))
        pen.ellipse((385, 470, 405, 510), fill=(255, 252, 248))   # 鼻の光。縁の片側だけが明るい
        picture, points = sheet.resize((200, 200), 4), {"right_eye": (70, 100), "left_eye": (130, 100)}
        got = line_eyes.lost_marks(picture, points, [], 4)
        self.assertEqual(len(got), 2)
        for q, _wide in got:
            self.assertLess(abs(q[:, 0].mean() - 141), 1.5)
        self.assertEqual(line_eyes.lost_marks(picture, points, [path((566, 360), (566, 440))], 4), [])   # もう線のある所には足さない

    def test_the_corner_of_an_open_mouth_is_closed(self):
        from atelier.dev.pro_flow import model_lines
        up, low = path((500, 340), (500, 460)), path((530, 350), (508, 456))
        got = model_lines._shut_corners([up, low], (np.array([500.0, 400.0]), 100.0))
        ends = [p[k] for p, _b in got for k in (0, -1)]
        self.assertLess(min(np.hypot(*(ends[i] - ends[j])) for i in (0, 1) for j in (2, 3)), 0.5)
        self.assertGreater(min(np.hypot(*(ends[i] - ends[j])) for i, j in ((0, 2),)), 20)   # 大きく離れた端は閉じない

    def test_the_back_of_a_white_bird_before_green_leaves_gets_an_outline(self):
        from atelier.dev.pro_flow import line_borders
        y, x = np.mgrid[:800, :800]
        sheet = np.where((np.hypot(y - 420, x - 400) < 230)[..., None], (250, 248, 246), (150, 185, 90)).astype(np.uint8)
        got = line_borders.with_borders([], Image.fromarray(sheet))
        every = np.concatenate([p for p, _b in got])
        self.assertLess(np.abs(np.hypot(*(every - (420, 400)).T) - 230).max(), 12)
        self.assertGreater(len(every), 900)

    def test_an_outlined_ornament_in_the_hair_stays_and_the_shine_goes(self):
        from scipy import ndimage as nd
        y, x = np.mgrid[:200, :200]
        a = np.full((200, 200, 3), (120.0, 115, 125))
        a[130:] = (240, 215, 200)
        rings = []
        for cx, wall in ((75, False), (125, True)):
            far = np.hypot(y - 85, x - cx)
            a[far < 9] = (225, 222, 230)
            if wall:   # 髪飾りには、髪より暗い縁取りがある
                a[(far >= 8) & (far < 12)] = (45, 40, 50)
            turn = np.linspace(0, 2 * np.pi, 240)
            rings.append((np.stack([85 + 9.5 * np.sin(turn), cx + 9.5 * np.cos(turn)], 1) * 4 + 1.5, np.ones((240, 2))))
        picture = Image.fromarray(np.uint8(nd.gaussian_filter(a, (0.6, 0.6, 0)))).resize((800, 800), 3)
        got = line_sort.no_shine(rings, picture, (np.array([640.0, 400.0]), 0.42 * 4 * 70), 2.0)
        self.assertEqual({round(p[:, 1].mean() / 4 / 25) for p, _b in got}, {5})
        rim = np.zeros((200, 200), bool)
        rim[:, 86:] = True   # つやに見えても、人物の外の輪郭に乗る線は残す
        rim[:, :74] = False
        self.assertGreater(len(line_sort.no_shine(rings[:1], picture, (np.array([640.0, 400.0]), 0.42 * 4 * 70), 2.0, rim)), 0)

    def test_a_finger_before_a_pillar_is_not_cut_by_the_pillar(self):
        lab = np.full((200, 300, 3), (80, 0, 0), np.float32)
        lab[:146, 150:] = (45, 5, 5)   # 指の後ろまで続く柱
        pillar, finger = path((20, 598), (560, 598)), path((430, 636), (640, 580))
        got = line_rule.rule([pillar, finger], lab)
        self.assertTrue(any(np.ptp(p[:, 1]) > 50 and len(p) == len(finger[0]) for p, _b in got))
        self.assertLess(max(p[:, 0].max() for p, _b in got if np.ptp(p[:, 1]) < 6), 590)

    def test_an_edge_between_skin_and_skin_is_not_an_outline(self):
        body = np.zeros((200, 200), bool)
        body[:, :100] = True   # 手のひらの途中で、人物を分け損ねた
        lab = np.where(body[..., None], (85, 12, 14), (80, 16, 16)).astype(np.float32)
        ends = [path((8, 380), (24, 420)), path((776, 380), (790, 420))]
        self.assertGreater(len(figure_edge.with_rim(ends, body, lab)), 2)
        self.assertEqual(len(figure_edge.with_rim(ends, body, lab, 4.0, np.ones((200, 200), np.float32))), 2)

    def test_a_soft_shade_of_cloth_is_not_an_outline(self):
        from scipy import ndimage as nd
        body = np.zeros((200, 200), bool)
        body[:, :100] = True   # 服の丸みの陰を、人物の縁と分け損ねた
        lab = np.where(body[..., None], (75, 2, 2), (45, 2, 2)).astype(np.float32)
        ends = [path((8, 380), (24, 420)), path((776, 380), (790, 420))]
        self.assertGreater(len(figure_edge.with_rim(ends, body, lab)), 2)
        soft = nd.gaussian_filter(lab, (0, 4, 0))
        self.assertEqual(len(figure_edge.with_rim(ends, body, soft)), 2)

    def test_a_gap_is_joined_only_where_the_same_line_goes_on(self):
        lab = np.full((100, 200, 3), (80.0, 0, 0))
        lab[49:51, 20:180] = (30, 0, 0)   # 左から右まで続く線
        a, b = path((198, 80), (198, 360))[0], path((198, 440), (198, 720))[0]
        dark = np.full((400, 800), 0.5, np.float32)   # 跡の濃さは、どこでも同じ
        def joined(lab):
            check = line_support.same_line(line_support.softened(lab), 4)
            return len(line_paths.bridge([a, b], dark, 120, 0.2, check=check))
        self.assertEqual(joined(lab), 1)
        lab[49:51, 94:108] = (80, 0, 0)   # 間に何も描かれていない
        self.assertEqual(joined(lab), 2)

    def test_a_ruled_line_that_grows_faint_is_still_one_line(self):
        lab = np.full((100, 200, 3), (30.0, 0, 0))
        lab[49:51, 20:180] = (24, 0, 0)
        lab[49:51, 92:108] = (28.6, 0, 0)   # 暗い所で、同じ線が薄くなる
        q = np.stack([np.full(151, 49.5), np.arange(25.0, 176)], 1)
        self.assertTrue(line_support.goes_on(q, 60, 90, line_support.softened(lab)))
        lab[49:51, 92:108] = (30, 0, 0)
        self.assertFalse(line_support.goes_on(q, 60, 90, line_support.softened(lab)))

    def test_the_rim_of_a_lip_stays_where_a_shadow_falls_across_the_face(self):
        y, x = np.mgrid[:800, :800] / 4
        face, frame = (np.array([400.0, 400.0]), 120.0), path((20, 20), (20, 780))
        lab = np.full((800, 800, 3), (80, 10, 14), np.float32)
        lab[x > 112] = (52, 14, 14)   # 顔の片側に落ちた影
        lab[(y > 105) & (y < 113) & (np.abs(x - 100) < 22)] = (55, 42, 24)   # 影とつながる唇
        lab[18:23] = (20, 0, 0)
        rim = path((420, 325), (420, 440))
        self.assertEqual(len(line_sort.no_shades([rim, frame], lab, 4, face=face)), 2)

    def test_the_coloured_eye_of_an_animal_is_drawn_in_lines_and_a_berry_is_not(self):
        from scipy import ndimage as nd
        y, x = np.mgrid[:960, :960]
        a = np.full((960, 960, 3), (120.0, 135, 170))
        for cx, pupil in ((250, True), (700, False)):
            r = np.hypot(y - 480, x - cx)
            a[r < 64] = (235, 170, 20)
            if pupil:
                a[r < 24] = (15, 10, 10)
                a[np.hypot(y - 468, x - cx + 10) < 8] = 255
        dark, irises, rings = eye_shape.read_beasts(Image.fromarray(np.uint8(nd.gaussian_filter(a, (1.5, 1.5, 0)))), 4)
        self.assertEqual(len(irises), 1)
        rim = max((q for q, _w in rings), key=len)
        self.assertLess(np.abs(np.hypot(rim[:, 0] - 480, rim[:, 1] - 250) - 64).max(), 5)
        self.assertGreater(len(rings), 1)   # 瞳孔か光も、線で引く
        self.assertFalse(dark.any())   # 瞳の中は塗らない

    def test_the_edge_of_a_shadow_over_the_nose_goes_and_an_open_mouth_stays(self):
        y, x = np.mgrid[:800, :800] / 4
        face, frame = (np.array([400.0, 400.0]), 120.0), path((20, 20), (20, 780))   # frame は、顔から離れた別の線
        shade = np.full((800, 800, 3), (80, 14, 16), np.float32)
        shade[y > x * 0.3 + 72] = (68, 16, 18)   # 顔を斜めに横切って落ちた影
        shade[18:23] = black = (20, 0, 0)
        line = path((390, 340), (406, 394))
        self.assertEqual(len(line_sort.no_shades([line, frame], shade, 4, face=face)), 1)
        mouth = np.full((800, 800, 3), (80, 14, 16), np.float32)
        mouth[((y - 108) / 9) ** 2 + ((x - 100) / 14) ** 2 < 1] = (62, 26, 18)   # 開いた口の中
        mouth[18:23] = black
        turn = np.linspace(-2.4, -0.7, 60)
        lip = path(*np.stack([4 * (108 + 9 * np.sin(turn)), 4 * (100 + 14 * np.cos(turn))], 1))
        self.assertEqual(len(line_sort.no_shades([lip, frame], mouth, 4, face=face)), 2)

    def test_only_the_black_upper_lid_is_filled_not_red_lashes_or_a_deep_violet_iris(self):
        from scipy import ndimage as nd
        y, x = np.mgrid[:480, :800]
        a = np.full((480, 800, 3), (240.0, 215, 200))
        for cx in (260, 540):
            a[np.hypot(y - 240, x - cx) < 44] = (40, 15, 80)
            a[(np.abs(y - 196) < 9) & (np.abs(x - cx) < 70)] = 12
            a[(np.abs(y - 300) < 7) & (np.abs(x - cx) < 60)] = (150, 15, 25)   # 赤い下まつ毛
        picture = Image.fromarray(np.uint8(nd.gaussian_filter(a, (2, 2, 0))))
        dark = eye_shape.read(picture, 4, {"right_eye": (65, 60), "left_eye": (135, 60)})[0]
        self.assertEqual(int(dark[290:312].sum()), 0)
        self.assertGreater(dark[192:200, 200:320].mean(), 0.9)
        self.assertEqual(int(dark[220:280, 230:290].sum()), 0)   # 濃くても色のある瞳は、線で引く

    def test_a_folded_edge_near_the_frame_is_drawn_on_both_sides(self):
        y, x = np.mgrid[:200, :400]
        a = np.full((200, 400, 3), (150, 170, 200), np.uint8)
        a[((y - 175) / 20) ** 2 + ((x - 200) / 170) ** 2 < 1] = (215, 235, 250)   # 絵の下の縁のきわまである台
        got = line_borders.with_borders([], Image.fromarray(a).resize((1600, 800), 3))
        every = np.concatenate([p for p, _b in got]) / 4
        self.assertGreater(np.ptp(every[every[:, 0] < 170][:, 1]), 200)
        self.assertGreater(np.ptp(every[every[:, 0] > 182][:, 1]), 200)

    def test_two_eyes_alike_are_drawn_alike(self):
        y, x = np.mgrid[:240, :400]
        light = np.full((240, 400), 235.0)
        for cx in (130, 270):
            light[np.hypot(y - 120, x - cx) < 22] = 85
            light[(np.abs(y - 100) < 4) & (np.abs(x - cx) < 34)] = 8
        light[np.hypot(y - 124, x - 270) < 6] = 10   # 片目だけ、瞳孔の縁がはっきりしている
        picture = Image.fromarray(np.uint8(np.repeat(light[..., None], 3, 2)))
        shape, _blobs, rings = eye_shape.read(picture, 1, {"right_eye": (130, 120), "left_eye": (270, 120)})
        left, right = shape[:, :200].sum(), shape[:, 200:].sum()
        self.assertGreater(left, 300)
        self.assertLess(abs(right - left), 0.2 * left)
        sides = [q[:, 1].mean() < 200 for q, _w in rings]
        self.assertEqual((sides.count(True), sides.count(False)), (1, 1))   # 片目だけに瞳孔を引かない

    def test_an_iris_as_black_as_the_lid_is_filled_and_keeps_its_light(self):
        y, x = np.mgrid[:480, :800]
        for tone in (14, 110):   # まぶたの線と同じくらい黒い瞳と、灰色の瞳
            light = np.full((480, 800), 235.0)
            for cx in (260, 540):
                light[np.hypot(y - 240, x - cx) < 44] = tone
                light[np.hypot(y - 226, x - cx + 12) < 9] = 250
                light[(np.abs(y - 196) < 9) & (np.abs(x - cx) < 70)] = 8
            picture = Image.fromarray(np.uint8(np.repeat(light[..., None], 3, 2)))
            shape = eye_shape.read(picture, 4, {"right_eye": (65, 60), "left_eye": (135, 60)})[0]
            for cx in (260, 540):
                self.assertEqual(bool(shape[240:270, cx - 15:cx + 15].mean() > 0.9), tone == 14)
                self.assertFalse(shape[223:229, cx - 15:cx - 9].any())   # 光は白く残す

    def test_a_blot_beyond_a_thin_neck_is_not_a_lash(self):
        y, x = np.mgrid[:100, :200]
        lid = (np.abs(y - 50) < 9 - (x - 60) / 14) & (x > 60) & (x < 150)   # 目尻へ細くなるまつ毛
        blot = np.hypot(y - 50, x - 165) < 16
        got = eye_shape._tapered(lid | blot, lid & (x < 90))
        self.assertGreater(got[lid & (x < 140)].mean(), 0.95)
        self.assertEqual(int(got[:, 155:].sum()), 0)

    def test_the_edge_of_a_body_goes_on_past_a_brighter_light_beside_it(self):
        from scipy import ndimage as nd
        y, x = np.mgrid[:300, :300]
        a = np.where((np.hypot(y - 300, x - 0) < 220)[..., None], (70.0, 60, 40), (150, 165, 90))
        a[(np.hypot(y - 128, x - 172) < 24) & (np.hypot(y - 300, x) > 224)] = (255, 255, 200)   # 縁のすぐ外の、ぼけた光の玉
        picture = Image.fromarray(np.uint8(nd.gaussian_filter(a, (2.5, 2.5, 0))))
        got = [p / 4 for p, _b in line_borders.with_borders([], picture.resize((1200, 1200), 3))]
        along = [q[np.abs(np.hypot(q[:, 0] - 300, q[:, 1]) - 220) < 6] for q in got]
        turn = np.concatenate([np.arctan2(300 - q[:, 0], q[:, 1]) for q in along])
        self.assertLess(np.diff(np.sort(turn)).max() * 220, 10)   # 輪郭のどこにも大きな抜けが無い

    def test_black_hair_touching_the_corner_of_an_eye_is_not_part_of_the_eye(self):
        y, x = np.mgrid[:240, :400]
        light = np.full((240, 400), 235.0)
        for cx in (130, 270):
            light[np.hypot(y - 120, x - cx) < 20] = 60
            light[(np.abs(y - 100) < 4) & (np.abs(x - cx) < 40)] = 8
        light[:, 308:] = 5   # 左目の目尻に触れる髪
        shape = eye_shape.read(Image.fromarray(np.uint8(np.repeat(light[..., None], 3, 2))), 1, {"right_eye": (130, 120), "left_eye": (270, 120)})[0]
        self.assertGreater(shape[96:104, 240:300].mean(), 0.7)
        self.assertEqual(int(shape[:, 312:].sum()), 0)

    def test_the_rim_of_an_iris_is_one_line_without_the_colours_inside(self):
        from scipy import ndimage as nd
        y, x = np.mgrid[:480, :800]
        a = np.full((480, 800, 3), (240.0, 215, 200))
        for cx in (260, 540):
            far = np.hypot(y - 240, x - cx)
            a[far < 44] = (200, 150, 40)
            a[(far < 44) & (y < 236)] = (70, 45, 30)
            a[np.hypot(y - 222, x - cx + 14) < 8] = 255
            a[(np.abs(y - 196) < 9) & (np.abs(x - cx) < 70)] = 12   # 上まぶたの線
        picture = Image.fromarray(np.uint8(nd.gaussian_filter(a, (2, 2, 0))))
        dark, blobs, rings = eye_shape.read(picture, 4, {"right_eye": (65, 60), "left_eye": (135, 60)})
        self.assertEqual((len(blobs), len(rings)), (2, 4))
        rings = [q for q, _w in rings]
        for cx in (260, 540):
            rim, light = sorted((q for q in rings if abs(q[:, 1].mean() - cx) < 60), key=len, reverse=True)
            self.assertLess(np.abs(np.hypot(rim[:, 0] - 240, rim[:, 1] - cx) - 44).max(), 8)
            self.assertLess(np.abs(np.hypot(light[:, 0] - 222, light[:, 1] - cx + 14) - 8).max(), 4)
            self.assertEqual(int(dark[216:290, cx - 40:cx + 40].sum()), 0)   # 中の濃い上半分は、塗りの工程に任せる
            self.assertTrue(dark[196, cx - 45])

    def test_a_shut_eye_gets_no_iris(self):
        y, x = np.mgrid[:240, :400]
        light = np.full((240, 400), 235.0)
        light[np.hypot(y - 120, x - 130) < 22] = 85
        for cx, cy in ((130, 100), (270, 120)):
            light[(np.abs(y - cy) < 5) & (np.abs(x - cx) < 34)] = 8
        shape, _blobs, rings = eye_shape.read(Image.fromarray(np.uint8(np.repeat(light[..., None], 3, 2))), 1, {"right_eye": (130, 120), "left_eye": (270, 120)})
        self.assertFalse([q for q, _w in rings if q[:, 1].mean() > 200])
        self.assertGreater(shape[117:123, 245:295].mean(), 0.9)

    def test_a_light_on_the_nose_is_not_ringed_and_the_nose_stays(self):
        picture = np.full((200, 200, 3), (240, 215, 200), np.uint8)
        y, x = np.mgrid[:200, :200]
        picture[np.hypot(y - 125, x - 100) < 7] = 255
        picture[138:146, 99:101] = (150, 100, 90)
        turn = np.linspace(0, 2 * np.pi, 200)
        ring_ = np.stack([125 + 7 * np.sin(turn), 100 + 7 * np.cos(turn)], 1) * 4
        got = line_eyes.calm_eyes([(ring_, np.ones((200, 2))), path((552, 400), (584, 400))], Image.fromarray(picture),
                                  {"right_eye": (70, 100), "left_eye": (130, 100)}, 4)
        self.assertEqual([len(p) for p, _b in got], [len(path((552, 400), (584, 400))[0])])

    def test_the_back_of_an_animal_is_not_made_straight(self):
        lab = np.full((300, 400, 3), (90.0, 0, 0), np.float32)
        y, x = np.mgrid[:300, :400]
        lab[y > 150 + 1.2 * np.sin(x / 7)] = (30, 10, 20)   # 毛で揺れた縁
        fur = path((150, 60), (150, 340))
        got = line_rule.rule([((fur[0] + 0.5) * 4 - 0.5, fur[1])], lab)
        self.assertEqual(len(got), 1)
        self.assertEqual(len(got[0][0]), len(fur[0]))

    def test_a_longer_line_beside_a_straight_one_is_not_cut(self):
        lab = np.full((200, 300, 3), (80, 0, 0), np.float32)
        lab[100:, :200] = (50, 0, 0)   # 棚の縁
        x = np.arange(20.0, 1180)
        under = np.stack([408 + 24 * (x / 1180 - 0.4) ** 2, x], 1)   # そのすぐ下を、わずかに曲がって先まで続く縁
        got = line_rule.rule([path((398, 20), (398, 790)), (under, np.ones((len(x), 2)))], lab)
        self.assertTrue(any(np.ptp(p[:, 1]) > 1100 for p, _b in got))

    def test_a_mouth_that_fades_in_the_middle_is_followed_to_its_end(self):
        faint = np.zeros((480, 480), np.float32)
        faint[240:243, 280:330] = 0.3
        face = (np.array([240.0, 240.0]), 120.0)
        mouth = path((240, 180), (241, 235))
        got = model_lines._whole_mouth([mouth], faint, face)
        self.assertGreater(got[0][0][:, 1].max(), 320)
        self.assertEqual(model_lines._whole_mouth([mouth], 0 * faint, face)[0][0][:, 1].max(), mouth[0][:, 1].max())

    def test_pencil_tone_is_uneven_and_stays_off_small_and_light_places(self):
        a = np.full((400, 400, 3), 240, np.uint8)
        a[60:260, 60:260] = 60
        a[330:342, 300:380] = 60   # ベルトのような細い所
        made = pencil_tone.strokes(Image.fromarray(a), [], 1)
        self.assertGreater(len(made), 20)
        ends = np.array([(s["points"][0][:2], s["points"][-1][:2]) for s in made])
        self.assertTrue(((ends > 55) & (ends < 265)).all())
        way = ends[:, 1] - ends[:, 0]
        self.assertGreater(np.std(np.arctan2(way[:, 1], way[:, 0]) % np.pi), 0.08)
        self.assertGreater(np.std(np.hypot(*way.T)) / np.mean(np.hypot(*way.T)), 0.15)

    def test_the_shade_on_a_flat_board_runs_along_the_board(self):
        a = np.full((300, 400, 3), 220, np.uint8)
        a[60:240, 60:340] = (190, 150, 110)
        a[60:240, 200:340] = (120, 95, 70)
        frame = [path(*(np.array(c) * 4.0)) for c in (((60, 60), (60, 340)), ((240, 60), (240, 340)), ((60, 60), (240, 60)), ((60, 340), (240, 340)))]
        made = shade_lines.shadow_lines(Image.fromarray(a), frame, 4)
        self.assertGreater(len(made), 5)
        way = np.array([np.subtract(s["points"][-1][:2], s["points"][0][:2]) for s in made])
        turn = np.arctan2(way[:, 1], way[:, 0]) % np.pi
        self.assertLess(np.hypot(np.sin(2 * turn).std(), np.cos(2 * turn).std()), 0.3)   # 扇の形に広がらない

    def test_brown_hair_is_not_read_as_the_skin_of_the_face(self):
        lab = np.full((60, 60, 3), (90, 6, 12), np.float32)
        lab[:20] = (55, 12, 22)
        skin = line_borders.like_face(lab, 40, 30, 5)
        self.assertTrue(skin[25:].all())
        self.assertFalse(skin[:20].any())


if __name__ == "__main__":
    unittest.main()
