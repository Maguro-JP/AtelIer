"""検品の部品が無いときの Pro モードの扱い。部品が無くて読めない検品は絵の崩れではないので、絵を直さず・土台を描き直さず、
部品が無くて読めていないことを利用者に 1 度だけ知らせ、未検品として残す（完成にはしない）。

本物の検品（request_check・hand_check・顔の検品）は、部品が無いとき例外を出さず、readable=False と
「…の部品がありません（…）」の訳を返す。顔の検品の訳は、手の検品の結果の中（face）にだけ入る。
ここでは偽の検品を本物と同じ形で返す"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests import test_phases as tp  # noqa: E402
from tests.test_finish_base import SeedPainter, scratch_paints  # noqa: E402

PROMPT = "1girl, red scarf"
ANIMAL = "1cat"
SEED = 5
REQUEST_OK = {"readable": True, "missing": [], "extra": [], "people": [], "body": []}
# 本物の request_check（部品か模型が無いとき）と hand_check（手の部品・顔の部品が無いとき）が返す形
REQUEST_NO_PARTS = {"readable": False, "missing": [], "extra": [], "reason": "頼んだ物の検品の部品がありません（No module named 'onnxruntime'）"}
HANDS_NO_PARTS = {"readable": False, "bad": [], "hands": [], "reason": "検品の部品がありません（No module named 'ai_edge_litert'）"}
FACE_NO_PARTS = {"box": None, "readable": False, "bad": [], "reason": "顔の検品の部品がありません（No module named 'facecheck'）"}
# 猫の絵の手の検品: 人の手は見つからず（読めないのは当たり前）、顔の検品の部品が無い
ANIMAL_FACE_NO_PARTS = {"readable": False, "bad": [], "hands": [], "feet": [], "faces": [], "face": FACE_NO_PARTS}


def draw(painter, C, prompt=PROMPT):
    said = []
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, prompt, SEED, (64, 96), Path(d) / "k", checks=C, say=said.append)
    return got, said


def unreadable_mends(got):
    """「検品できませんでした」（読めるか）を直そうとした直し"""
    return [m for r in got["history"] for m in r.get("mends", []) if "検品できませんでした" in str(m.get("found"))]


def notices(said, reason):
    """部品が無くて読めないことを途中で知らせた文。仕上げの検品のまとめの 1 行は、残った物の一覧なので数えない"""
    return [s for s in said if reason in s and not s.startswith("「仕上げ」の検品: ")]


def returns(result):
    return staticmethod(lambda image, prompt: dict(result))


class PartsHopelessTest(unittest.TestCase):
    """部品が無くて読めない検品（直しても描き直しても読めない）の見分け"""

    def test_request_check_without_parts_is_hopeless(self):
        """返り値で部品が無いと言う頼んだ物の検品は、例外で落ちた検品と同じく、直す工程に回さない物にする"""
        self.assertEqual(phases._parts_hopeless("person", REQUEST_NO_PARTS), [("request", REQUEST_NO_PARTS["reason"])])

    def test_unreadable_picture_is_not_hopeless(self):
        """部品はあって絵から読めなかった検品は、部品の無さにしない（絵を直せば読めることがあるので、崩れとして直す）"""
        self.assertEqual(phases._parts_hopeless("person", {"readable": False, "missing": [], "extra": []},
                                                {"readable": False, "bad": [], "hands": []}), [])

    def test_animal_face_check_without_parts_is_hopeless(self):
        """動物の絵は顔・足で読めるかが決まる。顔の検品の部品が無い訳は手の検品の結果の中にあり、それも拾う"""
        self.assertEqual(phases._parts_hopeless("face", REQUEST_OK, ANIMAL_FACE_NO_PARTS), [("face", FACE_NO_PARTS["reason"])])

    def test_face_parts_missing_does_not_hide_other_reasons(self):
        """顔の検品の部品の無さで絵が読めないことにならない回は拾わない。人の絵（手を読めた）と、足を読めた動物の絵。
        拾うと、別の訳で読めない絵まで部品の無さにして、直さずに残してしまう"""
        person = {"readable": True, "bad": [], "hands": [{"box": [0, 0, 4, 4]}], "face": FACE_NO_PARTS}
        self.assertEqual(phases._parts_hopeless("person", REQUEST_OK, person), [])
        feet = dict(ANIMAL_FACE_NO_PARTS, feet=[{"box": [0, 0, 4, 4], "count": 4}])
        self.assertEqual(phases._parts_hopeless("face", REQUEST_OK, feet), [])


class MissingPartsNotRedrawnTest(unittest.TestCase):
    def assert_told_once(self, said, reason):
        """部品が無くて読めていないことは 1 度だけ知らせ、その文の中でも訳を 1 度だけ書く"""
        told = notices(said, reason)
        self.assertEqual(len(told), 1, told)
        self.assertEqual(told[0].count(reason), 1, told)

    def test_request_without_parts_is_not_mended(self):
        """頼んだ物の検品の部品が無いとき、読めなさを直す工程を回さず、1 度知らせて未検品として残す"""
        painter = tp.Painter()
        C = tp.hand_only_checks(bad_times=0)
        C.request = returns(REQUEST_NO_PARTS)
        got, said = draw(painter, C)
        self.assertEqual(unreadable_mends(got), [])   # 部品の無い検品のために絵を直さない
        self.assertEqual([x for x in painter.log if x[0] == "redraw"], [])   # 人物の枠を描き直さない
        self.assertFalse(got["complete"])   # 未検品を通ったことにしない
        self.assertTrue(any("部品がありません" in x for x in got["left"]), got["left"])
        self.assert_told_once(said, REQUEST_NO_PARTS["reason"])
        # 仕上げのまとめを待たずに、途中の工程で知らせる
        self.assertTrue(any("「ラフ画」" in s or "「アタリ」" in s for s in notices(said, REQUEST_NO_PARTS["reason"])), said)

    def test_hands_without_parts_are_not_mended(self):
        """手の検品の部品が無いとき、手・足・顔の読めなさを直す工程を回さず、1 度知らせて未検品として残す"""
        painter = tp.Painter()
        C = tp.hand_only_checks(bad_times=0)
        C.hands = returns(HANDS_NO_PARTS)
        got, said = draw(painter, C)
        self.assertEqual(unreadable_mends(got), [])
        self.assertEqual([x for x in painter.log if x[0] == "redraw"], [])
        self.assertFalse(got["complete"])
        self.assertTrue(any("部品がありません" in x for x in got["left"]), got["left"])
        self.assert_told_once(said, HANDS_NO_PARTS["reason"])

    def test_animal_face_without_parts_is_not_mended(self):
        """動物の顔の検品の部品が無いとき、顔の読めなさを直す工程を回さず、1 度知らせて未検品として残す"""
        painter = tp.Painter()
        C = tp.hand_only_checks(bad_times=0)
        C.hands = returns(ANIMAL_FACE_NO_PARTS)
        got, said = draw(painter, C, ANIMAL)
        self.assertEqual(unreadable_mends(got), [])
        self.assertEqual([x for x in painter.log if x[0] == "redraw"], [])
        self.assertFalse(got["complete"])
        self.assertTrue(any(FACE_NO_PARTS["reason"] in x for x in got["left"]), got["left"])
        self.assert_told_once(said, FACE_NO_PARTS["reason"])

    def test_base_is_not_redrawn_when_hand_parts_are_missing(self):
        """土台の手の検品の部品が無いときは、種を替えても読めないので土台を描き直さず、知らせてその土台で進む。
        土台はラフ画で 1 回だけ描く。手・足・顔はラフ画とアタリでは測らず、線画で土台（色の絵）を測るので、知らせは線画の確かめで出る"""
        painter = SeedPainter()   # 種ごとに違う土台を描く（同じ絵で描き直しが止まることに頼らない）
        C = tp.hand_only_checks(bad_times=0)
        C.hands = returns(HANDS_NO_PARTS)
        got, said = draw(painter, C)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)
        self.assertFalse([s for s in said if "土台を描き直しています" in s])
        told = notices(said, HANDS_NO_PARTS["reason"])
        self.assertTrue(any("「線画」" in s and "絵を直しても直らない" in s for s in told), said)
        thumb = next(r for r in got["history"] if r["phase"] == "ラフ画")
        self.assertNotIn("手・足・顔", thumb["numbers"].get("unread", []), thumb["numbers"])   # ラフ画では手・足・顔を測らない

    def test_base_is_not_redrawn_when_animal_face_parts_are_missing(self):
        """動物の土台の顔の検品の部品が無いときも、種を替えても読めないので土台を描き直さない（知らせは線画の確かめで出る）"""
        painter = SeedPainter()
        C = tp.hand_only_checks(bad_times=0)
        C.hands = returns(ANIMAL_FACE_NO_PARTS)
        got, said = draw(painter, C, ANIMAL)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)
        self.assertFalse([s for s in said if "土台を描き直しています" in s])
        told = notices(said, FACE_NO_PARTS["reason"])
        self.assertTrue(any("「線画」" in s and "絵を直しても直らない" in s for s in told), said)
        thumb = next(r for r in got["history"] if r["phase"] == "ラフ画")
        self.assertNotIn("手・足・顔", thumb["numbers"].get("unread", []), thumb["numbers"])   # ラフ画では手・足・顔を測らない


if __name__ == "__main__":
    unittest.main()
