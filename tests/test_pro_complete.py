"""Pro モードが完成しない原因のうち、直しの採り方の物を、本物の回 47509159553 と同じ形で確かめる。

- 責任の判定: 透けの直し（脚と背景の境だけを暗くする純粋な操作）は手の画素に触れないのに、手の検品の読みが
  「指が 2 本にしか見えない」から別の文に揺れただけで「手が壊れた」とされ、2 回とも戻されて透けが残った。
  直した画素と場所の重ならない手・足・顔の読みの揺れは、その直しの失敗に数えない（最後の検品は全部を測り直すので、
  手の崩れは残った崩れとして正直に残る）。
- 読めなくなった手: 検品の枠の一覧（bad_regions）は読めた手しか返さない。直しが、それまで読めていた手を
  読めなくしたときも、その手の枠（直す前の検品の枠）と比べる。読みの揺れとして直しを採ったときも、
  崩れの増えた項目は最後の残った崩れに出す。
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atelier.ai import phase_tools as pt
from atelier.ai import phases
from tests.test_phases import ScenePainter
from tests.test_see_through_fix import make_checks, scene

HAND_BOX = [2, 16, 12, 28]   # 脚の囲み（下半分）から離れた所の手
BEFORE = "手 1: 指を数えられない（指が 2 本にしか見えない（重なって隠れている））"
AFTER = "手 1: 指を数えられない（数が揺れる（4 本と同じ線が 2 本））"   # 同じ手の、読みの揺れた文（重さが増える）


def outlined(image) -> bool:
    """透けの直し（outline_legs）が脚の境を暗くした絵か。手の検品の読みは、手と関係の無いこの違いで揺れる"""
    w, h = image.size
    x, y = int(w * 0.36), int(h * 0.80)
    r, g, b = image.convert("RGB").getpixel((x, y))
    return (r + g + b) / 3 < 120


def hands_reading(image, prompt=None):
    bad = AFTER if outlined(image) else BEFORE
    return {"readable": True, "bad": [bad], "hands": [{"box": list(HAND_BOX), "bad": [bad], "seen": True}],
            "feet": [], "faces": []}


def run_flow(said, hands=hands_reading):
    class P(ScenePainter):
        def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
            self.log.append(("redraw", seed, kw.get("strength")))
            return image.convert("RGB")   # 手の直しは絵を変えない（手は直らないまま残る）

    P.scene = staticmethod(lambda size: scene(size)[0])
    C = make_checks()
    C.hands = staticmethod(hands)
    with tempfile.TemporaryDirectory() as d, \
            mock.patch.object(phases, "THUMB_SHAPE", False), \
            mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}), \
            mock.patch.object(pt, "parts", side_effect=lambda image: scene(image.size)[1]):
        return phases.draw(P(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append, checks=C)


class BlameOutsideTheMendTest(unittest.TestCase):
    def test_reading_wobble_far_from_the_mend_does_not_revert_it(self):
        said = []
        got = run_flow(said)
        self.assertEqual(len(got["phases"]), len(phases.PHASES))   # 完走した
        mended = [m for row in got["history"] for m in row["mends"] if m["item"] == "透け"]
        self.assertTrue(mended, "仕上げで透けの直しが走っていない")
        self.assertFalse(any("「透け」の直しで「手」が壊れた" in s for s in said),
                         [s for s in said if "壊れた" in s])
        self.assertFalse(any("透け" in x for x in got["left"]), got["left"])   # 透けは直った
        self.assertTrue(any("手" in x for x in got["left"]), got["left"])      # 直らなかった手は、残った崩れとして正直に残る
        self.assertFalse(got["complete"])

    def test_mend_that_touches_the_hand_is_still_blamed(self):
        """手の囲みに掛かる所を変えた直しは、今までどおり壊した直しとして戻す（検品を弱めない）"""
        from atelier.ai.phases import _blame_far
        self.assertFalse(_blame_far((10, 20, 30, 40), [[(20, 30, 50, 60), "hand"]]))   # 重なる: 責任を問う
        self.assertTrue(_blame_far((10, 20, 30, 40), [[(60, 70, 80, 90), "hand"]]))    # 離れている: 読みの揺れ
        self.assertFalse(_blame_far((10, 20, 30, 40), []))   # 場所が分からない: 今までどおり責任を問う
        self.assertFalse(_blame_far(None, [[(60, 70, 80, 90), "hand"]]))   # 変えた所が分からない: 責任を問う

    def test_small_hand_box_still_blames_a_mend_near_the_hand(self):
        """手の検品の枠は実際の手より小さいことがある（指先が枠の外に出る）。枠の大きさに見合う幅で広げて確かめ、
        GROW の 12 画素を超えても手の近くを変えた直しは、今までどおり壊した直しとして戻す"""
        from atelier.ai.phases import _blame_far
        hand = [[(100, 100, 160, 160), "hand"]]   # 60 画素の手の枠
        self.assertFalse(_blame_far((180, 100, 200, 160), hand))   # 枠の右 20 画素: 枠の外の指先に掛かりうる
        self.assertTrue(_blame_far((240, 100, 260, 160), hand))    # 枠の右 80 画素: 離れている
        small = [[(100, 100, 110, 110), "hand"]]   # 10 画素の小さい枠は、GROW の 12 画素が下限
        self.assertFalse(_blame_far((115, 100, 130, 110), small))   # 枠の右 5 画素: 責任を問う
        self.assertTrue(_blame_far((125, 100, 130, 110), small))    # 枠の右 15 画素: 離れている


HAND_A = [2, 16, 12, 28]   # 脚から離れた所の、ずっと崩れたままの手
A_BAD = "手 1: 指を数えられない（指が 2 本にしか見えない（重なって隠れている））"


def unreadable_after_mend(box_b):
    """透けの直しのあとだけ、手 2（box_b）が読めなくなる（seen False）。手 1 は離れた所で崩れたまま"""
    def hands(image, prompt=None):
        w, h = image.size
        b = [int(v * (w if j % 2 == 0 else h)) for j, v in enumerate(box_b)]
        a = {"box": list(HAND_A), "bad": [A_BAD], "seen": True}
        if outlined(image):
            why = "読めない（指の形が見えない）"
            return {"readable": True, "bad": [A_BAD, f"手 2: {why}"],
                    "hands": [a, {"box": b, "bad": [why], "seen": False}], "feet": [], "faces": []}
        return {"readable": True, "bad": [A_BAD], "hands": [a, {"box": b, "bad": [], "seen": True}],
                "feet": [], "faces": []}
    return hands


class MendThatMakesAHandUnreadableTest(unittest.TestCase):
    def test_mend_that_makes_the_hand_by_it_unreadable_is_reverted(self):
        """透けの直しが脚の横の手 2 を読めなくした。離れた所に崩れた手 1 があっても、手 2 の枠（直す前の検品の枠）と
        変えた所が重なるので、手を壊した直しとして戻す"""
        said = []
        got = run_flow(said, unreadable_after_mend([.30, .70, .45, .90]))
        self.assertTrue(any("「透け」の直しで「手」が壊れた" in s for s in said), [s for s in said if "透け" in s])
        self.assertFalse(got["complete"])

    def test_unreadable_hand_far_from_the_mend_stays_in_the_left(self):
        """変えた所から離れた手 2 が読めなくなったときは、読みの揺れとして直しを採る。そのかわり、読めなくなった
        手 2 は最後の残った崩れに出す（読めない手を「崩れが無い」にしない）"""
        said = []
        got = run_flow(said, unreadable_after_mend([.70, .02, .95, .14]))
        self.assertFalse(any("「透け」の直しで「手」が壊れた" in s for s in said), [s for s in said if "壊れた" in s])
        self.assertTrue(any("手 2" in x and "読めない" in x for x in got["left"]), got["left"])
        self.assertFalse(got["complete"])

    def test_hand_without_a_box_is_not_far(self):
        """枠の取れない手・足・顔があるときは、離れているとはみなさない（責任を問う側に倒す）"""
        from atelier.ai.phases import _blame_far
        self.assertFalse(_blame_far((10, 20, 30, 40), [[(60, 70, 80, 90), "hand"], [None, "hand"]]))


if __name__ == "__main__":
    unittest.main()
