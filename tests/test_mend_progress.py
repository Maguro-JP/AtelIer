"""直しの進みの数え（B-174）。どれも直す前の作りで落ち、直したあとに通ることを確かめた。

1. 手の崩れの重さは崩れた手の数で数える。文の中の指の本数を足すと、「指が 6 本」より「手の形が読めない」が軽くなり、
   読めなくなった直しを進んだと数えて直しを続けた（本物の模型の回で、アタリの手の直しが 14.7 分余計に続いた）
2. 位置ずれ・ゴミのように個数が意味を持つ崩れの数え方は変えない
3. 責任の判定で戻した直しは、進まなかった直しとして 1 回だけ数える（前は同じ確かめ直しの中で 2 回数え、2 回の試しで止まっていた）
4. 絵が変わらなかった直しの知らせは、数えと合わせる（数えているのに「試した数に入れず」と知らせていた）
5. 進みの物差しを手の数にしても、見張り（出口の見張り、責任の判定、直しで崩れが増えたときの戻し、土台と最後の絵の比べ）は
   崩れた手の中の変わり方（新しい崩れ、指の本数のずれの広がり）を見逃さない。前は手の数だけで比べ、崩れた手に新しい崩れが
   出ても、4 本が 7 本になっても 1 → 1 で働かなかった
6. 見張りは、1 つの手を直しきった直しを、残った手の文が揺れた（数えられない が 6 本 になった）ことで戻さない。
   前の直しでは種類が入れ替わっただけで「崩れが増えた」と読み、本物の回の並びで崩れた手を 2 つ残して止まった
7. 見張りは、前の版の物差しが働いていた変わり方（番号の無い手の文の数が増えた）と、前の版が見逃した変わり方
   （親指の外に見える指が減った、6 本の手が読めなくなった）を見逃さない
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
        # 足は手と違い、前の版と同じく（）の中の数を足す（1 文 + 6 = 7）
        foot = ["足 1: 指が多い（6 本。5 本のはず）"]
        self.assertEqual(items.item_of(foot[0]), "足")
        self.assertEqual(phases._severity(foot), 7.0)
        self.assertEqual(phases._severity(foot), phases._count_severity(foot))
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


SIX = "手 1: 指が多い（親指の外に 6 本。4 本のはず）"
FOUR = "手 1: 指が足りない（親指の外に 3 本。4 本のはず）"
SEVEN = "手 1: 指が多い（親指の外に 7 本。4 本のはず）"
STUCK = "手 1: 指がくっついている（指 2 本分の幅の塊）"
UNREADABLE = "手 1: 手の形が読めない（指がくっついたか、ぼやけている）"


class HandWorseTest(unittest.TestCase):
    def test_new_flaw_on_a_broken_hand_is_worse(self):
        self.assertTrue(phases._worse([SIX], [SIX, STUCK]))

    def test_finger_count_moving_away_is_worse(self):
        self.assertTrue(phases._worse([FOUR], [SEVEN]))
        self.assertTrue(phases._worse([SIX], [SEVEN]))

    def test_unreadable_and_six_are_not_lighter_than_each_other(self):
        # 読めなくなるのも、読めない手が別の崩れの手になるのも、どちらも良くなったとは読まない（重さは同じ）
        self.assertTrue(phases._worse([SIX], [UNREADABLE]))
        self.assertTrue(phases._worse([UNREADABLE], [SIX]))

    def test_better_or_same_is_not_worse(self):
        self.assertFalse(phases._worse([SIX], [SIX]))
        self.assertFalse(phases._worse([SEVEN], [SIX]))
        self.assertFalse(phases._worse([SIX, STUCK], [SIX]))
        self.assertFalse(phases._worse([SIX], []))
        # 手の番号が入れ替わっただけでは悪くならない
        self.assertFalse(phases._worse([SIX, "手 2: " + STUCK[5:]], ["手 1: " + STUCK[5:], "手 2: " + SIX[5:]]))

    def test_hand_colour_and_other_items_keep_working(self):
        self.assertTrue(phases._worse([], ["手 1: 肌の手の色 0.31（0.4〜0.9）"]))
        self.assertTrue(phases._worse(["体から離れている物がある（2 個）"], ["体から離れている物がある（5 個）"]))
        self.assertFalse(phases._worse(["ゴミがある（10 個）"], ["ゴミがある（10 個）"]))


COUNTLESS = "指を数えられない（指が 3 本にしか見えない）"


class HandGuardAgreesWithProgressTest(unittest.TestCase):
    def test_fixing_one_hand_is_not_worse_even_if_the_other_hand_reads_differently(self):
        # 本物の回 47524766270 の job.log の並び: 2 つの手が数えられない → 手 2 だけが 6 本（手 1 は直った）
        before = ["手 1: " + COUNTLESS, "手 2: " + COUNTLESS]
        after = ["手 2: " + SIX[5:]]
        self.assertLessEqual(phases._severity(after), phases._severity(before) - phases.PROGRESS_MIN)
        self.assertFalse(phases._worse(before, after, 0.0))
        # 前の版（0.1.134）の物差しも 8 → 7 で採っていた
        self.assertLess(phases._count_severity(after), phases._count_severity(before))

    def test_progress_and_revert_never_disagree_on_hands(self):
        before = [SIX, "手 2: " + STUCK[5:]]
        after = [UNREADABLE]
        self.assertLessEqual(phases._severity(after), phases._severity(before) - phases.PROGRESS_MIN)
        self.assertFalse(phases._worse(before, after, 0.0))

    def test_changes_the_old_measure_caught_are_still_caught(self):
        # 番号の無い手の文の数が増えた（前の版は 4 → 5 で働いていた）
        self.assertTrue(phases._worse(["指がくっついている（3 本）"], ["指がくっついている（4 本）"], 0.0))
        self.assertGreater(phases._count_severity(["指がくっついている（4 本）"]),
                           phases._count_severity(["指がくっついている（3 本）"]))

    def test_changes_the_old_measure_missed_are_caught(self):
        # 親指の外に見える指が減った（前の版は 4 → 3 で良くなったと読んでいた）
        few = "手 1: 指を数えきれない（親指の外に {} 本しか見えない。指が足りないか重なっている）"
        self.assertTrue(phases._worse([few.format(3)], [few.format(2)], 0.0))
        self.assertFalse(phases._worse([few.format(2)], [few.format(3)], 0.0))
        self.assertLess(phases._count_severity([few.format(2)]), phases._count_severity([few.format(3)]))
        # 6 本の手が読めない手になった（前の版は 7 → 1 で良くなったと読んでいた）
        self.assertTrue(phases._worse([SIX], [UNREADABLE], 0.0))
        self.assertLess(phases._count_severity([UNREADABLE]), phases._count_severity([SIX]))


class HandMendNotRevertedTest(unittest.TestCase):
    def test_mend_that_fixes_one_hand_is_kept(self):
        class Marking(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                out = super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
                box = mask.convert("L").getbbox() if mask is not None else None
                if box:
                    out.putpixel(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), MARK)
                return out

        class C(make_checks()):
            @staticmethod
            def hands(image, prompt):
                marked = MARK in [c for _n, c in (image.convert("RGB").getcolors(1 << 16) or [])]
                if marked:   # 直しのあと: 手 1 は直り、手 2 は 6 本と読める
                    return {"readable": True, "bad": ["手 2: " + SIX[5:]], "feet": [], "faces": [],
                            "hands": [{"box": [10, 10, 30, 30], "bad": [], "seen": True},
                                      {"box": [34, 10, 54, 30], "bad": [SIX[5:]], "seen": True}]}
                return {"readable": True, "bad": ["手 1: " + COUNTLESS, "手 2: " + COUNTLESS], "feet": [], "faces": [],
                        "hands": [{"box": [10, 10, 30, 30], "bad": [COUNTLESS], "seen": True},
                                  {"box": [34, 10, 54, 30], "bad": [COUNTLESS], "seen": True}]}

        _got, said = run(Marking(), C)
        self.assertTrue([s for s in said if "崩れた所の囲みの中だけを直しています" in s], said)
        # 手 1 を直しきった直しを「崩れが増えた」で戻さない
        self.assertFalse([s for s in said if "「手」の直しで崩れが増えたので" in s], said)


class GuardSeesHandChangeTest(unittest.TestCase):
    def test_others_worse_reverts_a_mend_that_adds_a_flaw_to_a_broken_hand(self):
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
                bad = [SIX, STUCK] if marked else [SIX]
                return {"readable": True, "bad": bad, "feet": [], "faces": [],
                        "hands": [{"box": [10, 10, 30, 30], "bad": [b[5:] for b in bad], "seen": True}]}

        _got, said = run(Marking(), C)
        # すでに崩れた手に新しい崩れを足した直しを、責任の判定か直しで崩れが増えたときの戻しが戻す
        self.assertTrue([s for s in said if "が壊れたので" in s or "崩れが増えたので" in s], said)


if __name__ == "__main__":
    unittest.main()
