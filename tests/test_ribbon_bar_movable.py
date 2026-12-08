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

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtWidgets import QToolButton  # noqa: E402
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


def where(w, name: str, side: str):
    """「ウィンドウ」の「帯の位置」から帯を置く（利用者がメニューで押すのと同じ経路）"""
    subs = {a.text(): a.menu() for a in w._where.actions() if a.menu() is not None}
    {a.text(): a for a in subs[name].actions()}[side].trigger()
    spin(3)


class RibbonRowTest(unittest.TestCase):
    """リボンは自分の段に置き、ほかの帯と同じ段に詰めない。詰めると 1280 の窓でリボンが半分ほどに潰れ、端の道具が隠れた"""

    def assert_own_row(self, w, other):
        self.assertEqual(w.toolBarArea(w.ribbon_bar), w.toolBarArea(other))
        self.assertNotEqual(w.ribbon_bar.y(), other.y(), f"リボンが{other.windowTitle()}と同じ段に詰まっている")
        self.assertGreaterEqual(w.ribbon_bar.width(), w.width() * 0.9, "リボンが潰れて端が隠れている")

    def test_other_bar_placed_after_ribbon_gets_next_row(self):
        with TemporaryDirectory() as d:
            w = fresh(d)
            try:
                where(w, "リボン", "下")
                where(w, "下の帯", "下")
                self.assert_own_row(w, w.bottom_bar)
                where(w, "リボン", "上")
                where(w, "道具の設定の帯", "上")
                w.options.show()
                spin(2)
                self.assert_own_row(w, w.options)
            finally:
                clean(w)
                done(w)

    def test_bar_placed_while_ribbon_hidden_does_not_squeeze_it(self):
        """リボンを隠している間に、リボンのいる所へほかの帯を置き、あとでリボンを出し直しても、リボンは自分の段に出る"""
        with TemporaryDirectory() as d:
            w = fresh(d)
            try:
                w.bottom_bar.show()
                where(w, "リボン", "下")
                w.ribbon_bar.toggleViewAction().trigger()   # 「リボン」の入り切りで隠す（利用者が押すのと同じ経路）
                spin(2)
                self.assertTrue(w.ribbon_bar.isHidden())
                where(w, "下の帯", "下")
                w.ribbon_bar.toggleViewAction().trigger()   # 出し直す
                spin(3)
                self.assertTrue(w.ribbon_bar.isVisible())
                self.assert_own_row(w, w.bottom_bar)
            finally:
                clean(w)
                done(w)

    def test_ribbon_returned_from_group_window_gets_own_row(self):
        with TemporaryDirectory() as d:
            w = fresh(d)
            try:
                w.options.show()
                w.put_bar_in(w.ribbon_bar)
                spin(2)
                w.return_bar(w.ribbon_bar)
                spin(3)
                self.assert_own_row(w, w.options)
            finally:
                clean(w)
                done(w)

    def test_return_from_group_window_follows_lock(self):
        """まとめた窓の中では動かせる形にするが、戻したら「帯を固定する」の入り切りに従う（固定は利用者が決める）"""
        with TemporaryDirectory() as d:
            w = fresh(d)
            try:
                w.lock_bars_action.setChecked(True)
                for b in (w.ribbon_bar, w.bottom_bar):
                    w.put_bar_in(b)
                    spin(2)
                    w.return_bar(b)
                    spin(2)
                    self.assertFalse(b.isMovable(), f"「帯を固定する」を入れているのに{b.windowTitle()}が動かせる形で戻る")
                w.lock_bars_action.setChecked(False)
                self.assertTrue(w.ribbon_bar.isMovable())
            finally:
                w.lock_bars_action.setChecked(False)
                clean(w)
                done(w)


class RibbonOnSideTest(unittest.TestCase):
    """左右に置いたリボンは、ほかの縦の帯と同じく中身を縦に並べる。横のままだと頁の幅がそのまま帯の幅になり、
    1280 の窓で絵の場所が 160 画素まで細くなった"""

    def test_ribbon_on_side_stacks_and_keeps_canvas(self):
        with TemporaryDirectory() as d:
            w = fresh(d)
            try:
                top_height = w.ribbon_bar.height()
                w.place_bar(w.ribbon_bar, Qt.LeftToolBarArea)   # 帯の端をドラッグして左へ置いたときと同じ置き場
                spin(4)
                self.assertEqual(w.ribbon_bar.orientation(), Qt.Vertical)
                self.assertLessEqual(w.ribbon_bar.width(), w.width() * 0.25, "縦に置いたリボンが窓の幅を取りすぎる")
                self.assertGreaterEqual(w.centralWidget().width(), w.width() * 0.25, "縦に置いたリボンで絵の場所が細くなる")
                # 全部の頁で、ボタンが帯の幅に収まり、右が切れない
                for i in range(w.ribbon.count()):
                    w.ribbon.setCurrentIndex(i)
                    spin(1)
                    area = w.ribbon.widget(i)
                    view = area.viewport()
                    for b in area.widget().findChildren(QToolButton):
                        right = b.mapTo(view, QPoint(b.width() - 1, 0)).x()
                        self.assertLess(right, view.width(), f"{w.ribbon.tabText(i)}の「{b.text()}」の右が切れている")
                # 上へ戻すと横の並びに戻り、前と同じ高さで窓の幅に出る
                w.place_bar(w.ribbon_bar, Qt.TopToolBarArea)
                spin(4)
                self.assertEqual(w.ribbon_bar.orientation(), Qt.Horizontal)
                self.assertEqual(w.ribbon_bar.height(), top_height)
                self.assertGreaterEqual(w.ribbon_bar.width(), w.width() * 0.9)
            finally:
                clean(w)
                done(w)


if __name__ == "__main__":
    unittest.main()
