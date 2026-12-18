"""描き方の表示と実行が同じ 1 つのモードを指すかを、全部の経路で確かめる（#431、#400）。
Pro → phases、Plus → plus、AI → auto。保存した値が知らない値でも、メニュー・設定の窓・保存する値・描き手が
同じモードになる。前はメニューが先頭の Pro を出し、描き手は AI モード（auto）で描いた"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QSettings  # noqa: E402

from atelier.app.settings import (AI_MODE, PLUS, PRECISE, SELECT, _OLD_WAY, Settings, SettingsDialog,  # noqa: E402
                                  normalize_draw_way, studio_way)
from tests.test_editing import app  # noqa: E402

# 保存した値 → (モード, メニューの見出し, 描き手の way)。表示と実行の組をここ 1 か所に書く
UNKNOWN = ("", "知らない値", "Pro モード", "Plus モード", "AI モード", "phases", "plus", "auto")
EXPECT = {PRECISE: (PRECISE, "Pro モード", "phases"), PLUS: (PLUS, "Plus モード", "plus"),
          AI_MODE: (AI_MODE, "AI モード", "auto"), SELECT: (SELECT, "Select モード", "auto")}
EXPECT.update({old: EXPECT[new][:2] + ({"1つの模型で描く": "one", "構図と仕上げを分けて描く": "two"}.get(old, EXPECT[new][2]),)
               for old, new in _OLD_WAY.items()})
EXPECT.update({raw: EXPECT[PRECISE] for raw in UNKNOWN})   # 知らない値は Pro として表示し、Pro として描く


class NormalizeTest(unittest.TestCase):
    def test_every_value_maps_to_one_mode(self):
        for raw, (mode, _label, way) in EXPECT.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize_draw_way(raw), mode)
                self.assertEqual(studio_way(raw, "おまかせ") if raw not in _OLD_WAY else studio_way(raw, raw), way)
        self.assertEqual(normalize_draw_way(None), PRECISE)

    def test_saved_value_is_rewritten(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for i, (raw, (mode, _label, way)) in enumerate(EXPECT.items()):
            with self.subTest(raw=raw):
                store = QSettings(str(Path(d.name) / f"{i}.ini"), QSettings.IniFormat)
                store.setValue("draw_way", raw)
                st = Settings(store)
                self.assertEqual(st.get("draw_way"), mode)
                self.assertEqual(store.value("draw_way"), mode)   # 保存する値も同じモードに直る
                self.assertEqual(studio_way(st.get("draw_way"), st.get("ai_way")), way)   # 前の版の AI の中の描き方も残る
        st = Settings(QSettings(str(Path(d.name) / "set.ini"), QSettings.IniFormat))
        st.set("draw_way", "知らない値")
        self.assertEqual(st.store.value("draw_way"), PRECISE)


class WindowPathsTest(unittest.TestCase):
    """メニュー（描くボタンの上の描き方）、設定の窓、描き手の way が同じモードを指す"""

    @classmethod
    def setUpClass(cls):
        cls.qapp = app()
        cls.store = QSettings("AtelIer", "atelier-settings")
        cls.saved = cls.store.value("draw_way", None)

    @classmethod
    def tearDownClass(cls):
        if cls.saved is None:
            cls.store.remove("draw_way")
        else:
            cls.store.setValue("draw_way", cls.saved)

    def test_menu_dialog_and_studio_agree(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        cases = [PRECISE, PLUS, AI_MODE, "知らない値", "Plus モード"]
        with TemporaryDirectory() as d:
            for raw in cases:
                mode, label, way = EXPECT[raw]
                with self.subTest(raw=raw):
                    self.store.setValue("draw_way", raw)
                    self.store.sync()
                    w = Window(Studio(FakeWords(), FakePainter(), Path(d)))
                    try:
                        self.assertEqual(w.way_pick.currentData(), mode)
                        self.assertEqual(w.way_pick.currentText(), label)
                        self.assertEqual(self.store.value("draw_way"), mode)
                        self.assertEqual(studio_way(w.settings.get("draw_way"), "おまかせ"), way)   # 起動で描き手を作る経路
                        w._pick_way()   # メニューで選んだ経路
                        self.assertEqual(w.studio.way, way)
                        dialog = SettingsDialog(w.settings, w)
                        combo = dialog.inputs["draw_way"][1]
                        self.assertEqual(dialog.value("draw_way"), mode)
                        self.assertTrue(combo.currentText().startswith(label), combo.currentText())
                        dialog.deleteLater()
                    finally:
                        w.closing_checked = True
                        w.close()


if __name__ == "__main__":
    unittest.main()
