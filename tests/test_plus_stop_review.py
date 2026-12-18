"""Regression for a stopped Plus review that still owns the worker."""
import unittest
import time
import threading
import types
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from PySide6.QtWidgets import QApplication

from atelier.ai import engine, plus_pipeline as pp
from atelier.app.main_window import Window
from atelier.files import storage


class PlusStopReviewTest(unittest.TestCase):
    def test_next_job_waits_until_stopped_review_worker_exits(self):
        app = QApplication.instance() or QApplication([])
        started, published = [], []
        held, release = threading.Event(), threading.Event()
        with TemporaryDirectory() as directory:
            root = Path(directory)

            def draw(studio, text, seed, **_):
                started.append(text)

                def review(image, prompt):
                    if text == "first":
                        held.set()
                        if not release.wait(15):
                            raise AssertionError("test did not release review")
                    return pp.Inspection(unknown=("test",))

                def stop():
                    if engine.STOP.is_set() or studio.painter.stop is True:
                        raise engine.Stopped("stopped")

                painter = types.SimpleNamespace(paint=lambda *a, **k: Image.new("RGB", (32, 32), "red"))
                pp.run(painter, text, seed, (32, 32), root, be_inspected=review,
                       trace=lambda *a: iter(()), stop=stop,
                       on_stage=lambda image, row: published.append((text, row["phase"])))
                result = root / "result.png"
                Image.new("RGB", (32, 32), "red").save(result)
                return text, str(result)

            def tick(predicate, timeout=5):
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    app.processEvents()
                    if predicate():
                        return True
                    time.sleep(.01)
                return False

            with patch.object(engine.Studio, "draw_anyway", draw), \
                 patch.object(storage, "default_dir", lambda: root), \
                 patch.object(storage, "pictures_dir", lambda: root):
                window = Window()
                window.studio.way = "plus"
                window.check_ai = lambda: {"image": True}
                window._remember_prompt = lambda _: None
                window.feature_tour = lambda *a: None
                window.before_heavy = lambda *a: None
                window.library.save = lambda: None
                try:
                    window._draw_now("first")
                    self.assertTrue(tick(lambda: held.is_set() and
                                         sum(text == "first" for text, _ in published) >= 6))
                    window.stop_button.click()
                    self.assertFalse(window.button.isEnabled())
                    window._draw_now("second")
                    self.assertIsNone(window.thread)
                    release.set()
                    self.assertTrue(tick(lambda: not window._zombies))
                    self.assertTrue(window.button.isEnabled())
                    window._draw_now("second")
                    self.assertTrue(tick(lambda: ("second", "仕上がりの確認") in published))
                    self.assertTrue(tick(lambda: window.thread is None))
                    self.assertEqual(started, ["first", "second"])
                    self.assertNotIn(("first", "仕上がりの確認"), published)
                finally:
                    release.set()
                    if window.thread is not None:
                        window.stop()
                    tick(lambda: window.thread is None and not getattr(window, "_zombies", []))
                    window.deleteLater()
