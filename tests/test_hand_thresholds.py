"""手の検品（tools/gen/hands.py）の範囲と数え方を、崩れていない手の読み違いに合わせて広げないことを確かめる。

検品の閾値は誤りが出た絵に合わせて動かさず、誤りは測り方を直して消す（docs/knowledge/decisions.md の 2026-11-28）。
崩れていない手に合わせて広げた比の範囲（手のひら 0.6〜3.4、小指 0.55〜1.7 など）、手の色から外れた指が 1 本なら
崩れにしない形、5 本の線のうち 3 本で 4 本と数える形は、どれも崩れた手を通す道になった。
手の模型は使わず、関節の点を決めた手の絵を measure と count_fingers に渡す。
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "gen"))

import hands  # noqa: E402

SKIN = (230, 190, 160)
BACK = (70, 100, 170)      # 手の外（背景）。手の色から大きく外れる
CLOTH = (200, 140, 180)    # 服の色。手の色との RGB の差の和は 100 で、色合いも外れる（手の色ではないが、指の筋としては切れない）
MID = 80                   # 中指の長さ（画素）
BASE_Y = 200               # 人差し指〜小指の付け根の高さ
XS = (160, 200, 240, 280)  # 人差し指〜小指の付け根の x
WIDTH = 16                 # 指の太さ


def hand(palm=1.30, thumb=0.98, index=0.86, ring=0.88, pinky=0.72, colors=None, extra=None):
    """手の甲を正面に向け、指を伸ばした手の絵と関節 21 点。比は中指の長さを 1 とした長さで、既定は 3D の素体の手で
    測った値（NORMS の中心）。colors は指ごとの色（{"index": CLOTH}）、extra は余分な指の (x, 上の y, 下の y)"""
    a = np.empty((448, 448, 3), np.uint8)
    a[:] = BACK
    lm = np.zeros((21, 2))
    wrist_y = BASE_Y + palm * MID          # 手首は中指の付け根の真下。手のひらの比は |点 9 - 点 0| / 中指
    lm[0] = (XS[1], wrist_y)
    a[BASE_Y:int(wrist_y) + 1, XS[0] - WIDTH // 2:XS[-1] + WIDTH // 2] = SKIN
    for (name, k, ratio), x in zip((("index", 5, index), ("middle", 9, 1.0), ("ring", 13, ring), ("pinky", 17, pinky)), XS):
        L = ratio * MID
        for j in range(4):
            lm[k + j] = (x, BASE_Y - L * j / 3)
        a[int(round(BASE_Y - L)):BASE_Y + 1, x - WIDTH // 2:x + WIDTH // 2] = (colors or {}).get(name, SKIN)
    if extra:
        x, y0, y1 = extra
        a[y0:y1, x - 5:x + 5] = SKIN
    # 親指は手首の近くから左上へまっすぐ伸ばす（指の扇を切る線には掛からない）
    start = np.array([XS[0] - 10, wrist_y - 0.25 * palm * MID])
    step = np.array([-0.6, -0.8]) * thumb * MID / 3
    for j in range(4):
        lm[1 + j] = start + step * j
    im = Image.fromarray(a)
    ImageDraw.Draw(im).line([tuple(lm[1]), tuple(lm[4])], fill=SKIN, width=14)
    return im, lm


def measure(im, lm):
    with mock.patch.object(hands, "landmarks", return_value=(im, lm, 0.9)):
        return hands.measure(im)


class RatioRangeKeepsBrokenHandsTest(unittest.TestCase):
    """指の長さの比は、3D の素体の手で測った範囲で比べる。崩れていない手の読み違いに合わせて広げると、
    手のひらの長すぎる手や、中指ほど長い小指の手が通った"""

    def test_clean_hand_passes(self):
        im, lm = hand()
        m, bad, _ = measure(im, lm)
        self.assertEqual(m["fingers"]["count"], 4)
        self.assertEqual(bad, [])

    def test_out_of_range_ratios_are_broken(self):
        for key, value in (("palm", 2.5), ("index", 1.3), ("ring", 1.5), ("pinky", 1.0)):
            with self.subTest(key=key):
                im, lm = hand(**{key: value})
                m, bad, _ = measure(im, lm)
                self.assertEqual(m[key], value)
                self.assertTrue(any(b.startswith(f"{key} {value}（") for b in bad), bad)


class OneFingerColorTest(unittest.TestCase):
    """手の色から外れた指は、1 本だけでも崩れとして出す。1 本だけなら崩れにしない形では、
    指 1 本が服の色に溶けた手が、ほかの項目に掛からないまま通った"""

    def test_one_finger_in_cloth_color_is_broken(self):
        im, lm = hand(colors={"index": CLOTH})
        m, bad, _ = measure(im, lm)
        self.assertEqual(m["fingers"]["count"], 4)   # 指の数では捕まらない手
        self.assertEqual(m["cover"]["index"], 0.0)
        self.assertTrue(any(b.startswith("indexの手の色 0.0（") for b in bad), bad)


class FingerCountAgreementTest(unittest.TestCase):
    """指の数は、5 本の切った線のうち 4 本で同じ数が出たときだけ言い切る。3 本で 4 本と数える形では、
    指先の側の 2 本の線で 5 本と読める 6 本指の手を、4 本の正しい手として通した"""

    def _count(self, extra=None):
        im, lm = hand(index=1.0, ring=1.0, pinky=1.0, extra=extra)   # 指の長さをそろえ、切る線を横にまっすぐ通す
        a = np.asarray(im, float)
        return hands.count_fingers(a, lm, np.array(SKIN, float))

    def test_clean_hand_is_counted(self):
        r = self._count()
        self.assertEqual(r["count"], 4)
        self.assertEqual(r["rows"], [4, 4, 4, 4, 4])

    def test_extra_finger_on_two_rows_is_not_counted_as_four(self):
        # 小指の外に、指先の側（付け根から 6〜7 割の 2 本の線）にだけ出る余分な指
        r = self._count(extra=(304, BASE_Y - MID + 16, BASE_Y - MID + 36))
        self.assertEqual(r["rows"], [4, 4, 4, 5, 5])
        self.assertIsNone(r["count"])
        self.assertIn("数が揺れる", r["reason"])

    def test_measure_reports_the_uncountable_hand(self):
        im, lm = hand(index=1.0, ring=1.0, pinky=1.0, extra=(304, BASE_Y - MID + 16, BASE_Y - MID + 36))
        _, bad, _ = measure(im, lm)
        self.assertTrue(any(b.startswith("指を数えられない（切った線ごとに数が揺れる") for b in bad), bad)


class PaleGround(unittest.TestCase):
    """手の色に近い淡い壁の前の手。指の間から見える壁を指と数えない。足りない指も、壁で埋めて数えない（B-548）"""

    PALM = np.array([252.0, 235.0, 215.0])
    WALL = np.array([250.0, 205.0, 180.0])     # 手のひらとの RGB の差の和は 67。手の色とみる幅の中にある
    LINE = np.array([110.0, 70.0, 60.0])

    def fan(self, fingers):
        """指を fingers 本立てた手の絵と、模型が置く 4 本の点（指が何本でも 4 本に置く）"""
        a = np.empty((448, 448, 3))
        a[:] = self.WALL
        xs = np.linspace(130, 300, fingers)
        a[260:400, 116:314] = self.PALM
        for x in xs:
            a[100:262, int(x) - 14:int(x) + 14] = self.LINE
            a[103:262, int(x) - 12:int(x) + 12] = self.PALM
        lm = np.zeros((21, 2))
        lm[0] = (215, 400)
        for k, i in zip((5, 9, 13, 17), np.linspace(0, fingers - 1, 4).round().astype(int)):
            for j in range(4):
                lm[k + j] = (xs[i], 260 - 48 * j)
        return a, lm

    def test_wall_between_the_fingers_is_not_a_finger(self):
        a, lm = self.fan(4)
        got = hands.count_fingers(a, lm, self.PALM)
        self.assertEqual(4, got["count"], got)

    def test_an_extra_finger_before_the_same_wall_is_still_counted(self):
        a, lm = self.fan(5)
        got = hands.count_fingers(a, lm, self.PALM)
        self.assertEqual(5, got["count"], got)

    def before_a_skin_wall(self, fingers):
        """一番外の指の後ろの壁だけが肌とほぼ同じ色で、その指の外側の輪郭線が薄い手"""
        a, lm = self.fan(fingers)
        a[(a == self.WALL).all(axis=2)] = (150.0, 100.0, 90.0)
        a[:260, :118] = (250.0, 228.0, 205.0)
        a[100:262, 114:120] = (243.0, 212.0, 192.0)
        return a, lm

    def test_a_faint_outline_before_a_skin_coloured_wall_ends_the_outer_finger(self):
        a, lm = self.before_a_skin_wall(4)
        got = hands.count_fingers(a, lm, self.PALM)
        self.assertEqual(4, got["count"], got)

    def test_a_missing_finger_before_a_skin_coloured_wall_is_still_missing(self):
        a, lm = self.before_a_skin_wall(3)
        got = hands.count_fingers(a, lm, self.PALM)
        self.assertNotEqual(4, got["count"], got)


if __name__ == "__main__":
    unittest.main()
