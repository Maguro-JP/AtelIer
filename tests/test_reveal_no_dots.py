"""筆で描き込む様子（atelier/paint/brush_reveal.py の Plan）が、小さなかけらごとに筆を置いて点を打つように描かないかを数える。

塗りの細かい所は、同じ色の小さなかけらごとに 1 回ずつ筆を置いていた。本物の絵の塗りの工程で、細かい所の筆 683 本のうち
609 本が筆の太さより短い道のりで、紙に点を打つ動きに見えた。近い同じ色のかけらを 1 本の筆の通り道でつなぐ形にした。
"""
from __future__ import annotations

import bisect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def dots(plan) -> tuple[int, int]:
    """細かい所の段の筆の数と、そのうち道のりが筆の太さより短い筆（点）の数"""
    s0, s1 = plan.stage["detail"]
    n = d = 0
    for a, b, _k in plan.strokes:
        if not s0 <= a <= s1:
            continue
        i0, i1 = bisect.bisect_left(plan._ttimes, a), bisect.bisect_right(plan._ttimes, b)
        seg = plan.tips[i0:i1]
        L = sum(np.hypot(seg[j + 1][1] - seg[j][1], seg[j + 1][2] - seg[j][2]) for j in range(len(seg) - 1))
        r = abs(plan._meta[i0][0] or 1.0)
        n += 1
        d += int(L < max(2.0, r))
    return n, d


class RevealNoDotsTest(unittest.TestCase):
    def test_small_same_color_bits_are_joined_into_strokes(self):
        from atelier.paint.brush_reveal import Plan
        rng = np.random.default_rng(3)
        after = Image.new("RGB", (240, 240), "white")
        g = ImageDraw.Draw(after)
        g.rectangle([20, 20, 220, 220], fill=(200, 170, 150))   # 大きな面（筆で塗る）
        for _ in range(60):   # 面の中の、同じ色の小さなかけら（髪の毛先や布の柄のような細かい所）
            x, y = rng.integers(40, 200, 2)
            g.rectangle([int(x), int(y), int(x) + 1, int(y) + 1], fill=(60, 40, 30))
        plan = Plan(Image.new("RGB", (240, 240), "white"), after, group_colors=True)
        plan.fill()
        n, d = dots(plan)
        self.assertGreater(n, 0)
        self.assertLessEqual(d, 6, f"細かい所の筆 {n} 本のうち {d} 本が点を打つだけの筆")

    def test_plus_color_replay_does_not_tap_single_dabs(self):
        """Plus の塗り（plus_reveal.ColorReplay）も、1 升だけの色の所に筆を 1 回置いて点を打たない"""
        from atelier.paint.plus_reveal import ColorReplay
        rng = np.random.default_rng(5)
        after = Image.new("RGB", (240, 240), "white")
        g = ImageDraw.Draw(after)
        g.rectangle([10, 10, 230, 230], fill=(90, 110, 70))
        for _ in range(30):   # 面の中の、色の違う小さな所（1 升ほど）
            x, y = rng.integers(20, 210, 2)
            g.ellipse([int(x), int(y), int(x) + 12, int(y) + 12], fill=tuple(int(v) for v in rng.integers(0, 255, 3)))
        r = ColorReplay(Image.new("RGB", (240, 240), "white"), after)
        strokes, cur = [], 0
        for step in r.steps:
            if step is None:
                if cur:
                    strokes.append(cur)
                cur = 0
            else:
                cur += 1
        if cur:
            strokes.append(cur)
        single = sum(1 for n in strokes if n == 1)
        # 直す前は 29 本のうち 12 本（41%）、直したあとは 25 本のうち 4 本。もう塗った所に重なって 1 回で終わる筆は残る
        self.assertLessEqual(single, max(2, len(strokes) // 5), f"筆 {len(strokes)} 本のうち {single} 本が 1 回置くだけの点")


if __name__ == "__main__":
    unittest.main()
