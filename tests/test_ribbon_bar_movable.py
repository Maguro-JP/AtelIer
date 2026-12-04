"""リボンの帯も、ほかの帯と同じく利用者が動かして置ける（欄や帯は利用者が出し入れ・移動して自分で整える）ことの試験。

リボンの帯だけが動かせない形で固定され、「帯を固定する」を外しても、まとめた窓から戻しても動かせず、
「帯の位置」にも無かった。利用者の設計では、帯は全部自由に置け、固定するかどうかは利用者が「帯を固定する」で決める。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt  # noqa: E402
from tests.test_menuedit import clean  # noqa: E402
from tests.test_panels import done, fresh  # noqa: E402
from tests.test_uifix import spin  # noqa: E402


class RibbonBarMovableTest(unittest.TestCase):
    def test_ribbon_moves_like_other_bars_and_follows_lock(self):
        with TemporaryDirectory() as d:
            w = fresh(d)
            try:
                w.lock_bars_action.setChecked(False)
                others = (w.tools, w.options, w.quick_bar, w.panel_bar, w.bottom_bar)
                self.assertTrue(all(b.isMovable() for b in others))
                self.assertTrue(w.ribbon_bar.isMovable(), "固定していないのにリボンの帯だけが動かせない")
                # 固定するかどうかは利用者が決める。固定すればリボンの帯も止まり、外せばまた動く
                w.lock_bars_action.setChecked(True)
                self.assertFalse(w.ribbon_bar.isMovable())
                w.lock_bars_action.setChecked(False)
                self.assertTrue(w.ribbon_bar.isMovable(), "固定を外してもリボンの帯が動かせないまま")
            finally:
                clean(w)
                done(w)

    def test_ribbon_still_movable_after_group_window(self):
        with TemporaryDirectory() as d:
            w = fresh(d)
            try:
                w.lock_bars_action.setChecked(False)
                w.put_bar_in(w.ribbon_bar)
                spin(2)
                self.assertTrue(w.ribbon_bar.isMovable())
                w.return_bar(w.ribbon_bar)
                spin(2)
                self.assertIs(w.ribbon_bar.parent(), w)
                self.assertTrue(w.ribbon_bar.isMovable(), "まとめた窓から戻すとリボンの帯が動かせない形に戻る")
            finally:
                clean(w)
                done(w)

    def test_ribbon_in_bar_position_menu(self):
        with TemporaryDirectory() as d:
            w = fresh(d)
            try:
                subs = {a.text(): a.menu() for a in w._where.actions() if a.menu() is not None}
                self.assertIn("リボン", subs, "「帯の位置」にリボンが無い")
                items = {a.text(): a for a in subs["リボン"].actions()}
                items["下"].trigger()
                spin(2)
                self.assertEqual(w.toolBarArea(w.ribbon_bar), Qt.BottomToolBarArea)
                self.assertTrue(w.ribbon_bar.isVisible())
                items["上"].trigger()
                spin(2)
                self.assertEqual(w.toolBarArea(w.ribbon_bar), Qt.TopToolBarArea)
                # 上へ戻したリボンは道具の設定の帯と同じ段に詰まらず、窓の幅で出る（詰まると中身が潰れて端が隠れた）
                self.assertNotEqual(w.ribbon_bar.y(), w.options.y())
                self.assertGreaterEqual(w.ribbon_bar.width(), w.width() * 0.9)
            finally:
                clean(w)
                done(w)


if __name__ == "__main__":
    unittest.main()
