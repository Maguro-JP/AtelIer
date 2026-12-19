"""ごみ箱の目録（manifest.json）だけが書けなかったときに、絵が行方不明にならないことの試験。

前は絵と付属のファイルを全部移してから目録を書き、目録の書き込み（空き容量が足りないなど）が落ちると、
絵は目録の無い箱に残って、元の場所にもごみ箱の画面にも出なくなった。呼び手は OSError を受けると
「消せませんでした」と知らせてライブラリーの記録を戻すので、絵は元の場所に残っていることを見る。
"""
from __future__ import annotations

import errno
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock


class TrashManifestFailTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.out, self.home = root / "out", root / "home"
        self.out.mkdir()
        self.env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.home)})
        self.env.start()
        from atelier.files.trash import Trash
        self.trash = Trash(self.home / "trash")
        self.png = self.out / "a.png"
        self.png.write_bytes(b"a-png")
        self.png.with_suffix(".json").write_bytes(b"a-json")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _disk_full(self, half: bool = False):
        """目録の書き込みだけを、空き容量が足りないときと同じく落とす。half なら途中まで書いてから落とす"""
        real = Path.write_text

        def write_text(p, data, *a, **k):
            if p.name.startswith("manifest.json"):
                if half:
                    real(p, data[: len(data) // 2], *a, **k)
                raise OSError(errno.ENOSPC, "No space left on device", str(p))
            return real(p, data, *a, **k)
        return mock.patch.object(Path, "write_text", write_text)

    def _check_kept(self):
        self.assertEqual(self.png.read_bytes(), b"a-png")
        self.assertEqual(self.png.with_suffix(".json").read_bytes(), b"a-json")
        root = self.trash.root
        boxes = list(root.iterdir()) if root.is_dir() else []
        self.assertEqual(boxes, [], "目録の無い箱が残っている")
        self.assertEqual(self.trash.entries(), [])

    def test_manifest_write_fails_keeps_image_in_place(self):
        with self._disk_full(), self.assertRaises(OSError):
            self.trash.put([str(self.png)], [{"path": str(self.png)}])
        self._check_kept()

    def test_half_written_manifest_keeps_image_in_place(self):
        with self._disk_full(half=True), self.assertRaises(OSError):
            self.trash.put([str(self.png)], [{"path": str(self.png)}])
        self._check_kept()

    def test_normal_put_and_restore_still_work(self):
        key = self.trash.put([str(self.png)], [{"path": str(self.png)}])
        self.assertFalse(self.png.exists())
        self.assertEqual([m["key"] for m in self.trash.entries()], [key])
        self.assertFalse(any(p.name.endswith(".part") for p in (self.trash.root / key).iterdir()))
        m = self.trash.restore(key)
        self.assertEqual(self.png.read_bytes(), b"a-png")
        self.assertEqual(m["library"], [{"path": str(self.png)}])


if __name__ == "__main__":
    unittest.main()
