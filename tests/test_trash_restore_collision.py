"""ごみ箱から戻すとき、元の名前も「-戻し」の名前も既にある作品に使われていたら、どちらも上書きしないことの試験。

前は元の名前とぶつかると候補を固定の「a-戻し.png」にし、候補があるかを見ずに移したので、
既にある別の作品「a-戻し.png」（と付属の .json、記録のディレクトリ）を上書きした。
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock


class TrashRestoreCollisionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.out, self.home = root / "out", root / "home"
        self.out.mkdir()
        self.env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.home)})
        self.env.start()
        from atelier.files.trash import Trash
        self.trash = Trash(self.home / "trash")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _image(self, name: str, tag: str) -> Path:
        p = self.out / f"{name}.png"
        p.write_bytes(f"{tag}-png".encode())
        p.with_suffix(".json").write_bytes(f"{tag}-json".encode())
        return p

    def _record(self, image: Path, tag: str):
        from atelier.ai.finishers import record_dir
        rd = record_dir(image)
        rd.mkdir(parents=True, exist_ok=True)
        (rd / "check.json").write_text(tag, encoding="utf-8")
        return rd

    def test_existing_modoshi_is_not_overwritten(self):
        from atelier.ai.finishers import record_dir
        a = self._image("a", "trashed")
        self._record(a, "trashed-record")
        key = self.trash.put([str(a)])
        self.assertFalse(a.exists())
        self._image("a", "other")
        b = self._image("a-戻し", "existing")
        self._record(b, "existing-record")

        m = self.trash.restore(key)

        self.assertEqual(b.read_bytes(), b"existing-png")
        self.assertEqual(b.with_suffix(".json").read_bytes(), b"existing-json")
        self.assertEqual((record_dir(b) / "check.json").read_text(encoding="utf-8"), "existing-record")
        self.assertEqual(a.read_bytes(), b"other-png")
        back = Path(m["images"][0])
        self.assertNotIn(back, (a, b))
        self.assertEqual(back.read_bytes(), b"trashed-png")
        self.assertEqual(back.with_suffix(".json").read_bytes(), b"trashed-json")
        self.assertEqual((record_dir(back) / "check.json").read_text(encoding="utf-8"), "trashed-record")

    def test_companions_share_one_name(self):
        """絵と付属は同じ新しい名前で戻す（a.png だけが「-戻し2」、a.json が「-戻し」に分かれない）"""
        a = self._image("a", "trashed")
        key = self.trash.put([str(a)])
        self._image("a", "other")
        (self.out / "a-戻し.png").write_bytes(b"existing-png")   # 付属の .json は無い
        m = self.trash.restore(key)
        back = Path(m["images"][0])
        self.assertEqual(back.read_bytes(), b"trashed-png")
        self.assertEqual(back.with_suffix(".json").read_bytes(), b"trashed-json")
        self.assertFalse((self.out / "a-戻し.json").exists())


if __name__ == "__main__":
    unittest.main()
