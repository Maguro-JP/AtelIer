"""線を読む模型の濃さの図から、なぞれるストロークを作る所の試験（模型は使わず、形の分かっている図を渡す）"""
import unittest

import numpy as np
from PIL import Image

from atelier.dev.pro_flow import model_lines, read_lines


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
        self.assertEqual(model_lines.shadow_lines(Image.new("RGB", (120, 90), "white"), [], 2), [])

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
        made = model_lines.strokes(model_lines.trace_furrows(drawn(d), ALL), Image.new("RGB", (120, 120), "white"), 4)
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
        mouth = model_lines.nose_and_mouth({"right_eye": (47, 60), "left_eye": (77, 60)}, 4)
        self.assertLess(np.hypot(*(mouth[0] - (320, 250))), mouth[1])
        paths = model_lines.trace_furrows(drawn(np.clip(dark, 0, 1).astype(np.float32)), ALL, face=mouth)
        self.assertTrue([p for p, _b in paths if abs(p[:, 0].mean() - 320) < 3 and abs(p[:, 1].mean() - 250) < 8])

    def test_a_furrow_the_models_did_not_read_is_not_drawn(self):
        self.assertEqual(model_lines.trace_furrows(drawn(ring()), 0 * ALL), [])

    def test_a_black_eye_is_filled_and_keeps_its_light(self):
        y, x = np.mgrid[:1200, :1200]
        a = np.full((1200, 1200, 3), 190, np.uint8)
        a[np.hypot(x - 240, y - 240) < 48] = 4
        a[np.hypot(x - 222, y - 222) < 9] = 250
        dark = model_lines.black_dots(Image.fromarray(a), 4)
        self.assertTrue(dark[260, 260])
        self.assertFalse(dark[222, 222] or dark[100, 100])
        a[:480, :480][np.hypot(x - 222, y - 222)[:480, :480] < 9] = 4   # 中に光の無い黒い丸は、耳や暗いすき間かもしれないので塗らない
        self.assertFalse(model_lines.black_dots(Image.fromarray(a), 4).any())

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


if __name__ == "__main__":
    unittest.main()
