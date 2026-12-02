"""拡張の登録口（atelier/extensions.py）。本体がキャラクターデザインを持たずに動くこと、拡張の口が働くこと。

キャラクターデザインは CharacterDesigner の `character_designer` パッケージに移り、entry points で入る
（拡張を付けた窓の試験は CharacterDesigner の tests/test_atelier_extension.py）。同梱の拡張（Designer 家族 6 つ）が
真面に動くかは tests/test_bundled_extensions.py で見る。ここで見るのは、本体のどのファイルも
キャラクターデザインのパッケージを読んでいないこと（文字で調べる）、同梱は Designer 家族だけであること、拡張の無い窓に
キャラクターデザインのメニュー・ファイルの項目・ライブラリーのタブ・モードが無いこと、
小さな見本の拡張がメニューとモードを足せること、entry points の拡張が読めること。
仕組みの直し: 同梱・置き場・entry points の読み込みの失敗を黙って捨てず窓の知らせに出すこと、置き場の拡張が
同じモジュールの名前で混ざらないこと、入れ替えた拡張が並びの位置を保つこと、拡張のメニューが本体の決めた置き場に入り
ツールチップが見え、既にあるモードに入れられること、項目を押したときの失敗が窓の知らせに出ること。
"""
from __future__ import annotations

import io
import os
import re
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

CHARA_MENU = "キャラクターデザイン"


class SourceTest(unittest.TestCase):
    def test_core_does_not_import_character_design(self):
        """本体は、キャラクターデザインのパッケージ（前の atelier.chara、今の character_designer）を読まない。
        本体が拡張を読むと、拡張を別のリポジトリに置けなくなるため"""
        self.assertFalse((ROOT / "atelier" / "chara").exists())
        # 読み方の形だけを見る（置き場を書いた説明は読み込みではないので拾わない）
        pattern = re.compile(r"atelier\.chara\b|from\s+atelier\s+import\s+[^\n]*\bchara\b|^\s*(from|import)\s+character_designer\b")
        hits = []
        for path in sorted((ROOT / "atelier").rglob("*.py")):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if pattern.search(line):
                    hits.append((path.relative_to(ROOT).as_posix(), n, line.strip()))
        self.assertEqual(hits, [])

    def test_only_the_designer_family_is_bundled(self):
        """同梱は Designer 家族の 6 つだけ。キャラクターデザインは同梱に入れない（entry points で入る）"""
        self.assertEqual([m.split(".")[2] for m in extensions.BUNDLED],
                         ["logo_designer", "emblem_designer", "stamp_maker",
                          "designer3d", "fashion_designer", "virtual_designer"])
        self.assertNotIn("character_designer", " ".join(extensions.BUNDLED))

    def test_structure_doc_tells_the_bundled_place(self):
        """同梱があるのに、構成の文書が「同梱は無い」と書いていて、atelier/bundled/ が表に無かった"""
        doc = (ROOT / "docs" / "STRUCTURE.md").read_text(encoding="utf-8")
        # 文書は長いので、落ちたときに全文を出さないよう assertTrue で見る
        self.assertTrue("`atelier/bundled/`" in doc, "STRUCTURE.md のディレクトリの表に atelier/bundled/ が無い")
        self.assertFalse("同梱の拡張（`BUNDLED`）はいまは無い" in doc, "STRUCTURE.md が「同梱は無い」と書いている")
        missing = [m.split(".")[2] for m in extensions.BUNDLED if m.split(".")[2] not in doc]
        self.assertEqual(missing, [])


