"""確かめ直しの責任の判定（B-177）。直しで別の項目の崩れが増えたとき、直した所と重なる崩れだけを直しの責任にする。

1. 直した所（変わった画素を少し広げた範囲）から離れた所で手の崩れが増えたときは、直しを戻さない。増えた崩れは消さずに
   残して次の確かめで測り直す（本物の模型の回 47524766270 で、左右の端の帯の中だけをならした端の筋の直しが、
   160 画素以上離れた手の崩れの揺れで「手が壊れた」と 2 回戻され、残った崩れになった）。直す前の作りで落ちることを確かめた
2. 直した所と重なる手の崩れが増えたときは、今まで通り戻す（見逃しを増やさない）
3. 場所の分からない崩れ（枠を持たない手の文）が増えたときは、今まで通り戻す
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from tests import test_audit_holes as holes  # noqa: E402
from tests.test_audit_holes import make_checks, run  # noqa: E402
from tests.test_phases import CLEAN_HAND, Painter  # noqa: E402


def setUpModule():
    holes.setUpModule()   # tests/test_audit_holes.py と同じく、サムネイルの形の描き直しは切ってアタリから後を見る


def tearDownModule():
    holes.tearDownModule()


MARK = (1, 2, 3)   # 直しが絵に残した印。印のある絵は手が崩れたと返す（直しのあとに手の崩れが増えた役）
SIZE = (256, 96)   # 人物は横の 35〜65%（x 90〜166）。体の直しの囲みは広げても x 65〜191 に収まる
BLAMED = "「ほかの崩れ」の直しで「手」が壊れたので"


class Marking(Painter):
    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        out = super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
        box = mask.convert("L").getbbox() if mask is not None else None
        if box:
            out.putpixel(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), MARK)
        return out


def checks_with(after):
    """体の崩れを直させ、直しの印のある絵では手の検品が after を返す検品"""
    base = make_checks(body_bad=["体が崩れている"])

    class C(base):
        @staticmethod
        def hands(image, prompt):
            marked = MARK in [c for _n, c in (image.convert("RGB").getcolors(1 << 16) or [])]
            return dict(after if marked else CLEAN_HAND)
    return C


def hand_at(box, text="指が 6 本"):
    return {"readable": True, "bad": [f"手 1: {text}"], "hands": [{"box": list(box), "bad": [text], "seen": True}],
            "feet": [], "faces": []}


class BlameByPlaceTest(unittest.TestCase):
    def test_far_hand_does_not_revert_and_the_flaw_is_kept(self):
        got, said = run(Marking(), checks_with(hand_at([220, 40, 250, 70])), size=SIZE)
        self.assertFalse([s for s in said if BLAMED in s], [s for s in said if "壊れたので" in s])
        # 戻さなかった訳を知らせ、増えた手の崩れは消さずに残す（次の確かめで測り直す）
        self.assertTrue([s for s in said if "直した所から離れている" in s], said)
        # 確かめの済んでいた手を、同じ工程の確かめの最後でもう一度測り、残った崩れとして最後まで持つ
        self.assertTrue([s for s in said if s.startswith("「アタリ／確かめる 手」: 崩れ 手 1:")], said)
        self.assertTrue([f for f in got["left"] if "手 1:" in str(f)], got["left"])

    def test_hand_on_the_mended_place_still_reverts(self):
        _got, said = run(Marking(), checks_with(hand_at([110, 40, 140, 70])), size=SIZE)
        self.assertTrue([s for s in said if BLAMED in s], said)

    def test_hand_without_a_box_still_reverts(self):
        unplaced = {"readable": True, "bad": ["指がくっついている（3 本）"], "hands": [], "feet": [], "faces": []}
        _got, said = run(Marking(), checks_with(unplaced), size=SIZE)
        self.assertTrue([s for s in said if BLAMED in s], said)

    def test_place_helpers(self):
        from PIL import Image
        a = Image.new("RGB", (100, 50), "white")
        b = a.copy()
        b.putpixel((10, 20), (0, 0, 0))
        self.assertEqual(phases._changed_box(a, b, 5), [5, 15, 16, 26])
        self.assertIsNone(phases._changed_box(a, a.copy(), 5))   # 変わった所が無ければ場所は分からない
        self.assertIsNone(phases._changed_box(a, a.resize((50, 25)), 5))
        self.assertTrue(phases._boxes_meet([0, 0, 10, 10], [9, 9, 20, 20]))
        self.assertFalse(phases._boxes_meet([0, 0, 10, 10], [10, 0, 20, 10]))

    def test_unplaced_face_and_detached_texts_still_revert(self):
        # 枠を返さない検品の文（体の検品の「顔の外に目」、ポーズの検品の「手首も腰から離れている」）は、同じ項目の枠が
        # 離れた所にあっても場所が分からない崩れ。前の版と同じく直しの責任にする（見逃しを増やさない）
        mended = [65, 0, 191, 96]
        far_face = [([220, 40, 250, 70], "face")]
        far_part = [([220, 40, 250, 70], "part")]
        self.assertTrue(phases._blamed("顔", ["顔: 目が描かれていない（顔の無い人に読める）", "顔の外に目（eye）"],
                                       far_face, far_face, mended))
        self.assertTrue(phases._blamed("顔", ["顔が多い"], far_face, far_face, mended))
        self.assertTrue(phases._blamed("位置ずれ", ["体から離れている物がある（1 個）",
                                                 "手を腰に当てる姿勢を頼んだが、どちらの手首も腰から離れている"],
                                       far_part, far_part, mended))
        # 顔の検品・離れた物の検品の文だけで、枠が直した所から離れていれば、直しの責任にしない
        self.assertFalse(phases._blamed("顔", ["顔: 目が描かれていない（顔の無い人に読める）", "顔 1: 目が足りない"],
                                        far_face, far_face, mended))
        self.assertFalse(phases._blamed("位置ずれ", ["体から離れている物がある（1 個）"], far_part, far_part, mended))


if __name__ == "__main__":
    unittest.main()
