"""直しの進みの数え（B-174）。どれも直す前の作りで落ち、直したあとに通ることを確かめた。

1. 手の崩れの重さは崩れた手の数で数える。文の中の指の本数を足すと、「指が 6 本」より「手の形が読めない」が軽くなり、
   読めなくなった直しを進んだと数えて直しを続けた（本物の模型の回で、アタリの手の直しが 14.7 分余計に続いた）
2. 位置ずれ・ゴミのように個数が意味を持つ崩れの数え方は変えない
3. 責任の判定で戻した直しは、進まなかった直しとして 1 回だけ数える（前は同じ確かめ直しの中で 2 回数え、2 回の試しで止まっていた）
4. 絵が変わらなかった直しの知らせは、数えと合わせる（数えているのに「試した数に入れず」と知らせていた）
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_items as items  # noqa: E402
from tests import test_audit_holes as holes  # noqa: E402
from tests.test_audit_holes import make_checks, mends, run  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND, Painter  # noqa: E402



def setUpModule():
    holes.setUpModule()   # tests/test_audit_holes.py と同じく、サムネイルの形の描き直しは切ってアタリから後を見る


def tearDownModule():
    holes.tearDownModule()


MARK = (1, 2, 3)   # 直しが絵に残した印。印のある絵は手が崩れたと返す（直しが別の項目を壊した役）


class HandSeverityTest(unittest.TestCase):
    def test_unreadable_hand_is_not_lighter_than_six_fingers(self):
        six = phases._severity(["手 1: 指が多い（親指の外に 6 本）"])
        unreadable = phases._severity(["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"])
        self.assertGreaterEqual(unreadable, six)
        self.assertEqual(six, 1.0)

    def test_counts_broken_hands_not_finger_numbers(self):
        two = ["手 1: 指が足りない（指が 2 本）", "手 2: 指が足りない（4 本）"]
        self.assertEqual(phases._severity(two), 2.0)
        # 同じ手の文が 2 つあっても、崩れた手は 1 つ
        self.assertEqual(phases._severity(["手 1: 指が 6 本", "手 1: 指が重なっている（2 本）"]), 1.0)
        # 2 つの手が崩れた絵から 1 つの手が直れば、もう 1 つの手の指の本数が増えても進んだと読める
        self.assertLess(phases._severity(["手 2: 指が多い（親指の外に 6 本）"]), phases._severity(two) - phases.PROGRESS_MIN + 1e-9)
        # 番号の無い手の文（手で見た検品など）は 1 文を 1 つに数える
        self.assertEqual(phases._severity(["指がくっついている（3 本）"]), 1.0)

    def test_other_items_keep_their_counts(self):
        self.assertEqual(phases._severity(["体から離れている物がある（124 個）"]), 125.0)
        self.assertEqual(phases._severity(["ゴミがある（2349 個）"]), 2350.0)
        self.assertEqual(phases._compare_severity(["ゴミがある（758 個）"]), 1.0)
        self.assertEqual(phases._severity(["足 1: 足の指 6 本"]), phases._severity(["足 1: 足の指 6 本"]))
        mixed = ["手 1: 指が 6 本", "体から離れている物がある（2 個）"]
        self.assertEqual(phases._severity(mixed), 1.0 + 3.0)


class RevertedMendCountsOnceTest(unittest.TestCase):
    def test_reverted_mend_is_one_no_progress(self):
        class Marking(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                out = super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
                box = mask.convert("L").getbbox() if mask is not None else None
                if box:
                    out.putpixel(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), MARK)
                return out

        base = make_checks(body_bad=["体が崩れている"])

        class C(base):
            @staticmethod
            def hands(image, prompt):
                marked = MARK in [c for _n, c in (image.convert("RGB").getcolors(1 << 16) or [])]
                return dict(HAND if marked else CLEAN_HAND)

        got, said = run(Marking(), C)
        atari = [m for m in mends(got, items.OTHER) if m["phase"] == "アタリ" and m.get("changed")]
        reverted = [s for s in said if "の直しで「手」が壊れたので" in s]
        self.assertTrue(reverted, said)
        # 戻した直しを 1 回に数えるので、NO_PROGRESS 回試してから止まる（2 重に数えると 2 回で止まった）
        self.assertEqual(len(atari), phases.NO_PROGRESS, [m["mend"] for m in atari])


class UnchangedMendMessageTest(unittest.TestCase):
    def test_message_matches_counting(self):
        class Idle(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                return image.convert("RGB")
        got, said = run(Idle(), make_checks(body_bad=["体が崩れている"]))
        idle = [s for s in said if "直しで絵がほとんど変わらなかった" in s]
        self.assertTrue(idle)
        self.assertFalse([s for s in idle if "試した数に入れず" in s], idle)
        self.assertTrue(all("進まなかった直しに数え" in s for s in idle), idle)


if __name__ == "__main__":
    unittest.main()
