"""自分のテーマと自分の配置は、名前に「/」「\\」「%」が入っても、保存・起動し直し・選択・削除ができる（#522）。

QSettings はキーの「/」「\\」を階層の区切りとして読むので、名前をそのままキーにつなぐと、
保存できたように見えて、起動し直したあとの一覧（childKeys）から消えた。
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QSettings  # noqa: E402

from atelier.ui import layouts, themes  # noqa: E402

NAMES = ["仕事/夜", "a\\b", "50%", "普通の名前"]


class SavedNameKeys(unittest.TestCase):
    def setUp(self):
        base = "/dev/shm" if os.path.isdir("/dev/shm") else None
        self.dir = tempfile.TemporaryDirectory(dir=base)
        self.path = os.path.join(self.dir.name, "s.ini")

    def tearDown(self):
        themes.CUSTOM.clear()
        self.dir.cleanup()

    def store(self):
        return QSettings(self.path, QSettings.Format.IniFormat)

    def test_theme_survives_restart_and_remove(self):
        s = self.store()
        for n in NAMES:
            themes.save_custom(s, n, dict(themes.THEMES[themes.DEFAULT]))
        s.sync()
        del s
        s = self.store()   # 起動し直し
        themes.load_custom(s)
        self.assertEqual(sorted(themes.CUSTOM), sorted(NAMES))
        themes.remove_custom(s, "仕事/夜")
        s.sync()
        themes.load_custom(self.store())
        self.assertEqual(sorted(themes.CUSTOM), sorted(set(NAMES) - {"仕事/夜"}))

    def test_layout_listed_loaded_removed(self):
        s = self.store()
        with mock.patch.object(layouts, "snapshot", return_value={"x": 1}):
            for n in NAMES:
                layouts.save(None, s, n)
        s.sync()
        del s
        s = self.store()   # 起動し直し
        self.assertEqual(layouts.saved_names(s), sorted(NAMES))
        got = []
        with mock.patch.object(layouts, "restore", side_effect=lambda w, d: got.append(d) or True):
            for n in NAMES:
                self.assertTrue(layouts.load(None, s, n))
        self.assertEqual(got, [{"x": 1}] * len(NAMES))
        layouts.remove(s, "仕事/夜")
        self.assertEqual(layouts.saved_names(s), sorted(set(NAMES) - {"仕事/夜"}))

    def test_old_plain_names_still_read(self):
        # 前の版で保存した名前（区切りの無い名前）は、そのまま読める
        s = self.store()
        s.setValue("layouts/前の配置", "{}")
        s.setValue("themes/前のテーマ", '{"bg": "#000000"}')
        self.assertIn("前の配置", layouts.saved_names(s))
        themes.load_custom(s)
        self.assertIn("前のテーマ", themes.CUSTOM)


if __name__ == "__main__":
    unittest.main()
