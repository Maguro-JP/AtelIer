"""atelier/bundled/ の Designer 家族 6 つの拡張パッケージが、拡張の置き場から入れたときに真面に動くこと。

本体の起動はこの 6 つを読まない（同梱しない）。AtelIer はほかのアプリの中身を知らない形にし、ほかのアプリとは
拡張の置き場とインストーラーでつなぐため（docs/knowledge/decisions.md の 2026-11-21）。そこで、ほかのアプリの
インストーラーと同じ形（置き場の extension.json）で入れたときに、本体の窓に付いてメニューが出る、ダイアログが開いて
実際に 1 つ作れる、窓が壊れない、を見る。同梱の読み込みの口は、ATELIER_NO_BUNDLED_EXTENSIONS=1 で止まることと、
壊れた物があっても止まらないことを見る。核は各パッケージの中の物を使う（リポジトリの根に頼らない）ことも、核の出どころで見る。
"""
from __future__ import annotations

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier import extensions  # noqa: E402
from tests.test_editing import app  # noqa: E402

# (モジュール, 拡張の名前, メニュー, ダイアログのクラス名, 生成の確かめ方)
CASES = (
    ("atelier.bundled.logo_designer.extension", "logo-designer", "ロゴデザイン", "LogoDialog", "svg"),
    ("atelier.bundled.emblem_designer.extension", "emblem-designer", "エンブレムデザイン", "EmblemDialog", "svg"),
    ("atelier.bundled.stamp_maker.extension", "stamp-maker", "スタンプデザイン", "StampDialog", "svg"),
    ("atelier.bundled.designer3d.extension", "3d-designer", "3Dデザイン", "MeshDialog", "obj"),
    ("atelier.bundled.fashion_designer.extension", "fashion-designer", "ファッションデザイン", "MeshDialog", "obj"),
    ("atelier.bundled.virtual_designer.extension", "virtual-designer", "バーチャルデザイン", "VirtualDesignerDialog", "avatar"),
)


def place_in_dropins(root: Path) -> Path:
    """6 つを、ほかのアプリのインストーラーと同じ形で拡張の置き場に置く（extension.json だけを置き、中身はこのリポジトリの物を読む）"""
    for i, (module, name, *_rest) in enumerate(CASES):
        folder = root / f"{i}-{name}"   # 置き場はフォルダーの名前の順に読むので、番号で CASES の順にそろえる
        folder.mkdir(parents=True)
        (folder / extensions.MANIFEST).write_text(json.dumps({"module": module, "path": str(ROOT)}), encoding="utf-8")
    return root


def generate(mod, dialog, kind):
    """ダイアログ自身の口で 1 つ作り、出力を返す"""
    if kind == "svg":
        return dialog.current_svg()
    if kind == "obj":
        return dialog.current_obj()
    if kind == "avatar":
        return dialog.avatar_tab.current_svg()
    raise AssertionError(kind)


class BundledListTest(unittest.TestCase):
    def test_designers_are_not_bundled(self):
        """6 つは同梱に入れない。起動のたびに足すと、置き場から入った同じアプリの拡張とメニューが二重に並ぶ"""
        self.assertEqual([c[0] for c in CASES if c[0] in extensions.BUNDLED], [])

    def test_packages_are_self_contained(self):
        """各同梱パッケージは、中に拡張と核を持つ（外のファイルに頼らない）"""
        for module, *_ in CASES:
            pkg = ROOT.joinpath(*module.split(".")[:-1])
            self.assertTrue((pkg / "__init__.py").is_file(), module)
            self.assertTrue((pkg / "extension.py").is_file(), module)
            cores = [p for p in pkg.glob("*core*.py") if p.name != "extension.py"]
            self.assertTrue(cores, f"{module}: 核がパッケージの中に無い")


