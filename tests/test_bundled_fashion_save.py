"""AtelIer 同梱の FashionDesigner のダイアログから OBJ / GLB を保存する。"""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QPushButton

from atelier.bundled.fashion_designer import extension


class FashionSaveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dialog = extension.MeshDialog()
        self.addCleanup(self.dialog.close)

    def button(self, fmt):
        return next(b for b in self.dialog.findChildren(QPushButton) if b.text() == f"{fmt}で保存…")

    def test_save_failure_shows_reason_for_both_formats(self):
        with TemporaryDirectory() as tmp:
            for fmt in ("OBJ", "GLB"):
                with self.subTest(fmt=fmt):
                    path = Path(tmp) / "missing-directory" / f"model.{fmt.lower()}"
                    with (patch.object(extension.QFileDialog, "getSaveFileName", return_value=(str(path), "")),
                          patch.object(extension.QMessageBox, "warning") as warn,
                          patch.object(sys, "excepthook") as exception):
                        self.button(fmt).click()
                    exception.assert_not_called()
                    warn.assert_called_once()
                    parent, title, reason = warn.call_args.args
                    self.assertIs(parent, self.dialog)
                    self.assertEqual(title, "保存できません")
                    self.assertIn("missing-directory", reason)
                    self.assertFalse(path.exists())

    def test_successful_save_preserves_output_format(self):
        with TemporaryDirectory() as tmp:
            for fmt, magic in (("OBJ", b"v "), ("GLB", b"glTF")):
                with self.subTest(fmt=fmt):
                    path = Path(tmp) / f"model.{fmt.lower()}"
                    with (patch.object(extension.QFileDialog, "getSaveFileName", return_value=(str(path), "")),
                          patch.object(extension.QMessageBox, "warning") as warn):
                        self.button(fmt).click()
                    warn.assert_not_called()
                    self.assertIn(magic, path.read_bytes()[:256])
