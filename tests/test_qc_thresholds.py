"""検品の閾値の境目の取り違え（atelier/qc の request_check・sanity・hand_check・subject_check、tools/gen/tagger.py）。

模型を使わず、読んだタグ・体の点を偽物にして、良い絵を崩れと取り違えないかを見る。読めない手・足・顔を崩れとする決まりは変えない"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))
sys.modules.setdefault("onnxruntime", types.ModuleType("onnxruntime"))   # check() は部品の有無だけ見る

import tagger  # noqa: E402
from atelier.qc import request_check as requestcheck  # noqa: E402


def fake_tagger(probs: dict):
    """本物と同じく、threshold より低い確からしさのタグを返さない偽物の tagger"""
    return types.SimpleNamespace(
        read=lambda path, threshold=0.35: {t: p for t, p in probs.items() if p >= threshold},
        missing=tagger.missing, extras=tagger.extras)


def run_check(prompt, probs):
    from PIL import Image
    fake = fake_tagger(probs)
    with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), \
            mock.patch.object(tagger, "vocabulary", lambda: set(probs)), \
            mock.patch.object(requestcheck, "judged_extras", lambda tags, extra, model="auto": (extra, [])), \
            mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
        return requestcheck.check(Image.new("RGB", (8, 8), "white"), prompt)


class ReadThresholdTest(unittest.TestCase):
    """頼んだ物の検品は「0.2 以上で読めた物は描かれている」と決めているのに、タグを 0.35 未満は捨てて読んでいたので、
    0.2〜0.35 で読めた頼んだ物を「描かれていない」、solo を「人数が違う（solo 0.0）」としていた"""

    def test_asked_tag_read_between_least_and_read_threshold_is_drawn(self):
        res = run_check("1girl, solo, red scarf", {"1girl": 0.95, "solo": 0.9, "red scarf": 0.27})
        self.assertTrue(res["readable"], res)
        self.assertEqual(res["missing"], [])

    def test_solo_read_low_but_above_least_is_not_wrong_people(self):
        res = run_check("1girl, solo", {"1girl": 0.95, "solo": 0.28})
        self.assertEqual(res["people"], [])

    def test_weak_solo_with_weak_second_girl_is_wrong_people(self):
        # solo を 0.2 で通しながら 2 人目の印を 0.35 で見ると、どちらも弱い 2 人の絵が崩れ 0 件で通る
        res = run_check("1girl, solo", {"1girl": 0.9, "solo": 0.3, "2girls": 0.3, "multiple girls": 0.25})
        self.assertNotEqual(res["people"], [])

    def test_mixed_bodies_with_weak_solo_is_wrong_people(self):
        # 2 人の体が混ざった絵の読み（tools/gen/qc.py の not_solo、tests/test_not_solo.py と同じ値）
        res = run_check("1girl, solo", {"1girl": 0.73, "solo": 0.2, "multiple girls": 0.18})
        self.assertNotEqual(res["people"], [])

    def test_really_missing_tag_is_still_missing(self):
        # 弱めていないこと: 0.2 未満の頼んだ物と solo は、今まで通り崩れ
        res = run_check("1girl, solo, red scarf", {"1girl": 0.95, "solo": 0.1, "red scarf": 0.1})
        self.assertEqual(res["missing"], ["red scarf"])
        self.assertEqual(res["people"], ["solo 0.1"])

    def test_helmet_knight_with_weak_gender_read_stays_one_person(self):
        # 低い所まで読んでも、兜の騎士（男女の読めない 1other）を 2 人目に数え直さない
        res = run_check("1boy, solo, knight, armor", {"1other": 0.8, "1boy": 0.27, "solo": 0.9, "knight": 0.8, "armor": 0.9})
        self.assertEqual(res["people"], [])
        self.assertEqual(res["missing"], [])

    def test_returned_read_keeps_the_old_threshold(self):
        # 他の検品（人がいるか、体の数と目）に渡す read は、今まで通り 0.35 以上だけ
        res = run_check("1girl, solo", {"1girl": 0.95, "solo": 0.9, "hat": 0.3})
        self.assertNotIn("hat", res["read"])


class AskedGenderThresholdTest(unittest.TestCase):
    """頼んだ男女（1girl・1boy・1other）の欠けは GENDER_LEAST（0.35）で決める。タグを低い所まで読むようにしたとき、
    頼んだ物の欠けを男女にも 0.2 で決めていたので、頼んだ男女が 0.2〜0.35 で逆の男女に寄った絵（1girl 0.3・1boy 0.45）を
    「描かれている」とし、人数違い（1boy は 0.5 から）にもならず、男女の取り違えが崩れ 0 件で通った"""

    def test_asked_girl_read_weak_and_leaning_boy_is_missing(self):
        res = run_check("1girl, school uniform", {"1girl": 0.3, "1boy": 0.45, "school uniform": 0.9})
        self.assertEqual(res["missing"], ["1girl"])
        res = run_check("1girl, solo, school uniform", {"1girl": 0.3, "1boy": 0.45, "solo": 0.9, "school uniform": 0.9})
        self.assertEqual(res["missing"], ["1girl"])

    def test_asked_boy_read_weak_and_leaning_girl_is_missing(self):
        res = run_check("1boy, school uniform", {"1boy": 0.25, "1girl": 0.48, "school uniform": 0.9})
        self.assertEqual(res["missing"], ["1boy"])

    def test_asked_gender_read_at_gender_least_is_drawn(self):
        # 崩れに倒しすぎていないこと: 0.35 以上で読めた頼んだ男女は、今まで通り描かれている
        res = run_check("1girl, solo, school uniform", {"1girl": 0.36, "solo": 0.9, "school uniform": 0.9})
        self.assertEqual(res["missing"], [])


class LowLeastExtraTest(unittest.TestCase):
    """頼んでいない物（tagger.extras の 0.3、dual wielding の 0.2）と体（body_check の gigantic breasts 0.3）は
    0.35 未満の値で決めてあるのに、check() は 0.35 以上だけのタグを渡していたので、決めた値では働かなかった
    （剣を 1 本頼んで 2 本描いた絵の dual wielding 0.28、白いビキニに羽織った薄いシャツの 0.32 を見逃した）"""

    def test_dual_wielding_read_low_is_extra(self):
        res = run_check("1boy, holding sword", {"1boy": 0.9, "sword": 0.9, "dual wielding": 0.28})
        self.assertIn("dual wielding", res["extra"])

    def test_thin_overshirt_read_low_is_extra(self):
        res = run_check("1girl, white bikini, beach",
                        {"1girl": 0.9, "white bikini": 0.9, "beach": 0.9, "open shirt": 0.32, "white shirt": 0.33})
        self.assertEqual(sorted(res["extra"]), ["open shirt", "white shirt"])

    def test_exaggerated_body_read_low_is_body_flaw(self):
        res = run_check("1girl, solo", {"1girl": 0.9, "solo": 0.9, "gigantic breasts": 0.32})
        self.assertEqual(len(res["body"]), 1, res["body"])
        self.assertIn("gigantic breasts", res["body"][0])

    def test_below_the_decided_values_is_not_counted(self):
        # 崩れに倒しすぎていないこと: 決めた値より低い読みは、今まで通り数えない
        res = run_check("1girl, solo, holding sword",
                        {"1girl": 0.9, "solo": 0.9, "sword": 0.9, "dual wielding": 0.15, "open shirt": 0.25, "gigantic breasts": 0.25})
        self.assertEqual(res["extra"], [])
        self.assertEqual(res["body"], [])


class StrayHandsInfoTest(unittest.TestCase):
    """手首から離れた手（stray_hands）は記録だけの検品なのに、測れない（片方の手首が枠の外・背中の後ろ）と体の検品全体を
    「読めない」にし、工程は読めない絵として描き直していた（上半身の絵、片手を後ろに回した絵）"""

    def run_body(self, stray, people=None):
        import os
        import tempfile
        import numpy as np
        __import__("importlib").import_module("scipy.ndimage")   # sys.modules を差し替える前に読む（差し替えの間に読むと、戻すときに消えて読み直せない）
        from PIL import Image
        from atelier.qc import hand_check as handcheck
        from atelier.qc import sanity
        d = Path(tempfile.mkdtemp())
        (d / "model.onnx").write_bytes(b"")
        fake_tg = types.SimpleNamespace(DIR=d, read=lambda path, threshold=0.35: {"1girl": 0.9})
        seg = np.zeros((64, 64), int)
        seg[5:15, 25:35] = sanity.FACE
        kp = {"left_shoulder": (20, 20), "left_elbow": (18, 30), "left_wrist": (17, 40),
              "right_shoulder": (40, 20), "right_elbow": (42, 30), "right_wrist": (43, 40),
              "left_hip": (25, 40), "left_knee": (25, 50), "left_ankle": (25, 60),
              "right_hip": (35, 40), "right_knee": (35, 50), "right_ankle": (35, 60)}
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.dict(sys.modules, {"tagger": fake_tg, "edit": types.SimpleNamespace()}), \
                mock.patch.object(handcheck, "parts_of", return_value=seg), \
                mock.patch.object(handcheck, "_keypoints", return_value=kp), \
                mock.patch.object(sanity, "count_people", **(people or {"return_value": 1})), \
                mock.patch.object(sanity, "stray_hands", **stray):
            return sanity.check(Image.new("RGB", (64, 64), "white"), "1girl, solo, upper body", tags={"1girl": 0.9})

    def test_unmeasured_stray_hands_does_not_make_body_unreadable(self):
        res = self.run_body({"side_effect": RuntimeError("手首が 2 つ読めない")})
        self.assertTrue(res["readable"], res.get("reason"))
        self.assertTrue(any("手首から離れた手" in x for x in res.get("info", [])), res.get("info"))

    def test_other_checks_still_make_it_unreadable(self):
        # 弱めていないこと: 崩れを決める検品（人の数）が読めなければ、今まで通り読めない
        res = self.run_body({"return_value": []}, people={"side_effect": RuntimeError("模型なし")})
        self.assertFalse(res["readable"])
        self.assertTrue(self.run_body({"return_value": []})["readable"])


class MissedHandOutOfFrameTest(unittest.TestCase):
    """手首と肘が枠の下の端に見え、手が枠の外にある絵（腕を下ろした上半身の絵）で、手の模型が手を見つけないのは当たり前なのに、
    枠の外の所を「手の形が読めない」崩れの手として足し、工程が描き直していた。枠の中の見逃した手は今まで通り崩れにする"""

    def missed(self, kp):
        from PIL import Image
        from atelier.qc import hand_check as handcheck
        out = {"hands": [], "bad": []}
        with mock.patch.object(handcheck, "_keypoints", return_value=kp):
            handcheck._add_missed_hands(out, Image.new("RGB", (400, 400)))
        return out

    def test_hand_beyond_the_frame_is_not_a_broken_hand(self):
        out = self.missed({"left_wrist": (60, 392), "left_elbow": (60, 300)})
        self.assertEqual(out["bad"], [])

    def test_hand_inside_the_frame_is_still_a_broken_hand(self):
        out = self.missed({"left_wrist": (60, 250), "left_elbow": (60, 170)})
        self.assertEqual(len(out["bad"]), 1)


class WaistUpCropTest(unittest.TestCase):
    """腰から上だけの構図（close-up・portrait・upper body）では腰から下の服は画面に入らないのに、頼んだスカートを
    「描かれていない」とし、描き直しで寄せた構図を崩そうとした（「親しみのある」の頼みには構図の言葉 close-up が足される）。
    足元の言葉（靴）は前から数えていない。膝まで入る構図（cowboy shot）のスカートは今まで通り数える"""

    def missing(self, prompt, got):
        with mock.patch.object(tagger, "vocabulary", lambda: {"1girl", "pleated skirt", "loafers", "red scarf", "black pantyhose"}):
            return tagger.missing(prompt, got)

    def test_skirt_not_required_in_close_up(self):
        got = {"1girl": 0.9, "red scarf": 0.8}
        self.assertEqual(self.missing("1girl, red scarf, pleated skirt, black pantyhose, loafers, close-up, eye level", got), [])

    def test_skirt_still_required_when_it_can_be_seen(self):
        got = {"1girl": 0.9, "red scarf": 0.8}
        self.assertEqual(self.missing("1girl, red scarf, pleated skirt, cowboy shot", got), ["pleated skirt"])
        self.assertEqual(self.missing("1girl, red scarf, pleated skirt", got), ["pleated skirt"])


class WaistUpWordAndDrawnFrameTest(unittest.TestCase):
    """腰から上の構図かを頼みの文字列の部分一致だけで決めていたので、bustier・underbust・buster sword の中の bust を
    構図の言葉と読み、全身の頼みでも頼んだ脚の服の欠けを数えなかった。また、upper body を頼んで模型が cowboy shot で
    別の色のスカートを描いた絵（腰から下が画面に入っている）でも、頼んだスカートの欠けを数えず崩れ 0 件で通した"""

    def missing(self, prompt, got):
        vocab = {t.strip() for t in prompt.split(",")} | set(got)
        with mock.patch.object(tagger, "vocabulary", lambda: vocab):
            return tagger.missing(prompt, got)

    def test_bust_inside_a_word_is_not_a_frame(self):
        self.assertEqual(self.missing("1girl, bustier, miniskirt", {"1girl": 0.9, "bustier": 0.7}), ["miniskirt"])
        self.assertEqual(self.missing("1girl, underbust, black pantyhose", {"1girl": 0.9, "underbust": 0.7}),
                         ["black pantyhose"])
        self.assertEqual(self.missing("1boy, buster sword, black pants", {"1boy": 0.9, "buster sword": 0.7}), ["black pants"])

    def test_full_body_asked_counts_legwear(self):
        got = {"1girl": 0.9, "full body": 0.8, "bustier": 0.7}
        self.assertEqual(self.missing("1girl, full body, bustier, miniskirt", got), ["miniskirt"])

    def test_lower_body_drawn_counts_asked_legwear(self):
        got = {"1girl": 0.9, "blue skirt": 0.8, "cowboy shot": 0.6, "red skirt": 0.05}
        self.assertEqual(self.missing("1girl, upper body, red skirt", got), ["red skirt"])
        got = {"1girl": 0.9, "full body": 0.8, "red skirt": 0.02}
        self.assertEqual(self.missing("1girl, upper body, red skirt", got), ["red skirt"])

    def test_close_up_drawn_as_asked_still_skips(self):
        # 寄りの構図が頼んだ通りに描けて、腰から下の印が弱くしか読めない絵では、今まで通り数えない
        got = {"1girl": 0.9, "red scarf": 0.8, "close-up": 0.7, "skirt": 0.1}
        self.assertEqual(self.missing("1girl, red scarf, pleated skirt, close-up", got), [])


class PortraitOfAnimalTest(unittest.TestCase):
    """portrait は寄りの構図の言葉で、動物にも使う。人の言葉として先に見ていたので、犬の portrait を人として扱い、
    人の手の検品（犬に人の手は無いので読めない）で読めない絵として描き直し続けた"""

    def test_animal_portrait_is_animal(self):
        from atelier.ai import phases
        self.assertEqual(phases.subject_kind("dog, portrait"), "face")
        self.assertEqual(phases.subject_kind("portrait of a cat"), "face")

    def test_person_portrait_is_person(self):
        from atelier.ai import phases
        self.assertEqual(phases.subject_kind("1girl, portrait"), "person")
        self.assertEqual(phases.subject_kind("portrait"), "person")
        self.assertEqual(phases.subject_kind("portrait", {"readable": True, "people": [], "read": {}}), "person")


class JapaneseCountWordTest(unittest.TestCase):
    """頼んだ物の数を日本語の数の語で部分一致で探していたので、「三つ編み」「十字」の中の数を頼んだ数と読み、
    塊の数と比べて「物の数が違う」としていた。数の語のすぐ後に漢字が続く（言葉の一部）ときは数えない。助数詞は数える"""

    def test_number_inside_a_word_is_not_a_count(self):
        from atelier.qc import subject_check as sc
        self.assertIsNone(sc.asked_count("三つ編みの猫"))
        self.assertIsNone(sc.asked_count("十字の模様のカップ"))

    def test_counts_are_still_read(self):
        from atelier.qc import subject_check as sc
        self.assertEqual(sc.asked_count("林檎が三つ"), 3)
        self.assertEqual(sc.asked_count("三つの林檎"), 3)
        self.assertEqual(sc.asked_count("十個の林檎"), 10)


class BackgroundPlaceTest(unittest.TestCase):
    """背景の検品は、頼んだ場所が読めず別の場所が強く読めた絵を「背景が違う」にする。場所の語を部分一致で探していたので、
    knight の中の night を頼んだ場所と読み、頼んだ雪と城が描けた騎士の絵を「knight を頼んだのに snow が描かれている」とした。
    頼んだ場所どうし（雪が読めて城が弱い）も「別の場所」と数えていた。城が読めないことは頼んだ物の検品が見る"""

    def flaws(self, prompt, read):
        from atelier.ai import phases
        return phases._background_flaws(prompt, {"readable": True, "read": read})

    def test_knight_is_not_night(self):
        read = {"snow": 0.9, "castle": 0.8, "armor": 0.9, "1other": 0.8}
        self.assertEqual(self.flaws("1boy, solo, knight, armor, holding sword, full body, castle, snow", read), [])

    def test_other_asked_place_is_not_a_different_place(self):
        self.assertEqual(self.flaws("1boy, castle, snow", {"snow": 0.9, "castle": 0.1}), [])

    def test_different_place_is_still_a_flaw(self):
        got = self.flaws("1girl, beach", {"beach": 0.1, "mountain": 0.9})
        self.assertEqual(len(got), 1)
        self.assertIn("mountain", got[0])


if __name__ == "__main__":
    unittest.main()
