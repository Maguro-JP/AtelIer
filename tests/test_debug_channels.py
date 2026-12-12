"""Dev と Labs は、通常機能から切り離した独立した設定として扱う。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialogButtonBox

from atelier.app import debug_log
from atelier.app.settings import Settings, SettingsDialog
from tests.test_editing import app


class DebugChannelsTest(unittest.TestCase):
    def setUp(self):
        self.app = app()
        self.folder = self.enterContext(TemporaryDirectory())
        self.ini = str(Path(self.folder) / "settings.ini")
        self.enterContext(mock.patch.object(debug_log, "folder", return_value=Path(self.folder) / "logs"))
        self.addCleanup(debug_log.configure, False)

    def settings(self):
        return Settings(QSettings(self.ini, QSettings.IniFormat))

    def dialog(self, settings):
        dialog = SettingsDialog(settings, tab="デバッグ")
        dialog.show()
        self.app.processEvents()
        self.addCleanup(dialog.close)
        return dialog

    def click(self, widget):
        if hasattr(widget, "isChecked"):
            # QFormLayout stretches an unlabeled checkbox; hit its indicator, not the empty middle.
            from PySide6.QtCore import QPoint
            QTest.mouseClick(widget, Qt.LeftButton, pos=QPoint(6, widget.height() // 2))
        else:
            QTest.mouseClick(widget, Qt.LeftButton)
        self.app.processEvents()

    def save(self, dialog, settings):
        self.click(dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok))
        settings.store.sync()

    def test_defaults_are_off_even_after_debug_is_enabled(self):
        settings = self.settings()
        dialog = self.dialog(settings)
        self.assertEqual(dialog.tabs.tabText(dialog.tabs.currentIndex()), "デバッグ")
        dev, labs = [dialog.inputs[k][1] for k in ("debug_dev", "debug_labs")]
        self.assertFalse(dev.isEnabled())
        self.assertFalse(labs.isEnabled())
        self.click(dialog.inputs["debug"][1])
        self.assertTrue(dev.isEnabled())
        self.assertTrue(labs.isEnabled())
        self.assertFalse(dev.isChecked())
        self.assertFalse(labs.isChecked())
        self.save(dialog, settings)
        reopened = self.settings()
        self.assertEqual(reopened.get("debug"), 1)
        self.assertFalse(reopened.experimental_enabled("dev"))
        self.assertFalse(reopened.experimental_enabled("labs"))

    def test_saved_choices_are_independent_and_debug_off_vetoes_both(self):
        settings = self.settings()
        settings.set("draw_way", "Pro モード（工程に分けて描く）")
        original = settings.get("draw_way")
        dlg = self.dialog(settings)
        self.click(dlg.inputs["debug"][1])
        self.click(dlg.inputs["debug_labs"][1])
        self.save(dlg, settings)
        reopened = self.settings()
        self.assertFalse(reopened.experimental_enabled("dev"))
        self.assertTrue(reopened.experimental_enabled("labs"))
        dlg = self.dialog(reopened)
        self.click(dlg.inputs["debug_dev"][1])
        self.click(dlg.inputs["debug"][1])
        self.assertTrue(dlg.inputs["debug_dev"][1].isChecked())
        self.assertFalse(dlg.inputs["debug_dev"][1].isEnabled())
        self.save(dlg, reopened)
        saved = self.settings()
        self.assertEqual((saved.get("debug_dev"), saved.get("debug_labs")), (1, 1))
        self.assertEqual(saved.get("draw_way"), original)
        self.assertFalse(saved.experimental_enabled("dev"))
        self.assertFalse(saved.experimental_enabled("labs"))
        self.assertFalse(saved.experimental_enabled("unknown"))
        saved.set("debug", 1)
        self.assertTrue(saved.experimental_enabled("dev"))
        self.assertTrue(saved.experimental_enabled("labs"))
        dlg = self.dialog(saved)
        self.click(dlg.inputs["debug_labs"][1])
        self.click(dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.Cancel))
        self.assertTrue(self.settings().experimental_enabled("labs"))


if __name__ == "__main__":
    unittest.main()
