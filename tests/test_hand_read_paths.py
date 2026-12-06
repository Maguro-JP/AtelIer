"""手の検品のどの経路も、同じ読み方（tools/gen/hands.py の read）で手を測るか。

手の検品（hand_check.check）は読み直し（read）を使うのに、体の検品の手首から離れた手（sanity.stray_hands）と、
綺麗にする加工の手の見張り（finishers.hand_guard）は一番手らしい切り出し 1 つ（best_crop と measure）を直に測っていた。
同じ手でも経路で判定が違い、手の検品が通した手を、加工の見張りは「読めない」として元の画素に戻していた（B-172 の確かめ）。
偽の手の読み手で、直の読みと読み直しの答えを違えておき、どの経路も読み直しの答えで動くことを見る。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402


class Hands:
    """直の読み（best_crop と measure）は読めない手、読み直し（read）は崩れの無い 5 本指の手と答える"""

    def __init__(self):
        self.read_calls = 0

    def _litert(self):
        pass

    def best_crop(self, im, box, ang):
        return im.crop(box)

    def measure(self, crop):
        return ({"presence": 0.3, "fingers": {}}, ["読めない: 手らしさ 0.30"], None)

    def read(self, im, box, ang):
        self.read_calls += 1
        return ({"presence": 0.95, "palm": 1.0, "fingers": {"count": 5}}, [], None)


class HandReadPathsTest(unittest.TestCase):
    def test_hand_guard_reads_hands_the_same_way_as_the_hand_check(self):
        from atelier.ai import finishers
        from atelier.qc import hand_check as handcheck
        src = Image.new("RGB", (200, 200), (230, 200, 180))
        out = src.copy()
        h = Hands()
        finishers._HANDS.clear()
        with mock.patch.object(handcheck, "_hands", lambda: h), \
                mock.patch.object(handcheck, "ensure_models", lambda fetch=True: True), \
                mock.patch.object(handcheck, "find_hands", lambda hs, im: ["10,10,60,60:0", "100,100,150,150:0"]), \
                mock.patch.object(finishers, "seg_of", lambda im: None):
            _got, n = finishers.hand_guard(src, out)
        finishers._HANDS.clear()
        # 読み直しでは 2 つとも崩れの無い 5 本指の手なので、どちらも元の画素に戻さない
        self.assertEqual(n["hands_back"], 0, n)
        self.assertEqual(h.read_calls, 4)   # 元の絵と直した絵の 2 つの手を、読み直しで測った

    def test_stray_hands_reads_hands_the_same_way_as_the_hand_check(self):
        from atelier.qc import hand_check as handcheck
        from atelier.qc import sanity
        im = Image.new("RGB", (400, 400), (230, 200, 180))
        h = Hands()
        kp = {"left_wrist": (100, 200), "left_elbow": (100, 150), "right_wrist": (300, 200), "right_elbow": (300, 150),
              "left_ankle": (150, 390), "right_ankle": (250, 390)}
        with mock.patch.object(handcheck, "_hands", lambda: h), \
                mock.patch.object(handcheck, "ensure_models", lambda fetch=True: True), \
                mock.patch.object(handcheck, "_keypoints", lambda im: kp), \
                mock.patch.object(handcheck, "find_hands", lambda hs, im, keep=True: [(200, 40, "180,20,220,60:0")]):
            got = sanity.stray_hands(im)
        # 手首から離れた手は、読み直しで手らしさ 0.95 なので、離れた手として数える
        self.assertEqual(got, [[180, 20, 220, 60]])
        self.assertEqual(h.read_calls, 1)

    def test_old_reader_without_read_still_measures_the_best_crop(self):
        # 読み直しの無い前の手の読み手（read が無い）では、今まで通り一番手らしい切り出しを測る
        from atelier.qc import hand_check as handcheck

        class Old:
            def best_crop(self, im, box, ang):
                return im.crop(box)

            def measure(self, crop):
                return ({"presence": 0.9, "size": crop.size}, [], None)
        m, bad, _ = handcheck.read_hand(Old(), Image.new("RGB", (100, 100)), (10, 10, 50, 50), 0.0)
        self.assertEqual((m["size"], bad), ((40, 40), []))


if __name__ == "__main__":
    unittest.main()
