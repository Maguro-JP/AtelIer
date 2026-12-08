"""Opening a named project must not bypass unclean-exit tracking."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


class StartupRecoveryTest(unittest.TestCase):
    def test_open_project_marks_process_before_opening(self):
        from PySide6.QtCore import QSettings
        from atelier import extensions
        from atelier.ai import logo_maker
        from atelier.app import crash_log, migrate_dialog
        from atelier.app import main_window
        from atelier.app.window import process_check
        from atelier.ui import window_fit

        class InterruptedOpen(Exception):
            pass

        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "layout.ini")
            store = QSettings(path, QSettings.IniFormat)
            window = Mock(layout_store=store)
            window.open_path.side_effect = InterruptedOpen
            with (patch.object(sys, "argv", ["atelier", "--open", "drawing.atelier"]),
                  patch.object(main_window, "QApplication"),
                  patch.object(main_window, "dark"),
                  patch.object(main_window, "Window", return_value=window),
                  patch.object(crash_log, "install"),
                  patch.object(window_fit, "install"),
                  patch.object(logo_maker, "icon_png", return_value=None),
                  patch.object(extensions, "load_bundled"),
                  patch.object(extensions, "load_dropins"),
                  patch.object(extensions, "load_entry_points"),
                  patch.object(migrate_dialog, "offer_on_start")):
                with self.assertRaises(InterruptedOpen):
                    main_window.main()
            window.open_path.assert_called_once_with("drawing.atelier")
            window.offer_restore.assert_not_called()
            saved = QSettings(path, QSettings.IniFormat)
            pid = os.getpid()
            self.assertEqual(saved.value("running", type=int), pid)
            with (patch.object(process_check.os, "getpid", return_value=pid + 1),
                  patch.object(process_check, "pid_alive", return_value=False)):
                self.assertTrue(process_check.crashed_before(saved))
