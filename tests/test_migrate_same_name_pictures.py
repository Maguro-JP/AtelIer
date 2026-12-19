"""CharacterDesigner から引き継ぐとき、置き場の外の同じ名前・同じ大きさの別の絵を 1 枚にまとめないかの試験（#508）。

置き場の外の絵は library/works へ写す。前は写し先に同じ名前の物があると、大きさが同じだけで「前に写した物」とみなし、
中身の違う 2 枚目は 1 枚目の道を割り当てられ、一覧の行も重なりとして外れた（2 枚目の作品が消えた）。
中身が同じと確かめられた物だけを同じ物として扱い、引き継ぎをやり直しても写した物が増えないことも確かめる。
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from atelier.app import migrate


class SameNamePicturesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cd, self.home = root / "cd-home", root / "home"
        a, b = root / "dirA" / "scene.png", root / "dirB" / "scene.png"
        a.parent.mkdir(parents=True)
        b.parent.mkdir(parents=True)
        a.write_bytes(b"\x89PNG" + b"A" * 60)
        b.write_bytes(b"\x89PNG" + b"B" * 60)   # 同じ名前・同じバイト数で、中身は別
        self.a, self.b = a, b
        rows = [{"id": "one", "path": str(a), "added": "2026-01-02"},
                {"id": "two", "path": str(b), "added": "2026-01-01"}]
        (self.cd / "library").mkdir(parents=True)
        (self.cd / "library" / "index.json").write_text(json.dumps(rows), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _paths(self):
        rows = json.loads((self.home / "library" / "index.json").read_text(encoding="utf-8"))
        return [r["path"] for r in rows]

    def test_different_pictures_are_kept_apart(self):
        added, copied = migrate.merge_library(self.cd, self.home)
        self.assertEqual((added, copied), (2, 2))
        paths = self._paths()
        self.assertEqual(len(set(paths)), 2)
        self.assertEqual(sorted(Path(p).read_bytes() for p in paths),
                         sorted([self.a.read_bytes(), self.b.read_bytes()]))
        # 元の絵は残す
        self.assertTrue(self.a.is_file() and self.b.is_file())

    def test_second_import_does_not_copy_again(self):
        migrate.merge_library(self.cd, self.home)
        added, copied = migrate.merge_library(self.cd, self.home)
        self.assertEqual((added, copied), (0, 0))
        self.assertEqual(len(list((self.home / "library" / "works").iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
