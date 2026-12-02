"""Pro モード（atelier/ai/phases.py の draw）の、描き直しと直しの並びの不具合を偽の描き手と偽の検品で止める試験。

- 利用者の「この工程を描き直す」で積み直した計画も、初めの計画と同じ項目の差し替え（線画の頼みの線の仕上げ）を使う
"""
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

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_phases import Painter, checks  # noqa: E402


class RedoKeepsPhaseItemsTest(unittest.TestCase):
    def test_line_finish_redo_keeps_line_items(self):
        """線画の頼みで「線の仕上げ」を描き直しても、確かめる項目は線の項目のまま。
        前は積み直しに項目の差し替えを渡さず、線の仕上げに色の項目（色の差など）が並んだ"""
        answers = {4: ["redo"]}

        def confirm(i, name, image, row):
            q = answers.get(i)
            return q.pop(0) if q else "go"
        C, _seen = checks(False)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "1girl, red scarf, 線画", 5, (64, 96), Path(d) / "k", checks=C, confirm=confirm)
        late = [r for r in got["plan"] if r["phase"] == 4 and r["kind"] == "check" and r.get("status") != "dropped"]
        self.assertTrue(late)
        self.assertFalse({r["item"] for r in late} & {"色の差", "色のにじみ", "斑点", "塗り残し", "色の薄さ"}, late)



if __name__ == "__main__":
    unittest.main()
