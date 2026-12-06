"""AtelIer の起動は Designer 家族（ロゴ・エンブレム・スタンプ・3D・服飾・バーチャル）のメニューを足さないこと。

AtelIer は道具の本体で、服飾などほかのアプリの中身を知らない形にする（docs/knowledge/decisions.md の 2026-11-21）。
ほかのアプリは拡張の置き場（ProgramData\\AtelIer\\extensions）とインストーラーでつなぐので、メニューを足すのは
置き場に入った拡張だけにする。本体が同じ物を持って起動のたびに足すと、置き場の FashionDesigner の拡張と
服のメニューが 2 つ並び、初めの画面も簡素でなくなる。
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier import extensions  # noqa: E402
from tests.test_editing import app  # noqa: E402

DESIGNER_MENUS = ("ロゴデザイン", "エンブレムデザイン", "スタンプデザイン",
                  "3Dデザイン", "ファッションデザイン", "バーチャルデザイン")
CLOTHING_MENUS = ("服飾", "ファッションデザイン")
DROPIN_MODULE = "dropin_fashion_sample"

# FashionDesigner のインストーラーが置き場に置く拡張と同じ形の見本（name と、服飾のメニューを 1 つ足す attach）
DROPIN_SOURCE = '''
from PySide6.QtWidgets import QMenu


class Fashion:
    name = "fashion"

    def attach(self, window):
        window.menuBar().addMenu(QMenu("服飾", window))


EXTENSION = Fashion()
'''


class StartMenusTest(unittest.TestCase):
    def setUp(self):
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        from atelier.files import paths
        self.patches = [mock.patch.object(paths, "data_home", lambda: self.d / "data"),
                        mock.patch.object(paths, "LLM_HOME", self.d / "LLM"),
                        mock.patch.object(paths, "HOME", self.d / "home")]
        for p in self.patches:
            p.start()
        self.windows = []
        self.path_before = list(sys.path)
        self.clear()

    def tearDown(self):
        for w in self.windows:
            w.dirty = False
            w.closing_checked = True
            w.close()
        self.qapp.processEvents()
        self.clear()
        os.environ.pop(extensions.NO_BUNDLED_ENV, None)
        sys.path[:] = self.path_before
        sys.modules.pop(DROPIN_MODULE, None)
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    @staticmethod
    def clear():
        for e in extensions.registered():
            extensions.unregister(e)

    def window(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        w = Window(Studio(FakeWords(), FakePainter(), self.d / "out"))
        w.show()
        self.qapp.processEvents()
        self.windows.append(w)
        return w

    @staticmethod
    def menus(w):
        return [a.text() for a in w.menuBar().actions() if a.menu() is not None]

    def test_start_adds_no_designer_menus(self):
        """起動の道（同梱を読む）で開いた窓のメニューは、本体だけの窓と同じで、Designer 家族のメニューは無い"""
        os.environ[extensions.NO_BUNDLED_ENV] = "1"
        core_only = self.menus(self.window())
        os.environ.pop(extensions.NO_BUNDLED_ENV)
        extensions.load_bundled(again=True)
        started = self.menus(self.window())
        self.assertEqual([m for m in started if m in DESIGNER_MENUS], [])
        self.assertEqual(started, core_only)

    def test_fashion_from_the_dropin_folder_is_the_only_clothing_menu(self):
        """服のメニューは、置き場に入った FashionDesigner の拡張が足す 1 つだけ"""
        folder = self.d / "extensions" / "FashionDesigner"
        folder.mkdir(parents=True)
        (folder / f"{DROPIN_MODULE}.py").write_text(DROPIN_SOURCE, encoding="utf-8")
        (folder / extensions.MANIFEST).write_text(json.dumps({"module": DROPIN_MODULE}), encoding="utf-8")
        extensions.load_bundled(again=True)
        self.assertEqual(extensions.load_dropins(self.d / "extensions"), ["fashion"])
        menus = self.menus(self.window())
        self.assertEqual([m for m in menus if m in CLOTHING_MENUS], ["服飾"])


if __name__ == "__main__":
    unittest.main()
