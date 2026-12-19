"""線画・清書のストロークを人が描く順に並べ直すか（ink_order）、線画の窓の頼みが描き足しの回を持たないか（draft_line_job）を確かめる。

前は道の順（主の輪郭を絵全体で先に、補足の線をあと。Plus は長い順）のまま引き、ペン先が顔から足へ、また髪へと飛んで、
線が絵のあちこちから現れた（B-361。832×1216 の人物で、ペンを上げて移る道のりの合計 33,196 画素、幅の 20% を超える飛びが 105 本中 69 回）。
直したあと、飛ぶ道のりが半分より短くなり、部位（顔・髪・胴・腕・脚）が 1 つずつまとまって描かれる（部位へ戻らない）ことを見る。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from atelier.ai import ink_order  # noqa: E402

W, H = 200, 400


def labels():
    """顔（11）・髪（2）・胴（4）・腕（14, 15）・脚（12, 13）の部位分け"""
    a = np.zeros((H, W), np.uint8)
    a[20:60, 60:140] = 2      # 髪
    a[50:110, 70:130] = 11    # 顔
    a[110:230, 60:140] = 4    # 胴
    a[110:230, 20:60] = 14    # 左腕
    a[110:230, 140:180] = 15  # 右腕
    a[230:390, 60:100] = 12   # 左脚
    a[230:390, 100:140] = 13  # 右脚
    return a


def line(a, b, what="輪郭"):
    n = 8
    return {"tool": "pen", "color": (22, 22, 25), "width": 2.0, "what": what,
            "points": [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n, 0.9) for k in range(n + 1)]}


def strokes():
    """主の輪郭を絵全体で先に、補足の線をあとに並べた道の順（直す前の並び）"""
    outer = [line((70, 50), (70, 105)), line((60, 230), (60, 385)), line((22, 115), (22, 225)), line((130, 50), (130, 105)),
             line((138, 230), (138, 385)), line((178, 115), (178, 225)), line((62, 112), (62, 228)), line((138, 112), (138, 228))]
    inner = [line((85, 70), (95, 70)), line((80, 300), (80, 380)), line((40, 150), (40, 200)), line((105, 70), (115, 70)),
             line((120, 300), (120, 380)), line((160, 150), (160, 200)), line((100, 130), (100, 210)), line((90, 95), (110, 95))]
    hair = [line((70, 25), (65, 55), what="形の補足"), line((130, 25), (135, 55), what="形の補足"), line((100, 22), (100, 48), what="形の補足")]
    return outer + inner + hair


class InkOrderTest(unittest.TestCase):
    def test_travel_drops_and_parts_stay_together(self):
        lab = labels()
        before = strokes()
        after = ink_order.order(before, (W, H), lab)
        self.assertEqual(len(after), len(before))   # 本数は変えない（順と向きだけ）
        m0, m1 = ink_order.travel(before, (W, H), lab), ink_order.travel(after, (W, H), lab)
        self.assertLess(m1["travel"], m0["travel"] * 0.5)
        self.assertLess(m1["jumps"], m0["jumps"])
        self.assertEqual(m1["part_back"], 0)        # 描き終えた部位へ戻らない
        self.assertGreater(m0["part_back"], 0)
        parts = [ink_order.part_of(s, lab, (W, H)) for s in after]
        self.assertEqual(parts, sorted(parts))      # 顔 → 髪 → 胴 → 腕 → 脚 の順
        self.assertEqual(parts[0], ink_order.FACE)

    def test_hair_keeps_root_first_and_shapes_stay(self):
        lab = labels()
        before = strokes()
        after = ink_order.order(before, (W, H), lab)
        key = lambda s: tuple(sorted(tuple(p[:2]) for p in s["points"]))   # noqa: E731
        self.assertEqual(sorted(map(key, before)), sorted(map(key, after)))   # 形は同じ（向きを逆にしただけ）
        for s in after:
            if s["what"] == "形の補足" and ink_order.part_of(s, lab, (W, H)) == ink_order.HAIR:
                self.assertLess(s["points"][0][1], s["points"][-1][1])   # 髪は根元（上）から毛先へ

    def test_without_parts_lines_are_drawn_place_by_place(self):
        before = strokes()
        after = ink_order.order(before, (W, H), None)
        self.assertEqual(len(after), len(before))
        m0, m1 = ink_order.travel(before, (W, H)), ink_order.travel(after, (W, H))
        self.assertLess(m1["travel"], m0["travel"] * 0.6)
        # 行ごとの走査（左上から右下へ 1 行ずつ）にしない: 始まりの y の順に並べ替えた並びと同じにならない
        ys = [s["points"][0][1] for s in after]
        self.assertNotEqual(ys, sorted(ys))


class DraftLineJobTest(unittest.TestCase):
    def test_draft_line_draws_once_and_leaves_refining_to_cleanup(self):
        from PIL import Image, ImageDraw
        from atelier.paint.draft_line_job import DraftLineJob
        from atelier.paint.tool_player import ToolJob
        im = Image.new("RGB", (120, 120), "white")
        ImageDraw.Draw(im).line((10, 60, 110, 60), fill=(20, 20, 20), width=3)
        empty = np.zeros((120, 120, 4), np.uint8)
        draft, full = DraftLineJob(im, "line", "pen", erase=False), ToolJob(im, "line", "pen", erase=False)
        self.assertTrue(draft.first_ops())                   # 初めの描き込みはする
        self.assertEqual(draft.refine(empty, 1), [])         # 描き足しの回は出さない（清書が受け持つ）
        self.assertTrue(full.refine(empty, 1))               # 清書などの頼みは前のまま描き足す


if __name__ == "__main__":
    unittest.main()
