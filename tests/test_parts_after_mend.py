"""直した後の絵でも部位分けが読め、読めなかった検品を直しの責任にしない（帳簿 B-179）。

本物の模型で描いた回で、影の工程の絵の部位分けが 1 度 None になると、その None が縮めた指紋の同じ絵（影を置かなかった絵、
直しを戻した絵）にずっと返った。仕上げでは直す前の絵だけが「部位分けが無く」で透けを測れず、直した後の絵では測れたので、
瞳の色をそろえるだけの直しでも「透けが壊れた」と数えて戻し、直しが 13 回戻された。
模型は使わない（部位分けの読み手は偽物に差し替える）。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai import face_features as facefeat  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402


def picture(size=(48, 72)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, (200, 220, 240))
    ImageDraw.Draw(im).rectangle([16, 10, 32, 66], fill=(180, 60, 60))
    return im


class FakeEdit:
    """部位分けの読み手の偽物。呼ばれた回数を数え、絵と同じ大きさの番号の絵（脚の番号 12）を返す"""

    def __init__(self, fail_first=0):
        self.calls = 0
        self.fail_first = fail_first

    def parts(self, path):
        from PIL import Image
        self.calls += 1
        if self.calls <= self.fail_first:
            raise RuntimeError("1 度だけ落ちる")
        with Image.open(path) as im:
            return Image.new("L", im.size, 12)


class PartsAfterFailureTest(unittest.TestCase):
    def setUp(self):
        facefeat._SEG.clear()
        self.addCleanup(facefeat._SEG.clear)

    def test_not_ready_then_ready_reads_the_same_picture(self):
        # 模型がまだ置き場に無い間に測った絵も、模型がそろったら測り直す（None を覚えて返し続けない）
        edit = FakeEdit()
        im = picture()
        with mock.patch.object(facefeat, "ready", side_effect=[False, True, True]), \
                mock.patch("atelier.ai.finishers._gen", return_value=edit):
            self.assertIsNone(pt.parts(im))
            again = pt.parts(im)
            near = im.copy()
            near.putpixel((0, 0), (201, 220, 240))   # 縮めた指紋が同じになる、ほとんど同じ絵（直しを戻した絵）
            near_seg = pt.parts(near)
        self.assertIsNotNone(again)
        self.assertEqual(again.shape, (im.height, im.width))
        self.assertIsNotNone(near_seg)

    def test_one_failure_is_not_remembered(self):
        # 1 度だけ落ちた読み手は、次の呼び出しで読み直す
        edit = FakeEdit(fail_first=1)
        im = picture()
        with mock.patch.object(facefeat, "ready", return_value=True), \
                mock.patch("atelier.ai.finishers._gen", return_value=edit):
            self.assertIsNone(pt.parts(im))
            self.assertIsNotNone(pt.parts(im))
            self.assertIsNotNone(pt.parts(im))
        self.assertEqual(edit.calls, 2)   # 読めた物は覚えて、同じ絵を 2 度測らない

    def test_see_through_measurable_after_failure(self):
        # 部位分けが 1 度読めなかった絵でも、読み手が動くようになれば、透けの検品は「部位分けが無く」を返さない
        from atelier.qc import picture_flaws as pf
        edit = FakeEdit(fail_first=1)
        im = picture()
        with mock.patch.object(facefeat, "ready", return_value=True), \
                mock.patch("atelier.ai.finishers._gen", return_value=edit):
            first = pf.see_through(im, pt.parts(im))
            second = pf.see_through(im, pt.parts(im))
        self.assertEqual(first.get("reason"), "部位分けが無く、脚の所が分かりません")
        self.assertNotEqual(second.get("reason"), "部位分けが無く、脚の所が分かりません")

    def test_reuse_parts_does_not_copy_a_failure(self):
        # 組み合わせの次の工程へ部位分けを使い回すとき、読めなかった印は写さない
        from atelier.ai import finishers
        a, b = picture(), picture()
        b.paste((10, 10, 10), (0, 0, 48, 20))
        facefeat._SEG[facefeat._key(a)] = None
        finishers._reuse_parts(a, b)
        self.assertNotIn(facefeat._key(b), facefeat._SEG)


class BlameUnreadTest(unittest.TestCase):
    """責任の判定（phases._broken_by_mend）は、直す前に読めなかった項目を、この直しが壊したと数えない"""

    SEE = ["透けている所がある（脚の輪郭が背景に溶けている。縦 120 画素）"]

    def test_unread_before_is_not_blamed(self):
        before = {"by_item": {"目の色": ["左右の目の色が違う（差 67.1）"]},
                  "unread": {"透け": "部位分けが無く、脚の所が分かりません"}}
        after = {"by_item": {"目の色": ["左右の目の色が違う（差 67.1）"], "透け": self.SEE}, "unread": {}}
        self.assertEqual(phases._broken_by_mend("目の色", before, after), [])

    def test_read_before_and_worse_after_is_still_blamed(self):
        # 前に読めていて崩れが無かった項目に崩れが出たら、今まで通り直しの責任にする（責任の判定を弱めない）
        before = {"by_item": {"目の色": ["左右の目の色が違う（差 67.1）"]}, "unread": {}}
        after = {"by_item": {"目の色": [], "透け": self.SEE}, "unread": {}}
        self.assertEqual(phases._broken_by_mend("目の色", before, after), ["透け"])

    def test_unread_both_is_not_blamed(self):
        before = {"by_item": {"手": ["手 1: 指が 6 本"]}, "unread": {"透け": "部位分けが無く、脚の所が分かりません"}}
        after = {"by_item": {"手": ["手 1: 指が 6 本"]}, "unread": {"透け": "部位分けが無く、脚の所が分かりません"}}
        self.assertEqual(phases._broken_by_mend("手", before, after), [])

    def test_the_mended_item_itself_is_not_listed(self):
        before = {"by_item": {"手": ["手 1: 指が 6 本"]}, "unread": {}}
        after = {"by_item": {"手": ["手 1: 指が 6 本", "手 2: 指が 7 本"]}, "unread": {}}
        self.assertEqual(phases._broken_by_mend("手", before, after), [])


if __name__ == "__main__":
    unittest.main()
