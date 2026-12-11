"""Known-defect Plus output remains recoverable without entering works or learning."""
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from atelier.ai.plus_pipeline import Defect, Inspection
from atelier.app.window.image_convert import qimage_to_pil
from atelier.files.library import Library
from tests import test_plus_window
from tests.test_proposals import Flow


class Unfinished(Flow):
    def test_draw_registers_unfinished_opens_and_survives_library_reload(self):
        test_plus_window.PlusWindowTest._start_plus_colored_fixture(self)
        w = self.w
        old = w.library.index.read_bytes() if w.library.index.exists() else None
        profile = w.library.profile()
        completed = w.library_panel.works.count()
        with patch("atelier.ai.plus_pipeline.inspect",
                   return_value=Inspection(defects=(Defect("face", "輪郭の崩れ"),))):
            self.draw("still life")
        path, = w.batch
        rgb = Image.open(path).convert("RGB").tobytes()
        self.assertIn("未完成", [w.library_panel.tabs.tabText(i) for i in range(w.library_panel.tabs.count())])
        self.assertEqual(w.library_panel.works.count(), completed)
        self.assertEqual(w.library.index.read_bytes() if w.library.index.exists() else None, old)
        self.assertEqual(w.library.profile(), profile)
        self.assertNotIn(path, [row["path"] for row in w.library.works()])
        self.assertNotIn(path, [row["path"] for row in w.library.docs()])
        row = next(w.history.item(i) for i in range(w.history.count()) if w.history.item(i).data(Qt.UserRole) == path)
        menu = w._history_menu(w.history.visualItemRect(row).center(), run=False)
        text = [action.text() for action in menu.actions()]
        self.assertNotIn("学習用に集める", text)
        self.assertNotIn("SNS に送る", text)
        self.assertNotIn("★ お気に入りにする", text)
        self.assertNotIn("判定", text)

        w.library = Library(w.library.root)
        w.library_panel.refresh()
        self.assertEqual([entry["path"] for entry in w.library.unfinished()], [path])
        w.library_panel.show_unfinished()
        selected = w.library_panel.unfinished_view
        selected.setCurrentRow(0)
        self.assertEqual(selected.currentItem().data(Qt.UserRole+1), path)
        w.new_blank(*w.canvas.size_px())
        QTest.mouseClick(w.library_panel.open_unfinished, Qt.LeftButton)
        self.assertEqual(qimage_to_pil(w.canvas.flatten()).convert("RGB").tobytes(), rgb)
        self.assertEqual(w.library.profile(), profile)

    def test_batch_separates_works_and_pending_and_retry_is_idempotent(self):
        from atelier.ai.finishers import embedded
        w = self.w
        image = Image.new("RGB", (96, 128), "ivory")
        paths = []
        for seed, defects in ((321, ["線が切れている"]), (322, [])):
            path = w.studio._save(image, seed, dict(
                drawing_route="plus", way="plus", passed=False, interim=False,
                plus_review={"defects": defects, "unknown": ["品質は未確認"]},
            ))
            paths.append(str(path))
        w._batch_done(dict(done=paths, total=2, failed=[], stopped=False))
        lib = w.library
        self.assertIn(paths[1], [row["path"] for row in lib.works()])
        self.assertNotIn(paths[0], [row["path"] for row in lib.works()])
        self.assertEqual([row["path"] for row in lib.unfinished()], [paths[0]])
        saved = lib.unfinished_index.read_bytes()
        duplicate = lib.add_work(paths[0])
        w.library_panel.add(duplicate)
        self.assertEqual(w.library_panel.unfinished_view.count(), 1)
        self.assertEqual(lib.unfinished_index.read_bytes(), saved)
        self.assertEqual(embedded(paths[0])["plus_review"]["defects"], ["線が切れている"])
        self.assertNotIn(paths[0], [r["path"] for r in lib.items])

    def test_damaged_new_index_does_not_overwrite_it_or_the_original_png(self):
        w = self.w
        source = Image.new("RGB", (96, 128), "ivory")
        path = w.studio._save(source, 1, dict(drawing_route="plus", passed=False,
                            interim=False, plus_review={"defects": ["不具合"]}))
        original = path.read_bytes()
        (w.library.root).mkdir(exist_ok=True, parents=True)
        w.library.unfinished_index.write_bytes(b"existing damaged index")
        before = w.library.index.read_bytes() if w.library.index.exists() else None
        self.assertFalse(w.library.add_work(str(path)))
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(w.library.unfinished_index.read_bytes(), b"existing damaged index")
        w.library_panel.show_unfinished()
        self.assertIn("一覧を読み込めません", w.library_panel.unfinished_status.text())

        self.assertEqual(w.library.index.read_bytes() if w.library.index.exists() else None, before)

    def test_two_processes_register_ten_without_lost_updates(self):
        import subprocess
        import sys
        script = """import sys
from atelier.files.library import Library
lib = Library(sys.argv[1])
sys.stdin.buffer.read(1)
for path in sys.argv[2:]:
    assert lib.add_work(path, meta=dict(drawing_route='plus', passed=False,
               interim=False, plus_review={'defects': ['fault']}))
"""
        w = self.w
        paths = [str(self.d / f"unfinished-{i}.png") for i in range(10)]
        for path in paths:
            Image.new("RGB", (32, 32), "ivory").save(path)
        root = str(w.library.root)
        before = w.library.index.read_bytes() if w.library.index.exists() else None
        group = [subprocess.Popen([sys.executable, "-c", script, root, *paths[offset::2]],
                                   stdin=subprocess.PIPE, stderr=subprocess.PIPE) for offset in range(2)]
        try:
            for process in group:
                process.stdin.write(b"x")
                process.stdin.flush()
            for process in group:
                _, err = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 0, err.decode(errors="replace"))
        finally:
            for process in group:
                if process.poll() is None:
                    process.kill()
                    process.wait()
        self.assertEqual({r["path"] for r in Library(w.library.root).unfinished()}, set(paths))
        self.assertEqual(w.library.index.read_bytes() if w.library.index.exists() else None, before)
        self.assertEqual(len(list(self.d.glob("unfinished-*.png"))), 10)

    def test_corrupt_png_on_open_is_not_displayed_or_counted_as_opened(self):
        w = self.w
        p = self.d / "unreadable.png"
        Image.new("RGB", (32, 32), "ivory").save(p)
        item = w.library.add_work(str(p), meta=dict(drawing_route="plus", passed=False,
                             interim=False, plus_review={"defects": ["fault"]}))
        w.library_panel.add(item)
        p.write_bytes(b"damaged PNG")
        notices = []
        w.notify = lambda title, *args, **kwargs: notices.append(title)
        w.library_panel.show_unfinished()
        w.library_panel.unfinished_view.setCurrentRow(0)
        before = qimage_to_pil(w.canvas.flatten()).tobytes()
        QTest.mouseClick(w.library_panel.open_unfinished, Qt.LeftButton)
        self.assertEqual(notices[-1], "開けませんでした")
        self.assertEqual(qimage_to_pil(w.canvas.flatten()).tobytes(), before)
        self.assertEqual(p.read_bytes(), b"damaged PNG")
