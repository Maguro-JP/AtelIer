"""描いた大きさの絵で指を数えたとき、崩れ無しにしてよい手だけを選ぶ（B-905）"""
import unittest

from atelier.ai import hand_recount

WAVER = "指を数えられない（切った線ごとに数が揺れる（3 本と同じ線が 1 本））"
SHORT = "middleの手の色 0.29（0.85〜1.01）"
BOX, LOWER = (518, 137, 693, 312), (107, 568, 255, 716)


def result(*hands):
    return {"readable": True, "hands": [{"box": b, "seen": True, "bad": list(bad)} for b, *bad in hands],
            "bad": [f"手 {i}: {x}" for i, (_b, *bad) in enumerate(hands, 1) for x in bad] + ["顔: 目が無い"]}


class HandRecountTest(unittest.TestCase):
    def test_only_the_hand_that_just_wavered_is_cleared(self):
        clean = hand_recount.clean_boxes(result([tuple(v * 1.5 for v in BOX)], [tuple(v * 1.5 for v in LOWER), SHORT]), 1.5)
        self.assertEqual(clean, [tuple(map(float, BOX))], "描いた大きさで崩れのある手を、崩れ無しに入れた")
        got = hand_recount.settled(result([LOWER, SHORT], [BOX, WAVER]), clean)
        self.assertEqual([h["bad"] for h in got["hands"]], [[SHORT], []])
        self.assertEqual(got["bad"], [f"手 1: {SHORT}", "顔: 目が無い"])
        for name, first in (("別の所の手", result([LOWER, WAVER])), ("ほかの崩れもある手", result([BOX, SHORT, WAVER]))):
            with self.subTest(name):
                self.assertEqual(hand_recount.settled(first, clean), first)


if __name__ == "__main__":
    unittest.main()
