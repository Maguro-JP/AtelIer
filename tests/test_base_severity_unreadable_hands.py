"""Pro モードの土台と最後の絵の比べ（measure_base）が、手の検品の readable が偽の絵でも手・顔・足の崩れを数えること。

hand_check の readable は「形を読めた手が 1 つでもあるか」なので、見つけた手が全部読めない絵や手の写っていない絵で偽になる。
前は readable が偽だと崩れを全部捨て、読めない手も読めた顔の崩れも数えず、土台の重さが 0 になった。土台より最後の絵の
崩れが小さいことが完成の条件で、アタリの候補もこの重さで選ぶので、読めない手・足・顔を崩れとして扱わないと比べが狂う"""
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

HAND_UNREADABLE = "手 1: 手の形が読めない（指がくっついたか、ぼやけている）"
FACE_BAD = "顔: 目が描かれていない（顔の無い人に読める）"


def hands_result(readable):
    """見つけた手が読めず、顔の崩れは読めた手の検品の結果（本物の hand_check と同じ形）"""
    return {"readable": readable, "bad": [HAND_UNREADABLE, FACE_BAD],
            "hands": [{"box": [10, 10, 30, 30], "bad": ["手の形が読めない（指がくっついたか、ぼやけている）"],
                       "seen": True, "unreadable": True}],
            "feet": [], "faces": [{"box": [20, 5, 40, 20], "bad": ["顔: 目が描かれていない"], "seen": True}]}


def draw(readable):
    C = tp.hand_only_checks(bad_times=0)
    C.hands = staticmethod(lambda image, prompt: hands_result(readable))
    said = []
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(tp.Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, say=said.append)
    return got, said


class BaseCountsUnreadableHandsTest(unittest.TestCase):
    def test_unreadable_hand_and_face_flaws_are_counted_in_base(self):
        got, said = draw(readable=False)
        flaws = got["base"]["flaws"]
        self.assertIn(HAND_UNREADABLE, flaws)   # 読めない手は崩れ
        self.assertIn(FACE_BAD, flaws)          # 読めた顔の崩れを、手が読めないことを理由に捨てない
        self.assertGreater(got["base"]["severity"], 0.0)
        self.assertFalse([s for s in said if "土台の絵の崩れの重さは 0.0 です" in s], said)

    def test_readable_flag_does_not_change_the_base_flaws(self):
        """同じ崩れなら、手を 1 つでも読めたかどうかで土台の重さを変えない"""
        unread, _ = draw(readable=False)
        read, _ = draw(readable=True)
        self.assertEqual(unread["base"]["flaws"], read["base"]["flaws"])
        self.assertEqual(unread["base"]["severity"], read["base"]["severity"])


if __name__ == "__main__":
    unittest.main()
