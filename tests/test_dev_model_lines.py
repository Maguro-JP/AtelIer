"""線を読む模型の濃さの図から、なぞれるストロークを作る所の試験（模型は使わず、形の分かっている図を渡す）"""
import unittest

import numpy as np
from PIL import Image

from atelier.dev.pro_flow import model_lines, read_lines


def ring(size=240, radius=80, gap=False):
    """細い丸の線の図。gap なら右側を少しだけ薄くする（切れ目の間にも濃さは残る）"""
    y, x = np.mgrid[:size, :size] - size / 2 + 0.5
    d = np.exp(-((np.hypot(x, y) - radius) / 1.6) ** 2).astype(np.float32)
    if gap:
        d[(x > 0) & (np.abs(y) < 7)] *= 0.12
    return d


class ModelLines(unittest.TestCase):
    def test_a_ring_with_a_faint_part_is_one_smooth_line_on_the_centre(self):
        paths = model_lines.trace(ring(gap=True))
        self.assertEqual(len(paths), 1)
        p = paths[0][0]
        self.assertLess(np.abs(np.hypot(*(p - 119.5).T) - 80).max(), 0.8)
        self.assertGreater(np.hypot(*np.diff(p, axis=0).T).sum(), 0.95 * 2 * np.pi * 80)

    def test_no_line_where_the_map_is_blank(self):
        self.assertEqual(model_lines.trace(np.zeros((90, 120), np.float32)), [])
        self.assertEqual(model_lines.shadow_lines(Image.new("RGB", (120, 90), "white"), [], 2), [])

    def test_strokes_thin_out_at_both_ends(self):
        d = np.zeros((120, 300), np.float32)
        d[58:62, 40:260] = 1
        made = model_lines.strokes(model_lines.trace(d), Image.new("RGB", (150, 60), "white"), 2)
        self.assertEqual(len(made), 1)
        press = [q[2] for q in made[0]["points"]]
        self.assertLess(max(press[0], press[-1]), 0.5 * max(press))

    def test_blend_brings_maps_of_other_sizes_to_one_paper(self):
        small = ring()[::2, ::2]
        out = read_lines.blend([(small, 1), (ring(), 2)], (120, 120))
        self.assertEqual(out.shape, (240, 240))
        self.assertGreater(out[120, 199:202].max(), 0.6)
        self.assertLess(out[120, 120], 0.02)


if __name__ == "__main__":
    unittest.main()
