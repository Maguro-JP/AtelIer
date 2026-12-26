"""AtelIer Dev の、元の絵の質を上げる試し（atelier/dev/base_quality.py・base_bench.py）"""
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import numpy as np

from atelier.dev import base_bench, base_quality as bq


class Strengths(unittest.TestCase):
    def test_weaker_places_start_later_and_zero_never_starts(self):
        """強さの弱い所は遅く描き始め、0 の所は最後まで元の絵のまま（崩れていない所を描き変えない）"""
        self.assertEqual(bq.starts([0.0, 0.25, 0.5, 1.0], 28).tolist(), [28, 21, 14, 0])

    def test_map_keeps_the_rest_at_the_whole_strength(self):
        grid = bq.strength_map((300, 200), [((40, 40, 60, 60), 0.3), ((200, 100, 240, 140), 0.55)])
        self.assertAlmostEqual(float(grid[50, 50]), 0.3, places=3)
        self.assertAlmostEqual(float(grid[120, 220]), 0.55, places=3)
        self.assertAlmostEqual(float(grid[10, 290]), bq.WHOLE, places=3)

    def test_lowered_hand_is_not_asked_for_five_fingers(self):
        points = {"left_shoulder": (100, 100), "left_elbow": (95, 200), "left_wrist": (95, 290), "left_hip": (110, 280),
                  "right_shoulder": (180, 100), "right_elbow": (230, 160), "right_wrist": (240, 60), "right_hip": (170, 280)}
        self.assertEqual(bq.hand_words((80, 280, 110, 320), points), bq.LOWERED_HAND)
        self.assertEqual(bq.hand_words((225, 20, 255, 60), points), bq.OPEN_HAND)

    def test_lowered_hand_is_not_told_to_wave(self):
        asked = "1girl, waving, red scarf"
        self.assertEqual(bq.hand_prompt(bq.LOWERED_HAND, asked), f"{bq.LOWERED_HAND}, 1girl, red scarf")
        self.assertEqual(bq.hand_prompt(bq.OPEN_HAND, asked), f"{bq.OPEN_HAND}, {asked}")

    def test_big_face_and_hand_are_touched_less(self):
        """大きく描けた顔と手は弱く、小さい顔と手は今までの強さ（大きい顔では表情と瞳の色が変わった）"""
        small, big = {"left_eye": (445, 156), "right_eye": (395, 156)}, {"left_eye": (531, 341), "right_eye": (399, 349)}
        self.assertLess(bq.face_keep(big), bq.face_keep(small))
        self.assertEqual(bq.hand_strength((527, 147, 693, 314), 0.6), 0.6)
        self.assertEqual(bq.hand_strength((108, 385, 497, 773), 0.6), bq.BIG_HAND_MOST)


class Bench(unittest.TestCase):
    def run_bench(self, maker=base_bench.Fake, **env):
        made = []

        def keep(steps):
            made.append(maker(steps))
            return made[-1]
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"BENCH_SIZE": "192x288", **env}):
            code = base_bench.run(Path(d), keep)
            return code, json.loads((Path(d) / "bench.json").read_text()), {p.name for p in Path(d).iterdir()}, made[0]

    def test_every_method_keeps_the_large_size(self):
        """広げて描いた絵を、元の大きさへ縮めない"""
        code, got, files, kit = self.run_bench(BENCH_SUBJECT="wave")
        self.assertEqual(code, 0)
        self.assertEqual([r["name"] for r in got["rows"]], ["base", *base_bench.METHODS.split(",")])
        for row in got["rows"]:
            self.assertEqual(row["size"], [192, 288] if row["name"] in ("base", "steps-28") else [288, 432], row["name"])
            self.assertIn(row["name"] + ".png", files)
        prompt = base_bench.SUBJECTS["wave"][1]
        self.assertEqual([p == prompt for p, _s, _k in kit.asked], [True, True, True, False])   # 言葉を足すのは手だけの回
        hand = kit.asked[-1]
        self.assertTrue(hand[0].startswith(bq.LOWERED_HAND))
        self.assertEqual(float(np.asarray(hand[2])[5, 5]), 0.0)

    def test_whole_picture_is_drawn_on_the_mended_hand(self):
        """手を直した絵の上に全体を描き足す。手の描き直しは、前の方法で済んでいれば使い回す"""
        _code, got, _files, kit = self.run_bench(BENCH_SUBJECT="wave", BENCH_METHODS="hand-0.6,both-0.6@0.25")
        self.assertEqual([r["name"] for r in got["rows"]], ["base", "hand-0.6", "both-0.6@0.25"])
        self.assertEqual(len(kit.asked), 2)
        prompt, _size, grid = kit.asked[1]
        self.assertEqual(prompt, base_bench.SUBJECTS["wave"][1])
        self.assertAlmostEqual(float(grid[237, 100]), bq.KEEP, places=2)   # 直した手を、また強く描き変えない
        self.assertAlmostEqual(float(grid[5, 280]), 0.25, places=2)

    def test_animal_is_not_mended_as_a_person(self):
        code, got, _files, kit = self.run_bench(BENCH_SUBJECT="cat")
        self.assertEqual(code, 0)
        self.assertEqual([r["name"] for r in got["rows"]], ["base", "plain", "whole-0.35", "whole-0.45", "steps-28"])

    def test_one_broken_method_does_not_lose_the_others(self):
        class Breaks(base_bench.Fake):
            def large(self, prompt, seed, big, strengths):
                if strengths == 0.35:
                    raise RuntimeError("落ちた")
                return super().large(prompt, seed, big, strengths)
        code, got, files, _kit = self.run_bench(Breaks, BENCH_SUBJECT="cat")
        self.assertEqual(code, 1)
        self.assertIn("whole-0.45.png", files)
        self.assertEqual(got["failed"], ["whole-0.35"])


if __name__ == "__main__":
    unittest.main()
