"""各 Designer の拡張を、各アプリの install.ps1 と同じ形で拡張の置き場に入れたとき、本体の窓に付いて真面に動くこと。

本体は各 Designer の中身を持たない。写す元は、取っておいた各リポジトリの本物（scripts/extensions.py fetch、版は
atelier/assets/extensions.json）。前は本体の中の古い写しで試していて、各アプリの今の物が動くかは見えていなかった。
install.ps1 は、置き場の `<アプリの名前>` のフォルダーに atelier_extension/ の中身と、核（logo_core.py など）を写す。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier import extensions  # noqa: E402
from tests.test_editing import app  # noqa: E402

# (パッケージ, 拡張の名前, メニュー, ダイアログのクラス名, 生成の確かめ方)
CASES = (
    ("logo_designer", "logo-designer", "ロゴデザイン", "LogoDialog", "svg"),
    ("emblem_designer", "emblem-designer", "エンブレムデザイン", "EmblemDialog", "svg"),
    ("stamp_maker", "stamp-maker", "スタンプデザイン", "StampDialog", "svg"),
    ("designer3d", "3d-designer", "3Dデザイン", "MeshDialog", "obj"),
    ("fashion_designer", "fashion-designer", "ファッションデザイン", "MeshDialog", "obj"),
    ("virtual_designer", "virtual-designer", "バーチャルデザイン", "VirtualDesignerDialog", "avatar"),
)


# 拡張の名前: (置き場のフォルダーの名前, 取っておいたリポジトリ, install.ps1 が置き場の根へ写す核)
PINS = json.loads((ROOT / "atelier" / "assets" / "extensions.json").read_text(encoding="utf-8"))
INSTALLS = {name: next((pin["repo"].split("/")[1], ROOT / ".cache" / "extensions" / key, tuple(pin["cores"]))
                       for key, pin in PINS.items() if pin.get("package") == package)
            for package, name, *_rest in CASES}
# virtual_designer の核は互いを名前で読むので、拡張が sys.modules に入れる
CORE_MODULES = ("vd_common", "item_core", "avatar_core", "space_core")


def installed_module(package: str) -> str:
    return f"{package}.extension"


def place_in_dropins(root: Path) -> Path:
    """6 つを、各アプリの install.ps1 と同じ形で拡張の置き場に入れる"""
    for _package, name, *_rest in CASES:
        folder_name, repo, cores = INSTALLS[name]
        shutil.copytree(repo / "atelier_extension", root / folder_name, ignore=shutil.ignore_patterns("__pycache__"))
        for core in cores:
            shutil.copy2(repo / core, root / folder_name / core)
    return root


def forget_installed() -> None:
    """置き場から読んだパッケージを忘れる。試験ごとに一時の置き場が替わるので、前の置き場（消えた）の物を使い回さない"""
    tops = {c[0] for c in CASES} | set(CORE_MODULES)
    for key in [k for k in sys.modules if k.split(".")[0] in tops]:
        del sys.modules[key]


def dropin_order() -> list[str]:
    """load_dropins はフォルダーの名前の順に読むので、その順の拡張の名前"""
    return [name for _folder, name in sorted((INSTALLS[c[1]][0], c[1]) for c in CASES)]


def generate(mod, dialog, kind):
    """ダイアログ自身の口で 1 つ作り、出力を返す"""
    if kind == "svg":
        return dialog.current_svg()
    if kind == "obj":
        return dialog.current_obj()
    if kind == "avatar":
        return dialog.avatar_tab.current_svg()
    raise AssertionError(kind)


class LoadTest(unittest.TestCase):
    def setUp(self):
        self.clear()
        self.path_before = list(sys.path)
        forget_installed()

    def tearDown(self):
        self.clear()
        os.environ.pop(extensions.NO_BUNDLED_ENV, None)
        sys.path[:] = self.path_before
        forget_installed()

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
        self.assertEqual(names, dropin_order())
        self.assertEqual([e.name for e in extensions.registered()], dropin_order())


class WindowTest(unittest.TestCase):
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
        self.path_before = list(sys.path)
        forget_installed()
        self.dropins = place_in_dropins(self.d / "extensions")
        self.assertEqual(extensions.load_dropins(self.dropins), dropin_order())
        self.windows = []

    def tearDown(self):
        for w in self.windows:
            w.dirty = False
            w.closing_checked = True
            w.close()
        self.qapp.processEvents()
        for e in extensions.registered():
            extensions.unregister(e)
        sys.path[:] = self.path_before
        forget_installed()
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

    def test_each_extension_works_in_the_window(self):
        """置き場から入れた 6 つが、本体の窓にメニューを出し、ダイアログを開いて 1 つ作れ、窓が壊れない"""
        import importlib
        w = self.window()
        menus = [a.text() for a in w.menuBar().actions() if a.menu() is not None]
        for module, name, menu, dialog_name, kind in CASES:
            with self.subTest(module=module):
                self.assertIn(menu, menus)
                mod = importlib.import_module(installed_module(module))
                # 窓に付いたのは、置き場に入れたパッケージの物
                self.assertTrue(Path(mod.__file__).resolve().is_relative_to((self.dropins / INSTALLS[name][0]).resolve()),
                                mod.__file__)
                dialog = getattr(mod, dialog_name)(w)
                out = generate(mod, dialog, kind)
                self.assertIsInstance(out, str)
                self.assertGreater(len(out), 100)
                if kind in ("svg", "avatar"):
                    self.assertTrue(out.lstrip().startswith("<svg"), out[:60])
                dialog.close()
                self.qapp.processEvents()
                self.assertTrue(w.isVisible())

    def test_core_comes_from_the_dropin_folder(self):
        """核は、install.ps1 が置き場の根に写した物から読まれる（開発のリポジトリの根の物ではない）"""
        import importlib
        for module, name, _menu, dialog_name, _kind in CASES:
            with self.subTest(module=module):
                mod = importlib.import_module(installed_module(module))
                dialog = getattr(mod, dialog_name)(None)
                core = dialog.core if hasattr(dialog, "core") else dialog.avatar_tab.core   # バーチャルは欄ごとに核を持つ
                core_file = Path(core.__file__).resolve()
                folder = (self.dropins / INSTALLS[name][0]).resolve()
                self.assertEqual(core_file.parent, folder, core_file)
                dialog.close()


if __name__ == "__main__":
    unittest.main()
