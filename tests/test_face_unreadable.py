"""顔の検品（tools/gen/facecheck.check_face）が、読めない顔と測れなかった目を「崩れが無い」として通さないかの試験。

決まりは「読めない手・足・顔、検品できなかった絵は崩れとして扱い、直して描き直す」と
「描けない所をぼかしや虹色でごまかした絵は崩れ」。小さい顔だけを崩れにし、普通の大きさの顔で目を読めなかったときと、
目のぼかし・虹色を測る所が落ちたときは、崩れ無しで通していた。
タグの模型と目のごまかしの物差しは差し替え、顔の大きさと結果の扱いだけを確かめる。
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "gen"))
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

import facecheck  # noqa: E402
from atelier.qc import hand_check  # noqa: E402
from atelier.qc import manual_check  # noqa: E402

NO_EYE_TAGS = {"1girl": 0.9, "solo": 0.9}   # 目の色も閉じた目も目の無い顔も読めないタグ


def _kp(scale):
    """顔の点。scale 0.2 は小さい顔（枠が 64 画素未満）、1.5 は普通の大きさの顔"""
    return {"nose": (416, 200), "left_eye": (416 - 20 * scale, 185), "right_eye": (416 + 20 * scale, 185),
            "left_ear": (416 - 45 * scale, 190), "right_ear": (416 + 45 * scale, 190)}


def _image():
    return Image.new("RGB", (832, 1216), (230, 210, 200))


def _check(tags, kp, asked="1girl", smear=None):
    smear = smear if smear is not None else (lambda *a, **k: [])
    with mock.patch.object(facecheck, "_read_tags", lambda crop: dict(tags)), mock.patch.object(facecheck, "eye_smear", smear):
        return facecheck.check_face(_image(), keypoints=kp, asked=asked)


class UnreadableEyesTest(unittest.TestCase):
    def test_normal_face_with_unreadable_eyes_is_bad_like_small_face(self):
        # 普通の大きさの顔で目を読めないのに崩れ無しで通すと、目の消えた顔・溶けた目が検品を逃れる
        self.assertIsNotNone(facecheck.face_box(_kp(1.5), _image().size), "普通の大きさの顔の枠が取れていない")
        small = _check(NO_EYE_TAGS, _kp(0.2))
        normal = _check(NO_EYE_TAGS, _kp(1.5))
        self.assertTrue(small["bad"], small)
        self.assertTrue(normal["bad"], normal)
        self.assertTrue(any("読めない" in b for b in normal["bad"]), normal["bad"])
        self.assertTrue(all(str(b).startswith("顔") for b in normal["bad"]), normal["bad"])
        self.assertIsNotNone(normal["box"])   # 直す所（顔の枠）が無いと、崩れにしても囲んで直せない

    def test_normal_face_with_readable_eyes_stays_clean(self):
        # 目の色が読めた顔まで崩れにしない（崩れの無い顔を描き直させない）
        r = _check({"1girl": 0.9, "blue eyes": 0.8}, _kp(1.5))
        self.assertTrue(r["readable"], r)
        self.assertEqual(r["bad"], [])

    def test_asked_covered_eyes_are_not_redrawn_toward_open_eyes(self):
        # 目隠し・閉じた目を頼んだ顔は、目の色が読めないのが頼んだ通り。崩れにすると、頼んだ目隠しを消す方へ描き直す
        for asked in ("1girl, blindfold", "1girl, closed eyes, sleeping"):
            with self.subTest(asked=asked):
                self.assertEqual(_check({"1girl": 0.9, "blindfold": 0.9}, _kp(1.5), asked=asked)["bad"], [])

    def test_asked_eye_covering_items_are_not_redrawn(self):
        # サングラス・ゴーグル・兜・バイザーを頼んだ顔も、目の色が読めないのが頼んだ通り。崩れにすると、土台を描き直し続け、
        # 顔の枠を「correct face」で描き直して頼んだ物を消す（直す前の版は、この頼みを崩れ無しで通していた）
        for item in ("sunglasses", "goggles", "helmet", "visor"):
            with self.subTest(item=item):
                r = _check({"1girl": 0.9, item: 0.9}, _kp(1.5), asked=f"1girl, {item}")
                self.assertEqual(r["bad"], [], r)

    def test_asked_one_eye_hidden_is_not_redrawn(self):
        # 片目を髪や手で隠す頼みは、見えている片目の色のタグが弱く出る（台の値は 0.33〜0.43 で閾値 0.3 のすぐ上）。
        # 崩れにすると、顔の枠を頼みの言葉なしの「correct face」で描き直し、頼んだ髪の隠れを消す（直す前の版は崩れ無しで通していた）
        for word in ("hair over one eye", "one eye covered", "covering one eye"):
            with self.subTest(word=word):
                r = _check({"1girl": 0.9, word: 0.8, "blue eyes": 0.2}, _kp(1.5), asked=f"1girl, {word}")
                self.assertEqual(r["bad"], [], r)

    def test_asked_colourless_eye_styles_are_not_redrawn(self):
        # 点の目・ぐるぐるの目・記号の目は、描き方として目の色が無い。崩れにすると、頼んだ目の描き方を消す方へ描き直す
        for word in ("dot eyes", "solid circle eyes", "spiral eyes", "@_@", "x_x", ">_<"):
            with self.subTest(word=word):
                r = _check(NO_EYE_TAGS, _kp(1.5), asked=f"1girl, {word}")
                self.assertEqual(r["bad"], [], r)
        # 外すのは色の無い描き方の頼みだけ。目の色や細かさを頼んだ顔で目を読めなければ、崩れのまま直す
        r = _check(NO_EYE_TAGS, _kp(1.5), asked="1girl, blue eyes, detailed eyes")
        self.assertTrue(r["bad"], r)

    def test_colorless_rough_is_not_bad_for_missing_eye_colour(self):
        # 色の無い鉛筆のラフ（アタリ）では、目の色のタグはまず出ない。目の色が無いことで顔を崩れにすると、
        # アタリの顔を直しても消えず、先へ進めなくなる（線は下絵として扱い、色で消えてよい）
        tagged = _check({"monochrome": 0.9, "greyscale": 0.9, "sketch": 0.8}, _kp(1.5))
        self.assertEqual(tagged["bad"], [], tagged)
        grey = Image.new("RGB", (832, 1216), (235, 235, 235))   # タグが白黒と言わなくても、画素に色が無いラフ
        with mock.patch.object(facecheck, "_read_tags", lambda crop: {"1girl": 0.9, "sketch": 0.8}), \
                mock.patch.object(facecheck, "eye_smear", lambda *a, **k: []):
            pixels = facecheck.check_face(grey, keypoints=_kp(1.5), asked="1girl")
        self.assertEqual(pixels["bad"], [], pixels)

    def test_unreadable_face_keeps_eye_dark(self):
        # 目の帯の暗さ（eye_dark）は閾値を決めるために貯める数字。目を読めない顔こそ要るので、崩れにしても控える
        r = _check(NO_EYE_TAGS, _kp(1.5))
        self.assertTrue(r["bad"], r)
        self.assertIsNotNone(r["eye_dark"], r)


class SmearNotMeasuredTest(unittest.TestCase):
    def test_failed_smear_check_is_bad(self):
        # 目のぼかし・虹色を測れなかった顔を、測れて崩れが無かった顔と同じに通さない
        r = _check({"1girl": 0.9, "blue eyes": 0.9}, _kp(1.5), smear=mock.Mock(side_effect=RuntimeError("部品が無い")))
        self.assertTrue(r["bad"], r)
        self.assertTrue(all(str(b).startswith("顔") for b in r["bad"]), r["bad"])
        self.assertIn("部品が無い", r.get("smear_reason", ""))


class AppPathTest(unittest.TestCase):
    """アプリと同じ経路（hand_check._add_face → summary・bad_regions、manual_check.flaws）で、崩れとして見えるか"""

    def _through_app(self, face):
        out = {"readable": True, "bad": [], "hands": [{"box": [1, 1, 2, 2], "seen": True, "bad": []},
                                                     {"box": [3, 3, 4, 4], "seen": True, "bad": []}]}
        with mock.patch.object(hand_check, "_face", lambda im, asked: face), mock.patch.object(hand_check, "_add_legs", lambda *a: None):
            return hand_check._add_face(out, _image(), "1girl")

    def test_unreadable_face_and_unmeasured_eyes_reach_the_fix_list(self):
        cases = {"目を読めない顔": _check(NO_EYE_TAGS, _kp(1.5)),
                 "目のごまかしを測れなかった顔": _check({"blue eyes": 0.9}, _kp(1.5), smear=mock.Mock(side_effect=RuntimeError("部品が無い")))}
        for name, face in cases.items():
            with self.subTest(name=name):
                res = self._through_app(face)
                self.assertTrue(res["bad"], res)
                self.assertNotIn("崩れは見つかりませんでした", hand_check.summary(res))
                self.assertEqual([k for _b, k in hand_check.bad_regions(res)], ["face"])
                self.assertEqual(len(manual_check.flaws(res)), 1)   # 手で呼ぶ検品でも、顔の枠に赤ペンの印が付く


if __name__ == "__main__":
    unittest.main()
