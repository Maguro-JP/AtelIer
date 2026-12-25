"""前髪の先を瞳と読まず、左右の瞳の色は測った瞳の中だけでそろえ、触っていない手の検品の揺れを直しの責任にしない（帳簿 B-717）。

本物の仕上げの絵（tests/fixtures/eyes-beside-bangs-tip.png。目の周りだけを切り抜いた物）と、その絵で前の版が前髪の先を
右目の瞳と読んだときの体の点を使う。模型は使わない（瞳の楕円は、その絵で測った値を渡す）。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.qc import picture_flaws as pf  # noqa: E402

RIGHT_EYE, LEFT_EYE = (73, 68), (139, 78)   # 本物の瞳の真ん中（目で見て印を付けた）
RINGS = [(137.7, 78.6, 8.4, 12.8), (75.0, 69.5, 8.4, 12.8)]   # 画面の右の目、左の目（POINTS の順）
POINTS = [{"left_eye": p[:2], "right_eye": p[2:]} for p in (
    (145.8, 68.5, 99.9, 63.5), (145.8, 54.2, 100.2, 56.9), (144.9, 69.3, 101.0, 63.3))]   # 前の版が前髪の先を瞳と読んだ点


def picture():
    return Image.open(ROOT / "tests/fixtures/eyes-beside-bangs-tip.png").convert("RGB")


def away(image, other):
    """変わった画素のうち、どちらの瞳の真ん中からも 20 画素より離れた物の数"""
    moved = np.argwhere((np.asarray(image).astype(int) != np.asarray(other).astype(int)).any(2))
    return sum(1 for y, x in moved if min(np.hypot(x - ex, y - ey) for ex, ey in (RIGHT_EYE, LEFT_EYE)) > 20)


class EyePlaceTest(unittest.TestCase):
    def test_a_tip_of_the_bangs_is_not_read_as_an_eye(self):
        im = picture()
        for points in POINTS:
            for (box, found), want in zip(pt.eyes_on(im, points, person=True), (LEFT_EYE, RIGHT_EYE)):
                self.assertTrue(found, points)
                cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                self.assertLess(np.hypot(cx - want[0], cy - want[1]), 12, (points, box))

    def test_the_light_is_put_only_inside_the_eyes(self):
        im = picture()
        for points in POINTS:
            boxes = [b for b, f in pt.eyes_on(im, points, person=True) if f]
            out, n = pt.add_catchlights(im, boxes, sure=True, person=True)
            self.assertGreater(n, 0)
            self.assertEqual(away(im, out), 0, points)

    def test_the_eye_colors_come_closer_without_touching_the_bangs(self):
        im = picture()
        with mock.patch.object(pt, "irises", lambda image, boxes: RINGS, create=True):
            before = pf.eye_colors(im, POINTS[0], person=True)
            out, n = pt.match_eye_color(im, before["boxes"], "1girl", person=True)
            after = pf.eye_colors(out, POINTS[0], person=True)
        self.assertGreater(n, 0)
        self.assertLess(after["diff"], before["diff"] / 2)
        self.assertEqual(away(im, out), 0)

    def test_eyes_without_a_measured_iris_are_not_repainted(self):
        im = picture()
        boxes = [b for b, _f in pt.eyes_on(im, POINTS[0], person=True)]
        with mock.patch.object(pt, "irises", lambda image, boxes: None, create=True):
            _out, n = pt.match_eye_color(im, boxes, "1girl", person=True)
        self.assertEqual(n, 0)


class UntouchedPartTest(unittest.TestCase):
    """手の枠の中が 1 画素も変わっていなければ、手の重さの揺れを直しの責任にしない。変わっていれば今まで通り責任にする"""

    def setUp(self):
        self.pre = Image.new("RGB", (100, 100), (200, 180, 170))
        self.cur = self.pre.copy()
        self.cur.paste((10, 20, 30), (10, 10, 20, 20))   # 目の所だけを変えた

    @staticmethod
    def read(bad, box=(60, 60, 90, 90)):
        flaws = [bad] if bad else []
        return {"hands": [{"box": box, "bad": flaws}], "bad": [f"左手: {b}" for b in flaws]}

    def test_an_untouched_hand_is_not_blamed(self):
        worse = phases._part_touched_worse("手", self.pre, self.cur, self.read(None), self.read("親指の先が太い（1.21 倍）"))
        self.assertFalse(worse)

    def test_a_hand_painted_over_is_still_blamed(self):
        box = (5, 5, 40, 40)
        worse = phases._part_touched_worse("手", self.pre, self.cur, self.read(None, box), self.read("親指の先が太い（1.21 倍）", box))
        self.assertTrue(worse)

    def test_a_flaw_without_a_place_is_still_blamed(self):
        after = {"hands": [{"box": (60, 60, 90, 90), "bad": []}], "bad": ["手が 3 本ある"]}
        self.assertTrue(phases._part_touched_worse("手", self.pre, self.cur, self.read(None), after))


if __name__ == "__main__":
    unittest.main()
