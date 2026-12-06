"""配置（レイアウト）を変える入口を、AI が描いている途中に全部起こし、最後まで描けるかを窓から通す（偽の模型）。

入口は「ウィンドウ」「配置」のメニューと「表示」の全画面・モードから拾う。メニューに項目が増えると、その項目も
ここで描いている途中に押される（窓を開く項目が増えたら DIALOGS に足すまで落ちる）。メニューに無い入口
（保存した配置、まとめた窓、AI の欄のタブ、テーマ、窓の大きさなど）は test_other_entrances に書く。
道具立て（門のある偽の模型、描き始めと描き終わりの確かめ）は tests/test_layout_while_drawing.py。
"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.ai import phases  # noqa: E402
from tests import test_layout_while_drawing as LW  # noqa: E402
from tests import test_phases as TP  # noqa: E402

DONE = LW.DONE
is_stop_button = LW.is_stop_button
leaves = LW.leaves

# 窓（ダイアログ）を開くだけで、閉じるまで配置を変えない項目。描いている途中には押さない（中身は別の試験が見る）
DIALOGS = {"ウィンドウ / リボンの並びを変える…", "ウィンドウ / メニューを編集…", "ウィンドウ / 帯を編集…",
           "配置 / 今の配置を保存…", "配置 / 配置を書き出す…", "配置 / 配置を読み込む…",
           "表示 / モード / モードを選ぶ…", "表示 / モード / このモードのツアー"}


class GatePhasePainter(TP.Painter):
    """Pro モードの偽の模型。初めの 1 回だけ門で待つ（そのあとの工程は続けて描く）"""

    def __init__(self):
        super().__init__()
        self.entered = threading.Event()
        self.gate = threading.Event()
        self.stop = False

    def paint(self, prompt, seed, on_step=None, **kw):
        from atelier.ai.engine import STOP, Stopped
        self.entered.set()
        while not self.gate.wait(0.02):
            if self.stop is True or STOP.is_set():
                raise Stopped("止めました")
        return super().paint(prompt, seed, on_step=on_step, **kw)


class EveryEntranceTest(LW.Base):
    """配置を変える入口を、描いている途中に全部起こす。描くワーカーは止まらず、絵が置かれ、画面が待機に戻る"""

    def run_entrances(self, entrances: dict, per_draw: int = 12):
        w = self.w
        names = list(entrances)
        images = len(w.images)
        for i in range(0, len(names), per_draw):
            self.start(by_mouse=bool(i // per_draw % 2))   # 受け手が AI の欄の中のボタンの回と、書く欄の回を交互に
            for name in names[i:i + per_draw]:
                entrances[name]()
                self.pump(15)
                self.assertTrue(self.drawing(), f"「{name}」で描くのが止まった")
                self.assertFalse(is_stop_button(w, QApplication.focusWidget()), f"「{name}」でキーの受け手が止めるボタンになった")
                self.assertEqual(self.opened, [], f"「{name}」が窓を開いた（窓を開く項目は DIALOGS に足す）")
            self.stray_keys()
            self.finish()
            images += 1
            self.assertEqual(self.failed, [], names[i:i + per_draw])
            self.assertEqual(len(w.images), images, names[i:i + per_draw])
            self.assertEqual(self.center(), DONE, names[i:i + per_draw])
            self.assert_idle()

    def test_every_menu_item(self):
        """「ウィンドウ」「配置」の全部の項目と、「表示」の全画面・モード。項目が増えれば、ここで一緒に押される"""
        w = self.w
        found = leaves(w)
        found.update({k: a for k, a in leaves(w, ("表示",)).items()
                      if k.startswith(("表示 / 全画面", "表示 / モード"))})
        self.assertEqual(DIALOGS - set(found), set())   # 無くなった項目を DIALOGS に残さない
        go = {k: a.trigger for k, a in found.items() if k not in DIALOGS}
        self.assertGreaterEqual(len(go), 90)   # 欄の出し入れ、欄の位置、帯の位置、まとめた窓、決まった配置、寄せ、等分など
        self.fired = len(go)
        for must in ("ウィンドウ / 欄を隠す・出す（絵だけを見る）", "ウィンドウ / 並びを初めの形に戻す", "ウィンドウ / すべて別ウィンドウにする",
                     "配置 / 絵だけ", "配置 / 3 等分にする", "表示 / 全画面で描く"):
            self.assertIn(must, go)
        self.run_entrances(go)

    def test_other_entrances(self):
        """メニューの項目のほかの入口: 保存した配置（まとめた窓・全画面を含む）、ファイルからの読み込み、AI の欄のタブ、
        テーマ、欄を閉じる・別ウィンドウにする・畳む、帯の固定、窓の大きさ、デバッグの欄、チャットの頼み"""
        from atelier.agent import commands
        from atelier.ui import layouts as L
        from atelier.ui import themes
        w = self.w
        store = w.layout_store
        self.addCleanup(lambda: L.remove(store, "__試験__"))
        path = str(self.d / "layout.json")

        def saved():
            L.save(w, store, "__試験__")
            L.creator(w)
            self.assertTrue(L.load(w, store, "__試験__"))

        def saved_group():
            g = w.put_panel_in(w.panels["chat"][0])
            w.put_bar_in(w.tools, g)
            w.put_bar_in(w.stop_bar, g)
            snap = L.snapshot(w)
            w.return_all()
            self.assertTrue(L.restore(w, snap))
            self.assertEqual(len(w.groups), 1)
            w.return_all()

        def saved_fullscreen():
            w.enter_fullscreen()
            snap = L.snapshot(w)
            w.leave_fullscreen()
            self.assertTrue(L.restore(w, snap))
            self.assertTrue(w.fullscreen_on())
            QTest.keyClick(w.canvas, Qt.Key_Escape)
            self.assertFalse(w.fullscreen_on())

        def file_round():
            L.export(w, path)
            L.simple(w)
            self.assertIsNotNone(L.import_(w, path))

        def ai_tab():
            name = w.ai_tabs.order()[0]
            w.ai_tabs.pull_out(name, QPoint(100, 100))
            self.pump(20)
            w.ai_tabs.docks[name].close()

        def ai_tab_reset():
            w.ai_tabs.pull_out(w.ai_tabs.order()[0], QPoint(100, 100))
            w.reset_layout()

        def theme():
            now = themes.current["name"]
            w.set_theme(next(n for n in themes.all_names() if n != now))
            w.set_theme(now)

        def float_one():
            d = w.panels["chat"][0]
            d.setFloating(True)
            self.pump(20)
            d.setFloating(False)

        def collapse_ai():
            title = w.panels["chat"][0].titleBarWidget()
            title.toggle()
            title.toggle()

        def close_docks():
            for k in ("chat", "progress", "history"):
                w.panels[k][0].close()
            w._show_all(True)

        def resize():
            w.resize(820, 620)
            self.pump(20)
            w.showMaximized()
            self.pump(20)
            w.showNormal()
            w.resize(1200, 800)

        def debug():
            was = w.settings.get("debug")
            w.settings.set("debug", not was)
            w.apply_debug_mode()
            w.settings.set("debug", was)
            w.apply_debug_mode()

        def lock():
            w.lock_bars_action.trigger()
            w.lock_bars_action.trigger()

        self.run_entrances({
            "保存した配置": saved, "保存した配置（まとめた窓）": saved_group, "保存した配置（全画面）": saved_fullscreen,
            "配置のファイル": file_round, "AI の欄のタブを外へ出して閉じる": ai_tab, "AI の欄のタブを外へ出して並びを戻す": ai_tab_reset,
            "テーマ": theme, "欄を別ウィンドウにして戻す": float_one, "欄を畳んで広げる": collapse_ai, "欄を閉じる": close_docks,
            "窓の大きさ": resize, "デバッグの欄": debug, "帯の固定": lock,
            "チャットの頼み": lambda: self.assertTrue(commands.handle(w, "クリエイター向けの配置にして"))}, per_draw=5)


class PreciseTest(LW.Base):
    """Pro モード。工程の絵が次々に置かれている間に配置を替えても、全部の工程が終わる"""
    painter_class = GatePhasePainter

    def test_precise_mode(self):
        from atelier.ai import phase_tools as pt
        from atelier.ui import layouts as L
        w = self.w
        self.studio.way = "phases"
        C, _ = TP.checks(False)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k))) for k in ("request", "body", "points", "pose", "hands")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.start()
        snap = L.snapshot(w)
        changes = [lambda: QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_Tab),
                   lambda: w.shared["layout:絵だけ"].trigger(), w.reset_layout, lambda: L.restore(w, snap),
                   w.enter_fullscreen, w.leave_fullscreen, w.float_all, lambda: w.shared["layout:おすすめ"].trigger(),
                   lambda: QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_F11), lambda: w.shared["layout:AI 特化"].trigger()]
        changes[0]()
        self.pump()
        self.assertTrue(self.drawing())
        self.stray_keys()
        self.painter.gate.set()   # ここから工程が進む。進んでいる間に、残りの入口を間を空けて起こす
        fired = 1
        end = time.time() + 240
        while w.thread is not None and time.time() < end:
            if fired < len(changes):
                changes[fired]()
                fired += 1
                if w.thread is not None:
                    fw = QApplication.focusWidget()
                    self.assertFalse(is_stop_button(w, fw))
                    if fw is None or fw is w.canvas:
                        QTest.keyClick(fw or w, Qt.Key_Space)
            self.pump(150)
        self.finish()
        self.assertEqual(fired, len(changes), "工程が終わる前に入口を全部起こせなかった")
        self.assertEqual(self.failed, [])
        self.assertEqual(self.done, [1])
        self.assertEqual([r["phase"] for r in self.studio.last_phases], phases.NAMES)   # 全部の工程が終わった
        self.assertEqual(len(w.images), 1)
        # 描き終わったあとの裏の処理が残っている間は「裏の処理中」と出る。終わるのを待ってから、待機中に戻ることを見る
        end = time.time() + 60
        while (w.activity.background or w.stop_button.isEnabled()) and time.time() < end:
            self.pump(100)
        self.assertIn("待機中", w.activity.state.text())
        self.assertTrue(w.button.isEnabled())
        self.assertFalse(w.stop_button.isEnabled())
        self.assertFalse(w.fullscreen_on())
        self.assertEqual(self.opened, [])


class ReturnFromGroupMenuTest(LW.Base):
    def test_panel_and_toolbar_return_to_main_from_the_main_menu(self):
        from PySide6.QtWidgets import QMenu

        for title, widget, put in (("欄を入れる", self.w.panels["chat"][0], self.w.put_panel_in),
                                   ("帯を入れる", self.w.tools, self.w.put_bar_in)):
            with self.subTest(widget=widget.objectName()):
                group = put(widget)
                menu = QMenu(self.w)
                self.w.build_group_menu(menu)
                pane = next(a.menu() for a in menu.actions() if a.text() == title)
                child = next(a.menu() for a in pane.actions() if a.text() == widget.windowTitle())
                back = next(a for a in child.actions() if a.text() == "元の窓に戻す")
                with mock.patch.object(sys, "excepthook") as exceptions:
                    back.trigger()
                self.assertIs(widget.parent(), self.w, f"メニューから戻せません: {exceptions.call_args}")
                self.assertNotIn(group, self.w.groups)
                exceptions.assert_not_called()


if __name__ == "__main__":
    unittest.main()
