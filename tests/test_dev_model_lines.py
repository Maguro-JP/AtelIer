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
        paths = model_lines.trace_furrows(drawn(0 * ALL), ALL, read)
        self.assertEqual(len(paths), 1)
        self.assertLess(np.abs(np.hypot(*(paths[0][0] - 239.5).T) - 160).max(), 0.5)

    def test_strokes_thin_out_at_both_ends(self):
        d = np.zeros((480, 480), np.float32)
        d[236:244, 60:420] = 1
        made = model_lines.strokes(model_lines.trace_furrows(drawn(d), ALL), Image.new("RGB", (120, 120), "white"), 4)
        self.assertEqual(len(made), 1)
        press = [q[2] for q in made[0]["points"]]
        self.assertLess(max(press[0], press[-1]), 0.5 * max(press))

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

    def test_blend_keeps_a_line_that_every_map_has(self):
        out = read_lines.blend([ring(), ring()])
        self.assertGreater(out[240, 398:402].max(), 0.6)
        self.assertLess(out[240, 240], 0.02)


if __name__ == "__main__":
    unittest.main()
