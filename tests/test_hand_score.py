"""手の検品の前と後を数える台の数え方。外した崩れた手は、必ず見逃しに数える（数え違えると改悪を見落とす）"""
import unittest

from atelier.bench.phase_bench import score_hands


class ScoreHandsTest(unittest.TestCase):
    ITEMS = [{"box": [0, 0, 10, 10], "judge": "broken"}, {"box": [20, 0, 30, 10], "judge": "broken"},
             {"box": [40, 0, 50, 10], "judge": "ok"}, {"box": [60, 0, 70, 10], "judge": "not_hand"}]

    def test_all_found(self):
        found = [([0, 0, 10, 10], True), ([20, 0, 30, 10], True), ([40, 0, 50, 10], False), ([60, 0, 70, 10], True)]
        self.assertEqual(score_hands(self.ITEMS, found), {"caught": 2, "missed": 0, "false": 1, "clean": 1, "unjudged": 0})

    def test_dropped_broken_hands_are_all_missed(self):
        """崩れた手を 2 つとも外したら、見逃しは 2（前の数え方は、ほかの手と重なる枠があると 1 つしか数えなかった）"""
        found = [([40, 0, 50, 10], False), ([5, 0, 45, 10], True)]
        got = score_hands(self.ITEMS, found)
        self.assertEqual(got["missed"], 2)
        self.assertEqual(got["caught"], 0)

    def test_found_but_not_bad_is_missed(self):
        found = [([0, 0, 10, 10], False), ([20, 0, 30, 10], True)]
        got = score_hands(self.ITEMS, found)
        self.assertEqual((got["caught"], got["missed"]), (1, 1))

    def test_a_wide_box_around_one_hand_counts_for_that_hand(self):
        """検品の枠が小さく描かれた手を大きく囲んで IoU が届かなくても、その手だけを囲む枠なら、その手の判定に数える
        （崩れと言ったのに見逃しに数えていた。B-172 の線の絵の見本）"""
        found = [([-10, -10, 15, 15], True), ([20, 0, 30, 10], True)]
        got = score_hands(self.ITEMS, found)
        self.assertEqual((got["caught"], got["missed"], got["unjudged"]), (2, 0, 0))

    def test_inner_frame_keeps_clean_hand_counted_as_false(self):
        """崩れと言ったあと大きい崩れの枠の一部として外された枠の下の崩れていない手は、崩れと言われた手のまま数える。
        外された崩れた手は見逃しのまま（枠を外す決まりで、誤りが減ったように見えるのも、見逃しが隠れるのも止める）"""
        found = [([-5, -5, 75, 15], True)]
        inner = [[0, 0, 10, 10], [40, 0, 50, 10], [60, 0, 70, 10]]
        got = score_hands(self.ITEMS, found, inner=inner)
        self.assertEqual((got["false"], got["clean"], got["missed"]), (2, 0, 2))
        self.assertEqual(score_hands(self.ITEMS, found)["false"], 0)

    def test_boxes_without_a_label_are_unjudged(self):
        found = [([100, 100, 110, 110], True)]
        self.assertEqual(score_hands(self.ITEMS, found)["unjudged"], 1)


class SplitTest(unittest.TestCase):
    def test_check_samples(self):
        from atelier.bench.phase_bench import is_check_sample
        self.assertTrue(is_check_sample("g-open-s14") and is_check_sample("g-fist-s16") and is_check_sample("x01"))
        self.assertFalse(is_check_sample("g-open-s11") or is_check_sample("x02") or is_check_sample("s7"))


if __name__ == "__main__":
    unittest.main()
