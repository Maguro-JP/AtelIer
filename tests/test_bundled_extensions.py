"""同梱の拡張（atelier/bundled/ の Designer 家族 6 つ）が、真面に動くこと。

同梱の条件: 本体の窓に付いてメニューが出る、ダイアログが開いて実際に 1 つ作れる、
窓が壊れない、ATELIER_NO_BUNDLED_EXTENSIONS=1 で全部止まる、壊れた同梱があっても読み込みが止まらない。
核は各パッケージの中の物を使う（リポジトリの根や置き場に頼らない）ことも、核の出どころで見る。
利用者の通る道でも見る: メニューの項目を押すとダイアログが開く、メニューは「ロゴ・スタンプ」の前に BUNDLED の順で並ぶ、
項目のツールチップが出る、モードごとに合うメニューだけが出る、作った物を保存できる、保存できないときと核が読めないときは
画面で知らせる、窓を画面に収める見張りが落ちない、英語を選んだときの言葉がある。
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
    ("atelier.bundled.fashion_designer.extension", "fashion", "ファッションデザイン", "MeshDialog", "obj"),
    ("atelier.bundled.virtual_designer.extension", "virtual-designer", "バーチャルデザイン", "VirtualDesignerDialog", "avatar"),
)


# 保存の口: (ダイアログの中の保存する物, 関数の名前, 拡張子)。virtual は「アバター」のタブで見る
SAVES = {
    "svg": (lambda d: d, (("_save_svg", ".svg"), ("_save_png", ".png"))),
    "obj": (lambda d: d, (("_save_obj", ".obj"), ("_save_glb", ".glb"))),
    "avatar": (lambda d: d.avatar_tab, (("_save_svg", ".svg"), ("_save_png", ".png"))),
}


def package(module: str) -> str:
    return module.split(".")[2]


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


class WindowBase(unittest.TestCase):
    """同梱を読み、窓を作る土台（試験は持たない。継いだ組で同じ試験が 2 回流れないように）"""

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


class BundledWindowTest(WindowBase):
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


class BundledPathTest(WindowBase):
    """利用者の通る道（メニューの項目を押す、モードを替える、保存する）で見る"""

    @staticmethod
    def top_menus(w, visible_only=False):
        return [a.text() for a in w.menuBar().actions()
                if a.menu() is not None and (a.isVisible() or not visible_only)]

    def open_dialogs(self, w, module, dialog_name):
        """メニューの項目を押して開いたダイアログを返す（exec は差し替えて止めない）"""
        import importlib
        mod = importlib.import_module(module)
        cls = getattr(mod, dialog_name)
        opened = []
        with mock.patch.object(cls, "exec", lambda dlg: opened.append(dlg) or 0):
            menu = getattr(w, f"{package(module)}_menu")
            menu.actions()[0].trigger()
            self.qapp.processEvents()
        return opened

    def test_each_menu_item_opens_its_dialog(self):
        w = self.window()
        for module, _name, _menu, dialog_name, _kind in CASES:
            with self.subTest(module=module):
                opened = self.open_dialogs(w, module, dialog_name)
                self.assertEqual(len(opened), 1)
                self.assertEqual(type(opened[0]).__name__, dialog_name)
                opened[0].close()

    def test_menus_sit_before_logo_menu_in_bundled_order(self):
        """拡張のメニューが addMenu で「ヘルプ」の後ろに並んでいた。本体の置き場（ロゴ・スタンプの前）に BUNDLED の順で入れる"""
        w = self.window()
        bar = self.top_menus(w)
        at = [bar.index(c[2]) for c in CASES]
        self.assertEqual(at, list(range(at[0], at[0] + len(CASES))), bar)
        self.assertEqual(bar[at[-1] + 1], "ロゴ・スタンプ", bar)
        self.assertLess(at[-1], bar.index("ヘルプ"))

    def test_menus_show_tooltips(self):
        """項目にツールチップを付けても、メニューの toolTipsVisible が False のままで出なかった"""
        w = self.window()
        for module, *_ in CASES:
            with self.subTest(module=module):
                menu = getattr(w, f"{package(module)}_menu")
                self.assertTrue(menu.toolTipsVisible())
                tip = menu.actions()[0].toolTip()
                self.assertNotEqual(tip, menu.actions()[0].text())

    def test_modes_show_only_their_menus(self):
        """モードを持たない拡張のメニューはどのモードでも出て、上のメニューが 17 本になり、1280 の幅では「»」の奥に隠れた"""
        from atelier.app import modes
        w = self.window()
        w.resize(1280, 800)
        where = {c[2]: [] for c in CASES}
        for key in modes.MODES:
            with self.subTest(mode=key):
                w.set_mode(key, tour=False)
                self.qapp.processEvents()
                shown = self.top_menus(w, visible_only=True)
                for title in where:
                    if title in shown:
                        where[title].append(key)
                self.assertLessEqual(len(shown), 14, shown)
                bar = w.menuBar()
                cut = [a.text() for a in bar.actions() if a.menu() is not None and a.isVisible()
                       and (bar.actionGeometry(a).isEmpty() or bar.actionGeometry(a).right() > bar.width())]
                self.assertEqual(cut, [], f"{key}: 幅 {bar.width()} に入らないメニュー")
        # どのメニューも、ちょうど 1 つのモードで出る（どのモードでも出ない、全部で出る、を止める）
        self.assertEqual({t: len(k) for t, k in where.items()}, {t: 1 for t in where}, where)
        self.assertEqual(where["ロゴデザイン"], ["logo"])
        self.assertEqual(where["エンブレムデザイン"], ["logo"])
        self.assertEqual(where["スタンプデザイン"], ["logo"])

    def test_unload_takes_the_modes_back(self):
        from atelier.app import modes
        self.window()
        before = dict(modes.MODES)
        for e in extensions.registered():
            extensions.unregister(e)
        self.assertEqual(list(modes.MODES), ["illustrator", "logo"])
        self.assertEqual(modes.MODES["logo"]["menus"], ("ロゴ・スタンプ",))
        self.assertGreater(len(before), 2)

    def test_core_failure_is_told_on_the_window(self):
        """核が読めないときに項目を押すと、ImportError が crash.log に書かれるだけで、画面には何も出なかった"""
        import importlib
        w = self.window()
        for module, _name, _menu, _dialog_name, _kind in CASES:
            with self.subTest(module=module):
                mod = importlib.import_module(module)
                loader = "load_core" if hasattr(mod, "load_core") else "load_cores"
                said, hooked = [], []
                with mock.patch.object(mod, loader, mock.Mock(side_effect=ImportError("核が見つかりません"))), \
                        mock.patch.object(type(w), "notify", lambda _w, *a, **k: said.append(a)), \
                        mock.patch.object(sys, "excepthook", lambda *a: hooked.append(a)), redirect_stderr(io.StringIO()):
                    getattr(w, f"{package(module)}_menu").actions()[0].trigger()
                    self.qapp.processEvents()
                self.assertEqual(hooked, [])
                self.assertEqual(len(said), 1, said)
                self.assertEqual(said[0][1], "error")
                self.assertIn("核が見つかりません", said[0][2])

    def test_save_writes_a_file_and_warns_when_it_cannot(self):
        """書けない場所に保存すると、SVG・OBJ・GLB は FileNotFoundError が外へ出て、PNG は img.save の False を黙って捨てていた"""
        import importlib
        w = self.window()
        for module, _name, _menu, dialog_name, kind in CASES:
            mod = importlib.import_module(module)
            dialog = getattr(mod, dialog_name)(w)
            owner, saves = SAVES[kind]
            target = owner(dialog)
            for fn, ext in saves:
                with self.subTest(module=module, save=fn):
                    good = self.d / f"{package(module)}{fn}{ext}"
                    bad = self.d / "no" / "such" / "dir" / f"x{ext}"
                    for path, ok in ((good, True), (bad, False)):
                        warned, hooked = [], []
                        with mock.patch.object(mod.QFileDialog, "getSaveFileName", lambda *a, p=path, **k: (str(p), "")), \
                                mock.patch.object(mod.QMessageBox, "warning", lambda *a, **k: warned.append(a)), \
                                mock.patch.object(sys, "excepthook", lambda *a: hooked.append(a)):
                            getattr(target, fn)()
                        self.assertEqual(hooked, [])
                        if ok:
                            self.assertTrue(path.is_file() and path.stat().st_size > 0, path)
                            self.assertEqual(warned, [])
                        else:
                            self.assertFalse(path.exists())
                            self.assertEqual(len(warned), 1, warned)
                            self.assertIn(str(path.name), warned[0][2])
            dialog.close()

    def test_fit_does_not_break_on_dialog_attributes(self):
        """3Dデザインとファッションデザインの窓は self.width・self.height を欄で上書きしていて、窓を画面に収める見張りが
        TypeError で落ち、収める処理が効かなかった"""
        import importlib
        from atelier.ui import window_fit as fit
        w = self.window()
        area = w.screen().availableGeometry()
        for module, _name, _menu, dialog_name, _kind in CASES:
            with self.subTest(module=module):
                dialog = getattr(importlib.import_module(module), dialog_name)(w)
                dialog.show()
                dialog.resize(400, area.height() * 3)
                fit.fit(dialog)   # 落ちずに、画面の高さに収める
                self.assertLessEqual(dialog.frameGeometry().height(), area.height())
                dialog.close()

    def test_words_for_english(self):
        """英語を選んだとき、拡張のメニューと項目が日本語のまま残らないよう、拡張が自分の言葉を表に足す"""
        from atelier.ui import i18n
        w = self.window()
        for module, _name, menu_title, _dialog, _kind in CASES:
            with self.subTest(module=module):
                item = getattr(w, f"{package(module)}_menu").actions()[0]
                self.assertNotEqual(i18n.t(menu_title, "English"), menu_title)
                self.assertNotEqual(i18n.t(item.text(), "English"), item.text())

    def test_product_extension_replaces_the_bundled_one_in_place(self):
        """FashionDesigner の本物の拡張（name が fashion）を入れると、同梱の「ファッションデザイン」と 2 本並んでいた"""
        class Product:
            name = "fashion"

            def attach(self, window) -> None:
                pass

        product = Product()
        extensions.register(product)
        names = [e.name for e in extensions.registered()]
        self.assertEqual(names.count("fashion"), 1)
        self.assertIs(extensions.registered()[[c[1] for c in CASES].index("fashion")], product)


if __name__ == "__main__":
    unittest.main()
