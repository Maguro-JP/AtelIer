"""画面の端の縦の筋を、筋の区画の中だけ横にならして直す（純粋な操作。模型で背景を描き直さない）。
前は直す手が無く、見つけても「知らせて残します」で残った崩れになっていた"""
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.qc import picture_flaws as pf  # noqa: E402


def streaky(h=256, w=256):
    """縦のグラデーションの地の左右の端に、1 列ずつ明るさの違う縦の筋"""
    rng = np.random.default_rng(0)
    g = np.repeat(np.linspace(120, 200, h)[:, None], w, 1)
    a = np.stack([g, g * 0.9, g * 0.8], 2)
    cols = rng.uniform(-40, 40, (1, 30, 1))
    a[:, :30] += cols
    a[:, -30:] += cols[:, ::-1]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


class EdgeStreakFixTest(unittest.TestCase):
    def test_streaks_go_and_nothing_outside_changes(self):
        img = streaky()
        before = pf.edge_streaks(img)
        self.assertGreater(len(before["boxes"]), 0)
        out, n = pt.smooth_streaks(img, before["boxes"])
        after = pf.edge_streaks(out)
        self.assertGreater(n, 0)
        self.assertEqual(after["boxes"], [], after)
        a, b = np.asarray(img).astype(int), np.asarray(out).astype(int)
        inside = np.zeros(a.shape[:2], bool)
        for x0, y0, x1, y1 in before["boxes"]:
            inside[y0:y1, x0:x1] = True
        self.assertEqual(int(((a != b).any(2) & ~inside).sum()), 0)   # 枠の外は 1 画素も変えない

    def test_vertical_gradient_is_kept(self):
        img = streaky()
        out, _n = pt.smooth_streaks(img, pf.edge_streaks(img)["boxes"])
        b = np.asarray(out).astype(int)
        self.assertGreater(b[245, 5, 0] - b[10, 5, 0], 50)   # 上から下への明るさの移り変わりは残る

    def test_streak_is_mended_not_reported_only(self):
        self.assertNotIn("端の筋", phases.REPORT_ONLY)
        self.assertIn("streak", phases.PURE_OPS)


if __name__ == "__main__":
    unittest.main()
