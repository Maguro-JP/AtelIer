"""保存先の引っ越しで、絵と付属ファイル（.atelier、.json、.parts.png）を 1 組として名前を選ぶことの試験（#507）。
先に同じ名前の別の絵があるとき、絵だけ A-2.png になって作業が A.atelier に残ると、
移した絵はレイヤーを失い、先にいた別の A.png が他人の作業を開く。"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from atelier.files import storage


class MovePairTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(dir="/dev/shm")
        d = Path(self.tmp.name)
        self.old, self.new = d / "old", d / "new"
        self.old.mkdir()
        self.new.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_sidecars_follow_the_renamed_image(self):
        (self.old / "A.png").write_bytes(b"old image")
        (self.old / "A.atelier").write_bytes(b"old layers")
        (self.old / "A.json").write_bytes(b"{}")
        (self.old / "A.parts.png").write_bytes(b"old parts")
        (self.new / "A.png").write_bytes(b"other image")
        result = storage.move([self.old], [], self.new)
        self.assertEqual(result["failed"], [])
        self.assertEqual((self.new / "A.png").read_bytes(), b"other image")   # 先の絵はそのまま
        self.assertFalse((self.new / "A.atelier").exists())                   # 先の別の絵に作業を紐付けない
        self.assertFalse((self.new / "A.json").exists())
        self.assertFalse((self.new / "A.parts.png").exists())
        self.assertEqual((self.new / "A-2.png").read_bytes(), b"old image")
        self.assertEqual((self.new / "A-2.atelier").read_bytes(), b"old layers")
        self.assertEqual((self.new / "A-2.json").read_bytes(), b"{}")
        self.assertEqual((self.new / "A-2.parts.png").read_bytes(), b"old parts")
        self.assertEqual(result["moved"][str(self.old / "A.atelier")], str(self.new / "A-2.atelier"))

    def test_sidecar_collision_moves_the_whole_pair(self):
        """絵の名前は空いていても、作業の名前がふさがっていれば組ごと次の番号にする"""
        (self.old / "A.png").write_bytes(b"old image")
        (self.old / "A.atelier").write_bytes(b"old layers")
        (self.new / "A.atelier").write_bytes(b"stray layers")
        result = storage.move([self.old], [], self.new)
        self.assertEqual(result["failed"], [])
        self.assertFalse((self.new / "A.png").exists())
        self.assertEqual((self.new / "A.atelier").read_bytes(), b"stray layers")
        self.assertEqual((self.new / "A-2.png").read_bytes(), b"old image")
        self.assertEqual((self.new / "A-2.atelier").read_bytes(), b"old layers")

    def test_no_collision_keeps_names(self):
        (self.old / "A.png").write_bytes(b"old image")
        (self.old / "A.atelier").write_bytes(b"old layers")
        result = storage.move([self.old], [], self.new)
        self.assertEqual(result["failed"], [])
        self.assertEqual((self.new / "A.png").read_bytes(), b"old image")
        self.assertEqual((self.new / "A.atelier").read_bytes(), b"old layers")


if __name__ == "__main__":
    unittest.main()
