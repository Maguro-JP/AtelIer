"""未完成にした絵の場所を付け替えたら、続きから描く一覧も新しい場所を指す（#577）。旧い場所に別の絵があっても、そちらを開かない。"""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from atelier.files import pause_keep
from atelier.files.library import UNFINISHED, Library
from atelier.panels.library_panel import resume_key, sync_resume_list


class RelocateUnfinished(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._root = pause_keep.ROOT
        pause_keep.ROOT = self.tmp / "paused"
        self.addCleanup(setattr, pause_keep, "ROOT", self._root)

    def test_resume_entry_follows_relocated_path(self):
        old, new = self.tmp / "a.png", self.tmp / "moved" / "a.png"
        Image.new("RGB", (4, 4), "red").save(old)
        lib = Library(self.tmp / "lib")
        item = lib.get(lib.add_work(str(old))["id"])
        item["verdict"] = UNFINISHED
        sync_resume_list(item)
        new.parent.mkdir()
        old.rename(new)
        Image.new("RGB", (4, 4), "blue").save(old)   # 旧い場所に別の絵 B
        self.assertTrue(lib.relocate(item["id"], str(new)))
        self.assertIsNone(pause_keep.info(resume_key(str(old))))
        rec = pause_keep.info(resume_key(str(new)))
        self.assertIsNotNone(rec)
        self.assertEqual(rec["job"]["path"], str(new))
        lib.get(item["id"])["verdict"] = "finished"
        sync_resume_list(lib.get(item["id"]))   # 完成にしたら、移す前の項目も残らない
        self.assertEqual([r for r in pause_keep.listing() if r.get("kind") == "image"], [])


if __name__ == "__main__":
    unittest.main()