class BundledLoadTest(unittest.TestCase):
    def setUp(self):
        self.clear()

    def tearDown(self):
        self.clear()
        os.environ.pop(extensions.NO_BUNDLED_ENV, None)

    @staticmethod
    def clear():
        for e in extensions.registered():
            extensions.unregister(e)

    def test_dropins_register_all_six(self):
        """起動の同梱の読み込みでは 1 つも入らず、拡張の置き場に置いたときに 6 つとも入る"""
        extensions.load_bundled(again=True)
        self.assertEqual(extensions.registered(), ())
        with TemporaryDirectory() as td:
            names = extensions.load_dropins(place_in_dropins(Path(td)))
        self.assertEqual(names, [c[1] for c in CASES])
        self.assertEqual([e.name for e in extensions.registered()], [c[1] for c in CASES])

    def test_no_bundled_env_skips_all(self):
        os.environ[extensions.NO_BUNDLED_ENV] = "1"
        extensions.load_bundled(again=True)
        self.assertEqual(extensions.registered(), ())

    def test_broken_bundled_module_does_not_stop_loading(self):
        """同梱の 1 つが読み込みで落ちても、残りは登録され、失敗は stderr に残る"""
        with TemporaryDirectory() as td:
            bad = Path(td) / "broken_bundled_ext.py"
            bad.write_text("raise RuntimeError('同梱が壊れている')\n", encoding="utf-8")
            with mock.patch.object(extensions, "BUNDLED", ("broken_bundled_ext", CASES[0][0])), \
                    mock.patch.object(sys, "path", [td] + sys.path):
                err = io.StringIO()
                with redirect_stderr(err):
                    extensions.load_bundled(again=True)
        self.assertEqual([e.name for e in extensions.registered()], [CASES[0][1]])
        self.assertIn("broken_bundled_ext", err.getvalue())
        self.assertIn("同梱が壊れている", err.getvalue())


class BundledWindowTest(unittest.TestCase):
    def setUp(self):
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        from atelier.files import paths
        self.patches = [mock.patch.object(paths, "data_home", lambda: self.d / "data"),
                        mock.patch.object(paths, "LLM_HOME", self.d / "LLM"),
                        mock.patch.object(paths, "HOME", self.d / "home")]
        for p in self.patches:
            p.start()
        for e in extensions.registered():
            extensions.unregister(e)
        extensions.load_dropins(place_in_dropins(self.d / "extensions"))
        self.windows = []

    def tearDown(self):
        for w in self.windows:
            w.dirty = False
            w.closing_checked = True
            w.close()
        self.qapp.processEvents()
        for e in extensions.registered():
            extensions.unregister(e)
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def window(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        w = Window(Studio(FakeWords(), FakePainter(), self.d / "out"))
        w.show()
        self.qapp.processEvents()
        self.windows.append(w)
        return w

    def test_each_bundled_extension_works_in_the_window(self):
        import importlib
        w = self.window()
        menus = [a.text() for a in w.menuBar().actions() if a.menu() is not None]
        for module, _name, menu, dialog_name, kind in CASES:
            with self.subTest(module=module):
                self.assertIn(menu, menus)
                mod = importlib.import_module(module)
                dialog = getattr(mod, dialog_name)(w)
                out = generate(mod, dialog, kind)
                self.assertIsInstance(out, str)
                self.assertGreater(len(out), 100)
                if kind in ("svg", "avatar"):
                    self.assertTrue(out.lstrip().startswith("<svg"), out[:60])
                dialog.close()
                self.qapp.processEvents()
                self.assertTrue(w.isVisible())

    def test_core_comes_from_inside_the_package(self):
        """同梱の核は、パッケージの中のファイルから読まれる（開発リポジトリの根ではない）"""
        import importlib
        for module, _name, _menu, dialog_name, _kind in CASES:
            with self.subTest(module=module):
                mod = importlib.import_module(module)
                dialog = getattr(mod, dialog_name)(None)
                core_file = Path(dialog.core.__file__).resolve() if hasattr(dialog, "core") else None
                if core_file is not None:
                    self.assertIn("atelier/bundled", core_file.as_posix())
                dialog.close()


if __name__ == "__main__":
    unittest.main()
