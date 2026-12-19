"""拡張の置き場を一覧にできないときも、load_dropins は例外を外へ出さないこと（#526）。

load_dropins は起動で Window() を作る前に呼ばれる（atelier/app/main_window.py）。置き場は在る（is_dir が通る）のに
OS が一覧を拒むと、root.iterdir() の OSError が外へ出て本体の窓まで届かなかった。読めない拡張は飛ばして本体を
動かす設計（docs/knowledge/integration.md）なので、一覧にできないときは記録を残して 0 件として返す。
"""
from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier import extensions  # noqa: E402


class DropinsUnlistableTest(unittest.TestCase):
    def test_listing_refused_returns_empty_and_logs(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            (root / "Some").mkdir()
            (root / "Some" / extensions.MANIFEST).write_text(json.dumps({"module": "x"}), encoding="utf-8")
            err = io.StringIO()
            with mock.patch.object(Path, "iterdir", side_effect=PermissionError(13, "Permission denied")), \
                    redirect_stderr(err):
                self.assertEqual(extensions.load_dropins(root), [])
            self.assertIn("拡張の置き場", err.getvalue())
            self.assertIn("PermissionError", err.getvalue())

    def test_one_folder_unreadable_does_not_stop_the_others(self):
        """1 つのフォルダーの印を調べられなくても、ほかの拡張は読む"""
        with TemporaryDirectory() as td:
            root = Path(td)
            good = root / "B"
            good.mkdir()
            (good / "dropin_unlistable_sample.py").write_text(
                "class E:\n    name = 'unlistable-sample'\n    def attach(self, window):\n        pass\nEXTENSION = E\n",
                encoding="utf-8")
            (good / extensions.MANIFEST).write_text(json.dumps({"module": "dropin_unlistable_sample"}),
                                                    encoding="utf-8")
            (root / "A").mkdir()
            real = Path.is_file

            def is_file(self):
                if self.parent.name == "A":
                    raise PermissionError(13, "Permission denied")
                return real(self)

            with mock.patch.object(Path, "is_file", is_file), redirect_stderr(io.StringIO()):
                self.assertEqual(extensions.load_dropins(root), ["unlistable-sample"])


if __name__ == "__main__":
    unittest.main()
