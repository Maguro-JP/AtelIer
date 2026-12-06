"""おすすめの配置の右の列（上に AI、下に履歴のタブの組）の高さの試験。

AI の欄に要る高さを渡した残りが、履歴の欄の一番小さい高さに足りるかどうかの境目は、書体で変わる
（日本語の書体が無い機械では 1280×720 がちょうど境目で、履歴の欄に縦の流す棒が出た）。
決めた 1 つの窓の大きさでは境目に当たるかどうかが機械で変わるので、窓の高さを刻んで全部の高さで見る。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt  # noqa: E402
from tests.test_panels import done, fresh  # noqa: E402
from tests.test_uifix import spin  # noqa: E402

WIDTH = 1280
# 窓の高さの刻み。AI と履歴が 2 段で収まり始める境目は、日本語の書体が無い機械（DejaVu だけ）で 720〜740、
# Inter と IPA ゴシックの機械で 780〜800 だった。書体が変わっても境目が入るように広く取る
# （低い方は 1 つのタブにまとまり、高い方は 2 段で余る）
HEIGHTS = range(640, 901, 4)


def right_column(w):
    """右の列の今の様子: (AI の欄, 履歴の組の前に出ている欄, その欄の中身の一番小さい高さ（見出しを含む）, AI が組に重なっているか)"""
    ai, hist = w.panels["chat"][0], w.panels["history"][0]
    group = [hist] + [d for d in w.tabifiedDockWidgets(hist) if not d.isHidden()]
    front = next((d for d in group if d.isVisible() and not d.visibleRegion().isEmpty()), hist)
    body = front.widget()
    title = front.titleBarWidget()
    least = body.widget().minimumSizeHint().height() + (title.sizeHint().height() if title is not None else 0)
    return ai, front, least, ai in w.tabifiedDockWidgets(hist)


def trouble(w) -> list:
    """右の列で足りていない所。履歴の組の前の欄に縦の流す棒が出ている、AI の欄が指示のタブの要る高さに足りない"""
    from atelier.ui import layouts
    ai, front, least, tabbed = right_column(w)
    bad = []
    bar = front.widget().verticalScrollBar()
    if front is not ai and bar.isVisible():
        bad.append(("履歴の組に縦の流す棒", front.objectName(), front.height(), least, bar.maximum()))
    if not tabbed and ai.height() < layouts.need(w, "chat") - 4:
        bad.append(("AI の欄が足りない", ai.height(), layouts.need(w, "chat")))
    return bad


class RightColumnHeightsTest(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        # 試験の画面（offscreen）は 800×800 しかなく、「画面に収める」見張りが入っていると窓を縮めてしまう。
        # ここでは決めた大きさの窓で見るので、見張りを外しておく（tests/test_panels.py の OverflowTest と同じ）
        from PySide6.QtWidgets import QApplication
        from atelier.ui import window_fit as fit
        self._fit = fit._FILTER
        if self._fit is not None:
            QApplication.instance().removeEventFilter(self._fit)

    def tearDown(self):
        from PySide6.QtWidgets import QApplication
        if self._fit is not None:
            QApplication.instance().installEventFilter(self._fit)

    def window(self, tmp, height):
        w = fresh(tmp, (WIDTH, height))
        w.setWindowState(Qt.WindowNoState)
        w.resize(WIDTH, height)
        spin(3)
        self.assertEqual(w.size().toTuple(), (WIDTH, height))
        return w

    def test_history_fits_at_every_window_height(self):
        """おすすめの配置を当てた直後、どの窓の高さでも、履歴の欄に縦の流す棒が出ず、AI の欄も要る高さを保つ"""
        from atelier.ui import layouts
        with TemporaryDirectory() as tmp:
            w = self.window(tmp, HEIGHTS[0])
            fails, seen = [], set()
            for height in HEIGHTS:
                w.resize(WIDTH, height)
                spin(3)
                self.assertEqual(w.size().toTuple(), (WIDTH, height))
                w.apply_layout(layouts.recommended)
                spin(30)
                seen.add(right_column(w)[3])
                fails += [(height, *bad) for bad in trouble(w)]
            done(w)
            self.assertEqual(fails, [])
            # 境目をまたいでいること（低い窓では 1 つのタブにまとまり、高い窓では 2 段に並ぶ）。またがない刻みでは何も確かめていない
            self.assertEqual(seen, {True, False}, "窓の高さの刻み（HEIGHTS）が、2 段に並び始める境目をまたいでいない")

    def test_history_fits_while_window_shrinks(self):
        """2 段に並んだあと窓を少しずつ低くしても（配置は当て直さない）、履歴の欄に縦の流す棒が出ない。
        収まらなくなった高さからは 1 つのタブにまとまる"""
        from atelier.ui import layouts
        with TemporaryDirectory() as tmp:
            w = self.window(tmp, HEIGHTS[-1])
            w.apply_layout(layouts.recommended)
            spin(30)
            self.assertFalse(right_column(w)[3], "高い窓では AI と履歴が 2 段に並ぶ")
            fails = []
            for height in reversed(HEIGHTS):
                w.resize(WIDTH, height)
                spin(30)
                self.assertEqual(w.size().toTuple(), (WIDTH, height))
                fails += [(height, *bad) for bad in trouble(w)]
            tabbed = right_column(w)[3]
            done(w)
            self.assertEqual(fails, [])
            self.assertTrue(tabbed, "低い窓では AI を履歴の組に重ねる")

    def test_short_history_is_given_its_height_back(self):
        """AI の欄は足りていても、履歴の欄が中身より低くなっていたら、窓の大きさが変わったあとの配り直しで履歴に高さを戻す。
        前は AI の欄の高さだけを見ていて、履歴に流す棒が出たまま残った"""
        from atelier.ui import layouts
        with TemporaryDirectory() as tmp:
            w = self.window(tmp, HEIGHTS[-1])
            w.apply_layout(layouts.recommended)
            spin(30)
            ai, front, least, tabbed = right_column(w)
            self.assertFalse(tabbed, "高い窓では AI と履歴が 2 段に並ぶ")
            # 境目を下げて履歴を中身より低くする（AI の欄は要る高さより高い）
            room = ai.height() + front.height()
            w.resizeDocks([ai, front], [room - (least - 40), least - 40], Qt.Vertical)
            spin(30)
            self.assertTrue(front.widget().verticalScrollBar().isVisible(), (front.height(), least))
            self.assertGreaterEqual(ai.height(), layouts.need(w, "chat"))
            w.resize(WIDTH, HEIGHTS[-1] - 2)   # 窓の大きさが変わると、収まらなくなった欄を配り直す
            spin(30)
            ai, front, least, tabbed = right_column(w)
            bad = trouble(w)
            done(w)
            self.assertFalse(tabbed, "両方が収まる高さなので、タブにはまとめない")
            self.assertEqual(bad, [])
            self.assertGreaterEqual(front.height(), least)

    def test_view_and_library_fit_while_window_shrinks(self):
        """履歴の組の前に表示やライブラリーを出して窓を少しずつ低くしても、前に出ている欄に縦の流す棒が出ない。
        前に出ているのが履歴のときだけ配り直していて、表示やライブラリーを前に出した窓では棒が出たまま残った"""
        from atelier.ui import layouts
        for key in ("view", "library"):
            with self.subTest(front=key), TemporaryDirectory() as tmp:
                w = self.window(tmp, HEIGHTS[-1])
                w.apply_layout(layouts.recommended)
                spin(30)
                w.panels[key][0].raise_()
                spin(30)
                ai, front, least, tabbed = right_column(w)
                self.assertFalse(tabbed, "高い窓では AI と履歴の組が 2 段に並ぶ")
                self.assertIs(front, w.panels[key][0])
                self.assertEqual(trouble(w), [], "始めの高い窓では収まっている")
                fails = []
                for height in reversed(HEIGHTS):
                    w.resize(WIDTH, height)
                    spin(30)
                    self.assertEqual(w.size().toTuple(), (WIDTH, height))
                    fails += [(height, *bad) for bad in trouble(w)]
                tabbed = right_column(w)[3]
                done(w)
                self.assertEqual(fails, [])
                self.assertTrue(tabbed, "低い窓では AI を履歴の組に重ねる")

    def test_short_view_or_library_is_refit_when_window_resizes(self):
        """履歴の組の前に出ているのが表示やライブラリーでも、その欄が中身より低くなっていたら、窓の大きさが変わったあとの
        配り直しで流す棒を消す（高さを戻すか、戻せなければ 1 つのタブにまとめる）。書体や窓の高さに頼らず、境目を
        下げて足りない形を作ってから確かめる"""
        from atelier.ui import layouts
        for key in ("view", "library"):
            with self.subTest(front=key), TemporaryDirectory() as tmp:
                w = self.window(tmp, HEIGHTS[-1])
                w.apply_layout(layouts.recommended)
                spin(30)
                w.panels[key][0].raise_()
                spin(30)
                ai, front, least, tabbed = right_column(w)
                self.assertFalse(tabbed, "高い窓では AI と履歴の組が 2 段に並ぶ")
                self.assertIs(front, w.panels[key][0])
                # 境目を下げて前の欄を中身より低くする（AI の欄は要る高さより高い）
                room = ai.height() + front.height()
                w.resizeDocks([ai, front], [room - (least - 40), least - 40], Qt.Vertical)
                spin(30)
                self.assertTrue(front.widget().verticalScrollBar().isVisible(), (front.height(), least))
                self.assertGreaterEqual(ai.height(), layouts.need(w, "chat"))
                w.resize(WIDTH, HEIGHTS[-1] - 2)   # 窓の大きさが変わると、収まらなくなった欄を配り直す
                spin(30)
                ai, front, least, tabbed = right_column(w)
                bad = trouble(w)
                enough = tabbed or front.height() >= least
                done(w)
                self.assertEqual(bad, [])
                self.assertTrue(enough, "前の欄に中身の高さを戻すか、AI を組に重ねて 1 つずつ広く見せる")

    def test_collapsed_panel_stays_put_when_window_resizes(self):
        """履歴の組の前の欄か AI の欄を畳んだ（見出しだけにした）あと、窓の大きさが変わっても、AI を履歴の組にタブで
        まとめない。畳んだ欄は畳んだまま見える所に残り、相手の欄も隠れない。畳んだ欄を「中身より低い」と数えて配り直し、
        畳んだ履歴が AI の裏に隠れた（AI を畳んだときは、右の列が畳んだ AI の見出しだけになった）"""
        from atelier.ui import layouts, motion
        with TemporaryDirectory() as tmp, mock.patch.object(motion, "MOTION", False):   # 畳む動きを待たずに、すぐ畳んだ形にする
            w = self.window(tmp, HEIGHTS[0])
            fails, tried = [], {}
            for key in ("history", "view", "chat"):
                for height in HEIGHTS[::5]:
                    w.resize(WIDTH, height)
                    spin(3)
                    self.assertEqual(w.size().toTuple(), (WIDTH, height))
                    w.apply_layout(layouts.recommended)
                    spin(30)
                    if right_column(w)[3]:
                        continue   # 低い窓では初めから 1 つのタブにまとまっている（2 段の場面ではない）
                    d = w.panels[key][0]
                    d.raise_()   # 表示は履歴の裏のタブにあるので、前に出してから畳む
                    spin(30)
                    d.titleBarWidget().toggle()
                    spin(30)
                    self.assertTrue(d.titleBarWidget().collapsed)
                    tried[key] = tried.get(key, 0) + 1
                    for delta in (-2, 2, -40):
                        w.resize(WIDTH, height + delta)
                        spin(30)
                        ai, front, _least, tabbed = right_column(w)
                        if tabbed:
                            fails.append((key, height, delta, "AI が履歴の組にタブでまとめられた"))
                        if not d.titleBarWidget().collapsed:
                            fails.append((key, height, delta, "畳んだ欄が広がった"))
                        for name, shown in (("畳んだ欄", d), ("AI の欄", ai), ("履歴の組の前の欄", front)):
                            if shown.isHidden() or shown.visibleRegion().isEmpty():
                                fails.append((key, height, delta, name + "が隠れた"))
            done(w)
            self.assertEqual(fails, [])
            # 2 段に並ぶ高さを通っていること。通らない刻みでは何も確かめていない
            self.assertEqual({k: n > 0 for k, n in tried.items()}, {"history": True, "view": True, "chat": True})


if __name__ == "__main__":
    unittest.main()
