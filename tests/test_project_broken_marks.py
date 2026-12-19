"""赤ペンの印を読めない作業ファイルは、開くのを止めて知らせ、今のキャンバスと保存先を変えない。

前はレイヤーの PNG だけを裏の糸で確かめ、赤ペンの座標は画面の糸の apply で、キャンバスを置き換えたあとに変換していた。
座標が壊れていると、キャンバスだけが新しい絵になって例外で止まり、保存先は前の作業ファイルのまま残ったので、
続けて保存すると新しい（壊れた方の）絵で前の作業ファイルを上書きした。
"""
import json
import os
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from atelier.files import project_file  # noqa: E402


def _canvas(w, h, color):
    from atelier.paint.canvas import Canvas
    c = Canvas()
    c.new_canvas(w, h)
    c.draw_stroke([(5, 5), (w - 5, h - 5)], color=color, size=5)
    return c


def _break_marks(path: Path, marks):
    """manifest の赤ペンの座標だけを壊す（レイヤーの PNG は読めるまま）"""
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    manifest = json.loads(files["manifest.json"])
    manifest["marks"] = marks
    files["manifest.json"] = json.dumps(manifest).encode()
    with zipfile.ZipFile(path, "w") as z:
        for n, data in files.items():
            z.writestr(n, data)


class BrokenMarksTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])

    def test_read_refuses_broken_marks(self):
        with TemporaryDirectory() as d:
            for marks in ([[[1]]], [[None]], [["a", "b"]], 5, [[[1, 2]], 3]):
                path = Path(d) / ("bad" + project_file.SUFFIX)
                project_file.save(_canvas(32, 24, "#2040e0"), path)
                _break_marks(path, marks)
                with self.assertRaises(ValueError, msg=repr(marks)):
                    project_file.read(path)

    def test_apply_leaves_canvas_when_marks_broken(self):
        """read を通らない結果を渡されても、キャンバスを替える前に止める"""
        with TemporaryDirectory() as d:
            path = Path(d) / ("bad" + project_file.SUFFIX)
            project_file.save(_canvas(32, 24, "#2040e0"), path)
            manifest, layers = project_file.read(path)
            manifest["marks"] = [[[1]]]
            now = _canvas(64, 48, "#e02030")
            pic = now.flatten()
            with self.assertRaises(ValueError):
                project_file.apply(now, (manifest, layers))
            self.assertEqual(now.size_px(), (64, 48))
            self.assertEqual(now.flatten(), pic)

    def test_window_keeps_canvas_and_file_when_marks_broken(self):
        from PySide6.QtWidgets import QApplication
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords, wait_bg
        qapp = QApplication.instance()
        with TemporaryDirectory() as d:
            good = Path(d) / ("good" + project_file.SUFFIX)
            project_file.save(_canvas(64, 48, "#e02030"), good)
            bad = Path(d) / ("bad" + project_file.SUFFIX)
            project_file.save(_canvas(32, 24, "#2040e0"), bad)
            _break_marks(bad, [[[1]]])
            w = Window(Studio(FakeWords(), FakePainter(), Path(d)))
            try:
                w.open_path(str(good))
                wait_bg(qapp, w)
                self.assertEqual(w.project_path, str(good))
                pic = w.canvas.flatten()
                with mock.patch.object(w, "notify") as notify:
                    w.open_path(str(bad))
                    wait_bg(qapp, w)
                self.assertTrue(any(c.args and c.args[0] == "開けませんでした" for c in notify.call_args_list),
                                notify.call_args_list)
                self.assertEqual(w.canvas.size_px(), (64, 48))
                self.assertEqual(w.canvas.flatten(), pic)
                self.assertEqual(w.project_path, str(good))
                self.assertTrue(w.save_project(wait=True))
                self.assertEqual(project_file.read(good)[0]["size"], [64, 48])   # 壊れた方の絵で上書きしない
            finally:
                w.dirty = False
                w.closing_checked = True
                w.close()


if __name__ == "__main__":
    unittest.main()
