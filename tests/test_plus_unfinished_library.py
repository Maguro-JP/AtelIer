"""Plus で崩れの確認された絵は、完成の絵と同じ保存先・同じ一覧に「未完成」の印付きで並び、好みと学習には入らない。"""
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import Qt

from atelier.ai.plus_pipeline import Defect, Inspection
from atelier.app.window.image_convert import qimage_to_pil
from atelier.files.library import Library
from tests import test_plus_window
from tests.test_proposals import Flow


def _row(panel, path):
    return next(i for i in range(panel.works.count()) if panel.works.item(i).data(Qt.UserRole + 1) == str(path))


class Unfinished(Flow):
    def test_draw_lists_unfinished_with_a_mark_opens_and_survives_library_reload(self):
        test_plus_window.PlusWindowTest._start_plus_colored_fixture(self)
        w = self.w
        profile = w.library.profile()
        with patch("atelier.ai.plus_pipeline.inspect",
                   return_value=Inspection(defects=(Defect("face", "輪郭の崩れ"),))):
            self.draw("still life")
        path, = w.batch
        rgb = Image.open(path).convert("RGB").tobytes()
        tabs = [w.library_panel.tabs.tabText(i) for i in range(w.library_panel.tabs.count())]
        self.assertNotIn("未完成", tabs)   # 別の一覧に分けない
        self.assertEqual(Path(path).parent.parent, Path(w.studio.out))   # 完成の絵と同じ日付のフォルダー
        self.assertIn(path, [row["path"] for row in w.library.listing()])
        self.assertNotIn(path, [row["path"] for row in w.library.works()])   # 好み・学習の候補には入れない
        self.assertEqual(w.library.profile(), profile)
        panel = w.library_panel
        self.assertTrue(panel.works.item(_row(panel, path)).text().startswith("未完成"))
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
        self.assertIs(panel.tabs.currentWidget(), panel.works)
        self.assertEqual(panel.works.currentItem().data(Qt.UserRole + 1), path)
        w.new_blank(*w.canvas.size_px())
        panel.place_item(panel.works.currentItem())   # キャンバスに置く（ダブルクリックは見る窓）
        from PySide6.QtWidgets import QApplication
        from tests.test_draw import wait_bg
        wait_bg(QApplication.instance(), w)
        self.assertEqual(qimage_to_pil(w.canvas.flatten()).convert("RGB").tobytes(), rgb)
        self.assertEqual(w.library.profile(), profile)

    def test_batch_marks_defective_and_retry_is_idempotent(self):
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
        self.assertEqual(Path(paths[0]).parent, Path(paths[1]).parent)
        w._batch_done(dict(done=paths, total=2, failed=[], stopped=False))
        lib = w.library
        self.assertIn(paths[1], [row["path"] for row in lib.works()])
        self.assertNotIn(paths[0], [row["path"] for row in lib.works()])
        self.assertEqual([row["path"] for row in lib.unfinished()], [paths[0]])
        count = len(lib.items)
        duplicate = lib.add_work(paths[0])
        w.library_panel.add(duplicate)
        self.assertEqual(len(lib.items), count)   # 2 度足しても同じ行
        self.assertEqual(sum(1 for i in range(w.library_panel.works.count())
                             if w.library_panel.works.item(i).data(Qt.UserRole + 1) == paths[0]), 1)
        self.assertEqual(embedded(paths[0])["plus_review"]["defects"], ["線が切れている"])

    def test_damaged_legacy_index_is_left_alone_and_does_not_block(self):
        w = self.w
        source = Image.new("RGB", (96, 128), "ivory")
        path = w.studio._save(source, 1, dict(drawing_route="plus", passed=False,
                            interim=False, plus_review={"defects": ["不具合"]}))
        original = path.read_bytes()
        (w.library.root).mkdir(exist_ok=True, parents=True)
        w.library.unfinished_index.write_bytes(b"existing damaged index")
        self.assertTrue(w.library.add_work(str(path))["unfinished"])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(w.library.unfinished_index.read_bytes(), b"existing damaged index")
        self.assertEqual(Library(w.library.root).sync(w.studio.out)["added"], 0)

    def test_two_processes_register_ten_and_files_win(self):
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
        folder = self.d / "two"
        folder.mkdir()
        paths = [str(folder / f"unfinished-{i}.png") for i in range(10)]
        for path in paths:
            w.studio._save(Image.new("RGB", (32, 32), "ivory"), 0, dict(drawing_route="plus", passed=False,
                           interim=False, plus_review={"defects": ["fault"]}), where=folder)
        paths = sorted(str(p) for p in folder.glob("*.png"))
        root = str(w.library.root)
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
        # 2 つの処理が同じ索引を書き合っても、保存先のファイルを正として合わせれば 1 枚も欠けない
        lib = Library(w.library.root)
        lib.sync(folder)
        self.assertEqual({r["path"] for r in lib.unfinished()}, set(paths))
        self.assertEqual(len(list(folder.glob("*.png"))), 10)

    def test_corrupt_png_on_open_is_not_displayed_or_counted_as_opened(self):
        from tests.test_draw import wait_bg
        from PySide6.QtWidgets import QApplication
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
        before = qimage_to_pil(w.canvas.flatten()).tobytes()
        works = w.library_panel.works
        w.library_panel.place_item(works.currentItem())
        wait_bg(QApplication.instance(), w)
        self.assertEqual(notices[-1], "開けませんでした")
        self.assertEqual(qimage_to_pil(w.canvas.flatten()).tobytes(), before)
        self.assertEqual(p.read_bytes(), b"damaged PNG")
