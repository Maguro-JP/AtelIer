"""同梱のバーチャルデザイン（atelier/bundled/virtual_designer/extension.py）が、本物の窓の中で押して最後まで動くこと。

見るのは、メニューの置き場（「ロゴ・スタンプ」の前、自分のモードでだけ出す）と項目のツールチップ、窓の題と「閉じる」の置き場、
低い画面でも欄が読める大きさで出ること（欄は流す枠に入れる）、3 つのタブの保存の答え（書けた所を状態の文字に出す、
書けない所は警告で理由を出す）、空間のタブの「追加」「削除」が選んだ物で動くこと、入力の誤りを欄の見出しの語で出すこと、
開いたときの値が core の既定と同じこと、core を素の名前で sys.modules に入れないこと、英語に切り替えたときの言葉。
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QLineEdit,  # noqa: E402
                               QMessageBox, QPushButton, QScrollArea, QSpinBox)

from atelier import extensions  # noqa: E402
from tests.test_editing import app  # noqa: E402

MENU = "バーチャルデザイン"
ITEM = "アバター・空間・道具を作る…"
PACKAGE = ROOT / "atelier" / "bundled" / "virtual_designer"
BARE = ("vd_common", "item_core", "avatar_core", "space_core")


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
        for e in extensions.registered():
            extensions.unregister(e)
        extensions.load_bundled(again=True)
        self.w = self.window()

    def tearDown(self):
        self.w.dirty = False
        self.w.closing_checked = True
        self.w.close()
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
        return w

    def menus(self):
        return [a.text() for a in self.w.menuBar().actions() if a.menu() is not None]

    def item(self):
        """拡張のメニューの項目（英語に換えたあとも同じ物を引けるよう、見出しではなく並びで引く）"""
        return self.w.virtual_designer_menu.actions()[0]

    def open_dialog(self):
        """メニューの項目を押して窓を開く（exec は止めずに返すよう差し替え、開いた窓を拾う）"""
        from atelier.bundled.virtual_designer import extension as ext
        opened = []

        def fake_exec(dlg):
            opened.append(dlg)
            dlg.show()
            return 0
        with mock.patch.object(QDialog, "exec", fake_exec):
            self.item().trigger()
        self.assertEqual(len(opened), 1)
        dlg = opened[0]
        self.assertIsInstance(dlg, ext.VirtualDesignerDialog)
        self.qapp.processEvents()
        self.addCleanup(lambda: dlg.close() if not _deleted(dlg) else None)
        return dlg


def _deleted(widget) -> bool:
    try:
        widget.objectName()
        return False
    except RuntimeError:
        return True


def _shown_button(dlg, text):
    """今のタブで見えているボタン（タブの中のボタンは、隠れたタブの物を拾わない）"""
    found = [b for b in dlg.findChildren(QPushButton) if b.text() == text and b.isVisible()]
    assert len(found) == 1, (text, len(found))
    return found[0]


def _fields(widget):
    """入力の欄（一覧の中の部品や、選ぶ欄・数の欄の中の文字の欄は数えない）"""
    out = []
    for f in widget.findChildren(QComboBox) + widget.findChildren(QLineEdit) + \
            widget.findChildren(QSpinBox) + widget.findChildren(QDoubleSpinBox):
        if isinstance(f, QLineEdit) and isinstance(f.parent(), (QComboBox, QSpinBox, QDoubleSpinBox)):
            continue
        if f.isVisible():
            out.append(f)
    return out


class MenuTest(Base):
    def test_menu_sits_before_logo_stamp_not_after_help(self):
        """ヘルプの右に付けると、幅の狭い窓でメニューバーからはみ出して見えなかった。拡張のメニューの置き場の
        「ロゴ・スタンプ」の前に置く"""
        menus = self.menus()
        self.assertLess(menus.index(MENU), menus.index("ロゴ・スタンプ"), menus)
        self.assertLess(menus.index(MENU), menus.index("ヘルプ"), menus)
        self.assertGreater(menus.index(MENU), menus.index("AI"), menus)

    def test_menu_shows_item_tooltips(self):
        """項目の説明はツールチップに入れている。メニューの toolTipsVisible が False（QMenu の既定）では出なかった"""
        self.assertTrue(self.w.virtual_designer_menu.toolTipsVisible())
        self.assertEqual(self.item().text(), ITEM)
        self.assertTrue(self.item().toolTip())

    def test_menu_follows_its_own_mode(self):
        """どのモードでも出すと上のメニューが増え続けた。合う本体のモードが無いので自分のモードを足し、そこでだけ出す"""
        from atelier.app import modes
        act = self.w.virtual_designer_menu.menuAction()
        self.assertIn(MENU, modes.all_menus())
        for key in ("illustrator", "logo"):
            self.w.set_mode(key, tour=False)
            self.assertFalse(act.isVisible(), key)
        self.w.set_mode("virtual", tour=False)
        self.assertTrue(act.isVisible())
        self.assertEqual(self.w.app_mode, "virtual")
        self.assertIn("virtual", self.w.mode_actions)
        self.assertEqual(list(modes.MODES)[:2], ["illustrator", "logo"])   # 本体のモードの並びは変えない
        for e in extensions.registered():
            extensions.unregister(e)   # 外すと、足したモードも消える
        self.assertNotIn("virtual", modes.MODES)

    def test_second_window_keeps_one_mode(self):
        from atelier.app import modes
        other = self.window()
        self.addCleanup(lambda: (setattr(other, "dirty", False), setattr(other, "closing_checked", True), other.close()))
        self.assertEqual(list(modes.MODES).count("virtual"), 1)
        self.assertIn("virtual", other.mode_actions)

    def test_item_says_why_when_the_dialog_cannot_open(self):
        """核が読めないなどで窓を開けないとき、押しても何も起きないように見せず、窓の知らせで理由を出す"""
        from atelier.bundled.virtual_designer import extension as ext
        said, leaked = [], []
        with mock.patch.object(ext, "load_cores", side_effect=ImportError("avatar_core.py が見つかりません")), \
                mock.patch.object(self.w, "notify", lambda *a, **k: said.append(a)), \
                mock.patch.object(sys, "excepthook", lambda *a: leaked.append(a[1])):
            self.item().trigger()
            self.qapp.processEvents()
        self.assertEqual(leaked, [])
        self.assertEqual(said, [("アバター・空間・道具を作れません", "error", "avatar_core.py が見つかりません")])


class DialogTest(Base):
    def test_title_matches_the_item_and_close_sits_at_the_end_of_the_save_row(self):
        """窓の題はメニューの項目（「…」を取った物）にする。「閉じる」は保存のボタンの行の右端に置く
        （窓の幅いっぱいの別の行にあると、ほかの同梱の窓と形が違った）"""
        dlg = self.open_dialog()
        self.assertEqual(dlg.windowTitle(), "アバター・空間・道具を作る")
        close = _shown_button(dlg, "閉じる")
        svg = _shown_button(dlg, "SVGで保存…")
        png = _shown_button(dlg, "PNGで保存…")
        top = lambda b: b.mapTo(dlg, b.rect().topLeft())   # noqa: E731
        self.assertEqual(top(close).y(), top(svg).y())
        self.assertGreater(top(close).x(), top(png).x())
        self.assertLess(close.width(), dlg.width() / 2)

    def test_closed_dialog_is_deleted(self):
        """開くたびに作る窓なので、閉じたら消す（残すと開いた数だけ窓の子に溜まった）"""
        dlg = self.open_dialog()
        self.assertTrue(dlg.testAttribute(Qt.WA_DeleteOnClose))
        _shown_button(dlg, "閉じる").click()
        self.qapp.processEvents()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertTrue(_deleted(dlg))

    def test_fields_stay_readable_on_low_screens(self):
        """窓の最小の高さが 1140 あり、画面に収めると欄の高さだけが削られて文字が読めなかった（1080p で 18px、768 で 6px）。
        欄は流す枠に入れ、どの高さでも欄が要る高さのまま出て、最後の欄まで流して届くこと"""
        from atelier.ui import window_fit
        for height in (1040, 800, 728):
            with self.subTest(height=height), \
                    mock.patch.object(window_fit, "available", lambda w, h=height: QRect(0, 0, 1920, h)):
                dlg = self.open_dialog()
                window_fit.fit(dlg)
                self.qapp.processEvents()
                self.assertLessEqual(dlg.frameGeometry().height(), height)
                for i in range(dlg.tabs.count()):
                    dlg.tabs.setCurrentIndex(i)
                    self.qapp.processEvents()
                    tab = dlg.tabs.widget(i)
                    fields = _fields(tab)
                    self.assertGreater(len(fields), 8)
                    crushed = [(type(f).__name__, f.height(), f.minimumSizeHint().height()) for f in fields
                               if f.height() < f.minimumSizeHint().height() or f.width() < f.minimumSizeHint().width()]
                    self.assertEqual(crushed, [], dlg.tabs.tabText(i))
                    w, h = tab.preview_size
                    self.assertGreaterEqual(tab.preview.height(), h)
                    self.assertGreaterEqual(tab.preview.width(), w)
                    scroll = next(s for s in tab.findChildren(QScrollArea) if s.isVisible())
                    last = fields[-1] if fields[-1].parent() is not None else fields[-2]
                    scroll.ensureWidgetVisible(last)
                    self.qapp.processEvents()
                    at = last.mapTo(scroll.viewport(), last.rect().topLeft())
                    self.assertTrue(scroll.viewport().rect().contains(QRect(at, last.size())), dlg.tabs.tabText(i))
                dlg.close()
                self.qapp.processEvents()

    def test_widget_methods_are_not_hidden_by_fields(self):
        """size・window を欄の名前に使うと、QWidget の size()・window() が隠れ、大きさを測る道具が落ちた"""
        from PySide6.QtCore import QSize
        dlg = self.open_dialog()
        for i in range(dlg.tabs.count()):
            tab = dlg.tabs.widget(i)
            self.assertIsInstance(tab.size(), QSize)
            self.assertIs(tab.window(), dlg)

    def test_opening_values_are_the_core_defaults(self):
        """開いたときの値が core の既定と食い違い、髪の無いアバターと窓の無い部屋で開いていた"""
        dlg = self.open_dialog()
        for tab in (dlg.avatar_tab, dlg.item_tab, dlg.space_tab):
            spec = tab.spec()
            for key, value in tab.core.DEFAULTS.items():
                if key in ("format", "items"):
                    continue
                with self.subTest(tab=type(tab).__name__, key=key):
                    self.assertEqual(spec[key], value)


class CoreLoadTest(Base):
    def test_cores_are_not_put_in_sys_modules_under_bare_names(self):
        """core を vd_common・avatar_core などの素の名前で sys.modules に入れると、拡張の置き場の VirtualDesigner の
        同じ名前の物とぶつかった。窓を開くたびに読み直して入れ替えもしない"""
        first = self.open_dialog()
        cores = (first.avatar_tab.core, first.space_tab.core, first.item_tab.core)
        for name in BARE:
            mod = sys.modules.get(name)
            if mod is not None:
                self.assertNotIn(PACKAGE.as_posix(), Path(getattr(mod, "__file__", "") or "").resolve().as_posix(), name)
        for core in cores:
            self.assertEqual(Path(core.__file__).resolve().parent, PACKAGE.resolve())
        first.close()
        second = self.open_dialog()
        self.assertEqual((second.avatar_tab.core, second.space_tab.core, second.item_tab.core), cores)

    def test_same_named_modules_elsewhere_are_not_picked_up(self):
        """sys.path の上に同じ名前（vd_common など）の別の物があっても、パッケージの中の core を使う"""
        prefix = "atelier.bundled.virtual_designer."
        with TemporaryDirectory() as td:
            for name in BARE:
                Path(td, f"{name}.py").write_text("raise RuntimeError('置き場の別の物を読んだ')\n", encoding="utf-8")
            saved = {k: v for k, v in sys.modules.items() if k.startswith(prefix) and k.endswith(("_core", "_common"))}
            for k in saved:
                del sys.modules[k]
            self.addCleanup(sys.modules.update, saved)
            with mock.patch.object(sys, "path", [td] + sys.path):
                dlg = self.open_dialog()
        self.assertTrue(dlg.avatar_tab.current_svg().lstrip().startswith("<svg"))
        self.assertTrue(dlg.space_tab.current_svg().lstrip().startswith("<svg"))
        self.assertEqual(Path(dlg.item_tab.core.__file__).resolve().parent, PACKAGE.resolve())


class SaveTest(Base):
    # (タブの番号, 作れないときの見出し, PNG の大きさ)
    TABS = ((0, "アバターを作れません", (512, 512)), (1, "空間を作れません", (512, 384)), (2, "道具を作れません", (512, 512)))

    def save(self, dlg, label, target):
        """保存のボタンを押す。出た警告と、スロットから外へ漏れた例外（crash.log に行くだけで画面に出ない物）を返す"""
        warns, leaked = [], []
        with mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), "")), \
                mock.patch.object(QMessageBox, "warning", lambda *a, **k: warns.append(a[1:3])), \
                mock.patch.object(sys, "excepthook", lambda *a: leaked.append(a[1])):
            _shown_button(dlg, label).click()
            self.qapp.processEvents()
        return warns, leaked

    def test_saving_where_it_cannot_be_written_warns(self):
        """書けない所へ保存すると、SVG は例外が crash.log に行くだけ、PNG は save の False を見ずに黙っていた"""
        dlg = self.open_dialog()
        blocker = self.d / "afile"
        blocker.write_text("x")
        for index, failed, _size in self.TABS:
            dlg.tabs.setCurrentIndex(index)
            self.qapp.processEvents()
            for label, ext in (("SVGで保存…", "svg"), ("PNGで保存…", "png")):
                with self.subTest(tab=index, kind=ext):
                    target = blocker / f"out.{ext}"
                    warns, leaked = self.save(dlg, label, target)
                    self.assertEqual(leaked, [])
                    self.assertEqual(len(warns), 1, warns)
                    self.assertEqual(warns[0][0], failed)
                    self.assertIn(str(target), warns[0][1])
                    self.assertFalse(dlg.tabs.currentWidget().status.text().startswith("保存しました"))

    def test_saved_files_say_where(self):
        """保存できたら、どこに書いたかを状態の文字に出す（何も出さないと、保存できたのか分からなかった）"""
        dlg = self.open_dialog()
        for index, _failed, size in self.TABS:
            dlg.tabs.setCurrentIndex(index)
            self.qapp.processEvents()
            tab = dlg.tabs.currentWidget()
            with self.subTest(tab=index, kind="svg"):
                out = self.d / f"tab{index}.svg"
                self.assertEqual(self.save(dlg, "SVGで保存…", out), ([], []))
                self.assertTrue(out.read_text(encoding="utf-8").lstrip().startswith("<svg"))
                self.assertEqual(tab.status.text(), f"保存しました: {out}")
            with self.subTest(tab=index, kind="png"):
                out = self.d / f"tab{index}.png"
                self.assertEqual(self.save(dlg, "PNGで保存…", out), ([], []))
                img = QImage(str(out))
                self.assertEqual((img.width(), img.height()), size)
                self.assertEqual(tab.status.text(), f"保存しました: {out}")

    def test_cancelling_the_file_dialog_saves_nothing(self):
        dlg = self.open_dialog()
        self.assertEqual(self.save(dlg, "SVGで保存…", ""), ([], []))
        self.assertEqual(dlg.avatar_tab.status.text(), "")


class SpaceTest(Base):
    def space(self):
        dlg = self.open_dialog()
        dlg.tabs.setCurrentWidget(dlg.space_tab)
        self.qapp.processEvents()
        return dlg, dlg.space_tab

    def remove_all(self, dlg, tab):
        while tab.placements:
            _shown_button(dlg, "削除").click()
            self.qapp.processEvents()

    @staticmethod
    def choose(tab, key):
        tab.p_item.setCurrentIndex(tab.p_item.findData(key))

    def test_add_places_the_item_chosen_in_the_editor(self):
        """「追加」は「置く物」で選んだ物を足す。前は何を選んでもいつも椅子を足した"""
        dlg, tab = self.space()
        self.remove_all(dlg, tab)
        self.choose(tab, "tv")
        _shown_button(dlg, "追加").click()
        self.qapp.processEvents()
        self.assertEqual([p["item"] for p in tab.placements], ["tv"])
        self.choose(tab, "bed")
        _shown_button(dlg, "追加").click()
        self.qapp.processEvents()
        self.assertEqual(tab.placements[-1]["item"], "bed")
        self.assertEqual(tab.list.currentRow(), len(tab.placements) - 1)   # 足した物を選んだ状態にする

    def test_remove_is_disabled_when_nothing_is_placed_and_the_editor_feeds_add(self):
        """配置が 0 個のとき、「削除」は押せない。欄は「追加」で置く物の形を決めるので、変えた値で足す
        （前は x を変えても削除を押しても、何も起きず何も知らせなかった）"""
        dlg, tab = self.space()
        remove = _shown_button(dlg, "削除")
        self.assertTrue(remove.isEnabled())
        self.remove_all(dlg, tab)
        self.assertFalse(remove.isEnabled())
        tab.p_x.setValue(77)
        tab.p_flip.setChecked(True)
        _shown_button(dlg, "追加").click()
        self.qapp.processEvents()
        self.assertEqual(len(tab.placements), 1)
        self.assertEqual((tab.placements[0]["x"], tab.placements[0]["flip"]), (77, True))
        self.assertTrue(remove.isEnabled())

    def test_editing_the_selected_row_changes_only_that_row(self):
        dlg, tab = self.space()
        before = [dict(p) for p in tab.placements]
        tab.list.setCurrentRow(1)
        tab.p_x.setValue(12)
        self.assertEqual(tab.placements[1]["x"], 12)
        self.assertEqual(tab.placements[0], before[0])


class ErrorWordsTest(Base):
    def said(self, tab, field, value, good):
        field.setText(value)
        self.qapp.processEvents()
        text = tab.status.text()
        empty = tab.preview.pixmap().isNull()
        field.setText(good)
        self.qapp.processEvents()
        self.assertEqual(tab.status.text(), "")
        return text, empty

    def test_input_errors_use_the_field_labels(self):
        """入力の誤りを core の内部の鍵（skin、background2、items[0].main など）で出すと、どの欄か見出しから引けなかった"""
        dlg = self.open_dialog()
        a, s, i = dlg.avatar_tab, dlg.space_tab, dlg.item_tab
        cases = ((a, a.skin, "肌の色"), (a, a.hair_color, "髪の色"), (a, a.eye_color, "瞳の色"),
                 (a, a.outfit_color, "服の色"), (a, a.outfit_accent, "服の差し色"),
                 (a, a.background, "背景色"), (a, a.background2, "背景色2"),
                 (i, i.main, "メイン色"), (i, i.accent, "差し色"), (i, i.background2, "背景色2"),
                 (s, s.wall_color, "壁の色"), (s, s.floor_color, "床の色"),
                 (s, s.p_main, "1 つ目の配置のメイン色"), (s, s.p_accent, "1 つ目の配置の差し色"))
        for tab, field, label in cases:
            with self.subTest(label=label):
                dlg.tabs.setCurrentWidget(tab)
                tab.list.setCurrentRow(0) if tab is s else None
                good = field.text()
                text, empty = self.said(tab, field, "あか", good)
                self.assertTrue(text.startswith(label + "は"), text)
                for key in ("skin", "hair_color", "eye_color", "outfit", "background", "main", "accent",
                            "wall_color", "floor_color", "items["):
                    self.assertNotIn(key, text)
                self.assertTrue(empty)

    def test_names_cannot_be_typed_past_the_limit(self):
        """名前の欄は打てる上限が 32767 文字のままで、31 文字目で誤りが出た。core の上限（30 文字）で止める"""
        dlg = self.open_dialog()
        for tab in (dlg.avatar_tab, dlg.space_tab, dlg.item_tab):
            self.assertEqual(tab.name.maxLength(), 30)
            tab.name.setText("あ" * 31)
            self.qapp.processEvents()
            self.assertEqual(tab.status.text(), "")


class EnglishTest(Base):
    def test_english_menu_and_dialog(self):
        """英語に切り替えると、本体のメニューと同じく拡張のメニュー・項目・窓の題・タブ・ボタンも英語になる"""
        from atelier.ui import i18n
        i18n.translate_menus(self.w.menuBar(), "English")
        self.assertIn("Virtual Design", self.menus())
        self.assertEqual(self.item().text(), "Create Avatars, Spaces and Items…")
        dlg = self.open_dialog()
        i18n.translate_widgets(dlg, "English")
        self.assertEqual(dlg.windowTitle(), "Create Avatars, Spaces and Items")
        self.assertEqual([dlg.tabs.tabText(i) for i in range(2)], ["Avatar", "Space"])
        self.assertEqual(sorted(b.text() for b in dlg.findChildren(QPushButton) if b.isVisible()),
                         ["Close", "Save as PNG…", "Save as SVG…"])
        jp = lambda s: any("぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in s)   # noqa: E731
        for b in dlg.findChildren(QPushButton):
            self.assertFalse(jp(b.text()) or jp(b.toolTip()), (b.text(), b.toolTip()))


if __name__ == "__main__":
    unittest.main()
