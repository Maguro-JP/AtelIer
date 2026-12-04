"""後の工程（影・ディテール・仕上げ）が、何を確かめたか分からないまま通り過ぎない。

本物の回では、「手 2: 指が足りない」が「足りない」の「足」で足の項目に入って足の枠で直そうとし、
絵を変えなかった描く工程は「工程として数えません」とだけ知らせて、飛ばしたように見えた"""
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

from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests import test_phases as tp  # noqa: E402


_SURFACE = tp.surface_read()


def setUpModule():
    # 偽の絵の目の色・透けを、偽の検品と同じく読めた形にそろえる（理由は tests/test_phases.surface_read）
    for p in _SURFACE:
        p.start()


def tearDownModule():
    for p in _SURFACE:
        p.stop()


class PartItemTest(unittest.TestCase):
    def test_hand_flaw_with_the_word_tarinai_is_a_hand(self):
        self.assertEqual(items.item_of("手 2: 指が足りない（親指の外に 3 本。4 本のはず）"), "手")
        self.assertEqual(items.item_of("手 1: 指を数えられない（指の間に薄い指がある）"), "手")

    def test_other_flaws_keep_their_items(self):
        self.assertEqual(items.item_of("足 1: 指が 6 本"), "足")
        self.assertEqual(items.item_of("足 2: 指が足りない"), "足")
        self.assertEqual(items.item_of("顔 1: 手に隠れている"), "顔")
        self.assertEqual(items.item_of("重心が足の上に無い（0.7）"), "重心と等身")
        self.assertEqual(items.item_of("目の光が無い（168）"), "目の光")
        self.assertEqual(items.item_of("手の形が読めない"), "手")


class LaterPhasesTest(unittest.TestCase):
    def draw(self, C, prompt="1girl, red scarf"):
        said = []
        painter = tp.Painter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", checks=C, say=said.append)
        return got, said, painter

    def test_unchanged_draw_step_says_what_it_looked_at(self):
        got, said, _p = self.draw(tp.hand_only_checks(bad_times=0))
        self.assertTrue(got["complete"], got["left"])
        self.assertFalse([s for s in said if "工程として数えません" in s], said)
        detail = [s for s in said if s.startswith("「ディテール」: ")]
        self.assertTrue(detail and "この工程で足す物はありません" in detail[0] and "確かめへ進みます" in detail[0], said)
        # 工程の番号の出し方（工程 i/N 名前）は変えない
        self.assertTrue(any(s.startswith("工程 ") and "「ディテール／描く」" in s for s in said), said)

    def test_shadow_step_says_why_nothing_was_put(self):
        """主役の形（部位分け）が読めない絵では影を置かない。置かなかった訳を知らせる"""
        with mock.patch.object(pt, "shade_second", lambda img, lit, keep=None, subject=None: (img, 0)), \
                mock.patch.object(pt, "parts", lambda _im: None):
            _got, said, _p = self.draw(tp.hand_only_checks(bad_times=0))
        self.assertTrue([s for s in said if s.startswith("「影」: 主役の形（部位分け）が読めなかったので")], said)


if __name__ == "__main__":
    unittest.main()
