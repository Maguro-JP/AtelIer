"""同梱のスタンプデザイン（atelier/bundled/stamp_maker/extension.py）が、本物の窓の中で押して最後まで動くこと。

見るのは、メニューの置き場（「ロゴ・スタンプ」の前、ロゴ・エンブレム・スタンプのモードでだけ出す）、項目のツールチップが出ること、
保存の答え（書けた所を状態の文字に出す、書けない所は警告で理由を出す）と保存の窓を初めに開く場所、
欄の見出しとツールチップ、入力の誤りを欄の見出しの語で出すこと、「透明」と 3 桁の色を受けること、
見本と PNG の字体が SVG の字体の候補から選ばれること、英語に切り替えたときの言葉、閉じた窓が溜まらないこと。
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
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QLineEdit,  # noqa: E402
                               QMessageBox, QPushButton, QSpinBox)

from atelier import extensions  # noqa: E402
from tests.test_editing import app  # noqa: E402

MENU = "スタンプデザイン"
ITEM = "印影を作る…"
FAILED = "印影を作れません"


class Base(unittest.TestCase):
    def setUp(self):
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.out = self.d / "pictures" / "AtelIer"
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
        # 設定の「描いた絵の保存先」は一時フォルダーにする（保存の窓を開くたびに、無い保存先を作るため）
        real_get = w.settings.get
        w.settings.get = lambda k: str(self.out) if k == "output_dir" else real_get(k)
        w.show()
        self.qapp.processEvents()
        return w

    def menus(self):
        return [a.text() for a in self.w.menuBar().actions() if a.menu() is not None]

    def item(self):
        """拡張のメニューの項目（英語に換えたあとも同じ物を引けるよう、見出しではなく並びで引く）"""
        return self.w.stamp_maker_menu.actions()[0]

    def open_dialog(self):
        """メニューの項目を押して窓を開く（exec は止めずに返すよう差し替え、開いた窓を拾う）"""
        from atelier.bundled.stamp_maker import extension as ext
        opened = []

        def fake_exec(dlg):
            opened.append(dlg)
            dlg.show()
            return 0
        with mock.patch.object(QDialog, "exec", fake_exec):
            self.item().trigger()
        self.assertEqual(len(opened), 1)
        dlg = opened[0]
        self.assertIsInstance(dlg, ext.StampDialog)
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


def _fields(dlg):
    form = dlg.findChild(QFormLayout)
    return {form.itemAt(i, QFormLayout.LabelRole).widget().text(): form.itemAt(i, QFormLayout.FieldRole).widget()
            for i in range(form.rowCount())}


class MenuTest(Base):
    def test_menu_sits_before_logo_stamp_not_after_help(self):
        """ヘルプの右に付けると、幅の狭い窓でメニューバーからはみ出して見えなかった。同じ仕事（ロゴ・エンブレム・スタンプ）の
        入口の「ロゴ・スタンプ」の前に置く（ほかの拡張のメニューが間に入っても前に並ぶ）"""
        menus = self.menus()
        self.assertLess(menus.index(MENU), menus.index("ロゴ・スタンプ"), menus)
        self.assertLess(menus.index(MENU), menus.index("ヘルプ"), menus)
        self.assertGreater(menus.index(MENU), menus.index("AI"), menus)

    def test_menu_shows_item_tooltips(self):
        self.assertTrue(self.w.stamp_maker_menu.toolTipsVisible())
        self.assertEqual(self.item().text(), ITEM)
        self.assertTrue(self.item().toolTip())

    def test_menu_follows_the_logo_mode(self):
        """ロゴ・エンブレム・スタンプのモードでだけ出す。ほかのモードでは隠し、メニューの数を増やさない"""
        from atelier.app import modes
        act = self.w.stamp_maker_menu.menuAction()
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
        from atelier.bundled.stamp_maker import extension as ext
        said, leaked = [], []
        with mock.patch.object(ext, "load_core", side_effect=ImportError("stamp_core.py が見つかりません")), \
                mock.patch.object(self.w, "notify", lambda *a, **k: said.append(a)), \
                mock.patch.object(sys, "excepthook", lambda *a: leaked.append(a[1])):
            self.item().trigger()
            self.qapp.processEvents()
        self.assertEqual(leaked, [])
        self.assertEqual(said, [(FAILED, "error", "stamp_core.py が見つかりません")])

    def test_item_opens_a_dialog_that_is_deleted_when_closed(self):
        """開くたびに作る窓なので、閉じたら消す（残すと開いた数だけ窓の子に溜まった）"""
        dlg = self.open_dialog()
        self.assertTrue(dlg.testAttribute(Qt.WA_DeleteOnClose))
        self.assertEqual(dlg.windowTitle(), "印影を作る")
        _button(dlg, "閉じる").click()
        self.qapp.processEvents()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertTrue(_deleted(dlg))

    def test_english_menu_and_dialog(self):
        """英語に切り替えると、本体のメニューと同じく拡張のメニュー・項目・窓の見出しとボタンも英語になる"""
        from atelier.ui import i18n
        i18n.translate_menus(self.w.menuBar(), "English")
        self.assertIn("Stamp Design", self.menus())
        self.assertEqual(self.item().text(), "Create a Seal Impression…")
        dlg = self.open_dialog()
        i18n.translate_widgets(dlg, "English")
        self.assertEqual(list(_fields(dlg)), ["Text", "Shape", "Border", "Seal Color", "Background Color", "Size"])
        self.assertEqual(sorted(b.text() for b in dlg.findChildren(QPushButton)),
                         ["Close", "Save as PNG…", "Save as SVG…"])
        self.assertEqual(dlg.windowTitle(), "Create a Seal Impression")
        for w in dlg.findChildren(QPushButton) + list(_fields(dlg).values()) + [self.item()]:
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
        target = self.d / "no-such-folder" / "x.svg"
        warns, leaked = self.save(dlg, "SVGで保存…", target)
        self.assertEqual(leaked, [])
        self.assertEqual(len(warns), 1, warns)
        self.assertEqual(warns[0][0], FAILED)
        self.assertIn(str(target), warns[0][1])
        self.assertFalse(target.exists())

    def test_saving_png_where_it_cannot_be_written_warns(self):
        dlg = self.open_dialog()
        target = self.d / "no-such-folder" / "x.png"
        warns, leaked = self.save(dlg, "PNGで保存…", target)
        self.assertEqual(leaked, [])
        self.assertEqual(len(warns), 1, warns)
        self.assertEqual(warns[0][0], FAILED)
        self.assertIn(str(target), warns[0][1])
        self.assertFalse(target.exists())

    def test_saved_svg_says_where(self):
        dlg = self.open_dialog()
        out = self.d / "saved.svg"
        warns, leaked = self.save(dlg, "SVGで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        self.assertTrue(out.read_text(encoding="utf-8").lstrip().startswith("<svg"))
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")

    def test_saved_png_says_where(self):
        dlg = self.open_dialog()
        out = self.d / "saved.png"
        warns, leaked = self.save(dlg, "PNGで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        img = QImage(str(out))
        self.assertEqual((img.width(), img.height()), (512, 512))
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")

    def test_long_saved_path_does_not_widen_the_dialog(self):
        """保存した道は長いことがある（利用者の名前や OneDrive の下）。状態の文字で窓が横に広がらず、折り返して全部見せる"""
        dlg = self.open_dialog()
        width = dlg.width()
        out = self.d.joinpath(*["とても長い名前のフォルダー"] * 4) / "stamp.svg"
        out.parent.mkdir(parents=True)
        self.save(dlg, "SVGで保存…", out)
        self.qapp.processEvents()
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")
        self.assertEqual(dlg.width(), width)
        self.assertGreaterEqual(dlg.status.height(), dlg.status.heightForWidth(dlg.status.width()))
        self.assertGreaterEqual(dlg.status.geometry().top(), dlg.preview.geometry().bottom())   # 見本に重ねない

    def test_cancelling_the_file_dialog_saves_nothing(self):
        dlg = self.open_dialog()
        warns, leaked = self.save(dlg, "SVGで保存…", "")
        self.assertEqual((warns, leaked), ([], []))
        self.assertEqual(dlg.status.text(), "")

    def test_save_dialog_starts_in_the_output_folder(self):
        """保存の窓は、本体の書き出しと同じ設定の「描いた絵の保存先」から始める。相対の名前（stamp.svg）を渡すと
        処理の作業フォルダーで開き、インストーラーのショートカットでは書けない C:\\Program Files\\AtelIer を指した"""
        dlg = self.open_dialog()
        asked = []
        with mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: (asked.append(a[2]), ("", ""))[1]):
            _button(dlg, "SVGで保存…").click()
            _button(dlg, "PNGで保存…").click()
        out = self.out
        self.assertEqual([Path(p) for p in asked], [out / "stamp.svg", out / "stamp.png"])
        self.assertTrue(out.is_dir())   # 無い保存先は作ってから開く（無い所を渡すと作業フォルダーで開いた）


class FormTest(Base):
    def test_labels_carry_no_explanation_and_every_input_has_a_tooltip(self):
        """書き方の説明は見出しではなくツールチップに出す"""
        dlg = self.open_dialog()
        fields = _fields(dlg)
        self.assertEqual(list(fields), ["文字", "形", "枠", "印影の色", "背景色", "大きさ"])
        for label, f in fields.items():
            self.assertIsInstance(f, (QLineEdit, QComboBox, QSpinBox))
            self.assertTrue(f.toolTip(), label)
        self.assertIn("透明", fields["背景色"].toolTip())
        self.assertEqual(fields["大きさ"].suffix(), " px")
        for b in dlg.findChildren(QPushButton):
            self.assertTrue(b.toolTip(), b.text())

    def test_transparent_in_japanese_and_short_colors_are_accepted(self):
        """背景を透明にするのに英語の transparent を打たせない。#fff のような 3 桁の色も 6 桁と同じに受ける"""
        dlg = self.open_dialog()
        fields = _fields(dlg)
        fields["背景色"].setText("透明")
        self.assertEqual(dlg.status.text(), "")
        self.assertFalse(dlg.preview.pixmap().isNull())
        self.assertNotIn("<rect width=", dlg.current_svg())   # 背景を塗らない
        fields["背景色"].setText("#fff")
        self.assertEqual(dlg.status.text(), "")
        self.assertIn('fill="#ffffff"', dlg.current_svg())
        fields["印影の色"].setText("#C00")
        self.assertEqual(dlg.status.text(), "")
        self.assertIn('stroke="#cc0000"', dlg.current_svg())

    def test_input_errors_use_the_field_labels(self):
        """入力の誤りは、画面の見出しの語で出す（core の内部の鍵 text・color などや、Python の書き方の 'red' で出すと、
        どの欄の誤りか引けなかった）"""
        dlg = self.open_dialog()
        fields = _fields(dlg)
        keep = {label: f.text() for label, f in fields.items() if isinstance(f, QLineEdit)}
        cases = (("文字", ""), ("文字", "あいうえお"), ("文字", "a\tb"),
                 ("印影の色", "red"), ("印影の色", "透明"), ("背景色", "#12"), ("背景色", "none"))
        for label, value in cases:
            with self.subTest(label=label, value=value):
                fields[label].setText(value)
                said = dlg.status.text()
                self.assertTrue(said.startswith(label), said)
                for key in ("text", "color", "background", "size", "'", "必要があります"):
                    self.assertNotIn(key, said)
                self.assertTrue(dlg.preview.pixmap().isNull())
                warns = []
                with mock.patch.object(QMessageBox, "warning", lambda *a, **k: warns.append(a[1:3])):
                    _button(dlg, "SVGで保存…").click()
                self.assertEqual(warns, [(FAILED, said)])
                fields[label].setText(keep[label])
                self.assertEqual(dlg.status.text(), "")

    def test_widget_methods_are_not_hidden_by_fields(self):
        """size を欄の名前に使うと、窓の大きさを測る道具が dlg.size() で落ちた"""
        from PySide6.QtCore import QSize
        dlg = self.open_dialog()
        self.assertIsInstance(dlg.size(), QSize)
        from atelier.ui import window_fit
        window_fit.fit(dlg)


