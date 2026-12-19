import unittest
from types import SimpleNamespace
from unittest.mock import patch

from atelier.app.window.history import HistoryMixin


class FakeWindow:
    library_follow_canvas = HistoryMixin.library_follow_canvas
    sync_library_picture = HistoryMixin.sync_library_picture

    def __init__(self, path):
        self._placed = path
        self.canvas = SimpleNamespace(buffer=None)
        self.running = True
        self._pro_tool_queue = SimpleNamespace(active=lambda: self.running)
        self.writes = []
        self.layers = []

    def isVisible(self):
        return True

    def _write_canvas_picture(self, path):
        self.writes.append(path)
        return True

    def library_keep_layers(self, path):
        self.layers.append(path)


class LibraryFollowBatchTest(unittest.TestCase):
    @patch("atelier.app.window.history.QTimer")
    def test_history_only_result_cannot_cancel_current_canvas_save(self, timer):
        for first, second in (("red.png", "blue.png"), ("blue.png", "red.png")):
            with self.subTest(first=first):
                window = FakeWindow(first)
                window.library_follow_canvas(first)
                window.library_follow_canvas(second)
                window.running = False
                window.sync_library_picture()
                self.assertEqual(window.writes, [first])
                self.assertEqual(window.layers, [first])

    @patch("atelier.app.window.history.QTimer")
    def test_does_not_write_a_different_canvas_into_pending_work(self, timer):
        window = FakeWindow("red.png")
        window.library_follow_canvas("red.png")
        window._placed = "blue.png"
        window.running = False
        window.sync_library_picture()
        self.assertEqual(window.writes, [])

    @patch("atelier.app.window.history.QTimer")
    def test_reused_plus_layers_do_not_write_into_first_sheet(self, timer):
        window = FakeWindow("red.png")
        window.work_key = "red.png"
        window.library_follow_canvas("red.png")
        # The Plus next-sheet boundary clears the work key before _placed changes.
        window.job = SimpleNamespace(plus_first_preview=("red.png", 3))
        window.work_key = None
        window.running = False
        window.sync_library_picture()
        self.assertEqual(window.writes, [])
        self.assertEqual(window.layers, [])
