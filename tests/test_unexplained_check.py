"""名前の付けられない物が描かれた側の検品・第2段（設計: unnamed-object-check-design、案B の消し込み）。

語彙に無い見た目は、名前で呼ぶ手段が無い。ここでは名前ではなく「塊」で捉える: 部位分け（segformer）の
類・検出器の箱・骨組みの範囲で「説明できる領域」を塗り、人物の輪郭の内側に囲まれて残った領域を
「説明の付かない領域」として枠付きで返す。誤検出が高いので、初めは直しには使わない。
既存の REPORT_ONLY（透け）と同じ扱いで「知らせて残し、完成にしない理由にする」だけにし、
本物の回で知らせのうち本物が何割かを測ってから、直しへの昇格を判断する（設計の第2段）。
部品（部位分け）が無い環境では黙って無効（available が False で、崩れにはしない）。
正直な限界: 人物の輪郭の外へ突き出た物や背景と地続きの物は、背景とつながるので拾えない。
腕と胴の間の背景のような、囲まれた背景も拾う（だから直しには使わない）"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.qc import hand_check as handcheck  # noqa: E402
from atelier.qc import sanity  # noqa: E402
from atelier.qc import unexplained  # noqa: E402
from tests import test_phases as tp  # noqa: E402


def seg_with_pocket():
    """人物（服の類 4）の内側に、部位分けのどの類でもない 10×10 の塊がある部位分け"""
    seg = np.zeros((100, 100), dtype=int)
    seg[20:80, 30:70] = 4
    seg[40:50, 45:55] = 0
    return seg


class RegionsTest(unittest.TestCase):
    def test_enclosed_unexplained_blob_is_returned_with_its_box(self):
        self.assertEqual(unexplained.regions(seg_with_pocket()), [[45, 40, 55, 50]])

    def test_small_blob_is_not_returned(self):
        seg = seg_with_pocket()
        seg[40:50, 45:55] = 4
        seg[60:63, 45:48] = 0   # 3×3 は面積の下限未満
        self.assertEqual(unexplained.regions(seg), [])

    def test_blob_covered_by_a_detector_box_is_explained(self):
        # 検出器が名前で見つけた物の箱の中は、説明できる領域として塗る
        self.assertEqual(unexplained.regions(seg_with_pocket(), boxes=[[40, 35, 60, 55]]), [])

    def test_bone_line_explains_the_blob(self):
        # 骨組みの線が通る所は、説明できる領域として塗る
        seg = seg_with_pocket()
        self.assertEqual(unexplained.regions(seg, bones=[((49, 30), (49, 60))], least=0.005), [])
        self.assertEqual(unexplained.regions(seg, least=0.005), [[45, 40, 55, 50]])

    def test_gap_open_to_the_outside_is_not_a_blob(self):
        # 外とつながっている背景（腕と胴の間でも、外へ抜けていれば）は塊にしない
        seg = seg_with_pocket()
        seg[20:40, 45:55] = 0   # 上へ抜ける通り道
        self.assertEqual(unexplained.regions(seg), [])

    def test_no_person_no_regions(self):
        self.assertEqual(unexplained.regions(np.zeros((100, 100), dtype=int)), [])

    def test_bones_of_keypoints(self):
        kp = {"left_shoulder": (10, 10), "left_elbow": (20, 20), "left_wrist": (30, 25), "nose": (15, 5)}
        bones = unexplained.bones_of(kp)
        self.assertIn(((10, 10), (20, 20)), bones)
        self.assertIn(((20, 20), (30, 25)), bones)
        self.assertEqual(unexplained.bones_of({}), [])


class CheckTest(unittest.TestCase):
    def test_check_returns_regions_when_parts_exist(self):
        im = Image.new("RGB", (100, 100), "white")
        with mock.patch.object(handcheck, "parts_of", lambda _im: seg_with_pocket()), \
                mock.patch.object(handcheck, "_keypoints", lambda _im: {}):
            res = unexplained.check(im)
        self.assertTrue(res["available"])
        self.assertEqual(res["regions"], [[45, 40, 55, 50]])

    def test_check_is_silently_unavailable_without_parts(self):
        im = Image.new("RGB", (100, 100), "white")

        def boom(_im):
            raise RuntimeError("部位分けの模型がありません")

        with mock.patch.object(handcheck, "parts_of", boom):
            res = unexplained.check(im)
        self.assertEqual(res, {"available": False, "regions": []})


class SanityRecordTest(unittest.TestCase):
    """体の検品（sanity）の結果に、記録の形が残ること。形はここで固定する:
    res["unexplained"] = {"available": bool, "regions": [[x0, y0, x1, y1], ...]}。
    領域があれば bad に「説明の付かない領域がある（N か所）」が入る（知らせるだけの崩れ）"""

    def test_unexplained_is_recorded_in_sanity_result(self):
        im = Image.new("RGB", (100, 100), "white")
        # test_phases の import で ATELIER_CHECK=off が入るため、この試験だけ検品を有効に戻す
        # （test_sanity.py 等と同じ作法）。off のままだと sanity.check は記録を作らずに返す
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "parts_of", lambda _im: seg_with_pocket()):
            res = sanity.check(im, "1girl, solo", tags={"1girl": 0.9})
        self.assertEqual(res["unexplained"], {"available": True, "regions": [[45, 40, 55, 50]]})
        self.assertTrue(any("説明の付かない領域がある（1 か所）" in b for b in res["bad"]), res["bad"])


class ReportOnlyWiringTest(unittest.TestCase):
    def test_item_and_report_only(self):
        self.assertEqual(items.item_of("説明の付かない領域がある（1 か所）"), "説明の付かない物")
        self.assertIn("説明の付かない物", phases.REPORT_ONLY)   # 直しはせず、知らせて残す（完成にしない）
        self.assertIn("説明の付かない物", items.PHASE_ITEMS[1])   # サムネイルで測る
        self.assertIn("説明の付かない物", items.PHASE_ITEMS[2])   # アタリで測る
        self.assertNotIn("説明の付かない物", items.SHAPE_ITEMS)   # 直しに昇格させないので、形の項目には入れない

    def draw(self, C):
        painter = tp.Painter()
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            return phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, say=said.append)

    def test_unexplained_is_left_unfinished_and_never_mended(self):
        C = tp.hand_only_checks(bad_times=0)
        C.body = staticmethod(lambda image, prompt, tags=None:
                              {"readable": True, "bad": ["説明の付かない領域がある（1 か所）"], "avoid": []})
        got = self.draw(C)
        self.assertTrue(any("説明の付かない領域がある" in f for f in got["left"]), got["left"])
        mended = [m["item"] for r in got["history"] for m in r.get("mends", [])]
        self.assertNotIn("説明の付かない物", mended, got["history"])


if __name__ == "__main__":
    unittest.main()