class Base(unittest.TestCase):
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
        self.windows = []
        self.clear()

    def tearDown(self):
        for w in self.windows:
            w.dirty = False
            w.closing_checked = True
            w.close()
        self.qapp.processEvents()
        self.clear()
        os.environ.pop(extensions.NO_BUNDLED_ENV, None)
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def clear(self):
        for e in extensions.registered():
            extensions.unregister(e)
        extensions.take_failures()   # 前の試験の失敗を次の窓の知らせに持ち越さない

    def window(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        w = Window(Studio(FakeWords(), FakePainter(), self.d / "out"))
        for k in ("mode/current", "mode/ask"):
            w.layout_store.remove(k)
        w.show()
        self.qapp.processEvents()
        self.windows.append(w)
        return w

    @staticmethod
    def menus(w):
        return [a.text() for a in w.menuBar().actions() if a.menu() is not None]

    @staticmethod
    def file_items(w):
        return [a.text() for a in w.file_menu.actions() if not a.isSeparator()]

    @staticmethod
    def library_tabs(w):
        tabs = w.library_panel.tabs
        return [tabs.tabText(i) for i in range(tabs.count())]


class WithoutExtensionTest(Base):
    def test_window_opens_without_character_design(self):
        from atelier.app import modes
        os.environ[extensions.NO_BUNDLED_ENV] = "1"
        w = self.window()
        self.assertEqual(extensions.registered(), ())
        self.assertTrue(w.isVisible())
        self.assertNotIn(CHARA_MENU, self.menus(w))
        self.assertFalse(hasattr(w, "chara_menu"))
        self.assertEqual([t for t in self.file_items(w) if "キャラクター" in t], [])
        self.assertEqual(self.library_tabs(w), ["作品", "資料", "好み"])
        self.assertEqual(list(modes.MODES), ["illustrator", "logo"])
        self.assertEqual(list(w.mode_actions), ["illustrator", "logo"])
        self.assertEqual([b for b in modes.ModeDialog(w).buttons], ["illustrator", "logo"])
        self.assertEqual(w.studio_hooks, [])
        # 表情差分を持つ拡張が無いので、スタンプの項目も出さない。直に呼んでも、知らせを出して終わる
        self.assertNotIn("表情差分をまとめてスタンプにする…", [a.text() for a in w.logo_menu.actions()])
        said = []
        with mock.patch.object(w, "notify", lambda *a, **k: said.append(a)):
            w.stamp_from_expressions("line")
        self.assertEqual([a[0] for a in said], ["スタンプにできませんでした"])
        # モードを替えても、描く仕組みを作り直しても動く
        for key in modes.MODES:
            w.set_mode(key, tour=False)
            self.assertEqual(w.app_mode, key)
        w.set_mode("designer", tour=False)   # 前の回に覚えた、今は無いモードは初めのモードで開く
        self.assertEqual(w.app_mode, modes.DEFAULT)
        self.assertIsNone(w._studio_from_settings().character)
        w.library_panel.refresh()
        print(f"\n拡張なしのメニュー {len(self.menus(w))} 本: {'、'.join(self.menus(w))}")


class WithExtensionTest(Base):
    def test_load_bundled_registers_the_designers(self):
        extensions.load_bundled(again=True)   # 同梱の Designer 家族が登録される（中身の動作は test_bundled_extensions で見る）
        self.assertEqual([e.name for e in extensions.registered()],
                         ["logo-designer", "emblem-designer", "stamp-maker",
                          "3d-designer", "fashion", "virtual-designer"])
        w = self.window()
        self.assertNotIn(CHARA_MENU, self.menus(w))
        self.assertIn("ロゴデザイン", self.menus(w))

    def test_sample_extension_adds_a_mode(self):
        from atelier.app import modes

        class WithMode:
            name = "with-mode"

            def attach(self, window) -> None:
                modes.register("sample", dict(name="見本のモード", sub="見本", tip="見本のモードです", menus=(), hide_panels=()),
                               after="illustrator")
                window.add_mode("sample")

            def unload(self) -> None:
                modes.unregister("sample")

        ext = WithMode()
        extensions.register(ext)
        w = self.window()
        self.assertEqual(list(modes.MODES), ["illustrator", "sample", "logo"])
        self.assertIn("sample", w.mode_actions)
        extensions.unregister(ext)   # 外すと、足したモードも消える
        self.assertEqual(list(modes.MODES), ["illustrator", "logo"])

    def test_sample_extension_adds_one_menu(self):
        from PySide6.QtWidgets import QMenu
        os.environ[extensions.NO_BUNDLED_ENV] = "1"
        seen = []

        class Sample:
            name = "sample"

            def attach(self, window) -> None:
                window.sample_menu = QMenu("見本", window)
                window.sample_menu.addAction("見本の項目", lambda: seen.append(window))
                window.menuBar().addMenu(window.sample_menu)

        before = self.menus(self.window())
        sample = Sample()
        extensions.register(sample)
        extensions.register(sample)   # 2 回登録しても 1 つ
        self.assertEqual(extensions.registered(), (sample,))
        w = self.window()
        self.assertEqual(self.menus(w), before + ["見本"])
        w.sample_menu.actions()[0].trigger()
        self.assertEqual(seen, [w])

    def test_broken_extension_does_not_stop_the_window(self):
        os.environ[extensions.NO_BUNDLED_ENV] = "1"

        class Broken:
            name = "broken"

            def attach(self, window) -> None:
                raise RuntimeError("付けられない")

        extensions.register(Broken())
        err = io.StringIO()
        said = []
        from atelier.app.main_window import Window
        with redirect_stderr(err), mock.patch.object(Window, "notify", lambda _w, *a, **k: said.append(a)):
            w = self.window()
        self.assertTrue(w.isVisible())
        self.assertIn("broken", err.getvalue())        # 失敗は捨てずに stderr へ出す
        self.assertIn("付けられない", err.getvalue())
        # pythonw.exe では stderr は記録のファイルにしか行かないので、窓の知らせにも 1 回だけ出す
        self.assertEqual(len(said), 1, said)
        self.assertEqual(said[0][1], "error")
        self.assertIn("broken", said[0][2])
        self.assertIn("付けられない", said[0][2])

    def test_entry_points_load_and_skip_a_broken_one(self):
        class Good:
            name = "good"

            def attach(self, window) -> None:
                pass

        class Point:
            def __init__(self, name, value):
                self.name, self.value, self._value = name, name, value

            def load(self):
                if isinstance(self._value, Exception):
                    raise self._value
                return self._value

        points = [Point("bad", ImportError("読めない")), Point("cls", Good), Point("not-extension", object())]
        err = io.StringIO()
        with mock.patch("importlib.metadata.entry_points", lambda group: points if group == extensions.GROUP else []), \
                redirect_stderr(err):
            names = extensions.load_entry_points()
        self.assertEqual(names, ["good"])
        self.assertEqual([e.name for e in extensions.registered()], ["good"])
        self.assertIn("bad", err.getvalue())
        self.assertIn("not-extension", err.getvalue())


class LoadTest(unittest.TestCase):
    """読み込みの口（load_bundled、load_dropins、register、unregister）。窓は作らない"""

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.path = list(sys.path)
        self.modules = set(sys.modules)
        self.clear()

    def tearDown(self):
        self.clear()
        sys.path[:] = self.path
        for name in set(sys.modules) - self.modules:
            sys.modules.pop(name, None)
        self.tmp.cleanup()

    @staticmethod
    def clear():
        with redirect_stderr(io.StringIO()):
            for e in extensions.registered():
                extensions.unregister(e)
        extensions.take_failures()

    def bundled(self, *modules):
        """BUNDLED を見本の並びに替えて load_bundled を流し、stderr を返す"""
        err = io.StringIO()
        with mock.patch.object(extensions, "BUNDLED", modules), mock.patch.object(sys, "path", [str(self.d)] + sys.path), \
                redirect_stderr(err):
            extensions.load_bundled(again=True)
        return err.getvalue()

    def dropin(self, folder: str, name: str, module="atelier_extension.extension", bom=False):
        """拡張の置き場の 1 つのフォルダーに、name の拡張を置く"""
        top = self.d / "extensions" / folder
        pkg = top / module.split(".")[0]
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / f"{module.split('.')[-1]}.py").write_text(
            f"class E:\n    name = {name!r}\n\n    def attach(self, window):\n        pass\n\n\nEXTENSION = E()\n", encoding="utf-8")
        (top / extensions.MANIFEST).write_text(f'{{"module": "{module}"}}', encoding="utf-8-sig" if bom else "utf-8")
        return top

    def test_bundled_reports_an_import_error_inside_the_extension(self):
        """同梱の拡張の中の import の失敗（部品が無い、書き間違い）まで黙って捨てていた。
        飛ばすのは、同梱のモジュールそのものが無い配り方のときだけ"""
        (self.d / "inner_import_ext.py").write_text("import no_such_module_xyz  # noqa: F401\n", encoding="utf-8")
        err = self.bundled("inner_import_ext", "atelier.bundled.not_there.extension")
        self.assertEqual(extensions.registered(), ())
        self.assertIn("inner_import_ext", err)
        self.assertIn("no_such_module_xyz", err)
        self.assertNotIn("not_there", err)   # 同梱の無い配り方（本体だけ）は黙って飛ばす
        self.assertEqual([who for who, _how in extensions.take_failures()], ["inner_import_ext"])

    def test_bundled_checks_the_extension_shape(self):
        """entry points と置き場と同じく、同梱も name と attach を持つかを読むときに確かめる（窓を作るまで先送りしない）"""
        (self.d / "no_attach_ext.py").write_text("class X:\n    name = 'no-attach'\n\n\nEXTENSION = X()\n", encoding="utf-8")
        err = self.bundled("no_attach_ext")
        self.assertEqual(extensions.registered(), ())
        self.assertIn("no_attach_ext", err)
        self.assertIn("attach", err)

    def test_dropins_with_the_same_module_name_are_not_mixed(self):
        """2 つのフォルダーが同じモジュールの名前を使うと、2 つ目は sys.modules に残った 1 つ目を返し、黙って消えていた"""
        self.dropin("EmblemDesigner", "emblem-dropin")
        self.dropin("LogoDesigner", "logo-dropin")
        err = io.StringIO()
        with redirect_stderr(err):
            names = extensions.load_dropins(self.d / "extensions")
        self.assertEqual(names, ["emblem-dropin"])
        self.assertEqual([e.name for e in extensions.registered()], ["emblem-dropin"])
        self.assertIn("LogoDesigner", err.getvalue())
        self.assertIn("atelier_extension", err.getvalue())
        self.assertEqual([who for who, _how in extensions.take_failures()], ["LogoDesigner"])
        self.assertNotIn(str((self.d / "extensions" / "LogoDesigner").resolve()), sys.path)

    def test_dropin_manifest_with_bom_is_read(self):
        """Windows のメモ帳や PowerShell 5.1 で書いた extension.json は頭に BOM が付くことがあり、JSON として読めなかった"""
        self.dropin("BomDesigner", "bom-dropin", module="bom_extension.extension", bom=True)
        err = io.StringIO()
        with redirect_stderr(err):
            names = extensions.load_dropins(self.d / "extensions")
        self.assertEqual(names, ["bom-dropin"], err.getvalue())

    def test_failed_dropin_leaves_no_path(self):
        """読めなかったフォルダーの道が、起動の間ずっと sys.path に残っていた"""
        top = self.d / "extensions" / "Broken"
        top.mkdir(parents=True)
        (top / extensions.MANIFEST).write_text('{"module": "no_such_dropin_module"}', encoding="utf-8")
        err = io.StringIO()
        with redirect_stderr(err):
            names = extensions.load_dropins(self.d / "extensions")
        self.assertEqual(names, [])
        self.assertIn("no_such_dropin_module", err.getvalue())
        self.assertNotIn(str(top.resolve()), sys.path)

    def test_replacing_keeps_the_place(self):
        """製品の拡張が同梱と同じ name で入れ替わると、並びの最後に回り、メニューの位置が変わっていた"""
        def make(name, tag=""):
            return type(f"E{tag}", (), {"name": name, "attach": lambda self, window: None})()
        first, second, third = make("first"), make("second"), make("third")
        for e in (first, second, third):
            extensions.register(e)
        product = make("second", "product")
        extensions.register(product)
        self.assertEqual(extensions.registered(), (first, product, third))

    def test_unload_error_does_not_stop_unregister(self):
        """unload の失敗がそのまま外へ出て、続けて外す処理（試験の片付けなど）が途中で止まっていた"""
        class Bad:
            name = "bad"

            def attach(self, window) -> None:
                pass

            def unload(self) -> None:
                raise RuntimeError("外せない")

        bad = Bad()
        extensions.register(bad)
        err = io.StringIO()
        with redirect_stderr(err):
            extensions.unregister(bad)
        self.assertEqual(extensions.registered(), ())
        self.assertIn("外せない", err.getvalue())


