"""指を 1 本ずつ数える（atelier/ai/finger_count.py）。答えの分かっている合成の絵で、画素の数えと、
1 本ずつ確かめて足し上げる数えと、2 つが食い違ったら判らないを返すことを確かめる"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai import finger_count as fc  # noqa: E402
from atelier.bench.count_probes import COUNTS, probe  # noqa: E402


class Eye:
    """1 本ずつの問いに、決めた答えを返す偽の目"""
    def __init__(self, answers):
        self.answers, self.asked = list(answers), []

    def ready(self):
        return True

    def ask(self, images, text, **k):
        self.asked.append(text)
        return self.answers.pop(0) if self.answers else '{"answer": "unknown"}'


class FingerCountTest(unittest.TestCase):
    def test_pixel_counts_simple_hands(self):
        for n in COUNTS:
            for kw in ({}, {"blur": 3}, {"size": 96}):
                self.assertEqual(fc.pixel_count(probe("hand", n, **kw)), n, (n, kw))

    def test_blob_counts(self):
        for kind in ("dots", "lines", "bars"):
            for n in COUNTS:
                self.assertEqual(fc.blob_count(probe(kind, n)), n, (kind, n))

    def test_stepwise_asks_one_by_one(self):
        im = probe("hand", 5)
        eye = Eye(['{"answer": "yes"}'] * 4 + ['{"answer": "no"}'])
        self.assertEqual(fc.stepwise_count(eye, im), 4)
        self.assertEqual(len(eye.asked), 5)
        self.assertIn("point 3", eye.asked[2])

    def test_unknown_answer_not_filled(self):
        eye = Eye(['{"answer": "yes"}', '{"answer": "unknown"}'])
        self.assertIsNone(fc.stepwise_count(eye, probe("hand", 5)))

    def test_agree_then_count(self):
        eye = Eye(['{"answer": "yes"}'] * 5)
        got = fc.count_fingers(eye, probe("hand", 5))
        self.assertEqual((got["count"], got["zoomed"]), (5, False))

    def test_disagree_rezoom_then_unknown(self):
        eye = Eye(['{"answer": "yes"}'] * 4 + ['{"answer": "no"}'] + ['{"answer": "yes"}'] * 4 + ['{"answer": "no"}'])
        got = fc.count_fingers(eye, probe("hand", 5))
        self.assertTrue(got["zoomed"])
        self.assertEqual(got["count"], "unknown")   # 食い違いを推測で埋めない

    def test_no_eye_is_unknown(self):
        self.assertEqual(fc.count_fingers(None, probe("hand", 5))["count"], "unknown")

    def test_seg_mask_counts_without_color(self):
        """部位分けの手の形（色で取らない）を渡せば、背景と手が同じ色でも輪で数える"""
        import numpy as np
        for n in COUNTS:
            im = probe("hand", n)
            mask = np.asarray(im.convert("L")) < 250   # 合成の手の形そのもの
            gray = im.convert("L").point(lambda v: 200).convert("RGB")   # 色からは手が取れない絵
            self.assertEqual(fc.pixel_count(gray, mask), n)

    def test_cut_at_wrist_drops_forearm(self):
        import numpy as np
        arms = np.zeros((100, 100), bool)
        arms[10:90, 40:60] = True   # 縦の腕。手首は y=50、肘は y=90（下）
        m = fc.cut_at_wrist(arms, (0, 0, 100, 100), [((50, 50), (50, 90))])
        self.assertTrue(m[20, 50])
        self.assertFalse(m[70, 50])   # 手首より肘の側は外す

    def test_crop_mask_matches_zoom(self):
        import numpy as np
        from atelier.ai import thinker
        from PIL import Image
        full = np.zeros((200, 300), bool)
        full[50:100, 100:150] = True
        im = Image.new("RGB", (300, 200))
        crop = thinker.zoom(im, (100, 50, 150, 100))
        m = fc.crop_mask(full, (100, 50, 150, 100), crop.size, thinker.MARGIN)
        self.assertEqual(m.shape, (crop.height, crop.width))
        self.assertTrue(m[crop.height // 2, crop.width // 2])
        self.assertFalse(m[1, 1])

    def test_direct_count_shape(self):
        self.assertEqual(fc.direct_count(Eye(['{"count": 5}']), probe("dots", 5), "dots"), 5)
        self.assertIsNone(fc.direct_count(Eye(['{"count": "unknown"}']), probe("dots", 5), "dots"))


if __name__ == "__main__":
    unittest.main()
