"""Designer 家族 6 つの拡張を、各アプリの install.ps1 と同じ形で拡張の置き場に入れたとき、本体の窓に付いて真面に動くこと。

本体の起動はこの 6 つを読まない（同梱しない）。AtelIer はほかのアプリの中身を知らない形にし、ほかのアプリとは
拡張の置き場とインストーラーでつなぐため（docs/knowledge/decisions.md の 2026-11-21）。本体の側の責任は、置き場に
入った拡張を読んで窓に付ける所（load_dropins と attach_all）なので、そこを各アプリのインストーラーと同じ形で通す。
各アプリの atelier_extension/install.ps1 は、置き場の `<アプリの名前>` のフォルダーに extension.json（module は `<パッケージ>.extension`、
path は "."）と拡張のパッケージを写し、核（logo_core.py など）をその根に写す。place_in_dropins はこれと同じ形を作る。
AtelIer の試験の場には兄弟のリポジトリが無いので、写す元は atelier/bundled/ の写しを使う。写しは 0.1.79 で同梱したときの物で、
製品の起動からは読まれず、各アプリのリポジトリの今の物と違う所がある。ここで確かめるのは写しの中身ではなく、
置き場の形で入れたときに本体が読んで窓に付けられること（メニューが出る、ダイアログが開いて 1 つ作れる、窓が壊れない、
核が置き場から読まれる）と、同梱の読み込みの口が ATELIER_NO_BUNDLED_EXTENSIONS=1 で止まり、壊れた物があっても止まらないこと。
"""
from __future__ import annotations

import io
import json
import os
import shutil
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


# 拡張の名前: (置き場のフォルダーの名前, install.ps1 が置き場の根へ写す核)。各アプリの atelier_extension/install.ps1 と同じ。
# 3DDesigner の install.ps1 は visual_hull.py も写すが、拡張（extension.py）は読まないので、写しには無く、ここでも写さない
INSTALLS = {
    "logo-designer": ("LogoDesigner", ("logo_core.py",)),
    "emblem-designer": ("EmblemDesigner", ("emblem_core.py",)),
    "stamp-maker": ("StampMaker", ("stamp_core.py",)),
    "3d-designer": ("3DDesigner", ("mesh_core.py",)),
    "fashion-designer": ("FashionDesigner", ("mesh_core.py",)),
    "virtual-designer": ("VirtualDesigner", ("vd_common.py", "avatar_core.py", "item_core.py", "space_core.py")),
}
# virtual_designer の核は互いを名前で読むので、拡張が sys.modules に入れる
CORE_MODULES = ("vd_common", "item_core", "avatar_core", "space_core")


def package(module: str) -> str:
    """atelier.bundled.<パッケージ>.extension のパッケージの名前（置き場では一番上のパッケージになる）"""
    return module.split(".")[2]


def installed_module(module: str) -> str:
    return f"{package(module)}.extension"


def place_in_dropins(root: Path) -> Path:
    """6 つを、各アプリの install.ps1 と同じ形で拡張の置き場に入れる。
    `<置き場>/<アプリの名前>/` に extension.json と `<パッケージ>/`（__init__.py と extension.py）を置き、核はその根に置く"""
    for module, name, *_rest in CASES:
        src = ROOT / "atelier" / "bundled" / package(module)
        folder_name, cores = INSTALLS[name]
        folder = root / folder_name
        (folder / package(module)).mkdir(parents=True)
        for f in ("__init__.py", "extension.py"):   # install.ps1 が atelier_extension/<パッケージ>/ から写す物
            shutil.copy2(src / f, folder / package(module) / f)
        for core in cores:                          # install.ps1 が核をリポジトリの根から置き場の根へ写す
            shutil.copy2(src / core, folder / core)
        (folder / extensions.MANIFEST).write_text(
            json.dumps({"attr": "EXTENSION", "module": installed_module(module), "path": "."}), encoding="utf-8")
    return root


def forget_installed() -> None:
    """置き場から読んだパッケージを忘れる。試験ごとに一時の置き場が替わるので、前の置き場（消えた）の物を使い回さない"""
    tops = {package(c[0]) for c in CASES} | set(CORE_MODULES)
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


class BundledListTest(unittest.TestCase):
    def test_designers_are_not_bundled(self):
        """6 つは同梱に入れない。起動のたびに足すと、置き場から入った同じアプリの拡張とメニューが二重に並ぶ"""
        self.assertEqual([c[0] for c in CASES if c[0] in extensions.BUNDLED], [])

    def test_packages_are_self_contained(self):
        """置き場へ入れる元の各パッケージ（写し）は、拡張と核を持つ（place_in_dropins が install.ps1 の形に分けて写す元）"""
        for module, *_ in CASES:
            pkg = ROOT.joinpath(*module.split(".")[:-1])
            self.assertTrue((pkg / "__init__.py").is_file(), module)
            self.assertTrue((pkg / "extension.py").is_file(), module)
            cores = [p for p in pkg.glob("*core*.py") if p.name != "extension.py"]
            self.assertTrue(cores, f"{module}: 核がパッケージの中に無い")


class BundledLoadTest(unittest.TestCase):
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

    def test_no_bundled_env_skips_all(self):
        """同梱に 1 つあっても、ATELIER_NO_BUNDLED_EXTENSIONS=1 なら読まない（本体だけで動くかを確かめる口）。
        同梱は空なので、読める物を 1 つ同梱に当てて止めの効き目を見る。止めを外した読み込みでは入ることも見て、
        当てた物が読めずに空になっただけ（止めが効いていなくても通る）でないことを確かめる"""
        with mock.patch.object(extensions, "BUNDLED", (CASES[0][0],)):
            os.environ[extensions.NO_BUNDLED_ENV] = "1"
            extensions.load_bundled(again=True)
            self.assertEqual(extensions.registered(), ())
            os.environ.pop(extensions.NO_BUNDLED_ENV)
            extensions.load_bundled(again=True)
            self.assertEqual([e.name for e in extensions.registered()], [CASES[0][1]])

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

    def test_each_bundled_extension_works_in_the_window(self):
        """置き場から入れた 6 つが、本体の窓にメニューを出し、ダイアログを開いて 1 つ作れ、窓が壊れない"""
        import importlib
        w = self.window()
        menus = [a.text() for a in w.menuBar().actions() if a.menu() is not None]
        for module, name, menu, dialog_name, kind in CASES:
            with self.subTest(module=module):
                self.assertIn(menu, menus)
                mod = importlib.import_module(installed_module(module))
                # 窓に付いたのは、置き場に入れたパッケージの物（atelier.bundled の写しをそのまま読んだ物ではない）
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
        """核は、install.ps1 が置き場の根に写した物から読まれる（開発のリポジトリの根や atelier/bundled の写しではない）"""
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
