"""検証 #44 の最終検品に残った 5 件の崩れ（手の形が読めない・足の指 2 本・肘の比 0.25・
縮めると主役が目立たない・色がマフラーだけ）の再発防止。

#44 で分かった落ち方:
- 手・足: 下塗りが手を崩しても、形の見張り（shape_of）が「手の検品が読めない」絵を
  比べる対象から外していた（readable でないと None）ので、崩した工程の出力が通った。
- 肘の比: 骨の比は仕上げで測るのに、形の見張りの比べる物に入っていなかった。
  体の検品（sanity）も、比が大きい方しか見ず、短すぎる前腕（0.25）を通していた。
- 足: 指の点を置けないほど崩れた足は、足そのものが見つからず検品が黙って通した。
- 縮めて見る: 検品は落ちる（差 6.0）が、直しは模型の全体描き直しだけで、#44 では
  2 回とも差 0.0（絵が変わらない）で終わった。決まった操作の直しが無かった。
- 色: 下塗りの検品は色の数・斑点・塗り残しだけ。灰色の線画に 1 色だけ乗った絵は
  「色が散っている（20 色）」にもならず、色が付いていないことを見る検品が無かった
  （#44 の最終絵: 主役のうち彩度のある所は 7% だけ）。
"""
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.qc import hand_check, sanity  # noqa: E402
from tests.test_atari_first import MARK, Painter, base_checks, run  # noqa: E402
from tests.test_phases import CLEAN_HAND  # noqa: E402

FINAL44 = ROOT.parent / "goals" / "goal" / "hidden_files" / "precise-real-44-final.png"


class BoneRatioTest(unittest.TestCase):
    def test_short_forearm_is_off(self):
        """#44 の left_elbow 0.25（前腕が上腕の 1/4）は、短い方でも外れていると判定する"""
        self.assertTrue(sanity.bone_off(0.25))
        self.assertTrue(sanity.bone_off(2.8))    # 長い方（腕が 3 本の絵の 2.8）も今までどおり
        self.assertFalse(sanity.bone_off(1.0))
        self.assertFalse(sanity.bone_off(None))

    def test_pose_check_names_the_elbow_ratio(self):
        """工程の骨組み検品が、0.25 の肘を崩れとして名指しする（測る側の証拠）"""
        kp = {"left_shoulder": (40.0, 20.0), "left_elbow": (40.0, 60.0), "left_wrist": (40.0, 70.0),
              "right_shoulder": (60.0, 20.0), "right_elbow": (60.0, 60.0), "right_wrist": (60.0, 100.0)}
        skel = Image.new("RGB", (100, 120), "white")
        with mock.patch("atelier.ai.two_stage.keypoints", return_value=kp), \
                mock.patch("atelier.ai.two_stage.pose_map", return_value=(skel, 6)):
            res = phases.Checks.pose(Image.new("RGB", (100, 120), "white"))
        self.assertTrue(res["readable"])
        self.assertTrue(any("left_elbow 0.25" in b for b in res["bad"]), res["bad"])


class FeetNotFoundTest(unittest.TestCase):
    def _feet_module(self, found):
        m = types.ModuleType("feet")
        m.count_toes = lambda im: found
        m.public = lambda fs: [dict(f) for f in fs]
        m.sharp_reference = lambda im, side: 1.0
        m.sharpness = lambda im, box: 1.0
        return m

    def test_full_body_without_any_foot_is_a_flaw(self):
        """全身を頼んだのに足が 1 つも見つからない（指の点を置けないほど崩れている）は、黙って通さない"""
        im = Image.new("RGB", (64, 96), "white")
        with mock.patch.object(hand_check, "ensure_feet_model", lambda fetch=True: True), \
                mock.patch.dict(sys.modules, {"feet": self._feet_module([])}):
            _found, bad, why = hand_check.check_feet(im, fetch=False, asked="1girl, full body, standing", tags={})
        self.assertEqual(why, "")
        self.assertTrue(any("足が見つからない" in b for b in bad), bad)

    def test_no_full_body_no_foot_flaw(self):
        """全身でない頼み（上半身など）では、足が写っていなくても崩れにしない"""
        im = Image.new("RGB", (64, 96), "white")
        with mock.patch.object(hand_check, "ensure_feet_model", lambda fetch=True: True), \
                mock.patch.dict(sys.modules, {"feet": self._feet_module([])}):
            _found, bad, _why = hand_check.check_feet(im, fetch=False, asked="1girl, portrait, upper body", tags={})
        self.assertEqual(bad, [])


