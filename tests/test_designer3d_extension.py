"""同梱の 3Dデザイン（atelier/bundled/designer3d/extension.py）が、本物の窓の中で押して最後まで動くこと。

見るのは、メニューの置き場（「ロゴ・スタンプ」の前、3Dデザイナーのモードでだけ出す）、項目のツールチップが出ること、
保存の答え（書けた所を状態の文字に出す、書けない所は警告で理由を出す）、書いた GLB の中身と寸法の単位、
欄とボタンのツールチップ、英語に切り替えたときの言葉、閉じた窓が溜まらず核を読み直さないこと。
押し出しの形そのもの（閉じているか、向き、体積）は核の単位の試験（tests/test_designer3d_units.py）と合わせて見る。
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

from PySide6.QtCore import QCoreApplication, QEvent, Qt  # noqa: E402
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QMessageBox,  # noqa: E402
                               QPushButton, QSpinBox)

from atelier import extensions  # noqa: E402
from tests.test_editing import app  # noqa: E402

MENU = "3Dデザイン"
ITEM = "3Dモデルを作る…"
FAILED = "3Dモデルを作れません"


def _deleted(widget) -> bool:
    try:
        widget.objectName()
        return False
    except RuntimeError:
        return True


def _button(dlg, text):
    return next(b for b in dlg.findChildren(QPushButton) if b.text() == text)


def _glb_document(data: bytes) -> tuple[dict, bytes]:
    """GLB の見出し・JSON・バイナリーを分けて読む。長さとチャンクの種類が合わなければ落とす"""
    magic, version, total = struct.unpack_from("<III", data, 0)
    assert (magic, version, total) == (0x46546C67, 2, len(data)), (magic, version, total, len(data))
    json_len, json_kind = struct.unpack_from("<II", data, 12)
    assert json_kind == 0x4E4F534A
    document = json.loads(data[20:20 + json_len])
    bin_len, bin_kind = struct.unpack_from("<II", data, 20 + json_len)
    assert bin_kind == 0x004E4942
    binary = data[28 + json_len:28 + json_len + bin_len]
    assert len(binary) == bin_len == document["buffers"][0]["byteLength"]
    return document, binary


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
        return self.w.designer3d_menu.actions()[0]

    def open_dialog(self):
        """メニューの項目を押して窓を開く（exec は止めずに返すよう差し替え、開いた窓を拾う）"""
        from atelier.bundled.designer3d import extension as ext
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


class MenuTest(Base):
    def test_menu_sits_before_logo_stamp_not_after_help(self):
        """ヘルプの右に付けると、同梱の 6 本が並んで幅 1024 の窓では「»」の奥に隠れた。本体の決めた拡張の置き場の
        「ロゴ・スタンプ」の前に置く（ほかの拡張のメニューが間に入っても前に並ぶ）"""
        menus = self.menus()
        self.assertLess(menus.index(MENU), menus.index("ロゴ・スタンプ"), menus)
        self.assertLess(menus.index(MENU), menus.index("ヘルプ"), menus)
        self.assertGreater(menus.index(MENU), menus.index("AI"), menus)

    def test_menu_shows_item_tooltips(self):
        """QMenu の既定（toolTipsVisible が False）では、項目に付けた説明が出なかった"""
        self.assertTrue(self.w.designer3d_menu.toolTipsVisible())
        self.assertEqual(self.item().text(), ITEM)
        self.assertTrue(self.item().toolTip())

    def test_menu_follows_its_own_mode(self):
        """合う本体のモードが無いので、3Dデザイナーのモードを足してそこでだけ出す。どのモードでも出すと、
        メニューの数が増えて幅の狭い窓ではみ出した（modes.py がモードで絞る設計と食い違った）"""
        from atelier.bundled.designer3d import extension as ext
        from atelier.app import modes
        act = self.w.designer3d_menu.menuAction()
        self.assertIn(ext.MODE, modes.MODES)
        self.assertEqual(modes.MODES[ext.MODE]["menus"], (MENU,))
        self.assertIn(ext.MODE, self.w.mode_actions)
        for key in ("illustrator", "logo"):
            self.w.set_mode(key, tour=False)
            self.assertFalse(act.isVisible(), key)
        self.w.set_mode(ext.MODE, tour=False)
        self.assertTrue(act.isVisible())
        self.assertEqual(self.w.app_mode, ext.MODE)
        self.assertEqual(modes.tour(self.w, ext.MODE)[0].title, "3Dデザイナーのモード")   # 本体のイラストレーターのツアーではない
        for e in extensions.registered():
            extensions.unregister(e)   # 外すと、足したモードも外れる
        self.assertNotIn(ext.MODE, modes.MODES)

    def test_item_says_why_when_the_dialog_cannot_open(self):
        """核が読めないなどで窓を開けないとき、押しても何も起きないように見せず、窓の知らせで理由を出す"""
        from atelier.bundled.designer3d import extension as ext
        said, leaked = [], []
        with mock.patch.object(ext, "_core", None), \
                mock.patch.object(ext, "load_core", side_effect=ImportError("mesh_core.py が見つかりません")), \
                mock.patch.object(self.w, "notify", lambda *a, **k: said.append(a)), \
                mock.patch.object(sys, "excepthook", lambda *a: leaked.append(a[1])):
            self.item().trigger()
            self.qapp.processEvents()
        self.assertEqual(leaked, [])
        self.assertEqual(said, [(FAILED, "error", "mesh_core.py が見つかりません")])

    def test_closed_dialogs_are_deleted_and_the_core_is_read_once(self):
        """開くたびに窓を作るので、閉じたら消す。核も開くたびに読み直さない（3 回開くと窓と核が 3 つずつ残った）"""
        from atelier.bundled.designer3d import extension as ext
        cores = []
        for _ in range(3):
            dlg = self.open_dialog()
            self.assertTrue(dlg.testAttribute(Qt.WA_DeleteOnClose))
            cores.append(dlg.core)
            _button(dlg, "閉じる").click()
            self.qapp.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            self.assertTrue(_deleted(dlg))
        self.assertEqual(self.w.findChildren(ext.MeshDialog), [])
        self.assertEqual(len({id(c) for c in cores}), 1)

    def test_english_menu_and_dialog(self):
        """英語に切り替えると、本体のメニューと同じく拡張のメニュー・項目・窓の見出しとボタン・欄も英語になる"""
        from atelier.ui import i18n
        i18n.translate_menus(self.w.menuBar(), "English")
        self.assertIn("3D Design", self.menus())
        self.assertEqual(self.item().text(), "Create 3D Model…")
        self.assertFalse(any("぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in self.item().toolTip()), self.item().toolTip())
        dlg = self.open_dialog()
        i18n.translate_widgets(dlg, "English")
        form = dlg.findChild(QFormLayout)
        labels = [form.itemAt(i, QFormLayout.LabelRole).widget().text() for i in range(form.rowCount())]
        self.assertEqual(labels, ["Shape", "Width", "Height", "Thickness"])
        self.assertEqual(sorted(b.text() for b in dlg.findChildren(QPushButton)), ["Close", "Save as GLB…", "Save as OBJ…"])
        self.assertEqual(dlg.windowTitle(), "Create 3D Model")
        for w in dlg.findChildren(QPushButton) + [form.itemAt(i, QFormLayout.FieldRole).widget() for i in range(form.rowCount())]:
            self.assertFalse(any("぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in w.toolTip()), w.toolTip())


class SaveTest(Base):
    def save(self, dlg, label, target):
        """保存のボタンを押す。出た警告と、スロットから外へ漏れた例外（crash.log に行くだけで画面に出ない物）と、
        保存の窓に渡した引数を返す"""
        warns, leaked, asked = [], [], []

        def ask(*a, **k):
            asked.append(a[1:])
            return str(target), ""
        with mock.patch.object(QFileDialog, "getSaveFileName", ask), \
                mock.patch.object(QMessageBox, "warning", lambda *a, **k: warns.append(a[1:3])), \
                mock.patch.object(sys, "excepthook", lambda *a: leaked.append(a[1])):
            _button(dlg, label).click()
            self.qapp.processEvents()
        return warns, leaked, asked

    def test_saving_where_it_cannot_be_written_warns(self):
        """無いフォルダー・ファイルの下に保存すると、例外がスロットの外へ出て、画面には何も出なかった"""
        blocker = self.d / "afile"
        blocker.write_text("x")
        for label, target in (("OBJで保存…", self.d / "nope" / "m.obj"), ("GLBで保存…", self.d / "nope" / "m.glb"),
                              ("OBJで保存…", blocker / "m.obj"), ("GLBで保存…", blocker / "m.glb")):
            with self.subTest(label=label, target=target):
                dlg = self.open_dialog()
                before = dlg.status.text()
                warns, leaked, _asked = self.save(dlg, label, target)
                self.assertEqual(leaked, [])
                self.assertEqual(len(warns), 1, warns)
                self.assertEqual(warns[0][0], FAILED)
                self.assertIn(str(target), warns[0][1])
                self.assertFalse(target.exists())
                self.assertEqual(dlg.status.text(), before)   # 「保存しました」を出さない

    def test_saved_obj_says_where(self):
        dlg = self.open_dialog()
        out = self.d / "ok.obj"
        warns, leaked, _asked = self.save(dlg, "OBJで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        text = out.read_text(encoding="utf-8")
        self.assertEqual(sum(1 for line in text.splitlines() if line.startswith("v ")), 8)
        self.assertEqual(sum(1 for line in text.splitlines() if line.startswith("f ")), 12)
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")

    def test_saved_glb_says_where_and_reads_back(self):
        """書いた GLB は見出しと長さが合い、読み戻すと面と頂点の数が見本と同じ"""
        dlg = self.open_dialog()
        out = self.d / "ok.glb"
        warns, leaked, _asked = self.save(dlg, "GLBで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        document, binary = _glb_document(out.read_bytes())
        position, index = document["accessors"]
        vertices, faces = dlg.current_mesh()
        self.assertEqual(position["count"], len(vertices))
        self.assertEqual(index["count"], len(faces) * 3)
        self.assertEqual(len(binary), position["count"] * 12 + index["count"] * 4)
        self.assertEqual(dlg.status.text(), f"保存しました: {out}")

    def test_long_saved_path_wraps_below_the_preview(self):
        """保存した道が長いと折り返す。折り返した行の高さを取らないと、状態の文字が見本の上に重なった"""
        dlg = self.open_dialog()
        out = self.d / ("a-long-folder-name-" * 6) / "model-with-a-long-name.glb"
        out.parent.mkdir()
        warns, leaked, _asked = self.save(dlg, "GLBで保存…", out)
        self.assertEqual((warns, leaked), ([], []))
        self.qapp.processEvents()
        self.assertGreater(dlg.status.height(), dlg.status.fontMetrics().height() * 2)   # 折り返している
        self.assertGreaterEqual(dlg.status.geometry().top(), dlg.preview.geometry().bottom())

    def test_cancelling_the_file_dialog_saves_nothing(self):
        dlg = self.open_dialog()
        before = dlg.status.text()
        warns, leaked, _asked = self.save(dlg, "OBJで保存…", "")
        self.assertEqual((warns, leaked), ([], []))
        self.assertEqual(dlg.status.text(), before)

    def test_file_dialog_starts_in_the_output_folder(self):
        """相対の名前（model.obj）だけを渡すと、処理の作業フォルダー（インストールの置き場など）で開いた。
        本体の書き出しと同じく、設定の「描いた絵の保存先」から始める"""
        dlg = self.open_dialog()
        folder = self.d / "pictures"
        folder.mkdir()
        real_get = self.w.settings.get
        # 設定は差し替えて読む（試験から本物の設定の置き場へ書かない）
        with mock.patch.object(self.w.settings, "get", lambda key: str(folder) if key == "output_dir" else real_get(key)):
            _w, _l, asked = self.save(dlg, "OBJで保存…", "")
            _w, _l, asked_glb = self.save(dlg, "GLBで保存…", "")
        self.assertEqual(asked[0][0], "OBJで保存")
        self.assertEqual(Path(asked[0][1]), folder / "model.obj")
        self.assertEqual(Path(asked_glb[0][1]), folder / "model.glb")
        # 保存先が無いときは、作業フォルダーではなくホームから始める
        with mock.patch.object(self.w.settings, "get", lambda key: str(self.d / "gone") if key == "output_dir" else real_get(key)):
            _w, _l, asked = self.save(dlg, "OBJで保存…", "")
        self.assertEqual(Path(asked[0][1]), Path.home() / "model.obj")


class FormTest(Base):
    def test_every_input_and_button_has_a_tooltip(self):
        """OBJ と GLB の違いや、幅・高さ・厚みが何かは、見出しだけでは分からなかった。説明はツールチップに出す"""
        dlg = self.open_dialog()
        form = dlg.findChild(QFormLayout)
        labels = [form.itemAt(i, QFormLayout.LabelRole).widget().text() for i in range(form.rowCount())]
        self.assertEqual(labels, ["形", "幅", "高さ", "厚み"])
        for i in range(form.rowCount()):
            field = form.itemAt(i, QFormLayout.FieldRole).widget()
            self.assertIsInstance(field, (QComboBox, QSpinBox))
            self.assertTrue(field.toolTip(), labels[i])
            self.assertEqual(form.itemAt(i, QFormLayout.LabelRole).widget().toolTip(), field.toolTip())
        for b in dlg.findChildren(QPushButton):
            self.assertTrue(b.toolTip(), b.text())

    def test_lengths_show_their_unit_and_glb_is_in_meters(self):
        """幅・高さ・厚みは mm で、欄に単位を出す。GLB は glTF 2.0 の決まり（長さはメートル）に合わせて書く。
        前は単位が出ず、初期値の幅 100 が glTF を読む道具では 100 メートルの物として開いた"""
        dlg = self.open_dialog()
        for spin in dlg.findChildren(QSpinBox):
            self.assertEqual(spin.suffix(), " mm")
        document, _binary = _glb_document(dlg.current_glb())
        position = document["accessors"][0]
        self.assertEqual([round(v, 6) for v in position["max"]], [0.1, 0.0, 0.02])
        self.assertEqual([round(v, 6) for v in position["min"]], [0.0, -0.1, 0.0])
        self.assertIn("# units: millimeters", dlg.current_obj().splitlines()[:3])

    def test_widget_methods_are_not_hidden_by_fields(self):
        """width・height・depth を欄の名前に使うと、窓を画面に収める処理（window_fit.fit）が dlg.width() で落ちた"""
        from PySide6.QtCore import QSize
        dlg = self.open_dialog()
        self.assertIsInstance(dlg.width(), int)
        self.assertIsInstance(dlg.height(), int)
        self.assertIsInstance(dlg.depth(), int)
        self.assertIsInstance(dlg.size(), QSize)
        from atelier.ui import window_fit
        window_fit.fit(dlg)


if __name__ == "__main__":
    unittest.main()
