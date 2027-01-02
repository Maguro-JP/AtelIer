"""元の絵の縁のぎざぎざをならす直し（atelier/ai/edge_level.py）。途切れた縁だけをならし、ぼかさず、筋と手を変えないことを確かめる"""
import unittest

import numpy as np
from PIL import Image

from atelier.ai import edge_level

LIGHT, DARK = (222, 222, 240), (186, 130, 112)


def slope(broken=True, size=160):
    """明るい服と壁の、斜めの境。broken なら、縁の線が 2 行ごとに途切れて点線のぎざぎざになる（模型の絵に出た形）"""
    y, x = np.mgrid[:size, :size]
    line = 50 + y * .35
    a = np.clip(x - line + .5, 0, 1)[..., None]
    img = np.array(LIGHT) * (1 - a) + np.array(DARK) * a
    ink = np.clip(1 - np.abs(x - line), 0, 1) * ((y // 2) % 2 if broken else 0)
    return Image.fromarray((img * (1 - ink[..., None]) + np.array((70, 40, 40)) * ink[..., None]).round().astype(np.uint8))


def bumps(img):
    """縁の線の明るさが、隣の行とどれだけ違うか（途切れて点線になっているほど大きい）"""
    a = np.asarray(img.convert("L")).astype(float)
    y = np.arange(20, 140)
    at = np.array([a[r, int(50 + r * .35) - 1:int(50 + r * .35) + 3].mean() for r in y])
    return float(np.abs(at[2:] - at[:-2]).mean())


class EdgeLevelTest(unittest.TestCase):
    def test_broken_edges_are_joined_without_blurring_across(self):
        rough = slope()
        new, changed = edge_level.level(rough)
        self.assertGreater(changed, 0)
        self.assertLess(bumps(new), bumps(rough) * .6)
        # 縁から 6 画素離れた所は、ならしても元の色のまま（縁をまたいでぼけない）
        a, b = np.asarray(rough).astype(int), np.asarray(new).astype(int)
        y = np.arange(20, 140)
        for off in (-7, 9):
            x = (50 + y * .35 + off).astype(int)
            self.assertLessEqual(int(np.abs(a[y, x] - b[y, x]).max()), 2)

    def test_hair_like_stripes_stay(self):
        y, x = np.mgrid[:160, :160]
        stripes = np.where(((x + y * .3 + (y // 5) % 2) // 3).astype(int) % 2, 40, 210).astype(np.uint8)
        img = Image.fromarray(np.repeat(stripes[..., None], 3, 2))
        new, _ = edge_level.level(img)
        self.assertLess(float(np.abs(np.asarray(img).astype(int) - np.asarray(new).astype(int)).mean()), .5)

    def test_kept_boxes_are_untouched(self):
        rough, box = slope(), (40, 40, 120, 100)
        new, _ = edge_level.level(rough, [box])
        self.assertEqual(rough.crop(box).tobytes(), new.crop(box).tobytes())
        self.assertNotEqual(rough.tobytes(), new.tobytes())


if __name__ == "__main__":
    unittest.main()
