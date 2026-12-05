"""説明の付かない領域は、崩れに数えない代わりに、件数を記録に残して知らせ文でも言う。

この検品は腕と胴の間の背景のような描けている所も拾うので、測り方が直るまでは崩れに数えず、
直しにも使わない（tests/test_unexplained_check.py が見る）。それでも見つけた物を黙って捨てると、
本物の持ち物か背景かを利用者も後から確かめられない。サムネイルでは記録して知らせるだけにする
（判定と直しをサムネイルでしないのは、棚卸しと同じ扱い）。アタリでも同じく記録して知らせる。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_unexplained_check import DotPainter, sanity_checks  # noqa: E402


def run():
    said = []
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(DotPainter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                          checks=sanity_checks(pocket=True), say=said.append)
    return got, said


class UnexplainedAnnounceTest(unittest.TestCase):
    def test_count_is_said_at_thumbnail_and_atari(self):
        _got, said = run()
        for at in ("サムネイル", "アタリ"):
            self.assertTrue(any(m.startswith(f"{at}: 説明の付かない領域が 1 か所") for m in said), (at, said))

    def test_count_is_recorded_at_thumbnail_and_atari(self):
        got, _said = run()
        for at in ("サムネイル", "アタリ"):
            row = next(r for r in got["history"] if r["phase"] == at and "unexplained" in (r.get("numbers") or {}))
            self.assertEqual(row["numbers"]["unexplained"], 1, (at, row["numbers"]))


if __name__ == "__main__":
    unittest.main()
