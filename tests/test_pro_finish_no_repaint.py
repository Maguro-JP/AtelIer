"""仕上げが、同じ広さを何回も塗り直さずに手本へ合わせ切ることを確かめる試験（B-515）。

仕上げは色を 64 色までしか試さず、実寸の絵では 7 割の画素が合わずに残った。減らないまま同じ広さを 3 回塗り、そのあと値ごとの色の短い筆で
もう一度塗っていた（仕上げで置く画素が、塗る広さの 3 倍を超える）。色の数を増やし、減らない回を続けない。合わせ切る細かさは変えない。"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402


class FinishDoesNotRepaintTest(unittest.TestCase):
    def test_finish_lays_each_place_about_once_and_matches(self):
        from atelier.ai import light_steps
        from atelier.paint import human_paint as hp
        src = Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png").convert("RGB")
        w, h = src.size
        goal = src.crop((w // 2 - 130, 40, w // 2 + 130, 300))
        before = light_steps.base_split(goal)["flat"].convert("RGB")   # 固有色だけの見え方から仕上げる
        a, b = np.asarray(before), np.asarray(goal)
        todo = int(hp.todo_of(a.astype(np.int16), b.astype(np.int16), True, smooth=True).sum())
        self.assertGreater(todo, 10000, "塗る所が少なく、試せていない")
        out, put = a.astype(np.float32).reshape(-1, 3).copy(), 0
        for e in hp.plan(a, b, 17, allow_white=True, exact=True):
            if e[0] == "move" and len(e[2]):
                put += len(e[2])
                out[e[2]] = e[4][:3]
        self.assertLessEqual(put, 1.3 * todo, f"仕上げが同じ所を塗り直した（塗る所 {todo} 画素に {put} 画素を置いた、{put / todo:.2f} 倍）")
        self.assertEqual(int((np.abs(out - b.reshape(-1, 3)).max(axis=1) > hp.FINISH).sum()), 0, "仕上げのあとに手本から外れた画素がある")


if __name__ == "__main__":
    unittest.main()
