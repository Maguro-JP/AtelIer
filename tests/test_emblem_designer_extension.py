"""同梱のエンブレムデザイン（atelier/bundled/emblem_designer/extension.py）が、本物の窓の中で押して最後まで動くこと。

見るのは、メニューの置き場（「ロゴ・スタンプ」の前、ロゴ・エンブレム・スタンプのモードでだけ出す）、項目のツールチップが出ること、
窓を開けないときの知らせ、保存の答え（書けた所を状態の文字に出す、書けない所は警告で理由を出す）、欄の見出しとツールチップ、
入力の誤りを欄の見出しの語の日本語で出すこと、英語に切り替えたときの言葉、閉じた窓が溜まらないこと。
核（emblem_core）の絵は tests/test_emblem_designer_text_fit.py・test_emblem_designer_crest.py・test_emblem_designer_initials.py で見る。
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

MENU = "エンブレムデザイン"
ITEM = "エンブレムを作る…"
FAILED = "エンブレムを作れません"
LABELS = ["名前", "モットー", "紋章の形", "スタイル", "レイアウト", "メイン色", "アクセント色", "文字色", "背景色", "大きさ"]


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
        return self.w.emblem_designer_menu.actions()[0]

    def open_dialog(self):
        """メニューの項目を押して窓を開く（exec は止めずに返すよう差し替え、開いた窓を拾う）"""
        from atelier.bundled.emblem_designer import extension as ext
        opened = []

        def fake_exec(dlg):
            opened.append(dlg)
            dlg.show()
            return 0
        with mock.patch.object(QDialog, "exec", fake_exec):
            self.item().trigger()
        self.assertEqual(len(opened), 1)
        dlg = opened[0]
        self.assertIsInstance(dlg, ext.EmblemDialog)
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


def _form(dlg):
    form = dlg.findChild(QFormLayout)
    labels = [form.itemAt(i, QFormLayout.LabelRole).widget() for i in range(form.rowCount())]
    fields = [form.itemAt(i, QFormLayout.FieldRole).widget() for i in range(form.rowCount())]
    return labels, fields


class MenuTest(Base):
    def test_menu_sits_before_logo_stamp_not_after_help(self):
        """ヘルプの後ろに足すと、幅の狭い窓ではみ出し、ロゴ・エンブレム・スタンプの入口から離れた"""
        menus = self.menus()
        self.assertLess(menus.index(MENU), menus.index("ロゴ・スタンプ"), menus)
        self.assertLess(menus.index(MENU), menus.index("ヘルプ"), menus)

    def test_menu_shows_item_tooltips(self):
        self.assertTrue(self.w.emblem_designer_menu.toolTipsVisible())
        self.assertEqual(self.item().text(), ITEM)
        self.assertTrue(self.item().toolTip())

    def test_menu_follows_the_logo_mode(self):
        """ロゴ・エンブレム・スタンプのモードでだけ出す。ほかのモードでは隠し、メニューの数を増やさない"""
        from atelier.app import modes
        act = self.w.emblem_designer_menu.menuAction()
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
        from atelier.bundled.emblem_designer import extension as ext
        said, leaked = [], []
        with mock.patch.object(ext, "load_core", side_effect=ImportError("emblem_core.py が見つかりません")), \
                mock.patch.object(self.w, "notify", lambda *a, **k: said.append(a)), \
                mock.patch.object(sys, "excepthook", lambda *a: leaked.append(a[1])):
            self.item().trigger()
            self.qapp.processEvents()
        self.assertEqual(leaked, [])
        self.assertEqual(said, [(FAILED, "error", "emblem_core.py が見つかりません")])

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
        """英語に切り替えると、本体の「ロゴ・スタンプ」と同じく、拡張のメニュー・項目・窓の見出しとボタンも英語になる"""
        from atelier.ui import i18n
        i18n.translate_menus(self.w.menuBar(), "English")
        self.assertIn("Emblem Design", self.menus())
        self.assertEqual(self.item().text(), "Create Emblem…")
        dlg = self.open_dialog()
        i18n.translate_widgets(dlg, "English")
        labels, fields = _form(dlg)
        self.assertEqual([lab.text() for lab in labels],
                         ["Name", "Motto", "Crest Shape", "Style", "Layout", "Main Color",
                          "Accent Color", "Text Color", "Background Color", "Size"])
        self.assertEqual(sorted(b.text() for b in dlg.findChildren(QPushButton)),
                         ["Close", "Save as PNG…", "Save as SVG…"])
        self.assertEqual(dlg.windowTitle(), "Create Emblem")
        for w in dlg.findChildren(QPushButton) + fields + [self.item()]:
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
        target = self.d / "no_such_dir" / "emblem.svg"
        warns, leaked = self.save(dlg, "SVGで保存…", target)
        self.assertEqual(leaked, [])
        self.assertEqual(len(warns), 1, warns)
        self.assertEqual(warns[0][0], FAILED)
        self.assertIn(str(target), warns[0][1])
        self.assertFalse(dlg.status.text().startswith("保存しました"))

    def test_saving_png_where_it_cannot_be_written_warns(self):
        dlg = self.open_dialog()
        target = self.d / "no_such_dir" / "emblem.png"
        warns, leaked = self.save(dlg, "PNGで保存…", target)
        self.assertEqual(leaked, [])
        self.assertEqual(len(warns), 1, warns)
        self.assertEqual(warns[0][0], FAILED)
        self.assertIn(str(target), warns[0][1])
        self.assertFalse(dlg.status.text().startswith("保存しました"))

    def test_saved_svg_says_where(self):
        dlg = self.open_dialog()
        out = self.d / "ok.svg"
        warns, leaked = self.save(dlg, "SVGで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        self.assertTrue(out.read_text(encoding="utf-8").lstrip().startswith("<svg"))
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")

    def test_saved_png_says_where(self):
        dlg = self.open_dialog()
        dlg.background.setText("transparent")
        out = self.d / "ok.png"
        warns, leaked = self.save(dlg, "PNGで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        img = QImage(str(out))
        self.assertEqual((img.width(), img.height()), (512, 512))
        self.assertEqual(img.pixelColor(0, 0).alpha(), 0)   # 背景を transparent にした角は透明
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")

    def test_cancelling_the_file_dialog_saves_nothing(self):
        dlg = self.open_dialog()
        warns, leaked = self.save(dlg, "SVGで保存…", "")
        self.assertEqual((warns, leaked), ([], []))
        self.assertEqual(dlg.status.text(), "")


class FormTest(Base):
    def test_labels_carry_no_explanation_and_every_input_has_a_tooltip(self):
        """書き方の説明は見出しではなくツールチップに出す（前は「背景色（transparent で透明）」のように見出しに重ねていた）"""
        dlg = self.open_dialog()
        labels, fields = _form(dlg)
        self.assertEqual([lab.text() for lab in labels], LABELS)
        for f in fields:
            self.assertIsInstance(f, (QLineEdit, QComboBox, QSpinBox))
            self.assertTrue(f.toolTip(), type(f).__name__)
        self.assertIn("transparent", dlg.background.toolTip())
        for b in dlg.findChildren(QPushButton):
            self.assertTrue(b.toolTip(), b.text())

    def test_default_name_is_the_product_name(self):
        """名前の既定は、同梱のロゴデザインと同じく製品名にする（人の名前を既定にしない）"""
        dlg = self.open_dialog()
        self.assertEqual(dlg.name.text(), "AtelIer")
        self.assertEqual(dlg.status.text(), "")
        self.assertFalse(dlg.preview.pixmap().isNull())

    def test_input_errors_are_told_in_japanese_with_the_field_labels(self):
        """入力の誤りは、画面の見出しの語の日本語で出す（core の英語の文と鍵 primary・name などのままでは、どの欄か引けなかった）"""
        dlg = self.open_dialog()
        labels, fields = _form(dlg)
        field = dict(zip((lab.text() for lab in labels), fields))
        cases = (("メイン色", "red"), ("アクセント色", "x"), ("文字色", "#12"), ("背景色", "transp"),
                 ("名前", ""), ("名前", "A" * 31), ("モットー", "B" * 61))
        good = {"名前": "AtelIer", "モットー": ""}
        for label, value in cases:
            with self.subTest(label=label, value=value):
                field[label].setText(value)
                self.qapp.processEvents()
                said = dlg.status.text()
                self.assertTrue(said.startswith(label), said)
                for word in ("must", "primary", "accent", "text_color", "background", "name", "motto", "colour"):
                    self.assertNotIn(word, said)
                self.assertTrue(dlg.preview.pixmap().isNull())
                field[label].setText(good.get(label, {"背景色": "#ffffff"}.get(label, "#132c45")))
                self.assertEqual(dlg.status.text(), "")

    def test_save_with_an_input_error_warns_in_japanese(self):
        dlg = self.open_dialog()
        dlg.name.setText("")
        warns = []
        with mock.patch.object(QMessageBox, "warning", lambda *a, **k: warns.append(a[1:3])), \
                mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: self.fail("保存先を聞いた")):
            _button(dlg, "SVGで保存…").click()
        self.assertEqual(len(warns), 1)
        self.assertEqual(warns[0][0], FAILED)
        self.assertTrue(warns[0][1].startswith("名前"), warns[0][1])
        self.assertNotIn("must", warns[0][1])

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