class FontTest(Base):
    def test_preview_and_png_use_an_installed_family_from_the_candidates(self):
        """SVG の font-family に候補を並べると、Qt の SVG は並びを 1 つの名前として読み、どの候補も選ばずに既定の字体で描いた。
        見本と PNG は、候補のうち入っている最初の字体で描く"""
        from PySide6.QtGui import QFontDatabase
        dlg = self.open_dialog()
        text = _fields(dlg)["文字"]
        text.setText("Ag")

        def svg_with(family):
            return dlg.current_svg().replace(dlg.core.FONT_FAMILY, family)
        fallback = _preview(svg_with("NoSuchFontAtAll"))
        family = next((f for f in QFontDatabase.families() if _preview(svg_with(f'"{f}"')) != fallback), None)
        self.assertIsNotNone(family, "既定の字体と見分けの付く字体が入っていない")
        dlg.core.FONT_FAMILY = f'"No Such Mincho", "{family}", serif'
        text.setText("AB")   # 見本を作り直す
        text.setText("Ag")
        self.assertIn(dlg.core.FONT_FAMILY, dlg.current_svg())   # SVG の候補の並びは変えない（ブラウザーは並びから選ぶ）
        want = _preview(svg_with(f'"{family}"'))
        self.assertEqual(_bits(dlg.preview.pixmap().toImage()), want)
        out = self.d / "font.png"
        with mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), "")):
            _button(dlg, "PNGで保存…").click()
        self.assertEqual(_bits(QImage(str(out))), _png(svg_with(f'"{family}"'), 512))


def _bits(img: QImage) -> bytes:
    # 換えた絵を名前で持つ。式の中の一時の絵から constBits を取ると、読む前に絵が消えて別のメモリーを読んだ
    argb = img.convertToFormat(QImage.Format_ARGB32)
    return bytes(argb.constBits())


def _preview(svg: str) -> bytes:
    """見本と同じ道（320 四方の QPixmap）で描く"""
    from PySide6.QtGui import QPixmap
    pix = QPixmap(320, 320)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    QSvgRenderer(svg.encode("utf-8")).render(p)
    p.end()
    return _bits(pix.toImage())


def _png(svg: str, size: int) -> bytes:
    """PNG の保存と同じ道（ARGB32 の QImage）で描く"""
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    QSvgRenderer(svg.encode("utf-8")).render(p)
    p.end()
    return _bits(img)


if __name__ == "__main__":
    unittest.main()
