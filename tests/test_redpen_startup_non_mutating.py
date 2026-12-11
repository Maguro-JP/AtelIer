"""Never classify user data as disposable from a legacy metadata label."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

from PIL import Image, PngImagePlugin

from atelier.ai.engine import Studio
from atelier.ai.finishers import KEY
from atelier.app.main_window import Window
from atelier.files.library import Library
from tests.test_draw import FakePainter, FakeWords, wait_bg
from tests.test_editing import app


class RedpenStartupNonMutating(unittest.TestCase):
    def test_restart_preserves_opaque_and_transparent_marker_files_and_index(self):
        qapp = app()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            saved = root / "2026-10-01"
            saved.mkdir()
            opaque = saved / "20261001-120000-7.png"
            transparent = saved / "20261001-120000-8.png"
            notes = opaque.with_suffix(".notes.txt")
            metadata = opaque.with_suffix(".json")
            info = PngImagePlugin.PngInfo()
            info.add_itxt(KEY, json.dumps({"mode": "直す"}, ensure_ascii=False))
            Image.new("RGB", (10, 11), (220, 34, 9)).save(opaque, pnginfo=info)
            Image.new("RGBA", (10, 11), (220, 34, 9, 0)).save(transparent, pnginfo=info)
            notes.write_text("unrelated note")
            metadata.write_bytes(b'{"unrelated":true}')
            past = time.time() - 240
            for p in (opaque, transparent):
                os.utime(p, (past, past))
            lib = Library(root / ".library")
            lib.items = [dict(id="registered", kind="work", path=str(opaque), rating=0, tags=[])]
            lib.save()
            files = {p: p.read_bytes() for p in (opaque, transparent, notes, metadata, lib.index)}
            for _ in range(2):
                w = Window(Studio(FakeWords(), FakePainter(), root))
                w.closing_checked = True
                try:
                    w.show()
                    wait_bg(qapp, w)
                    self.assertTrue(all(p.is_file() for p in files), "startup lost image or associated file")
                    self.assertEqual({p: p.read_bytes() for p in files}, files)
                    self.assertEqual([entry["id"] for entry in w.library.items], ["registered"])
                    self.assertEqual(w.library_panel.works.count(), 1)
                    self.assertEqual(w.trash.entries(), [])
                finally:
                    w.close()
                    qapp.processEvents()
