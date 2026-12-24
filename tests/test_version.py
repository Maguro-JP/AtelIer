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