class MouthTest(Base):
    """拡張が使う口（add_menu、guard、modes.add_menus、words）と、本体のメニューのツールチップ"""

    def setUp(self):
        super().setUp()
        os.environ[extensions.NO_BUNDLED_ENV] = "1"

    @staticmethod
    def sample(title="見本", mode=None, words=None, fail=None):
        from PySide6.QtWidgets import QMenu
        from atelier.app import modes

        class Sample:
            name = "sample"
            seen = []

            def attach(self, window) -> None:
                window.sample_menu = QMenu(title, window)
                act = window.sample_menu.addAction("見本の項目")
                act.setToolTip("見本の項目のツールチップ")
                act.triggered.connect(extensions.guard(window, "見本の項目…", lambda: self.press(window)))
                extensions.add_menu(window, window.sample_menu)
                if mode:
                    modes.add_menus(mode, (title,))

            def press(self, window):
                if fail is not None:
                    raise fail
                self.seen.append(window)

            def unload(self) -> None:
                if mode:
                    modes.remove_menus(mode, (title,))

        if words:
            Sample.words = words
        return Sample()

    def test_extension_menu_goes_before_logo_menu_and_shows_tips(self):
        """拡張のメニューが addMenu で「ヘルプ」の後ろに並び、項目のツールチップも出なかった"""
        extensions.register(self.sample())
        w = self.window()
        bar = self.menus(w)
        self.assertEqual(bar[bar.index("見本") + 1], "ロゴ・スタンプ")
        self.assertLess(bar.index("見本"), bar.index("ヘルプ"))
        self.assertIs(w.menu_extension_anchor, w.logo_menu.menuAction())
        self.assertTrue(w.sample_menu.toolTipsVisible())

    def test_extension_menu_can_join_an_existing_mode(self):
        """既にあるモード（ロゴ・エンブレム・スタンプ）に拡張のメニューを足す口が無く、モードを持たない拡張のメニューはどのモードでも出た"""
        from atelier.app import modes
        sample = self.sample(mode="logo")
        extensions.register(sample)
        w = self.window()
        act = w.sample_menu.menuAction()
        w.set_mode("illustrator", tour=False)
        self.assertFalse(act.isVisible())
        w.set_mode("logo", tour=False)
        self.assertTrue(act.isVisible())
        self.assertEqual(modes.MODES["logo"]["menus"], ("ロゴ・スタンプ", "見本"))
        extensions.unregister(sample)   # 外すと、足したメニューの名前もモードから消える
        self.assertEqual(modes.MODES["logo"]["menus"], ("ロゴ・スタンプ",))

    def test_guard_tells_a_failure_on_the_window(self):
        """項目を押したときの失敗が crash.log に書かれるだけで、画面には何も出なかった（押しても何も起きないように見えた）"""
        extensions.register(self.sample(fail=ImportError("核が見つかりません")))
        w = self.window()
        said, hooked = [], []
        with mock.patch.object(type(w), "notify", lambda _w, *a, **k: said.append(a)), \
                mock.patch.object(sys, "excepthook", lambda *a: hooked.append(a)), redirect_stderr(io.StringIO()):
            w.sample_menu.actions()[0].trigger()
            self.qapp.processEvents()
        self.assertEqual(hooked, [])
        self.assertEqual(len(said), 1, said)
        self.assertEqual(said[0][1], "error")
        self.assertIn("見本の項目", said[0][0])
        self.assertIn("核が見つかりません", said[0][2])

    def test_guard_runs_the_item(self):
        sample = self.sample()
        extensions.register(sample)
        w = self.window()
        w.sample_menu.actions()[0].trigger()
        self.assertEqual(sample.seen, [w])

    def test_load_failure_is_told_once(self):
        """起動のときに読めなかった拡張は、最初の窓で 1 回だけ知らせる（窓を開くたびに繰り返さない）"""
        with TemporaryDirectory() as td:
            Path(td, "broken_load_ext.py").write_text("raise RuntimeError('読み込みで落ちる')\n", encoding="utf-8")
            with mock.patch.object(extensions, "BUNDLED", ("broken_load_ext",)), mock.patch.object(sys, "path", [td] + sys.path), \
                    redirect_stderr(io.StringIO()):
                os.environ.pop(extensions.NO_BUNDLED_ENV, None)
                extensions.load_bundled(again=True)
        sys.modules.pop("broken_load_ext", None)
        from atelier.app.main_window import Window
        said = []
        with mock.patch.object(Window, "notify", lambda _w, *a, **k: said.append(a)):
            self.window()
            self.window()
        self.assertEqual(len(said), 1, said)
        self.assertIn("broken_load_ext", said[0][2])
        self.assertIn("読み込みで落ちる", said[0][2])

    def test_extension_words_are_translated(self):
        """拡張が自分の言葉を英語の表に足す口が無く、英語を選んでも拡張のメニューは日本語のままだった"""
        from atelier.ui import i18n
        extensions.register(self.sample(words={"見本": "Sample", "見本の項目": "Sample Item"}))
        w = self.window()
        try:
            i18n.translate_menus(w.menuBar(), "English")
            self.assertEqual(w.sample_menu.title(), "Sample")
            self.assertEqual(w.sample_menu.actions()[0].text(), "Sample Item")
            self.assertEqual(i18n.ja("Sample"), "見本")
        finally:
            i18n.EN.pop("見本", None)
            i18n.EN.pop("見本の項目", None)
            i18n._JA.clear()

    def test_modes_work_in_english(self):
        """英語を選ぶとメニューの見出しが英語になり、モードの出し分け（日本語の名前で引く）がどのメニューにも当たらず、
        どのモードでも全部のメニューが出ていた"""
        from atelier.ui import i18n
        extensions.register(self.sample(mode="logo", words={"見本": "Sample"}))
        w = self.window()
        try:
            i18n.translate_menus(w.menuBar(), "English")
            w.set_mode("illustrator", tour=False)
            self.assertFalse(w.sample_menu.menuAction().isVisible())
            self.assertFalse(w.logo_menu.menuAction().isVisible())
            self.assertTrue(w.finish_menu.menuAction().isVisible())
            w.set_mode("logo", tour=False)
            self.assertTrue(w.sample_menu.menuAction().isVisible())
            self.assertTrue(w.logo_menu.menuAction().isVisible())
            self.assertFalse(w.finish_menu.menuAction().isVisible())
        finally:
            i18n.EN.pop("見本", None)
            i18n._JA.clear()

    def test_every_menu_shows_its_tooltips(self):
        """AI・設定・選択範囲・ウィンドウ・配置・ヘルプのメニューは、項目に付けたツールチップが出なかった（toolTipsVisible が False のまま）"""
        from PySide6.QtWidgets import QApplication, QMenu
        w = self.window()
        for top in [a for a in w.menuBar().actions() if a.menu() is not None]:
            top.menu().aboutToShow.emit()   # 開くたびに作り直すメニューも、開いたときの形で見る
        subs = {m.menuAction(): m for m in QApplication.allWidgets() if isinstance(m, QMenu)}
        hidden = []

        def walk(menu, where):
            for a in menu.actions():
                plain = a.text().replace("&", "")
                if a.toolTip() not in ("", plain, plain.replace("...", "")) and not menu.toolTipsVisible():
                    hidden.append(f"{where} > {plain}")
                if a in subs:
                    walk(subs[a], f"{where} > {plain}")

        for top in w.menuBar().actions():
            if top in subs:
                walk(subs[top], top.text())
        self.assertEqual(hidden, [])


class InstallerPartTest(unittest.TestCase):
    def test_characterdesigner_part_takes_extension_setup_only(self):
        """インストーラーの選べる部品の CharacterDesigner は、Release の拡張だけの Setup（CharacterDesigner-Extension-Setup.exe）を取る。
        Python ごと入った単体の CharacterDesigner-Setup.exe を取ると、AtelIer の横にアプリがもう 1 つ入るため"""
        ps1 = (ROOT / "packaging" / "get-characterdesigner.ps1").read_text(encoding="utf-8")
        self.assertIn("-like '*Extension*Setup*.exe'", ps1)
        self.assertNotIn("-like '*Setup*.exe'", ps1)
        self.assertIn("repos/Maguro-JP/CharacterDesigner/releases/latest", ps1)
        nsi = (ROOT / "packaging" / "installer.nsi").read_text(encoding="utf-8")
        self.assertIn('Section "CharacterDesigner も入れる', nsi)   # 選べる部品として出し、既定で選ぶ（/o を付けない）
        self.assertNotIn('Section /o "CharacterDesigner', nsi)
        self.assertIn("get-characterdesigner.ps1", nsi)


if __name__ == "__main__":
    unittest.main()
