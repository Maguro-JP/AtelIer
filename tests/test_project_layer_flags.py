"""通常の保存（project_file.save / snapshot）でも、レイヤーのロックと赤ペンの直しの印を残す（#525）。
付帯の作業ファイル（snapshot_of）だけが残していて、通常の保存で開き直すとロックが外れていた。
印の無い前の版の作業ファイルは、外したまま読む。"""
import json
import os
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from atelier.files import project_file  # noqa: E402


class ProjectLayerFlagsTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from atelier.paint.canvas import Canvas
        self.canvas = Canvas()
        self.canvas.new_canvas(32, 24)
        self.canvas.add_layer()
        self.canvas.add_layer()
        self.canvas.layers[0].locked = True
        self.canvas.layers[1].redpen = True
        self.want = [(l.locked, l.redpen) for l in self.canvas.layers]
        self.assertIn((True, False), self.want)
        self.assertIn((False, True), self.want)

    def test_save_and_load_keep_lock_and_redpen(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "a.atelier"
            project_file.save(self.canvas, path)
            self.canvas.new_canvas(8, 8)
            project_file.load(self.canvas, path)
        self.assertEqual([(l.locked, l.redpen) for l in self.canvas.layers], self.want)

    def test_old_file_without_flags_reads_unlocked(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "old.atelier"
            snap = project_file.snapshot(self.canvas)
            for row in snap["manifest"]["layers"]:
                row.pop("locked", None)
                row.pop("redpen", None)
            project_file.write(snap, path)
            with zipfile.ZipFile(path) as z:
                rows = json.loads(z.read("manifest.json"))["layers"]
            self.assertTrue(all("locked" not in r and "redpen" not in r for r in rows))
            project_file.load(self.canvas, path)
        self.assertEqual([(l.locked, l.redpen) for l in self.canvas.layers], [(False, False)] * len(self.want))


if __name__ == "__main__":
    unittest.main()
