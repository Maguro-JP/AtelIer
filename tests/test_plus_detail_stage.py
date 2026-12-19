"""Plus は下塗りのあとに細部の工程で、下塗りでまとめた小さな色の違う所（ボタン・飾り・模様）を塗り分けてから影へ進む（#453、#493）。
前は細部の工程が無く（PLUS_NOT_YET）、下塗りの次が影だった。細部の無い題材は、細部の工程を描かずに外す（同じ時間をかけない）"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def coat(buttons=True):
    """青い上着（上半分は明るく、下半分は影）に、小さな赤いボタンを 3 つ付けた絵"""
    im = Image.new("RGB", (200, 260), (250, 250, 250))
    d = ImageDraw.Draw(im)
    d.rectangle((40, 30, 160, 130), fill=(60, 90, 200))
    d.rectangle((40, 131, 160, 230), fill=(40, 60, 150))
    if buttons:   # 下塗り（base_colors）が隣の面にまとめる小ささ（BASE_SMALL より小さい）のボタン
        for y in (60, 110, 170):
            d.rectangle((98, y, 102, y + 4), fill=(220, 40, 40))
    return im


class PlusDetailStageTest(unittest.TestCase):
    def test_detail_comes_after_underpaint_and_before_shade(self):
        from atelier.ai import plus_pipeline
        self.assertEqual(plus_pipeline.PLUS_COLORS[:3], ("塗り", "細部", "影"))
        self.assertIn("細部", plus_pipeline.PLUS_PHASES)

    def test_split_paints_small_details_in_their_own_stage(self):
        from atelier.ai import light_steps
        im = coat()
        steps = light_steps.split_finish(im)
        self.assertEqual(list(steps), ["塗り", "細部", "影", "明暗", "ハイライト", "仕上げ"])
        ref = np.asarray(im, np.int16)
        button = (slice(111, 114), slice(99, 102))
        self.assertGreater(np.abs(np.asarray(steps["塗り"], np.int16)[button] - ref[button]).max(), 60)   # 下塗りではボタンは上着の色
        self.assertEqual(np.abs(np.asarray(steps["細部"], np.int16)[button] - ref[button]).max(), 0)       # 細部でボタンを赤く塗り分ける
        gaps = [float(np.abs(np.asarray(steps[n], np.int16) - ref).mean()) for n in steps]
        self.assertEqual(gaps, sorted(gaps, reverse=True))
        self.assertLess(gaps[1], gaps[0])
        self.assertEqual(gaps[-1], 0.0)

    def test_no_detail_stage_without_details(self):
        from atelier.ai import light_steps
        steps = light_steps.split_finish(coat(buttons=False))
        self.assertEqual(steps["細部"].tobytes(), steps["塗り"].tobytes())
        self.assertFalse(light_steps.has_detail(steps))
        self.assertTrue(light_steps.has_detail(light_steps.split_finish(coat())))


if __name__ == "__main__":
    unittest.main()
