"""位置ずれ（体から離れている物）の近さを、線のつながりではなく人物の形から測る（帳簿 B-176）。

背景の扉や窓の線が人物の線とつながると、一番大きい線のつながりの枠が絵のほぼ全体になり、
人物から遠い背景の手すりの欠片まで「体の近く」と数えた（本物の回のアタリで 1 個、3 回の確かめと
3 回の確かめ直しで出続け、背景の線を人物の言葉で描き直す直しを 22 分空振りした）。
人物の形（部位分け）が読めれば、その形からの近さで数える。読めなければ今の測り方に戻し、
戻したことを結果に残す（読めないのを崩れが無いとはしない）"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402

PERSON = (300, 200, 460, 1000)   # 人物の枠（部位分けが人物と読む所）


def scene(hand=None):
    """本物の回のアタリと同じつくりの合成の絵。人物の線が扉の線とつながり、一番大きい線のつながりの枠が
    絵のほぼ全体になる。左の窓の手すりの途切れた欠片は、人物から 200 画素ほど離れた背景"""
    im = Image.new("RGB", (768, 1152), "white")
    d = ImageDraw.Draw(im)
    d.rectangle(PERSON, outline=(20, 20, 20), width=5)                 # 人物
    d.line([120, 1060, 120, 40, 700, 40, 700, 1060], fill=(20, 20, 20), width=4)   # 扉の枠（下は開いていて、端には触れない）
    d.line([460, 600, 700, 600], fill=(20, 20, 20), width=4)           # 人物の線と扉の線がつながる所
    d.line([90, 880, 90, 910], fill=(20, 20, 20), width=3)             # 手すりの欠片（幅 3 画素・高さ 30 画素）
    if hand is not None:
        d.rectangle(hand, outline=(20, 20, 20), width=4)               # 体から離れた手
    return im


def person_mask(size=(768, 1152), box=PERSON):
    m = np.zeros((size[1], size[0]), bool)
    m[box[1]:box[3], box[0]:box[2]] = True
    return m


class DetachedPersonShapeTest(unittest.TestCase):
    def test_lines_measure_counts_the_background_fragment(self):
        """今の測り方（人物の形が読めない時の戻り先）は、背景の欠片を数える。戻ったことを結果に残す"""
        got = pt.detached(scene())
        self.assertEqual(got["count"], 1, got)
        self.assertEqual(got.get("shape"), "lines", got)

    def test_background_fragment_far_from_the_person_is_not_counted(self):
        """人物の形が読めれば、人物から遠い背景の手すりの欠片は数えない"""
        got = pt.detached(scene(), person=person_mask())
        self.assertEqual(got["count"], 0, got)
        self.assertEqual(got.get("shape"), "person", got)

    def test_hand_detached_from_the_body_is_still_counted(self):
        """体から本当に離れた手（人物の形から 30 画素）は、人物の形で測っても数える（見逃しを増やさない）"""
        hand = (490, 400, 530, 460)
        got = pt.detached(scene(hand), person=person_mask())
        self.assertEqual(got["count"], 1, got)
        self.assertEqual(got["boxes"][0][0], hand[0], got)
        # 部位分けが離れた手まで人物と読んだときも数える（手は人物の線とつながっていない）
        both = person_mask() | person_mask(box=(hand[0], hand[1], hand[2] + 1, hand[3] + 1))
        self.assertEqual(pt.detached(scene(hand), person=both)["count"], 1)

    def test_hand_left_of_the_body_is_counted_even_beside_the_fragment(self):
        """人物の左に離れた手も数え、同じ絵の手すりの欠片は数えない"""
        hand = (240, 500, 275, 560)
        got = pt.detached(scene(hand), person=person_mask())
        self.assertEqual([b[0] for b in got["boxes"]], [hand[0]], got)

    def test_person_shape_unreadable_falls_back(self):
        """部位分けが読めない（None）・人物が無い・絵の半分を超える（背景まで人物と読んだ）ときは読めないとし、今の測り方に戻す"""
        im = scene()
        with mock.patch.object(pt, "parts", return_value=None):
            self.assertIsNone(pt.person_shape(im))
        with mock.patch.object(pt, "parts", return_value=np.zeros((1152, 768), np.uint8)):
            self.assertIsNone(pt.person_shape(im))
        with mock.patch.object(pt, "parts", return_value=np.ones((1152, 768), np.uint8)):
            self.assertIsNone(pt.person_shape(im))
        seg = person_mask().astype(np.uint8) * 4
        with mock.patch.object(pt, "parts", return_value=seg):
            m = pt.person_shape(im)
        self.assertIsNotNone(m)
        self.assertEqual(int(m.sum()), int(person_mask().sum()))
        # 人物の形が線のどれとも重ならないときも、今の測り方に戻す
        got = pt.detached(im, person=person_mask(box=(0, 0, 10, 10)))
        self.assertEqual(got.get("shape"), "lines", got)
        self.assertEqual(got["count"], 1, got)


if __name__ == "__main__":
    unittest.main()