class FeetTagMatchTest(unittest.TestCase):
    """足の「覆われている」判定はタグ単位で見る。頼み文の部分文字列で見ると "wheels" に
    "heels" が当たって足の検品が丸ごと無効になり、タグの末尾一致では "horseshoes" が
    靴扱いになった（バグ捜し 2026-12-02 の AtelIer #1）"""

    def _feet_module(self, found):
        m = types.ModuleType("feet")
        m.count_toes = lambda im: found
        m.public = lambda fs: [dict(f) for f in fs]
        m.sharp_reference = lambda im, side: 1.0
        m.sharpness = lambda im, box: 1.0
        return m

    def _check(self, asked, tags):
        im = Image.new("RGB", (64, 96), "white")
        with mock.patch.object(hand_check, "ensure_feet_model", lambda fetch=True: True), \
                mock.patch.dict(sys.modules, {"feet": self._feet_module([])}):
            return hand_check.check_feet(im, fetch=False, asked=asked, tags=tags)

    def test_wheels_in_prompt_does_not_cover_feet(self):
        """車輪（wheels）を頼んでも足の検品は無効にならない"""
        _found, bad, _why = self._check("1girl, full body, bicycle, wheels", {})
        self.assertTrue(any("足が見つからない" in b for b in bad), bad)

    def test_horseshoes_tag_does_not_count_as_shod(self):
        """蹄鉄（horseshoes）のタグは靴ではない"""
        self.assertFalse(hand_check.shod({"horseshoes": 0.9}))
        _found, bad, _why = self._check("1girl, full body, standing", {"horseshoes": 0.9})
        self.assertTrue(any("足が見つからない" in b for b in bad), bad)

    def test_real_shoe_tags_still_cover_feet(self):
        """本物の靴タグでは従来どおり覆われているものとして扱う"""
        self.assertTrue(hand_check.shod({"shoes": 0.9}))
        self.assertTrue(hand_check.shod({"brown_shoes": 0.9}))   # 複合タグも靴
        _found, bad, _why = self._check("1girl, full body, shoes", {})
        self.assertEqual(bad, [])
        _found, bad, _why = self._check("1girl, full body, high heels", {})
        self.assertEqual(bad, [])


class ProminenceTest(unittest.TestCase):
    def pale_figure(self):
        im = Image.new("RGB", (120, 160), (200, 200, 200))
        d = ImageDraw.Draw(im)
        d.rectangle([45, 30, 75, 140], fill=(225, 185, 180))   # 色は違うが明るさが紙とほぼ同じ人物
        d.ellipse([48, 8, 72, 32], fill=(225, 185, 180))
        return im

    def test_prominence_fix_makes_subject_stand_out(self):
        """縮めると主役が目立たない絵に、決まった操作の直しで差が付く（模型の描き直し頼みにしない）"""
        im = self.pale_figure()
        before = pt.shrink_view(im)
        self.assertTrue(before["readable"])
        self.assertLess(before["contrast"], pt.SHRINK_CONTRAST)   # 検品が落ちる絵であること
        fixed, hit = pt.prominence_fix(im)
        self.assertTrue(hit)
        after = pt.shrink_view(fixed)
        self.assertGreaterEqual(after["contrast"], pt.SHRINK_CONTRAST, after)
        self.assertEqual(fixed.getpixel((2, 2)), im.getpixel((2, 2)))   # 紙の所は変えない


