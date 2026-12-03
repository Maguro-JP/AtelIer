"""名前の付けられない物が描かれた側の検品・第2段（設計: unnamed-object-check-design、案B の消し込み）。

語彙に無い見た目は、名前で呼ぶ手段が無い。ここでは名前ではなく「塊」で捉える: 部位分け（segformer）の
類・検出器の箱・骨組みの範囲で「説明できる領域」を塗り、人物の輪郭の内側に囲まれて残った領域を
「説明の付かない領域」として枠付きで返す。部品（部位分け）が無い環境では黙って無効
（available が False で、崩れにはしない）。
直し: 初めは知らせるだけ（REPORT_ONLY）だったが、検品には必ず効く直しを用意するという利用者の
決まりに反する（検出されたら直しが無く、必ず未完成で終わる）ため、アタリで囲んで周りの色で
埋めて消す直しを用意した（頼んでいない文字を背景で埋める直しと同じ型。名前の無い物を模型で
描き直すと、別の名前の無い物が出る）。枠が取れないときは直しようがないので、今までどおり
残った崩れとして正直に出す。直しが尽きたら、形の項目と同じくサムネイルと土台からの描き直しに
逃がし、それでも減らなければ一番良い候補で進む（未完成として出す）。
正直な限界: 人物の輪郭の外へ突き出た物や背景と地続きの物は、背景とつながるので拾えない。
腕と胴の間の背景のような、囲まれた背景も拾う（埋めても周りの背景色になるので、害は小さい）"""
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
    領域があれば bad に「説明の付かない領域がある（N か所）」が入り、枠は phases の直し（アタリで囲んで埋める）に渡る"""

    def test_unexplained_is_recorded_in_sanity_result(self):
        im = Image.new("RGB", (100, 100), "white")
        # test_phases の import で ATELIER_CHECK=off が入るため、この試験だけ検品を有効に戻す
        # （test_sanity.py 等と同じ作法）。off のままだと sanity.check は記録を作らずに返す
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "parts_of", lambda _im: seg_with_pocket()):
            res = sanity.check(im, "1girl, solo", tags={"1girl": 0.9})
        self.assertEqual(res["unexplained"], {"available": True, "regions": [[45, 40, 55, 50]]})
        self.assertTrue(any("説明の付かない領域がある（1 か所）" in b for b in res["bad"]), res["bad"])


DOT = [4, 40, 16, 52]   # 人物の左の白い余白に置く、説明の付かない物の役の黒い塊


class DotPainter(tp.Painter):
    """描く絵の白い余白に、説明の付かない物の役の黒い塊を置く画家。
    埋める直しが効けば塊は周りの白で埋まって消える（検品の偽物は塊の中心の色で判定する）。
    塊が下描きと土台の両方から消えたら、以後の描き重ねでは戻らない（実物の流れでも、消した物は
    土台の色にも下描きにも残らないので、描き重ねで復活しない）。消えたかどうかは検品の偽物が
    絵を見て画家に知らせる（dot_gone）"""

    dot_gone = False

    def paint(self, prompt, seed, on_step=None, **kw):
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        if not self.dot_gone:
            from PIL import ImageDraw
            ImageDraw.Draw(im).rectangle(DOT, fill=(0, 0, 0))
        return im


def dot_checks(painter):
    """体の検品の偽物。黒い塊が絵に残っている間だけ、説明の付かない領域の崩れと枠を返す。
    塊の消えた絵を見たら、画家にも知らせる（以後の描き重ねで塊は戻らない）"""
    C = tp.hand_only_checks(bad_times=0)

    def body(image, prompt, tags=None):
        cx, cy = (DOT[0] + DOT[2]) // 2, (DOT[1] + DOT[3]) // 2
        if sum(image.getpixel((cx, cy))) < 300:
            return {"readable": True, "bad": ["説明の付かない領域がある（1 か所）"], "avoid": [],
                    "unexplained": {"available": True, "regions": [list(DOT)]}}
        painter.dot_gone = True
        return {"readable": True, "bad": [], "avoid": [], "unexplained": {"available": True, "regions": []}}

    C.body = staticmethod(body)
    return C


class MendWiringTest(unittest.TestCase):
    """検品には必ず効く直しを用意する（利用者の決まり）。知らせるだけの項目から外し、
    アタリで囲んで周りの色で埋める直しを持たせる。形の項目に入れ、アタリで直しきれないときは
    サムネイルと土台からの描き直し（一番良い候補で進む出口）にも逃がせるようにする"""

    def test_item_is_measured_and_has_a_mend_now(self):
        self.assertEqual(items.item_of("説明の付かない領域がある（1 か所）"), "説明の付かない物")
        self.assertNotIn("説明の付かない物", phases.REPORT_ONLY)   # 知らせるだけの項目からは外す（直しができた）
        self.assertIn("説明の付かない物", items.PHASE_ITEMS[1])   # サムネイルで測る
        self.assertIn("説明の付かない物", items.PHASE_ITEMS[2])   # アタリで測る
        self.assertIn("説明の付かない物", items.SHAPE_ITEMS)   # 形の項目（直しきれないときは描き直しで逃がす）

    def draw(self, C, painter=None):
        painter = painter or tp.Painter()
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            return phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, say=said.append)

    def test_unexplained_is_filled_at_atari_and_can_finish(self):
        painter = DotPainter()
        got = self.draw(dot_checks(painter), painter=painter)
        mends = [m for r in got["history"] for m in r.get("mends", []) if m["item"] == "説明の付かない物"]
        self.assertTrue(mends, got["history"])   # アタリで直しが入る（前は直しが無く、必ず残った崩れになった）
        self.assertTrue(all(m["mend"] == "説明の付かない物を周りで埋める" for m in mends), mends)   # 模型で描き直さない
        self.assertTrue(any(m["changed"] for m in mends), mends)   # 実際に絵が変わった直しがある
        self.assertFalse(any("説明の付かない" in f for f in got["left"]), got["left"])   # 直って残った崩れにならない
        cx, cy = (DOT[0] + DOT[2]) // 2, (DOT[1] + DOT[3]) // 2
        self.assertGreater(sum(got["image"].getpixel((cx, cy))), 300)   # 塊は周りの色で埋まって消えている

    def test_unexplained_without_regions_stays_left(self):
        # 枠が取れない（検品が枠を返さない）ときは、囲んで消しようがない。正直に残った崩れとして出す
        C = tp.hand_only_checks(bad_times=0)
        C.body = staticmethod(lambda image, prompt, tags=None:
                              {"readable": True, "bad": ["説明の付かない領域がある（1 か所）"], "avoid": []})
        got = self.draw(C)
        self.assertTrue(any("説明の付かない領域がある" in f for f in got["left"]), got["left"])
        mended = [m["item"] for r in got["history"] for m in r.get("mends", [])]
        self.assertNotIn("説明の付かない物", mended, got["history"])

    def test_unexplained_that_survives_the_fill_is_left_after_trying(self):
        # 埋めても消えない（検品が返し続ける）ときは、直しを試したうえで、残った崩れとして進む（止まらない）
        C = tp.hand_only_checks(bad_times=0)
        C.body = staticmethod(lambda image, prompt, tags=None:
                              {"readable": True, "bad": ["説明の付かない領域がある（1 か所）"], "avoid": [],
                               "unexplained": {"available": True, "regions": [list(DOT)]}})
        got = self.draw(C, painter=DotPainter())
        mended = [m["item"] for r in got["history"] for m in r.get("mends", [])]
        self.assertIn("説明の付かない物", mended, got["history"])   # 直しは試した
        self.assertTrue(any("説明の付かない領域がある" in f for f in got["left"]), got["left"])   # それでも残れば正直に残す


if __name__ == "__main__":
    unittest.main()
