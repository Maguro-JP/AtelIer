"""配置の書き出しが途中で失敗しても、前のファイルを壊さないことを確かめる（B-392、Issue #567）"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atelier.ui import layouts as L


class LayoutExportAtomic(unittest.TestCase):
    def test_failed_write_keeps_old_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "layout.cdlayout.json"
            old = json.dumps({"name": "old", "docks": []})
            path.write_text(old, encoding="utf-8")

            def truncating_write(self, *a, **k):
                # 本物の write_text と同じく、先に切り詰めてから失敗させる
                open(self, "w").close()
                raise OSError(28, "No space left on device")
            with mock.patch.object(L, "snapshot", return_value={"docks": ["x"] * 50}), \
                    mock.patch("os.fsync", side_effect=OSError(28, "No space left on device")), \
                    mock.patch("pathlib.Path.write_text", truncating_write):
                with self.assertRaises(OSError):
                    L.export(None, str(path))
            self.assertEqual(path.read_text(encoding="utf-8"), old)
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), [path.name])

    def test_export_writes_json(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.json"
            with mock.patch.object(L, "snapshot", return_value={"docks": []}):
                L.export(None, str(path))
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["name"], "a")


if __name__ == "__main__":
    unittest.main()
