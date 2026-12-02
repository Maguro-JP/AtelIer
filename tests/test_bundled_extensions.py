"""同梱の拡張（atelier/bundled/ の Designer 家族 6 つ）が、真面に動くこと。

同梱の条件: 本体の窓に付いてメニューが出る、ダイアログが開いて実際に 1 つ作れる、
窓が壊れない、ATELIER_NO_BUNDLED_EXTENSIONS=1 で全部止まる、壊れた同梱があっても読み込みが止まらない。
核は各パッケージの中の物を使う（リポジトリの根や置き場に頼らない）ことも、核の出どころで見る。
"""
from __future__ import annotations

import io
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
    ("atelier.bundled.virtual_designer.extension", "virtual-designer", "バーチャルデザイン", "VirtualDesignerDialog", "tabs"),
)


def generate(mod, dialog, kind):
    """ダイアログ自身の口で 1 つ作り、出力を返す"""
    if kind == "svg":
        return dialog.current_svg()
    if kind == "obj":
        return dialog.current_obj()
    if kind == "tabs":
        # アバター・空間・道具の 3 つのタブで作る窓は、タブごとに 1 つずつ作る（アバターだけでは残りの 2 つを確かめなかった）
        outs = [dialog.tabs.widget(i).current_svg() for i in range(dialog.tabs.count())]
        if len(outs) != 3 or not all(o.lstrip().startswith("<svg") and len(o) > 100 for o in outs):
            raise AssertionError([o[:60] for o in outs])
        return "\n".join(outs)
    raise AssertionError(kind)


class BundledListTest(unittest.TestCase):
    def test_bundled_is_the_six_designers(self):
        self.assertEqual(extensions.BUNDLED, tuple(c[0] for c in CASES))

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

    def test_load_bundled_registers_all_six(self):
        extensions.load_bundled(again=True)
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
        extensions.load_bundled(again=True)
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
                if kind in ("svg", "tabs"):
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
                # 核を持たない窓で何も確かめずに通らないよう、窓かタブ（バーチャルデザイン）の核を必ず 1 つ以上見る
                tabs = getattr(dialog, "tabs", None)
                cores = [dialog.core] if hasattr(dialog, "core") else \
                    [tabs.widget(i).core for i in range(tabs.count())] if tabs is not None else []
                self.assertTrue(cores, f"{module}: 核が見つからない")
                for core in cores:
                    self.assertIn("atelier/bundled", Path(core.__file__).resolve().as_posix())
                dialog.close()


if __name__ == "__main__":
    unittest.main()
