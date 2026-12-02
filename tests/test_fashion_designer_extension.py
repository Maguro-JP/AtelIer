"""同梱のファッションデザイン（atelier/bundled/fashion_designer/extension.py）が、本物の窓の中で押して最後まで動くこと。

見るのは、メニューの置き場（「ロゴ・スタンプ」の前、ファッションデザイナーのモードでだけ出す）、項目のツールチップが出ること、
FashionDesigner の製品の拡張（服飾）を入れたときに 2 本並ばないこと、窓を画面に収める処理（window_fit）が落ちないこと、
保存の答え（書けた所を状態の文字に出す、書けない所は警告で理由を出す）と保存の窓を初めに開く場所、
ボタンと欄のツールチップ、英語に切り替えたときの言葉、閉じた窓が溜まらないこと。
"""
from __future__ import annotations

import json
import os
import struct
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QCoreApplication, QEvent, QSize, Qt  # noqa: E402
from PySide6.QtWidgets import QDialog, QFileDialog, QFormLayout, QMessageBox, QPushButton, QSpinBox  # noqa: E402

from atelier import extensions  # noqa: E402
from tests.test_editing import app  # noqa: E402

MENU = "ファッションデザイン"
ITEM = "衣服の形を作る…"
FAILED = "衣服の形を作れません"
MODE = "fashion"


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
        self.close(self.w)
        for e in extensions.registered():
            extensions.unregister(e)
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def close(self, w):
        w.dirty = False
        w.closing_checked = True
        w.close()
        self.qapp.processEvents()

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

    def menus(self, w=None):
        return [a.text() for a in (w or self.w).menuBar().actions() if a.menu() is not None]

    def item(self):
        """拡張のメニューの項目（英語に換えたあとも同じ物を引けるよう、見出しではなく並びで引く）"""
        return self.w.fashion_designer_menu.actions()[0]

    def open_dialog(self):
        """メニューの項目を押して窓を開く（exec は止めずに返すよう差し替え、開いた窓を拾う）"""
        from atelier.bundled.fashion_designer import extension as ext
        opened = []

        def fake_exec(dlg):
            opened.append(dlg)
            dlg.show()
            return 0
        with mock.patch.object(QDialog, "exec", fake_exec):
            self.item().trigger()
        self.assertEqual(len(opened), 1)
        dlg = opened[0]
        self.assertIsInstance(dlg, ext.MeshDialog)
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
        """ヘルプの右に付けると、幅の狭い窓でメニューバーからはみ出して見えなかった。拡張のメニューの置き場の
        「ロゴ・スタンプ」の前に置く（ほかの拡張のメニューが間に入っても前に並ぶ）"""
        menus = self.menus()
        self.assertLess(menus.index(MENU), menus.index("ロゴ・スタンプ"), menus)
        self.assertLess(menus.index(MENU), menus.index("ヘルプ"), menus)
        self.assertGreater(menus.index(MENU), menus.index("AI"), menus)

    def test_menu_shows_item_tooltips(self):
        """QMenu の既定（False）では、項目に付けたツールチップが出なかった"""
        self.assertTrue(self.w.fashion_designer_menu.toolTipsVisible())
        self.assertEqual(self.item().text(), ITEM)
        self.assertTrue(self.item().toolTip())

    def test_menu_follows_its_own_mode(self):
        """合う本体のモードが無いので自分のモードを足し、そのモードでだけ出す。ほかのモードでは隠し、メニューの数を増やさない"""
        from atelier.app import modes
        act = self.w.fashion_designer_menu.menuAction()
        self.assertIn(MODE, modes.MODES)
        self.assertEqual(modes.MODES[MODE]["menus"], (MENU,))
        self.assertIn(MODE, self.w.mode_actions)   # 「表示」の「モード」から選べる
        self.w.set_mode("illustrator", tour=False)
        self.assertFalse(act.isVisible())
        self.w.set_mode("logo", tour=False)
        self.assertFalse(act.isVisible())
        self.w.set_mode(MODE, tour=False)
        self.assertTrue(act.isVisible())
        self.assertEqual(list(modes.MODES)[:2], ["illustrator", "logo"])   # 本体のモードの並びは変えない
        steps = modes.tour(self.w, MODE)
        self.assertEqual(steps[0].title, "ファッションデザイナーのモード")   # イラストレーターのツアーを出さない
        for e in extensions.registered():
            extensions.unregister(e)   # 外すと、足したモードも消える
        self.assertNotIn(MODE, modes.MODES)

    def test_second_window_keeps_the_mode_once_and_in_place(self):
        from atelier.app import modes
        before = list(modes.MODES)
        other = self.window()
        self.addCleanup(lambda: self.close(other))
        self.assertEqual(list(modes.MODES), before)

    def test_item_says_why_when_the_dialog_cannot_open(self):
        """核が読めないなどで窓を開けないとき、押しても何も起きないように見せず、窓の知らせで理由を出す"""
        from atelier.bundled.fashion_designer import extension as ext
        said, leaked = [], []
        with mock.patch.object(ext, "load_core", side_effect=ImportError("mesh_core.py が見つかりません")), \
                mock.patch.object(self.w, "notify", lambda *a, **k: said.append(a)), \
                mock.patch.object(sys, "excepthook", lambda *a: leaked.append(a[1])):
            self.item().trigger()
            self.qapp.processEvents()
        self.assertEqual(leaked, [])
        self.assertEqual(said, [(FAILED, "error", "mesh_core.py が見つかりません")])

    def test_item_opens_a_dialog_that_is_deleted_when_closed(self):
        """開くたびに作る窓なので、閉じたら消す（残すと開いた数だけ窓の子に溜まった）"""
        dlg = self.open_dialog()
        self.assertTrue(dlg.testAttribute(Qt.WA_DeleteOnClose))
        self.assertEqual(dlg.windowTitle(), "衣服の形を作る")
        _button(dlg, "閉じる").click()
        self.qapp.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertTrue(_deleted(dlg))

    def test_english_menu_and_dialog(self):
        """英語に切り替えると、本体のメニューと同じく拡張のメニュー・項目・窓の見出しとボタンも英語になる"""
        from atelier.ui import i18n
        i18n.translate_menus(self.w.menuBar(), "English")
        self.assertIn("Fashion Design", self.menus())
        self.assertEqual(self.item().text(), "Create a Garment Shape…")
        dlg = self.open_dialog()
        i18n.translate_widgets(dlg, "English")
        self.assertEqual(list(_fields(dlg)), ["Shape", "Width", "Height", "Thickness"])
        self.assertEqual(sorted(b.text() for b in dlg.findChildren(QPushButton)),
                         ["Close", "Save as GLB…", "Save as OBJ…"])
        self.assertEqual(dlg.windowTitle(), "Create a Garment Shape")
        for w in dlg.findChildren(QPushButton) + list(_fields(dlg).values()) + [self.item()]:
            self.assertFalse(any("぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in w.toolTip()), w.toolTip())


class ProductTest(Base):
    def test_product_extension_replaces_the_bundled_one(self):
        """FashionDesigner の Setup.exe は拡張の置き場に name が fashion の拡張（服飾）を置く。同梱が別の name だと
        メニューが「ファッションデザイン」と「服飾」の 2 本並んだ。同じ name にして、製品を入れたら製品の物に入れ替わる"""
        drop = self.d / "extensions" / "FashionDesigner"
        drop.mkdir(parents=True)
        module = "fashion_product_ext_for_test"
        (drop / "extension.json").write_text(json.dumps({"module": module, "attr": "EXTENSION"}), encoding="utf-8")
        (drop / f"{module}.py").write_text(
            "from PySide6.QtWidgets import QMenu\n"
            "class E:\n"
            "    name = 'fashion'\n"
            "    def attach(self, window):\n"
            "        window.product_fashion_menu = QMenu('服飾', window)\n"
            "        window.menuBar().addMenu(window.product_fashion_menu)\n"
            "EXTENSION = E()\n", encoding="utf-8")
        self.addCleanup(lambda: sys.modules.pop(module, None))
        self.addCleanup(lambda: str(drop) in sys.path and sys.path.remove(str(drop)))
        for e in extensions.registered():
            extensions.unregister(e)
        extensions.load_bundled(again=True)      # 本物の起動と同じ順（同梱のあとに置き場）
        extensions.load_dropins(self.d / "extensions")
        names = [e.name for e in extensions.registered()]
        self.assertEqual(names.count("fashion"), 1, names)
        other = self.window()
        self.addCleanup(lambda: self.close(other))
        menus = self.menus(other)
        self.assertIn("服飾", menus)
        self.assertNotIn(MENU, menus)


class FitTest(Base):
    def test_screen_fit_does_not_fail_on_the_dialog(self):
        """幅・高さの欄を self.width・self.height に入れると QWidget.width()・height() が隠れ、窓を画面に収める処理
        （window_fit、本物の起動で入る）が出るたび・大きさが変わるたびに TypeError で落ち、窓が画面に収まらなかった"""
        from atelier.ui import window_fit
        screen_fit = window_fit.ScreenFit(self.qapp)
        self.qapp.installEventFilter(screen_fit)   # 本物の起動（window_fit.install）と同じ口で見張らせる
        self.addCleanup(self.qapp.removeEventFilter, screen_fit)
        leaked = []
        with mock.patch.object(sys, "excepthook", lambda *a: leaked.append(a[1])):
            dlg = self.open_dialog()
            for size in ((500, 600), (420, 700), (480, 640)):
                dlg.resize(*size)
                self.qapp.processEvents()
            QCoreApplication.sendPostedEvents()
            self.qapp.processEvents()
            window_fit.fit(dlg)
        self.assertEqual(leaked, [])
        self.assertIsInstance(dlg.size(), QSize)
        self.assertIsInstance(dlg.width(), int)
        self.assertIsInstance(dlg.height(), int)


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

    def test_saving_where_it_cannot_be_written_warns(self):
        for label, name in (("OBJで保存…", "x.obj"), ("GLBで保存…", "x.glb")):
            with self.subTest(label=label):
                dlg = self.open_dialog()
                shown = dlg.status.text()
                target = self.d / "no-such-folder" / name
                warns, leaked = self.save(dlg, label, target)
                self.assertEqual(leaked, [])
                self.assertEqual(len(warns), 1, warns)
                self.assertEqual(warns[0][0], FAILED)
                self.assertIn(str(target), warns[0][1])
                self.assertFalse(target.exists())
                self.assertNotIn("保存しました", dlg.status.text())
                self.assertEqual(dlg.status.text(), shown)

    def test_saved_obj_says_where(self):
        dlg = self.open_dialog()
        out = self.d / "saved.obj"
        warns, leaked = self.save(dlg, "OBJで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        lines = out.read_text(encoding="utf-8").splitlines()
        self.assertEqual(sum(1 for ln in lines if ln.startswith("v ")), 8)
        self.assertEqual(sum(1 for ln in lines if ln.startswith("f ")), 12)
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")

    def test_saved_glb_says_where(self):
        dlg = self.open_dialog()
        out = self.d / "saved.glb"
        warns, leaked = self.save(dlg, "GLBで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        data = out.read_bytes()
        magic, version, length = struct.unpack_from("<4sII", data)
        self.assertEqual((magic, version, length), (b"glTF", 2, len(data)))
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")

    def test_changing_the_shape_after_saving_drops_the_saved_line(self):
        """「保存しました」は今の形を書いたときだけ出す。形を変えたあとに残すと、変えた形まで保存したように読めた"""
        dlg = self.open_dialog()
        self.save(dlg, "OBJで保存…", self.d / "saved.obj")
        _fields(dlg)["厚み"].setValue(30)
        self.assertNotIn("保存しました", dlg.status.text())

    def test_long_saved_path_does_not_widen_the_dialog(self):
        """保存した道は長いことがある（利用者の名前や OneDrive の下）。状態の文字で窓が横に広がらず、折り返して全部見せる"""
        dlg = self.open_dialog()
        width = dlg.width()
        out = self.d.joinpath(*["とても長い名前のフォルダー"] * 4) / "model.obj"
        out.parent.mkdir(parents=True)
        self.save(dlg, "OBJで保存…", out)
        self.qapp.processEvents()
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")
        self.assertEqual(dlg.width(), width)

    def test_cancelling_the_file_dialog_saves_nothing(self):
        dlg = self.open_dialog()
        shown = dlg.status.text()
        warns, leaked = self.save(dlg, "OBJで保存…", "")
        self.assertEqual((warns, leaked), ([], []))
        self.assertEqual(dlg.status.text(), shown)

    def test_save_dialog_starts_in_the_output_folder(self):
        """保存の窓は、本体の書き出しと同じ設定の「描いた絵の保存先」から始める。相対の名前（model.obj）を渡すと
        処理の作業フォルダーで開き、インストーラーのショートカットでは書けない C:\\Program Files\\AtelIer を指した"""
        dlg = self.open_dialog()
        asked = []
        with mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: (asked.append(a[2]), ("", ""))[1]):
            _button(dlg, "OBJで保存…").click()
            _button(dlg, "GLBで保存…").click()
        self.assertEqual([Path(p) for p in asked], [self.out / "model.obj", self.out / "model.glb"])
        self.assertTrue(self.out.is_dir())   # 無い保存先は作ってから開く


class FormTest(Base):
    def test_every_input_and_button_has_a_tooltip(self):
        """欄とボタンの説明は、名前の中ではなくツールチップに出す"""
        dlg = self.open_dialog()
        fields = _fields(dlg)
        self.assertEqual(list(fields), ["形", "幅", "高さ", "厚み"])
        for label, f in fields.items():
            self.assertTrue(f.toolTip(), label)
            self.assertTrue(dlg.findChild(QFormLayout).labelForField(f).toolTip(), label)
        for label in ("幅", "高さ", "厚み"):
            self.assertIsInstance(fields[label], QSpinBox)
            self.assertIn("単位", fields[label].toolTip())   # 単位の無い数であることを書く（mm などと決めつけない）
        for b in dlg.findChildren(QPushButton):
            self.assertTrue(b.toolTip(), b.text())


if __name__ == "__main__":
    unittest.main()
