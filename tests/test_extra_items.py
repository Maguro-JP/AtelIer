"""頼んでいない服・持ち物の検品（tools/gen/tagger.extras）。白いビキニを頼んで白い上着が描かれた絵を、頼みと違う絵として返す"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "gen"))
import tagger  # noqa: E402


class ExtraItems(unittest.TestCase):
    def test_unasked_shirt_is_found(self):
        got = {"white shirt": 0.85, "open shirt": 0.7, "bikini": 0.9, "beach": 0.8}
        self.assertEqual(tagger.extras("1girl, white bikini, beach", got), ["white shirt", "open shirt"])

    def test_asked_items_and_weak_reads_are_not_counted(self):
        got = {"straw hat": 0.9, "jacket": 0.2, "bikini": 0.9}
        self.assertEqual(tagger.extras("1girl, bikini, straw hat", got), [])

    def test_unasked_sarong_is_found(self):
        # ビキニを頼んで、腰に長い布（sarong）を巻いた絵が出た（Windows の描画）
        self.assertEqual(tagger.extras("1girl, white bikini, beach", {"sarong": 0.93, "sandals": 0.84}), ["sarong"])

    def test_faint_open_shirt_is_found(self):
        # 薄い羽織りは確からしさが低く出た（Windows の描画 種 7: white shirt 0.37、open clothes 0.48）
        got = {"white bikini": 0.9, "white shirt": 0.37, "open clothes": 0.48, "jewelry": 0.95}
        self.assertEqual(tagger.extras("1girl, white bikini, beach", got), ["open clothes", "white shirt"])

    def test_check_side_does_not_decide_what_a_uniform_includes(self):
        # 制服のスカートが頼みの一部かは、検品側の固定した一覧では決めない。ここは候補を出すまでで、
        # 一部かの判断は思考の模型がその回の頼みでする（tests/test_request_belong.py。利用者の指示、2026-12-01）
        got = {"skirt": 0.9, "pleated skirt": 0.8, "jacket": 0.7, "school uniform": 0.9, "hat": 0.6}
        self.assertEqual(tagger.extras("1girl, solo, red scarf, school uniform", got),
                         ["skirt", "pleated skirt", "jacket", "hat"])
        # 語の途中の一致では頼んだ物にしない（水着に上着は候補のまま）
        self.assertEqual(tagger.extras("1girl, swimsuit", {"jacket": 0.7}), ["jacket"])


class LineartMissing(unittest.TestCase):
    def test_colored_item_is_checked_without_color_on_lineart(self):
        from atelier.ai import phases
        req = {"readable": True, "missing": ["red scarf", "blue hat"], "read": {"scarf": 0.8, "hat": 0.05}}
        self.assertEqual(phases._missing(req, lineart=True), ["描かれていない: blue hat"])   # 物そのものが無ければ出す
        self.assertEqual(phases._missing(req), ["描かれていない: red scarf", "描かれていない: blue hat"])   # 色の絵では色ごと見る


if __name__ == "__main__":
    unittest.main()
