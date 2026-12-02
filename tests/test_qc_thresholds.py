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


class PortraitOfPersonWithThingsTest(unittest.TestCase):
    """portrait を人の印から外す範囲を広く取ったので、乗り物・建物・亜人の言葉が付いた人の肖像（pilot と airplane、
    samurai と house、elf）を物・顔のある物として扱い、人の手の指・体の検品を回さずに崩れた手を通した。
    人の言葉の表に無い職業の語（pilot・sailor・samurai・maid）の人の肖像は、ほかの語に引かれずに人のままにする"""

    def test_portrait_with_vehicle_building_or_elf_is_person(self):
        from atelier.ai import phases
        tags = {"readable": True, "people": [], "read": {"1girl": 0.9, "airplane": 0.6}}
        for prompt in ("portrait, pilot, airplane, smile", "a portrait of a sailor on a ship",
                       "portrait, samurai, house", "portrait, elf, pointy ears"):
            self.assertEqual(phases.subject_kind(prompt), "person", prompt)
            self.assertEqual(phases.subject_kind(prompt, tags), "person", prompt)

    def test_portrait_with_animal_ears_is_person_when_tagger_reads_a_person(self):
        from atelier.ai import phases
        tags = {"readable": True, "people": [], "read": {"1girl": 0.9, "cat ears": 0.8}}
        self.assertEqual(phases.subject_kind("portrait, maid, cat ears", tags), "person")

    def test_animal_portrait_stays_animal_when_tagger_reads_the_portrait_tag(self):
        # タガーの portrait のタグ（寄りの構図）は人の印にしない。人の印にすると、犬の portrait を人に戻してしまう
        from atelier.ai import phases
        tags = {"readable": True, "people": [], "read": {"dog": 0.9, "portrait": 0.8, "no humans": 0.9}}
        self.assertEqual(phases.subject_kind("dog, portrait", tags), "face")
        self.assertEqual(phases.subject_kind("portrait of a cat", tags), "face")


class PortraitWithAnimalEarsTest(unittest.TestCase):
    """portrait を人の印にするのを動物の言葉が無いときだけにしたので、動物の言葉が人の飾り（猫耳の cat ears、狐の尻尾の
    fox tail）や人が抱える物（holding cat）に入っているだけの人の肖像を、タガーが人を読めないとき顔のある物とし、
    人の手の指・体の検品を回さずに崩れた指を通した。動物そのものの portrait（犬・猫）は今まで通り顔のある物にする"""

    def test_portrait_with_animal_ears_or_held_animal_is_person_without_a_person_tag(self):
        from atelier.ai import phases
        no_person = {"readable": True, "people": [], "read": {"cat ears": 0.8, "animal ears": 0.8}}
        for prompt in ("portrait, cat ears, maid", "portrait, fox ears", "portrait, wolf ears, smile",
                       "portrait, holding cat", "portrait, animal ears", "portrait, rabbit ears", "portrait, fox tail"):
            self.assertEqual(phases.subject_kind(prompt), "person", prompt)
            self.assertEqual(phases.subject_kind(prompt, no_person), "person", prompt)

    def test_animal_itself_in_portrait_stays_animal(self):
        from atelier.ai import phases
        for prompt in ("dog, portrait", "portrait of a cat", "portrait, cat", "portrait of a cat holding a fish"):
            self.assertEqual(phases.subject_kind(prompt), "face", prompt)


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


class LowReadInLineartAndBackgroundTest(unittest.TestCase):
    """線の絵の色抜き（red scarf を scarf で確かめる）と背景の検品は「0.2 以上で読めた物は描かれている」と比べるのに、
    渡す read が 0.35 以上だけだったので、0.2〜0.35 で読めた scarf・beach を読めなかったとし、missing では描けたとする
    物を「描かれていない」「背景が違う」の崩れにしていた"""

    def test_colorless_word_read_low_is_drawn_in_lineart(self):
        from atelier.ai import phases
        res = run_check("1girl, red scarf", {"1girl": 0.95, "scarf": 0.28, "red scarf": 0.1})
        self.assertEqual(res["missing"], ["red scarf"])
        self.assertEqual(phases._missing(res, lineart=True), [])

    def test_colorless_word_not_read_is_still_missing_in_lineart(self):
        # 弱めていないこと: 色抜きの語も 0.2 未満なら、今まで通り崩れ
        from atelier.ai import phases
        res = run_check("1girl, red scarf", {"1girl": 0.95, "scarf": 0.1, "red scarf": 0.1})
        self.assertEqual(phases._missing(res, lineart=True), ["描かれていない: red scarf"])

    def test_asked_place_read_low_is_not_a_different_place(self):
        from atelier.ai import phases
        res = run_check("1girl, beach", {"1girl": 0.95, "beach": 0.28, "ocean": 0.6})
        self.assertEqual(res["missing"], [])
        self.assertEqual(phases._background_flaws("1girl, beach", res), [])

    def test_asked_place_not_read_is_still_a_different_place(self):
        # 弱めていないこと: 頼んだ場所が 0.2 未満で別の場所が読めたら、今まで通り背景が違う
        from atelier.ai import phases
        res = run_check("1girl, beach", {"1girl": 0.95, "beach": 0.1, "ocean": 0.6})
        got = phases._background_flaws("1girl, beach", res)
        self.assertEqual(len(got), 1)
        self.assertIn("ocean", got[0])


if __name__ == "__main__":
    unittest.main()
