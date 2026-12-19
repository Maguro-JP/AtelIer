"""PSD の上書きが途中で失敗しても、前の PSD を壊さない（Issue #495）"""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtGui import QImage, QColor
from PySide6.QtWidgets import QApplication

from atelier.files import project_file


def _snap(color):
    img = QImage(8, 6, QImage.Format_ARGB32)
    img.fill(QColor(*color))
    layer = SimpleNamespace(name="下", visible=True, opacity=1.0, image=img)
    return {"size": (8, 6), "layers": [layer], "merged": img}


class PsdOverwriteFailure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_failed_overwrite_keeps_old_psd_and_leaves_no_part(self):
        with tempfile.TemporaryDirectory(dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as d:
            path = Path(d) / "old.psd"
            project_file.write_psd(_snap((200, 10, 10, 255)), path)
            before = path.read_bytes()
            real_fdopen = os.fdopen

            class Full:
                """ヘッダーを書いたあとで空き容量が尽きる書き先"""
                def __init__(self, f):
                    self.f, self.n = f, 0
                def write(self, b):
                    self.n += 1
                    if self.n > 1:
                        raise OSError(28, "No space left on device")
                    return self.f.write(b)
                def __getattr__(self, k):
                    return getattr(self.f, k)
                def __enter__(self):
                    return self
                def __exit__(self, *a):
                    self.f.close()

            real_open = open
            with patch("builtins.open", lambda p, m="r", *a, **k: Full(real_open(p, m, *a, **k)) if "w" in m else real_open(p, m, *a, **k)), \
                 patch("os.fdopen", lambda fd, m="r", *a, **k: Full(real_fdopen(fd, m, *a, **k)) if "w" in m else real_fdopen(fd, m, *a, **k)):
                with self.assertRaises(OSError):
                    project_file.write_psd(_snap((10, 200, 10, 255)), path)
            self.assertEqual(path.read_bytes(), before, "上書きに失敗したのに前の PSD が変わった")
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["old.psd"], "書きかけが残った")

    def test_successful_overwrite_replaces_content(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.psd"
            project_file.write_psd(_snap((200, 10, 10, 255)), path)
            before = path.read_bytes()
            project_file.write_psd(_snap((10, 200, 10, 255)), path)
            after = path.read_bytes()
            self.assertEqual(after[:4], b"8BPS")
            self.assertEqual(len(after), len(before))
            self.assertNotEqual(after, before)
            self.assertEqual([p.name for p in Path(d).iterdir()], ["a.psd"])


if __name__ == "__main__":
    unittest.main()
