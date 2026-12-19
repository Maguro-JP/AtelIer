"""保留の保存（atelier/files/pause_keep.py の save）は、本文（pickle）と見出し（JSON）を組で入れ替える。

前は JSON を直に上書きしていたので、書く途中で落ちると見出しが壊れ、本文が残っていても一覧と「続きから」から消えた（#403）。
本文を書く所と見出しを書く所のどちらで落ちても、前に保存した組が読め、次の保存で新しい組に替わることを確かめる"""
import pathlib
import tempfile
import unittest
from unittest.mock import patch

from atelier.files import pause_keep


class PauseKeepPairTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name) / "paused"
        patch.object(pause_keep, "ROOT", self.root).start()
        self.addCleanup(patch.stopall)
        self.addCleanup(self.tmp.cleanup)
        pause_keep.save("k", "phases", "工程 1", {"a": 1}, {"step": 1})

    def assert_first_pair(self):
        self.assertEqual(pause_keep.info("k")["label"], "工程 1")
        self.assertEqual([x["key"] for x in pause_keep.listing()], ["k"])
        self.assertEqual(pause_keep.state("k"), {"step": 1})

    def broken(self, cut_suffix, method):
        real = getattr(pathlib.Path, method)

        def write(path, data, *a, **kw):
            if path.name.endswith(cut_suffix):
                real(path, data[:8], *a, **kw)   # 先頭の 8 文字だけ書いて落ちる
                raise OSError("disk full")
            return real(path, data, *a, **kw)
        return patch.object(pathlib.Path, method, write)

    def test_head_write_cut_keeps_previous_pair(self):
        with self.broken((".json", ".json.part"), "write_text"), self.assertRaises(OSError):
            pause_keep.save("k", "phases", "工程 2", {"a": 2}, {"step": 2})
        self.assert_first_pair()
        pause_keep.save("k", "phases", "工程 2", {"a": 2}, {"step": 2})   # 書けるようになれば新しい組に替わる
        self.assertEqual(pause_keep.info("k")["label"], "工程 2")
        self.assertEqual(pause_keep.state("k"), {"step": 2})
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["k.json", "k.pickle"])

    def test_state_write_cut_keeps_previous_pair(self):
        with self.broken((".pickle", ".pickle.part"), "write_bytes"), self.assertRaises(OSError):
            pause_keep.save("k", "phases", "工程 2", {"a": 2}, {"step": 2})
        self.assert_first_pair()
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["k.json", "k.pickle"])


if __name__ == "__main__":
    unittest.main()
