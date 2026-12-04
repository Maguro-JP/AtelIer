"""検品の部品が無いときの Pro モードの扱い。部品が無くて読めない検品は絵の崩れではないので、絵を直さず・土台を描き直さず、
部品が無くて読めていないことを利用者に知らせ、未検品として残す（完成にはしない）。

本物の検品（request_check・hand_check・顔の検品）は、部品が無いとき例外を出さず、readable=False と
「…の部品がありません（…）」の理由を返す。前の作りは例外の形だけを部品不足として見分けていたので、本物の形では
読めなさを絵の崩れと取り違え、人物の枠を何度も描き直し、土台も種を替えて描き直し続けた。ここでは偽の検品を本物と同じ形で返す"""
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

from PIL import Image  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests import test_phases as tp  # noqa: E402
from tests.test_finish_base import SeedPainter, scratch_paints  # noqa: E402

PROMPT = "1girl, red scarf"
SEED = 5
# 本物の request_check（部品か模型が無いとき）と hand_check（手の部品が無いとき）が返す形
REQUEST_NO_PARTS = {"readable": False, "missing": [], "extra": [], "reason": "頼んだ物の検品の部品がありません（No module named 'onnxruntime'）"}
HANDS_NO_PARTS = {"readable": False, "bad": [], "hands": [], "reason": "検品の部品がありません（No module named 'ai_edge_litert'）"}


def draw(painter, C):
    said = []
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, PROMPT, SEED, (64, 96), Path(d) / "k", checks=C, say=said.append)
    return got, said


def unreadable_mends(got):
    """「検品できませんでした」（読めるか）を直そうとした直し"""
    return [m for r in got["history"] for m in r.get("mends", []) if "検品できませんでした" in str(m.get("found"))]


class SafeRecordsReturnedMissingPartsTest(unittest.TestCase):
    def test_missing_parts_returned_as_value_is_recorded(self):
        """返り値で部品不足を知らせた検品は、例外で落ちた検品と同じく部品不足として記録する"""
        class C:
            @staticmethod
            def request(image, prompt):
                return dict(REQUEST_NO_PARTS)

        safe = phases._Safe(C)
        got = safe.request(Image.new("RGB", (8, 8)), PROMPT)
        self.assertFalse(got["readable"])
        self.assertEqual(safe.failures, [("request", REQUEST_NO_PARTS["reason"])])

    def test_unreadable_picture_is_not_recorded_as_missing_parts(self):
        """部品はあって絵から読めなかった検品は部品不足にしない（絵を直せば読めることがあるので、崩れとして直す）"""
        class C:
            @staticmethod
            def hands(image, prompt):
                return {"readable": False, "bad": [], "hands": []}

        safe = phases._Safe(C)
        safe.hands(Image.new("RGB", (8, 8)), PROMPT)
        self.assertEqual(safe.failures, [])


class MissingPartsNotRedrawnTest(unittest.TestCase):
    def test_request_without_parts_is_not_mended(self):
        """頼んだ物の検品の部品が無いとき、読めなさを直す工程を回さず、知らせて未検品として残す"""
        painter = tp.Painter()
        C = tp.hand_only_checks(bad_times=0)
        C.request = staticmethod(lambda image, prompt: dict(REQUEST_NO_PARTS))
        got, said = draw(painter, C)
        self.assertEqual(unreadable_mends(got), [])   # 部品の無い検品のために絵を直さない
        self.assertEqual([x for x in painter.log if x[0] == "redraw"], [])   # 人物の枠を描き直さない
        self.assertFalse(got["complete"])   # 未検品を通ったことにしない
        self.assertTrue(any("部品がありません" in x for x in got["left"]), got["left"])
        # 仕上げのまとめを待たずに、途中の工程で部品が無くて読めていないことを知らせる
        early = [s for s in said if "部品がありません" in s and ("「サムネイル」" in s or "「アタリ」" in s)]
        self.assertTrue(early, [s for s in said if "部品" in s])

    def test_hands_without_parts_are_not_mended(self):
        """手の検品の部品が無いとき、手・足・顔の読めなさを直す工程を回さない"""
        painter = tp.Painter()
        C = tp.hand_only_checks(bad_times=0)
        C.hands = staticmethod(lambda image, prompt: dict(HANDS_NO_PARTS))
        got, _said = draw(painter, C)
        self.assertEqual(unreadable_mends(got), [])
        self.assertEqual([x for x in painter.log if x[0] == "redraw"], [])
        self.assertFalse(got["complete"])
        self.assertTrue(any("部品がありません" in x for x in got["left"]), got["left"])

    def test_base_is_not_redrawn_when_hand_parts_are_missing(self):
        """土台の手の検品の部品が無いときは、種を替えても読めないので土台を描き直さず、知らせてその土台で進む"""
        painter = SeedPainter()   # 種ごとに違う土台を描く（同じ絵で描き直しが止まることに頼らない）
        C = tp.hand_only_checks(bad_times=0)
        C.hands = staticmethod(lambda image, prompt: dict(HANDS_NO_PARTS))
        _got, said = draw(painter, C)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)
        self.assertFalse([s for s in said if "土台を描き直しています" in s])
        self.assertTrue(any("土台の手・足・顔を検品できませんでした" in s and "部品がありません" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
