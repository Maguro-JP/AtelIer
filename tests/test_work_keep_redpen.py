"""作業の復元で、指示文が足りなくても赤ペンの印を残す。"""
import json
import tempfile
import unittest
from pathlib import Path

from atelier.files import work_keep
from atelier.paint.canvas import Canvas
from tests.test_editing import app


class WorkKeepRedPenTest(unittest.TestCase):
    def test_legacy_notes_do_not_cut_off_marks_on_disk(self):
        app()
        canvas = Canvas()
        canvas.new_canvas(64, 64)
        self.addCleanup(canvas.close)
        with tempfile.TemporaryDirectory() as tmp:
            key = str(Path(tmp) / "picture.png")
            original = work_keep.capture(canvas)
            marks = [[[1, 2], [3, 4]], [[10, 20], [30, 40]], [[5, 6], [7, 8]]]
            hidden = [False, True, False]
            original["info"].update(marks=marks, notes=["最初", "", ""], hidden=hidden)
            work_keep.write(original, key)
            info_file = work_keep.places(key)[0][1]
            baseline = json.loads(info_file.read_text(encoding="utf-8"))
            for notes in (None, ["最初"], ["最初", "", "", "余分"]):
                with self.subTest(notes=notes):
                    saved = dict(baseline)
                    if notes is None:
                        saved.pop("notes")
                    else:
                        saved["notes"] = notes
                    info_file.write_text(json.dumps(saved), encoding="utf-8")
                    work_keep.apply(canvas, work_keep.read(key))
                    restored = work_keep.capture(canvas)["info"]
                    self.assertEqual(restored["marks"], marks)
                    self.assertEqual(restored["hidden"], hidden)
                    self.assertEqual(restored["notes"], ["最初" if notes else "", "", ""])
                    self.assertEqual(len(restored["shapes"]), len(marks))
