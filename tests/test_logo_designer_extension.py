"""同梱のロゴデザイン（atelier/bundled/logo_designer/extension.py）が、本物の窓の中で押して最後まで動くこと。

見るのは、メニューの置き場（「ロゴ・スタンプ」の隣、ロゴ・エンブレム・スタンプのモードでだけ出す）、項目のツールチップが出ること、
保存の答え（書けた所を状態の文字に出す、書けない所は警告で理由を出す）、欄の見出しとツールチップ、
入力の誤りを欄の見出しの語で出すこと、英語に切り替えたときの言葉、閉じた窓が溜まらないこと。
核（logo_core）の絵の形は tests/test_logo_designer_triangle.py と tests/test_logo_initials.py で見る。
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

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QLineEdit,  # noqa: E402
                               QMessageBox, QPushButton, QSpinBox)

from atelier import extensions  # noqa: E402
from tests.test_editing import app  # noqa: E402

MENU = "ロゴデザイン"
ITEM = "ロゴを作る…"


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
        return self.w.logo_designer_menu.actions()[0]

    def open_dialog(self):
        """メニューの項目を押して窓を開く（exec は止めずに返すよう差し替え、開いた窓を拾う）"""
        from atelier.bundled.logo_designer import extension as ext
        opened = []

        def fake_exec(dlg):
            opened.append(dlg)
            dlg.show()
            return 0
        with mock.patch.object(QDialog, "exec", fake_exec):
            self.item().trigger()
        self.assertEqual(len(opened), 1)
        dlg = opened[0]
        self.assertIsInstance(dlg, ext.LogoDialog)
        self.qapp.processEvents()
        self.addCleanup(lambda: dlg.close() if not _deleted(dlg) else None)
        return dlg


def _deleted(widget) -> bool:
    try:
        widget.objectName()
        return False
    except RuntimeError:
        return True


def _button(dlg, text):
    return next(b for b in dlg.findChildren(QPushButton) if b.text() == text)


class MenuTest(Base):
    def test_menu_sits_next_to_logo_stamp_not_after_help(self):
        """ヘルプの右に付けると、幅の狭い窓でメニューバーからはみ出して見えなかった。ロゴを作るもう 1 つの入口の
        「ロゴ・スタンプ」のすぐ前に置く（ほかの拡張のメニューが間に入っても前に並ぶ）"""
        menus = self.menus()
        self.assertLess(menus.index(MENU), menus.index("ロゴ・スタンプ"), menus)
        self.assertLess(menus.index(MENU), menus.index("ヘルプ"), menus)
        self.assertGreater(menus.index(MENU), menus.index("AI"), menus)

    def test_menu_shows_item_tooltips(self):
        self.assertTrue(self.w.logo_designer_menu.toolTipsVisible())
        self.assertEqual(self.item().text(), ITEM)
        self.assertTrue(self.item().toolTip())

    def test_menu_follows_the_logo_mode(self):
        """ロゴ・エンブレム・スタンプのモードでだけ出す。ほかのモードでは隠し、メニューの数を増やさない"""
        from atelier.app import modes
        act = self.w.logo_designer_menu.menuAction()
        self.w.set_mode("illustrator", tour=False)
        self.assertFalse(act.isVisible())
        self.w.set_mode("logo", tour=False)
        self.assertTrue(act.isVisible())
        self.assertIn(MENU, modes.MODES["logo"]["menus"])
        self.assertEqual(list(modes.MODES)[:2], ["illustrator", "logo"])   # モードの並びは変えない
        for e in extensions.registered():
            extensions.unregister(e)   # 外すと、本体のモードは元の形に戻る
        self.assertNotIn(MENU, modes.MODES["logo"]["menus"])
        self.assertIn("ロゴ・スタンプ", modes.MODES["logo"]["menus"])

    def test_second_window_does_not_add_the_menu_twice_to_the_mode(self):
        from atelier.app import modes
        other = self.window()
        self.addCleanup(lambda: (setattr(other, "dirty", False), setattr(other, "closing_checked", True), other.close()))
        self.assertEqual(modes.MODES["logo"]["menus"].count(MENU), 1)

    def test_item_says_why_when_the_dialog_cannot_open(self):
        """核が読めないなどで窓を開けないとき、押しても何も起きないように見せず、窓の知らせで理由を出す"""
        from atelier.bundled.logo_designer import extension as ext
        said, leaked = [], []
        with mock.patch.object(ext, "load_core", side_effect=ImportError("logo_core.py が見つかりません")), \
                mock.patch.object(self.w, "notify", lambda *a, **k: said.append(a)), \
                mock.patch.object(sys, "excepthook", lambda *a: leaked.append(a[1])):
            self.item().trigger()
            self.qapp.processEvents()
        self.assertEqual(leaked, [])
        self.assertEqual(said, [("ロゴを作れません", "error", "logo_core.py が見つかりません")])

    def test_item_opens_a_dialog_that_is_deleted_when_closed(self):
        """開くたびに作る窓なので、閉じたら消す（残すと開いた数だけ窓の子に溜まった）"""
        dlg = self.open_dialog()
        self.assertTrue(dlg.testAttribute(Qt.WA_DeleteOnClose))
        _button(dlg, "閉じる").click()
        self.qapp.processEvents()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertTrue(_deleted(dlg))

    def test_english_menu_and_dialog(self):
        """英語に切り替えると、本体のメニューと同じく拡張のメニュー・項目・窓の見出しとボタンも英語になる"""
        from atelier.ui import i18n
        i18n.translate_menus(self.w.menuBar(), "English")
        self.assertIn("Logo Design", self.menus())
        self.assertEqual(self.item().text(), "Create Logo…")
        dlg = self.open_dialog()
        i18n.translate_widgets(dlg, "English")
        form = dlg.findChild(QFormLayout)
        labels = [form.itemAt(i, QFormLayout.LabelRole).widget().text() for i in range(form.rowCount())]
        self.assertEqual(labels, ["Brand Name", "Tagline", "Shape", "Style", "Layout", "Main Color",
                                  "Accent Color", "Text Color", "Background Color", "Size"])
        self.assertEqual(sorted(b.text() for b in dlg.findChildren(QPushButton)),
                         ["Close", "Save as PNG…", "Save as SVG…"])
        self.assertEqual(dlg.windowTitle(), "Create Logo")
        for w in dlg.findChildren(QPushButton) + [form.itemAt(i, QFormLayout.FieldRole).widget() for i in range(form.rowCount())]:
            self.assertFalse(any("぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in w.toolTip()), w.toolTip())


class SaveTest(Base):
    def save(self, dlg, label, target):
        """保存のボタンを押す。出た警告と、スロットから外へ漏れた例外（crash.log に行くだけで画面に出ない物）を返す"""
        warns, leaked = [], []
        with mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), "")), \
                mock.patch.object(QMessageBox, "warning", lambda *a, **k: warns.append(a[1:3])), \
                mock.patch.object(sys, "excepthook", lambda *a: leaked.append(a[1])):
            _button(dlg, label).click()
            self.qapp.processEvents()
        return warns, leaked

    def test_saving_svg_where_it_cannot_be_written_warns(self):
        dlg = self.open_dialog()
        blocker = self.d / "afile"
        blocker.write_text("x")
        warns, leaked = self.save(dlg, "SVGで保存…", blocker / "logo.svg")
        self.assertEqual(leaked, [])
        self.assertEqual(len(warns), 1, warns)
        self.assertEqual(warns[0][0], "ロゴを作れません")
        self.assertIn(str(blocker / "logo.svg"), warns[0][1])

    def test_saving_png_where_it_cannot_be_written_warns(self):
        dlg = self.open_dialog()
        blocker = self.d / "afile"
        blocker.write_text("x")
        warns, leaked = self.save(dlg, "PNGで保存…", blocker / "logo.png")
        self.assertEqual(leaked, [])
        self.assertEqual(len(warns), 1, warns)
        self.assertEqual(warns[0][0], "ロゴを作れません")
        self.assertIn(str(blocker / "logo.png"), warns[0][1])

    def test_saved_svg_says_where(self):
        dlg = self.open_dialog()
        out = self.d / "ok.svg"
        warns, leaked = self.save(dlg, "SVGで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        self.assertTrue(out.read_text(encoding="utf-8").lstrip().startswith("<svg"))
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")

    def test_saved_png_says_where(self):
        dlg = self.open_dialog()
        out = self.d / "ok.png"
        warns, leaked = self.save(dlg, "PNGで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        img = QImage(str(out))
        self.assertEqual((img.width(), img.height()), (512, 512))
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")

    def test_cancelling_the_file_dialog_saves_nothing(self):
        dlg = self.open_dialog()
        warns, leaked = self.save(dlg, "SVGで保存…", "")
        self.assertEqual((warns, leaked), ([], []))
        self.assertEqual(dlg.status.text(), "")


class FormTest(Base):
    def test_labels_carry_no_explanation_and_every_input_has_a_tooltip(self):
        """書き方の説明は見出しではなくツールチップに出す"""
        dlg = self.open_dialog()
        form = dlg.findChild(QFormLayout)
        labels = [form.itemAt(i, QFormLayout.LabelRole).widget().text() for i in range(form.rowCount())]
        self.assertEqual(labels, ["ブランド名", "タグライン", "形", "スタイル", "レイアウト", "メイン色",
                                  "アクセント色", "文字色", "背景色", "大きさ"])
        fields = [form.itemAt(i, QFormLayout.FieldRole).widget() for i in range(form.rowCount())]
        for f in fields:
            self.assertIsInstance(f, (QLineEdit, QComboBox, QSpinBox))
            self.assertTrue(f.toolTip(), type(f).__name__)
        self.assertIn("transparent", dlg.background.toolTip())
        for b in dlg.findChildren(QPushButton):
            self.assertTrue(b.toolTip(), b.text())

    def test_shape_and_style_choices_are_told_apart(self):
        """形の badge（二重円）とスタイルの badge（縁取り）が、同じ「バッジ」の見出しで並ばない"""
        dlg = self.open_dialog()
        form = dlg.findChild(QFormLayout)
        shape, style = (form.itemAt(i, QFormLayout.FieldRole).widget() for i in (2, 3))
        shapes = {shape.itemText(i) for i in range(shape.count())}
        styles = {style.itemText(i) for i in range(style.count())}
        self.assertEqual(shapes & styles, set())

    def test_input_errors_use_the_field_labels(self):
        """入力の誤りは、画面の見出しの語で出す（core の内部の鍵 primary・brand などで出すと、どの欄か引けなかった）"""
        dlg = self.open_dialog()
        form = dlg.findChild(QFormLayout)
        field = {form.itemAt(i, QFormLayout.LabelRole).widget().text(): form.itemAt(i, QFormLayout.FieldRole).widget()
                 for i in range(form.rowCount())}
        cases = (("メイン色", "blue"), ("アクセント色", "x"), ("文字色", "#12"), ("背景色", "none"),
                 ("ブランド名", ""), ("ブランド名", "A" * 31), ("タグライン", "B" * 61))
        for label, value in cases:
            with self.subTest(label=label, value=value):
                field[label].setText(value)
                self.qapp.processEvents()
                said = dlg.status.text()
                self.assertTrue(said.startswith(label), said)
                for key in ("primary", "accent", "text_color", "background", "brand", "tagline"):
                    self.assertNotIn(key, said)
                self.assertTrue(dlg.preview.pixmap().isNull())
                field[label].setText({"ブランド名": "AtelIer", "タグライン": ""}.get(label, "#2563eb"))
                self.assertEqual(dlg.status.text(), "")

    def test_widget_methods_are_not_hidden_by_fields(self):
        """size・style・layout を欄の名前に使うと、窓の大きさを測る道具が dlg.size() などで落ちた"""
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QLayout, QStyle
        dlg = self.open_dialog()
        self.assertIsInstance(dlg.size(), QSize)
        self.assertIsInstance(dlg.style(), QStyle)
        self.assertIsInstance(dlg.layout(), QLayout)
        from atelier.ui import window_fit
        window_fit.fit(dlg)


if __name__ == "__main__":
    unittest.main()
