"""ATELIER_HOME をほかへ向けても、ほかのアプリのインストーラーが置いた拡張を読むこと（#540）。

FashionDesigner や 3DDesigner のインストーラーは、拡張を決まった置き場 %ProgramData%\\AtelIer\\extensions に置く
（利用者の決めた連携の置き場。docs/knowledge/integration.md）。本体は ATELIER_HOME があるとその下の extensions
だけを見ていたので、導入が「成功」と出てもメニューに出なかった。決まった置き場は ATELIER_HOME と関係なく見る。
"""
from __future__ import annotations

import inspect
import io
import json
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier import extensions  # noqa: E402


def _put(root: Path, folder: str, module: str, name: str) -> None:
    where = root / folder
    where.mkdir(parents=True)
    (where / f"{module}.py").write_text(
        f"class E:\n    name = {name!r}\n    def attach(self, window):\n        pass\nEXTENSION = E\n", encoding="utf-8")
    (where / extensions.MANIFEST).write_text(json.dumps({"module": module}), encoding="utf-8")


class DropinsSharedRootTest(unittest.TestCase):
    def test_shared_root_is_read_when_home_points_elsewhere(self):
        with TemporaryDirectory() as program_data, TemporaryDirectory() as home:
            env = {"ProgramData": program_data, "ATELIER_HOME": home}
            shared = Path(program_data) / "AtelIer" / "extensions"
            _put(shared, "FashionDesigner", "dropin_shared_root_sample", "shared-root-sample")
            roots = extensions.dropin_roots(Path(home), windows=True, env=env)
            self.assertIn(shared, roots)
            self.assertIn(Path(home) / "extensions", roots)
            with redirect_stderr(io.StringIO()):
                names = extensions.load_all_dropins(Path(home), windows=True, env=env)
            self.assertIn("shared-root-sample", names)

    def test_default_home_is_not_read_twice(self):
        with TemporaryDirectory() as program_data:
            home = Path(program_data) / "AtelIer"
            roots = extensions.dropin_roots(home, windows=True, env={"ProgramData": program_data})
            self.assertEqual(roots, [home / "extensions"])

    def test_home_extension_wins_over_shared_one_with_same_name(self):
        """開発で ATELIER_HOME に置いた物を、決まった置き場の同じ名前の物より後に読んで勝たせる"""
        with TemporaryDirectory() as program_data, TemporaryDirectory() as home:
            env = {"ProgramData": program_data}
            roots = extensions.dropin_roots(Path(home), windows=True, env=env)
            self.assertEqual(roots[-1], Path(home) / "extensions")

    def test_not_windows_reads_only_home(self):
        with TemporaryDirectory() as home:
            self.assertEqual(extensions.dropin_roots(Path(home), windows=False, env={}), [Path(home) / "extensions"])

    def test_startup_uses_all_roots(self):
        from atelier.app import main_window
        source = inspect.getsource(main_window.main)
        self.assertIn("load_all_dropins(", source)


if __name__ == "__main__":
    unittest.main()
