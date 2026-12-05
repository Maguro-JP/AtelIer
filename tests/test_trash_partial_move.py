"""ごみ箱へ移す途中で 1 つでも移せなかったときに、絵が行方不明にならないことの試験。

Windows でほかのアプリが開いている絵は、移す（os.rename）も、写したあとに元を消す（os.unlink）も落ちる。
前は、それより先に移した絵が manifest の無い箱に残り、ごみ箱の画面にも元の場所にも出なくなった。
呼び手は「消せませんでした。閉じてからもう一度消して」と知らせてライブラリーの記録だけを戻すので、
移せなかったときは、移した物が全部元の場所に戻っていること（戻せなかった物はごみ箱の画面から戻せること）を見る。
"""
from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock


def _locked(*names):
    """名前が names の物を、ほかのアプリが開いているときと同じく、移す・消すで PermissionError にする"""
    real_rename, real_unlink = os.rename, os.unlink

    def rename(src, dst, *a, **k):
        if Path(os.fspath(src)).name in names:
            raise PermissionError(13, "used by another process", os.fspath(src))
        return real_rename(src, dst, *a, **k)

    def unlink(path, *a, **k):
        if Path(os.fspath(path)).name in names:
            raise PermissionError(13, "used by another process", os.fspath(path))
        return real_unlink(path, *a, **k)

    return mock.patch.multiple(os, rename=rename, unlink=unlink)


class TrashPartialMoveTest(unittest.TestCase):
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

    def _image(self, name: str) -> Path:
        p = self.out / f"{name}.png"
        p.write_bytes(f"{name}-png".encode())
        p.with_suffix(".json").write_bytes(f"{name}-json".encode())
        return p

    def _boxes_without_manifest(self):
        root = self.trash.root
        return [b.name for b in root.iterdir() if not (b / "manifest.json").exists()] if root.is_dir() else []

    def test_locked_second_image_keeps_first_in_place(self):
        a, b = self._image("a"), self._image("b")
        with _locked("b.png"), self.assertRaises(PermissionError):
            self.trash.put([str(a), str(b)])
        print("元の場所:", sorted(p.name for p in self.out.iterdir()), "manifest の無い箱:", self._boxes_without_manifest())
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["a.json", "a.png", "b.json", "b.png"])
        self.assertEqual((a.read_bytes(), a.with_suffix(".json").read_bytes(), b.read_bytes()),
                         (b"a-png", b"a-json", b"b-png"))
        self.assertEqual(self._boxes_without_manifest(), [])   # 写しかけの b.png も箱に残さない
        self.assertEqual(self.trash.entries(), [])
        # 閉じてからもう一度消すと、付属のファイルも一緒にごみ箱へ移り、戻せる
        key = self.trash.put([str(a), str(b)])
        self.assertEqual(list(self.out.iterdir()), [])
        self.trash.restore(key)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["a.json", "a.png", "b.json", "b.png"])

    def test_locked_record_file_keeps_records(self):
        from atelier.ai.finishers import record_dir
        a = self._image("a")
        rd = record_dir(a)
        rd.mkdir(parents=True)
        (rd / "check.json").write_bytes(b"check")
        (rd / "open.bin").write_bytes(b"open")
        real_rmtree = shutil.rmtree

        def rmtree(path, *args, **kw):
            # Windows で中の 1 つを開かれているディレクトリは、消せる物だけ消えたところで止まる
            if Path(path) == rd:
                (rd / "check.json").unlink()
                raise PermissionError(13, "used by another process", str(rd / "open.bin"))
            return real_rmtree(path, *args, **kw)

        with _locked(rd.name), mock.patch.object(shutil, "rmtree", rmtree), self.assertRaises(PermissionError):
            self.trash.put([str(a)])
        print("元の場所:", sorted(p.name for p in self.out.iterdir()), "記録:", sorted(p.name for p in rd.iterdir()))
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["a.json", "a.png"])
        self.assertEqual(((rd / "check.json").read_bytes(), (rd / "open.bin").read_bytes()), (b"check", b"open"))
        self.assertEqual(self._boxes_without_manifest(), [])
        self.assertEqual(self.trash.entries(), [])

    def test_unreturnable_file_is_listed_and_restorable(self):
        a, b = self._image("a"), self._image("b")
        # 元の場所へ戻すときにも a.png が開かれていて戻せないときは、ごみ箱の画面に出して後から戻せるようにする
        with _locked("b.png", "000-a.png"), self.assertRaises(PermissionError):
            self.trash.put([str(a), str(b)], [{"path": str(a)}])
        entries = self.trash.entries()
        print("元の場所:", sorted(p.name for p in self.out.iterdir()), "ごみ箱:", [[f["from"] for f in e["files"]] for e in entries])
        self.assertEqual(self._boxes_without_manifest(), [])
        self.assertEqual(len(entries), 1)
        self.assertEqual([Path(f["from"]).name for f in entries[0]["files"]], ["a.png"])
        self.assertEqual(entries[0]["images"], [str(a)])
        self.assertEqual(entries[0]["library"], [])   # 記録は呼び手が戻すので、戻すときに二重に足さない
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["a.json", "b.json", "b.png"])
        self.trash.restore(entries[0]["key"])
        self.assertEqual(a.read_bytes(), b"a-png")
        self.assertEqual(self.trash.entries(), [])


if __name__ == "__main__":
    unittest.main()
