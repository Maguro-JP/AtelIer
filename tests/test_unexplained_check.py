"""名前の付けられない物が描かれた側の検品・第2段（設計: unnamed-object-check-design、案B の消し込み）。

語彙に無い見た目は、名前で呼ぶ手段が無い。ここでは名前ではなく「塊」で捉える: 部位分け（segformer）の
類・検出器の箱・骨組みの範囲で「説明できる領域」を塗り、人物の輪郭の内側に囲まれて残った領域を
「説明の付かない領域」として枠付きで返す。部品（部位分け）が無い環境では黙って無効
（available が False で、崩れにはしない）。
扱い: この検品は腕と胴の間の背景のような、描けている所も拾う（誤検出が多い）。誤った検品は正しい絵を
描き直させて壊す不具合なので、測り方が直るまでは崩れに数えず、直しにも使わない。体の検品の結果に
記録し、サムネイルとアタリで件数を知らせるだけにする（サムネイルで落としまくって進めないのは改悪。
直しは間違えた線だけを消し、広く消さない。枠を四角ごと周りの色で埋めると、抱えた持ち物や腕の縁まで消えた）。
正直な限界: 人物の輪郭の外へ突き出た物や背景と地続きの物は、背景とつながるので拾えない"""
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
    領域があっても bad には入れない（腕と胴の間の背景も拾う検品で、AI モード・2 段・手動の検品・Pro モードが
    bad を崩れとして数え、正しい絵を「検品を通らなかった」にしていた）"""

    def test_unexplained_is_recorded_but_not_counted_as_a_flaw(self):
        im = Image.new("RGB", (100, 100), "white")
        # test_phases の import で ATELIER_CHECK=off が入るため、この試験だけ検品を有効に戻す
        # （test_sanity.py 等と同じ作法）。off のままだと sanity.check は記録を作らずに返す
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "parts_of", lambda _im: seg_with_pocket()):
            res = sanity.check(im, "1girl, solo", tags={"1girl": 0.9})
        self.assertEqual(res["unexplained"], {"available": True, "regions": [[45, 40, 55, 50]]})
        self.assertFalse(any("説明の付かない" in b for b in res["bad"]), res["bad"])


DOT = [14, 40, 24, 52]   # 説明の付かない物の役の黒い塊。人物の体の左の縁に付けて置く
# （体から離した所に置くと「体から離れている物」の崩れでサムネイルが描き直され、この検品の扱いを見分けられない）


class DotPainter(tp.Painter):
    """描く絵の体の縁に、説明の付かない物の役の黒い塊を置く画家（描く絵には毎回置く）"""

    def paint(self, prompt, seed, on_step=None, **kw):
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        from PIL import ImageDraw
        ImageDraw.Draw(im).rectangle(DOT, fill=(0, 0, 0))
        return im


def sanity_checks(pocket: bool):
    """体の検品だけを本物の sanity で行う検品の偽物。部位分けは、黒い塊を人物の形で囲んだ物を返し、
    pocket が真なら塊の所を部位分けのどの類でもない穴にする（説明の付かない領域が 1 つ出る）。
    部品の無い環境では sanity が「読めない」を返すので、読めた扱いにし、bad は説明の付かない領域の
    分だけを渡す（ほかの bad は環境の模型の有無で変わり、ここで見る物ではない）"""
    C = tp.hand_only_checks(bad_times=0)

    def seg_of(image):
        w, h = image.size
        seg = np.zeros((h, w), dtype=int)
        seg[DOT[1] - 8:DOT[3] + 8, 0:DOT[2] + 8] = 4
        if pocket and sum(image.getpixel(((DOT[0] + DOT[2]) // 2, (DOT[1] + DOT[3]) // 2))) < 300:
            seg[DOT[1]:DOT[3], DOT[0]:DOT[2]] = 0
        return seg

    def body(image, prompt, tags=None):
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "parts_of", seg_of), \
                mock.patch.object(handcheck, "_keypoints", lambda _im: {}):
            got = sanity.check(image, prompt, tags={"1girl": 0.9})
        return {"readable": True, "bad": [b for b in got["bad"] if "説明の付かない" in b], "avoid": [],
                "unexplained": got["unexplained"]}

    C.body = staticmethod(body)
    return C


class ReportOnlyWiringTest(unittest.TestCase):
    """説明の付かない領域は、記録して知らせるだけにする。崩れに数えず、サムネイルを描き直さず、
    アタリで枠を周りの色で埋めない（囲んだ物や腕の縁まで消して、物が変わった）"""

    def test_item_is_recorded_not_judged(self):
        self.assertEqual(items.item_of("説明の付かない領域がある（1 か所）"), "説明の付かない物")
        self.assertIn("説明の付かない物", phases.REPORT_ONLY)   # 崩れの言葉がどこから届いても、直さずに知らせて残す
        self.assertNotIn("説明の付かない物", items.PHASE_ITEMS[1])   # サムネイルでは判定しない
        self.assertNotIn("説明の付かない物", items.PHASE_ITEMS[2])   # アタリでも判定しない（測り方が直るまで）
        self.assertNotIn("説明の付かない物", items.SHAPE_ITEMS)   # 形の項目にしない（サムネイルと土台からの描き直しに乗せない）
        self.assertNotIn("fill_unexplained", phases.PURE_OPS)   # 枠を四角ごと周りの色で埋める直しは持たない

    def draw(self, C, painter=None):
        painter = painter or tp.Painter()
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, say=said.append)
        return got, said

    def test_regions_do_not_change_the_picture(self):
        # 同じ画家・同じ種で、説明の付かない領域が出る回と出ない回の絵は 1 画素も違わない
        # （前はアタリで枠を 3 画素広げた四角ごと周りの色で埋め、塊が消えて絵が変わった）
        found, _s1 = self.draw(sanity_checks(pocket=True), painter=DotPainter())
        clean, _s2 = self.draw(sanity_checks(pocket=False), painter=DotPainter())
        self.assertEqual(found["image"].tobytes(), clean["image"].tobytes())
        mended = [m["item"] for r in found["history"] for m in r.get("mends", [])]
        self.assertNotIn("説明の付かない物", mended, found["history"])
        self.assertFalse(any("説明の付かない" in f for f in found["left"]), found["left"])   # 崩れとして残さない

    def test_regions_do_not_redraw_the_thumbnail(self):
        # サムネイルの段階の検品で落としまくって進めないのは改悪。説明の付かない領域ではサムネイルを描き直さない
        _got, said = self.draw(sanity_checks(pocket=True), painter=DotPainter())
        _got2, said_clean = self.draw(sanity_checks(pocket=False), painter=DotPainter())
        thumbs = [m for m in said if m.startswith("サムネイルを直接描きました")]
        self.assertEqual(len(thumbs), len([m for m in said_clean if m.startswith("サムネイルを直接描きました")]), thumbs)
        self.assertEqual(len(thumbs), 1, thumbs)

    def test_flaw_wording_is_left_and_never_mended(self):
        # ほかの経路から「説明の付かない領域がある」が届いても、枠を埋めず、模型で描き直さず、知らせて残す
        C = tp.hand_only_checks(bad_times=0)
        C.body = staticmethod(lambda image, prompt, tags=None:
                              {"readable": True, "bad": ["説明の付かない領域がある（1 か所）"], "avoid": [],
                               "unexplained": {"available": True, "regions": [list(DOT)]}})
        got, _said = self.draw(C, painter=DotPainter())
        mended = [m["item"] for r in got["history"] for m in r.get("mends", [])]
        self.assertNotIn("説明の付かない物", mended, got["history"])
        self.assertTrue(any("説明の付かない領域がある" in f for f in got["left"]), got["left"])


if __name__ == "__main__":
    unittest.main()