class ColorShareTest(unittest.TestCase):
    def gray_figure(self):
        im = Image.new("RGB", (120, 160), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([40, 30, 80, 140], fill=(120, 120, 120))
        d.ellipse([45, 5, 75, 32], fill=(150, 150, 150))
        d.rectangle([40, 55, 80, 65], fill=(200, 30, 30))   # マフラーだけ赤い（#44 と同じ落ち方）
        return im

    def colored_figure(self):
        im = Image.new("RGB", (120, 160), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([40, 30, 80, 140], fill=(60, 80, 180))
        d.ellipse([45, 5, 75, 32], fill=(240, 200, 170))
        return im

    def test_colored_share_separates_gray_from_colored(self):
        self.assertLess(pt.colored_share(self.gray_figure()), pt.COLOR_SHARE_LEAST)
        self.assertGreater(pt.colored_share(self.colored_figure()), 0.5)

    @unittest.skipUnless(FINAL44.exists(), "#44 の最終絵が無い")
    def test_run44_final_is_flagged_as_uncolored(self):
        """#44 の最終絵そのもので、色の検品が落ちる（直す前の数字）"""
        share = pt.colored_share(Image.open(FINAL44).convert("RGB"))
        self.assertIsNotNone(share)
        self.assertLess(share, pt.COLOR_SHARE_LEAST, share)

    def test_flaw_text_classifies_as_color_thinness(self):
        self.assertEqual(items.item_of("色が付いていない（主役のうち色の付いた所 0.07）"), "色の薄さ")
        self.assertIn("色の薄さ", items.PHASE_ITEMS[4])

    def test_saturate_op_raises_share(self):
        im = Image.new("RGB", (120, 160), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([40, 30, 80, 140], fill=(160, 130, 135))   # くすんだ色（彩度が境の少し下）
        before = pt.colored_share(im)
        fixed, hit = pt.saturate_subject(im)
        self.assertTrue(hit)
        self.assertGreater(pt.colored_share(fixed), before)


class ShapeGuardHoleTest(unittest.TestCase):
    """形の見張り（shape_of）の穴: 手が読めなくなった崩れと、骨の比の崩れを比べる物に入れる"""

    def _painter(self):
        class P(Painter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                out = image.convert("RGB").copy()
                if strength == phases.BASE_OVER:   # 下塗りの描き重ねで崩す
                    out.putpixel((0, 0), MARK)
                return out
        return P()

    def test_phase_that_makes_hands_unreadable_is_not_taken(self):
        unreadable = {"readable": False, "bad": ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"],
                      "hands": [{"box": [10, 10, 30, 30], "bad": ["手の形が読めない（指がくっついたか、ぼやけている）"],
                                 "seen": True, "unreadable": True}],
                      "feet": [], "faces": []}

        def hands(image):
            return dict(unreadable) if image.convert("RGB").getpixel((0, 0)) == MARK else dict(CLEAN_HAND)

        got, said, kept = run(self._painter(), base_checks(hands))
        self.assertTrue(any("「下塗り」で形・数の崩れが新しく出たので" in m for m in said), said)
        self.assertNotEqual(got["image"].convert("RGB").getpixel((0, 0)), MARK)

    def test_phase_that_breaks_bone_ratio_is_not_taken(self):
        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def pose(image):
                if image.convert("RGB").getpixel((0, 0)) == MARK:
                    return {"readable": True, "bad": ["骨の長さの比が外れている（left_elbow 0.25）"], "map": image}
                return {"readable": True, "bad": [], "map": image}

        got, said, kept = run(self._painter(), C)
        self.assertTrue(any("「下塗り」で形・数の崩れが新しく出たので" in m for m in said), said)
        self.assertNotEqual(got["image"].convert("RGB").getpixel((0, 0)), MARK)


if __name__ == "__main__":
    unittest.main()
