"""Plus の塗りの筆の通り道（plus_reveal._walk_nearest）が、実寸の仕上げの点の数で止まらないこと（B-459）。

窓の経路で 832×1216 の Plus を流すと、仕上げ（変わる画素 318,607）の筆が 17 分ほど進まず、描き終わりまで 1,389 秒かかった。
裏の糸の _walk_nearest が、1 歩ごとに残りの点を全部測り直し（点の数の 2 乗）、縁の画素を 1 つずつ並べた数万点の帯が 1 本で
数十秒から数分かかって、表示が筆を上げたまま待ち続けた。
確かめること:
- 選ぶ点と順が、残りを全部測るたどり方（前の _walk_nearest）と 1 点も違わないこと（同じ距離の点は表の前の方。筆の運びも絵も変えない）
- 実寸の仕上げの帯ほどの点（6 万点）を、画面の筆が待たされない秒でたどり終えること
"""
import os
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

MOST = 20.0   # 6 万点をたどり終える秒の上限。前のたどり方は手元で 24,041 点に 28.5 秒（6 万点で 3 分ほど）、今は 1 秒ほど


def full_scan(xs, ys, start):
    """前の _walk_nearest（1 歩ごとに残りの点を全部測る）。順の物差し"""
    pts = np.stack([np.asarray(xs, np.float64), np.asarray(ys, np.float64)], 1)
    left = np.ones(len(pts), bool)
    out = []
    at = None if start is None else np.asarray(start[:2], np.float64)
    for _ in range(len(pts)):
        idx = np.flatnonzero(left)
        j = idx[0] if at is None else idx[int(np.argmin(((pts[idx] - at) ** 2).sum(1)))]
        left[j] = False
        at = pts[j]
        out.append((int(at[0]), int(at[1])))
    return out


class PlusWalkNearestTest(unittest.TestCase):
    def test_same_order_as_full_scan(self):
        from atelier.paint.plus_reveal import _walk_nearest
        rng = np.random.default_rng(7)
        for case in range(400):
            n = int(rng.integers(0, 300))
            xs = rng.integers(-5, int(rng.integers(1, 300)), n)
            ys = rng.integers(0, int(rng.integers(1, 300)), n)   # 狭い幅は同じ点・同じ距離の点が多く並ぶ
            if case % 5 == 0:
                xs = xs + rng.random(n)
            start = None if case % 3 == 0 else (float(rng.uniform(-50, 350)), float(rng.uniform(-50, 350)), 4)
            self.assertEqual(full_scan(xs, ys, start), _walk_nearest(xs, ys, start), case)

    def test_finish_sized_ring_does_not_stall(self):
        from atelier.paint.plus_reveal import _walk_nearest
        # 832×1216 の仕上げの塗りの縁と同じく、絵じゅうに散った画素の縁（1 画素ずつの点）
        yy, xx = np.nonzero(np.random.default_rng(3).random((1216, 832)) < 0.06)
        self.assertGreater(len(xx), 60_000)
        t = time.monotonic()
        path = _walk_nearest(xx, yy, (400, 600))
        took = time.monotonic() - t
        print(f"\n{len(xx)} 点をたどった秒: {took:.2f}", file=sys.stderr)
        self.assertEqual(len(path), len(xx))
        self.assertEqual(sorted(path), sorted(zip(xx.tolist(), yy.tolist())))
        self.assertLess(took, MOST, f"{len(xx)} 点のたどりに {took:.1f} 秒かかった（裏の塗りが追いつかず、筆が止まる）")


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    unittest.main()
