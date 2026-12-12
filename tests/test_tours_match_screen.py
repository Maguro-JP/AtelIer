"""ツアーの文が、今の画面と動きに合っているかの試験。

使い方はツアーで案内する決まり（CLAUDE.md の「ユーザーの決めたこと」）なので、案内に書いた欄の名前が画面に無い、
案内に書いた動きと実際の動きが違う、主な描き方（Pro モード）と Select モードの案内が無い、を止める。
前は、はじめのツアーが無くなった見出し「描く内容」を指し、「AI で描く」の案内が「新しいレイヤーとして重なります」と書いたまま、
実際は新しく描いた絵がキャンバスを置き換えていた。描き方の欄（Pro・Select・AI）と提案数と案を選ぶ窓には案内が 1 つも無かった。
"""
import os
import re
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, assume_parts, wait_idle  # noqa: E402

QUOTED = re.compile(r"「([^「」]+)」")


def _window(d: str):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from atelier.app.main_window import Window
    app = QApplication.instance() or QApplication([])
    w = Window(Studio(FakeWords(), FakePainter(), Path(d)))
    w.layout_store = QSettings(str(Path(d) / "layout.ini"), QSettings.IniFormat)   # 見た案内の覚えを毎回まっさらにする
    w.layout_store.setValue("tour_done", 1)
    w.resize(1400, 900)
    w.show()
    w.arrange()
    app.processEvents()
    return app, w


def _close(app, w):
    if getattr(w, "tour", None) is not None and not w.tour.done:
        w.tour.finish()
    w.dirty = False
    w.close()
    app.processEvents()


def _texts_on(widget) -> set[str]:
    """部品の中で、利用者の目に見える名前（札・ボタン・タブ・選ぶ欄の項目）"""
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel, QTabWidget
    out = set()
    for lb in widget.findChildren(QLabel):
        out.add(lb.text().strip())
    for b in widget.findChildren(QAbstractButton):
        out.add(b.text().strip())
    for t in widget.findChildren(QTabWidget):
        out.update(t.tabText(i).strip() for i in range(t.count()))
    for c in widget.findChildren(QComboBox):
        out.update(c.itemText(i).strip() for i in range(c.count()))
    return {s for s in out if s}


def _tour_text(steps) -> str:
    return "\n".join(f"{s.title}\n{s.text}" for s in steps)


class StartTourTest(unittest.TestCase):
    def test_ai_panel_step_names_only_what_is_on_screen(self):
        """はじめのツアーの AI の欄の札は、AI の欄に今ある名前だけを「」で指し、描き方（Pro・Select・AI）を案内する"""
        with TemporaryDirectory() as d:
            app, w = _window(d)
            try:
                step = next(s for s in w.tour_steps() if s.title == "AI の欄")
                on_screen = _texts_on(w.panels["chat"][0])
                for name in QUOTED.findall(step.text):
                    self.assertIn(name, on_screen, f"案内の「{name}」が AI の欄に無い")
                for i in range(w.way_pick.count()):          # 主な描き方の欄を、はじめのツアーで知らせる
                    self.assertIn(w.way_pick.itemText(i).split()[0], step.text)
            finally:
                _close(app, w)


class DrawTourTest(unittest.TestCase):
    def test_draw_tour_tells_where_the_picture_goes(self):
        """初めて描くときの案内が、描けた絵の置き場を実際の動きのとおりに書いている。
        新しく描いた絵はキャンバスを置き換え（元に戻すで戻る）、ラフから描いた絵は一番上の新しいレイヤーに置く"""
        assume_parts(self)
        from unittest import mock
        from atelier.app.settings import AI_MODE
        from atelier.ui import tours
        with TemporaryDirectory() as d, mock.patch.object(tours, "HOLD_S", 0.0):
            app, w = _window(d)
            try:
                w.canvas.new_canvas(200, 160)
                w.canvas.add_layer()
                before = [ly.name for ly in w.canvas.layers]
                self.assertEqual(len(before), 3)
                w.choose_way(AI_MODE)
                w.mode.setCurrentIndex(0)                    # 新規
                w.entry.setText("1girl, red scarf")
                w.send()
                self.assertTrue(w.tour is not None and w.tour.isVisible())
                said = _tour_text(w.tour.steps)              # 実際に出た案内の文
                w.tour.finish()
                wait_idle(app, w)
                for _ in range(20):
                    app.processEvents()
                    time.sleep(0.01)
                self.assertEqual([ly.name for ly in w.canvas.layers], ["レイヤー 1", "AI の絵 1"])   # 置き換えた
                self.assertIn("置き換え", said)
                self.assertIn("元に戻す", said)
                self.assertNotIn("新しいレイヤーとして重なります", said)
                w.canvas.undo()                              # 1 回目は描く前に作った白紙（decisions.md 2026-12-05、test_new_draw_blank の AiModeTest）
                self.assertEqual([ly.name for ly in w.canvas.layers], ["背景", "レイヤー 1"])
                w.canvas.undo()
                self.assertEqual([ly.name for ly in w.canvas.layers], before)                     # 2 回目で前の絵に戻る

                n = len(w.canvas.layers)                     # ラフから描いた絵は、元の絵を残して一番上に足す
                picked = w.canvas.current
                w.mode.setCurrentIndex(1)
                w.entry.setText("1girl, red scarf")
                w.send()
                wait_idle(app, w)
                for _ in range(20):
                    app.processEvents()
                    time.sleep(0.01)
                self.assertEqual(len(w.canvas.layers), n + 1)
                self.assertEqual(w.canvas.current, picked)   # 一番上に足し、利用者の選んだレイヤーは動かさない
                self.assertIn("ラフから", said)
                self.assertIn("一番上の新しいレイヤー", said)
                # 欄の案内も、AI の絵が前の絵に重なるとだけは書かない（新しく描いた絵は置き換える）
                self.assertIn("置き換え", _tour_text(tours.catalog(w)["tour_panels"][1]))
            finally:
                _close(app, w)

    def test_draw_tour_explains_pro_mode_steps(self):
        """主な描き方の Pro モードの進み方（今の工程と工程の数、全部の工程が終わるまで完了と出さない）を、描くときの案内に書く"""
        from atelier.ui import tours
        with TemporaryDirectory() as d:
            app, w = _window(d)
            try:
                said = _tour_text(tours.catalog(w)["draw"][1])
                self.assertIn("Pro モード", said)
                self.assertRegex(said, r"工程 \d+/\d+")
                self.assertIn("完了", said)
            finally:
                _close(app, w)


