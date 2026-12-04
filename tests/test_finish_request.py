"""仕上げの検品は、頼んだ物も測る。

頼んだ物はサムネイルとアタリで測って直しきる決まりだが、仕上げは最後の検品なので、
仕上げでも測らなければ、途中の工程で頼んだ物が消えても誰も気付かず、
「仕上げの検品: 崩れは見つかりませんでした」のまま完成にできる。
前は m_finish が頼んだ物の検品（checks.request）を呼んでおらず、仕上げの項目（covers）にも
頼んだ物が無かった。手・足・顔が仕上げで測って直すようになった（0.1.102）のと同じ欠け。

再現の仕方: 偽の検品は、下塗りから先の色の絵は「読めない」と返し（読めなかった結果は
使い回されない決まりなので、工程の出口の形の見張りは比べずに通る）、仕上げに入って
初めて最後の絵が読めるようになると「red scarf が描かれていない」と返す。
仕上げで測れていれば、その崩れは仕上げの記録に残り、残った崩れとして最後に出て完成にならない。
"""
import os
import re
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
from tests.test_phases import CLEAN_HAND, Painter  # noqa: E402

_THUMB = mock.patch.object(phases, "THUMB_SHAPE", False)


def setUpModule():
    _THUMB.start()


def tearDownModule():
    _THUMB.stop()


POINTS = {"left_eye": (0.45, 0.15), "right_eye": (0.55, 0.15), "nose": (0.5, 0.18), "left_ear": (0.4, 0.15),
          "right_ear": (0.6, 0.15), "left_shoulder": (0.4, 0.27), "right_shoulder": (0.6, 0.27)}

CLEAN = {"readable": True, "missing": [], "extra": [], "people": [], "body": [], "read": {}}
UNREADABLE = {"readable": False, "reason": "色の絵はまだ読めません"}
MISSING = {"readable": True, "missing": ["red scarf"], "extra": [], "people": [], "body": [], "read": {}}


def make_checks(state):
    """頼んだ物の検品だけが工程で変わる偽の検品。それ以外は全部合格。
    state は知らせで進む: early（下塗りまで全部描けている）→ color（色の絵は読めない）
    → late（影の工程から先は、最後の絵で頼んだ物が欠けている）"""
    class C:
        @staticmethod
        def request(image, prompt):
            if state.get("stage") == "late":
                return dict(MISSING)
            if state.get("stage") == "color":
                return dict(UNREADABLE)
            return dict(CLEAN)

        @staticmethod
        def body(image, prompt, tags=None):
            return {"readable": True, "bad": [], "avoid": []}

        @staticmethod
        def points(image):
            w, h = image.size
            return {"readable": True, "points": {k: (x * w, y * h) for k, (x, y) in POINTS.items()}}

        @staticmethod
        def pose(image):
            return {"readable": True, "bad": [], "map": image}

        @staticmethod
        def hands(image, prompt):
            return dict(CLEAN_HAND)
    return C


class FinishMeasuresRequestTest(unittest.TestCase):
    """仕上げで初めて分かる頼んだ物の欠けを、仕上げの検品が拾って残った崩れにする"""

    def run_draw(self):
        state, said = {}, []

        def say(m):
            said.append(m)
            if re.match(r"工程 \d+/\d+「下塗り／描く", m):
                state["stage"] = "color"   # 色の工程に入った。ここから色の絵は検品が読めない
            elif re.match(r"工程 \d+/\d+「影／描く", m):
                state["stage"] = "late"    # 影の工程に入った。ここから先に測る絵は頼んだ物が欠けている

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              say=say, checks=make_checks(state))
        return got, said

    def test_missing_item_found_at_finish_is_measured_there(self):
        got, _said = self.run_draw()
        row = next(r for r in got["history"] if r["phase"] == "仕上げ")
        # 仕上げの検品が見つけた崩れに、頼んだ物の欠けが入っている（仕上げが実際に測っている）
        self.assertTrue(any("描かれていない: red scarf" in f for f in row["found"]), row["found"])
        self.assertEqual(row["numbers"].get("missing"), 1, row["numbers"])

    def test_missing_item_found_at_finish_is_left_unresolved(self):
        got, said = self.run_draw()
        # 仕上げで見つけた崩れは、後で直す工程が無いので残った崩れとして最後に出し、完成にしない
        self.assertTrue(any(x.startswith("仕上げ: ") and "描かれていない: red scarf" in x for x in got["left"]),
                        got["left"])
        self.assertFalse(got["complete"])
        # 仕上げの検品のまとめが「崩れは見つかりませんでした」と言わない
        summary = [s for s in said if s.startswith("「仕上げ」の検品:")]
        self.assertTrue(summary)
        self.assertNotIn("崩れは見つかりませんでした", summary[-1])


if __name__ == "__main__":
    unittest.main()
