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


class DetachedErasureRegionsTest(unittest.TestCase):
    """線画の最初の一手の欠片消し（erase_detached）は、検品が人物の形で数えた枠（regions）の中の欠片だけを消す。
    前は一番大きい線のつながりの枠の近さで欠片を探し直したので、人物の近くに欠片が 1 つ見つかると、
    人物から遠い背景の手すりの欠片まで一緒に消した（帳簿 B-176）"""

    PIECE = (480, 700, 488, 730)   # 人物の右 20 画素の小さい欠片（長い辺 30 画素）

    def picture(self):
        im = scene()
        ImageDraw.Draw(im).rectangle(self.PIECE, fill=(20, 20, 20))
        return im

    def test_only_the_fragment_counted_near_the_person_is_erased(self):
        im = self.picture()
        got = pt.detached(im, person=person_mask())
        self.assertEqual(got["count"], 1, got)
        regions = [[list(b), "part"] for b in got["boxes"]]
        mask = pt.detached_erasure_mask(im, regions=regions)
        self.assertIsNotNone(mask)
        a = np.asarray(mask) > 0
        self.assertTrue(a[715, 484])        # 人物の近くの欠片は消す
        self.assertFalse(a[895, 90])        # 人物から遠い手すりの欠片は消さない
        self.assertFalse(a[600, 300])       # 人物の線は消さない

    def test_regions_with_no_small_fragment_give_nothing(self):
        """渡した枠の中に消せる欠片が無ければ None（直しの側は囲みの描き直しに切り替える）。枠の外の手すりは拾わない"""
        im = scene()
        self.assertIsNone(pt.detached_erasure_mask(im, regions=[[[480, 300, 520, 340], "part"]]))

    def test_without_regions_keeps_the_lines_measure(self):
        """枠を渡さないときは今の測り方のまま（手すりの欠片も消す対象になる）"""
        a = np.asarray(pt.detached_erasure_mask(self.picture())) > 0
        self.assertTrue(a[715, 484])
        self.assertTrue(a[895, 90])


class DetachedWiringTest(unittest.TestCase):
    """工程に分けて描く（phases.draw）のアタリの確かめが、位置ずれを人物の形で測り、測り方を記録に残すこと。
    phase_tools の関数だけを試しても、phases が元の pt.detached(img) を呼んでいれば本物の回では背景の欠片を数え、
    背景の線を人物の言葉で描き直す直しを作る。偽の検品は、人物の形を渡されたら背景の欠片を数えず、
    渡されなければ数える（本物の回のアタリと同じ形）"""

    @staticmethod
    def run_draw(parts):
        from tempfile import TemporaryDirectory
        from atelier.ai import phases
        from tests import test_phases as tp
        seen = []

        def detached(image, person=None):
            seen.append(person is not None)
            boxes = [] if person is not None else [(2, 80, 5, 90)]   # 人物から遠い背景の欠片（線のつながりの測り方だけが数える）
            return {"readable": True, "boxes": boxes, "count": len(boxes), "shape": "person" if person is not None else "lines"}

        with TemporaryDirectory() as d, mock.patch.object(phases, "THUMB_SHAPE", False), \
                mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "detached", side_effect=detached), \
                mock.patch.object(pt, "parts", side_effect=parts):
            got = phases.draw(tp.Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=lambda _m: None,
                              checks=tp.hand_only_checks(bad_times=0))
        atari = [r for r in got["history"] if r["phase"] == "アタリ"]
        mends = [m for r in atari for m in r.get("mends", []) if m.get("item") == "位置ずれ"]
        return got, atari, mends, seen

    def test_atari_measures_from_the_person_shape(self):
        def parts(image):
            m = np.zeros((image.height, image.width), np.uint8)
            m[20:90, 20:45] = 3   # 偽の絵の人物の所
            return m
        got, atari, mends, seen = self.run_draw(parts)
        self.assertTrue(seen and all(seen), seen)                         # アタリの位置ずれは人物の形を渡して測った
        self.assertEqual(atari[0]["numbers"].get("detached_by"), "person", atari[0]["numbers"])
        self.assertEqual(mends, [])                                       # 背景の欠片を人物の言葉で描き直す直しを作らない
        self.assertFalse(any("離れている" in f for f in got["left"]), got["left"])

    def test_atari_falls_back_to_lines_and_records_it(self):
        """部位分けが読めなければ線のつながりで測り、その事を記録に残す。数えた物は崩れとして直しに回す（崩れが無いとはしない）"""
        got, atari, mends, seen = self.run_draw(lambda _image: None)
        self.assertTrue(seen and not any(seen), seen)
        self.assertEqual(atari[0]["numbers"].get("detached_by"), "lines", atari[0]["numbers"])
        self.assertTrue(mends, atari)


if __name__ == "__main__":
    unittest.main()