class DrawWayTourTest(unittest.TestCase):
    def _choose(self, w, value):
        """利用者が描き方の欄で選んだときと同じく、選んでから activated を出す"""
        i = w.way_pick.findData(value)
        w.way_pick.setCurrentIndex(i)
        w.way_pick.activated.emit(i)

    def test_choosing_a_way_shows_its_tour_once(self):
        """描き方の欄で選ぶと、初めての 1 回だけ、その描き方の案内が出る。Select モードは提案数と案を選ぶ窓まで案内する"""
        from unittest import mock
        from atelier.app.settings import PRECISE, SELECT
        from atelier.ui import tours
        with TemporaryDirectory() as d, mock.patch.object(tours, "HOLD_S", 0.0):
            app, w = _window(d)
            try:
                self._choose(w, SELECT)
                self.assertTrue(w.tour is not None and w.tour.isVisible())
                said = _tour_text(w.tour.steps)
                self.assertIn("Select モード", said)
                self.assertIn("「提案数」", said)
                self.assertIn("「案を選ぶ」", said)
                from atelier.panels.proposal_dialog import ProposalDialog
                box = ProposalDialog(2, parent=w)              # 案内に書いた名前は、画面の名前と同じ
                self.assertEqual(box.windowTitle(), "案を選ぶ")
                self.assertIn(f"「{box.adopt.text()}」", said)
                self.assertIn(f"「{box.redo.text()}」", said)
                box.deleteLater()
                self.assertEqual(w.proposal_label.text(), "提案数")
                targets = [s.target() for s in w.tour.steps]
                self.assertIn(w.way_pick, targets)
                self.assertIn((w.proposal_label, w.proposal_spin), targets)   # 見出しと欄を両方囲む
                self.assertTrue(w.proposal_spin.isVisible())  # 提案数は Select モードのときだけ出る欄。そのときに指す
                for k in range(len(w.tour.steps)):
                    if targets[k] == (w.proposal_label, w.proposal_spin):
                        # 札が、指している見出し「提案数」と欄を隠さない（前は欄だけを抜き、札が見出しに重なった）
                        card = w.tour.card.geometry()
                        for part in targets[k]:
                            at = part.mapTo(w, part.rect().topLeft())
                            self.assertFalse(card.intersects(part.rect().translated(at)), type(part).__name__)
                    w.tour.next.click()
                self.assertTrue(w.tour.done)
                first = w.tour
                self._choose(w, PRECISE)                      # Pro モードを選ぶと描き方の案内
                self.assertIsNot(w.tour, first)
                said = _tour_text(w.tour.steps)
                for name in ("Pro モード", "Select モード", "AI モード"):
                    self.assertIn(name, said)
                self.assertIn(w.way_pick, [s.target() for s in w.tour.steps])
                w.tour.finish()
                shown = w.tour
                self._choose(w, SELECT)                       # 2 回目からは出さない
                self._choose(w, PRECISE)
                self.assertIs(w.tour, shown)
                names = [name for name, _steps in tours.catalog(w).values()]   # 「ヘルプ」の「機能ごとの案内」からも見られる
                self.assertIn("描き方", names)
                self.assertIn("Select モード", names)
            finally:
                _close(app, w)

    def test_programmatic_change_does_not_pop_a_tour(self):
        """設定の窓や試験が描き方を替えたときは案内を出さない（利用者が選んだときだけ）"""
        from atelier.app.settings import SELECT
        with TemporaryDirectory() as d:
            app, w = _window(d)
            try:
                before = getattr(w, "tour", None)
                w.choose_way(SELECT)
                app.processEvents()
                self.assertIs(getattr(w, "tour", None), before)
            finally:
                _close(app, w)


class CardShowsWholeTextTest(unittest.TestCase):
    def test_card_text_is_not_cut(self):
        """案内の札の説明が、上下で切れずに全部見える（前は折り返した行の分だけ札が低く、はじめのツアーの文が上下で切れていた）"""
        from unittest import mock
        from atelier.ui import tours
        with TemporaryDirectory() as d, mock.patch.object(tours, "HOLD_S", 0.0):
            app, w = _window(d)
            try:
                w.start_tour()
                runs = [("はじめのツアー", len(w.tour_steps()))]
                for key in ("draw", "draw_way", "select_mode", "tour_panels"):
                    runs.append((key, len(tours.catalog(w)[key][1])))
                for name, n in runs:
                    if name != "はじめのツアー":
                        w.tour.finish()
                        tours.show(w, name, force=True)
                    for i in range(n):
                        app.processEvents()
                        label = w.tour.text
                        need = label.heightForWidth(label.width())
                        self.assertGreaterEqual(label.height(), need, (name, i, label.text()))
                        self.assertTrue(w.rect().contains(w.tour.card.geometry()), (name, i))   # 札は窓の中に収まる
                        if i < n - 1:
                            w.tour.next.click()
            finally:
                _close(app, w)


if __name__ == "__main__":
    unittest.main()
