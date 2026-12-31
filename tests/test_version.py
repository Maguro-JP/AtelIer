"""版の番号が 1 か所（VERSION）にあり、画面と変わったことの記録がそれに合っているか。"""
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class VersionTest(unittest.TestCase):
    def test_one_version_everywhere(self):
        v = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertRegex(v, r"^\d+\.\d+\.\d+$")
        # 版を上げたら、変わったことの記録に同じ版の節を足す
        heads = re.findall(r"^## (\d+\.\d+\.\d+)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
        self.assertEqual(heads[0], v)

    def test_every_version_has_one_heading(self):
        """同じ番号の節が 2 つある、番号が飛んでいる、を通さない。記録の無い番号は「（欠番）」の節を置く"""
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        heads = [tuple(map(int, v.split("."))) for v in re.findall(r"^## (\d+\.\d+\.\d+)", text, re.M)]
        heads = heads[:heads.index((0, 1, 0)) + 1]   # 新しい系列だけ。古い系列は、同じ番号から始まる別の記録
        self.assertEqual(sorted(set(heads), reverse=True), heads)
        for minor in {h[1] for h in heads}:
            self.assertEqual({h[2] for h in heads if h[1] == minor}, set(range(max(h[2] for h in heads if h[1] == minor) + 1)))

    def test_release_notes_are_those_of_this_version(self):
        """Release の説明に、この版の節の中身が出る。日付の無い見出しでは空になり、前の系列の同じ番号（0.2.0 など）の
        古い説明が出ていた"""
        v = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        first = re.split(r"^## .*\n", text, flags=re.M)[1].strip()
        got = subprocess.run(["bash", "scripts/release-notes.sh", v], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8")
        self.assertTrue(first)
        self.assertEqual(got.split("\n", 1)[1].strip(), first)


if __name__ == "__main__":
    unittest.main()
