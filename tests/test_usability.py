"""投げなわと多角形の選択を、画面の道具から押して最後まで通す。四角の選択と同じ仕組み（消す・塗る・写す・切り取る・AI の直し）に乗るか。
前は選択が四角だけで、斜めの所や曲がった所だけを直したいときに、要らない所まで範囲に入った"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402


class SelectionToolsTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.settings.set("output_dir", str(self.d / "out"))
        src = self.d / "a.png"
        figure((100, 100)).save(src)
        self.w.edit_image(str(src))
        self.w.show()
        self.c = self.w.canvas
        self.c.resize(400, 400)
        self.c.actual()
        self.qapp.processEvents()

    def tearDown(self):
        self.w.dirty = False
        self.w.close()
        self.tmp.cleanup()

    def vp(self, x, y):
        from PySide6.QtCore import QPointF
        return self.c.mapFromScene(QPointF(x, y))

    def press(self, kind, x, y, button=None):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        button = button or Qt.LeftButton
        types = {"press": QMouseEvent.Type.MouseButtonPress, "move": QMouseEvent.Type.MouseMove,
                 "release": QMouseEvent.Type.MouseButtonRelease, "double": QMouseEvent.Type.MouseButtonDblClick}
        held = Qt.NoButton if kind == "release" else button
        pt = QPointF(self.vp(x, y))
        e = QMouseEvent(types[kind], pt, self.c.viewport().mapToGlobal(pt), button if kind != "move" else Qt.NoButton,
                        held, Qt.NoModifier)
        handler = {"press": self.c.mousePressEvent, "move": self.c.mouseMoveEvent,
                   "release": self.c.mouseReleaseEvent, "double": self.c.mouseDoubleClickEvent}[kind]
        handler(e)

    def triangle_by_polygon(self):
        self.w.tool_actions["polygon"].trigger()
        self.assertEqual(self.c.tool, "polygon")
        for x, y in ((10, 10), (90, 10), (10, 90)):
            self.press("press", x, y)
            self.press("release", x, y)
        self.press("double", 10, 90)
        self.assertIsNotNone(self.c.selection_shape)

    def pixel(self, x, y):
        return self.c.layers[self.c.current].image.pixelColor(x, y)

    def test_polygon_select_and_clear_only_inside(self):
        self.triangle_by_polygon()
        before_out = self.pixel(85, 85).rgba()
        self.w.shared["sel_clear"].trigger()
        self.assertEqual(self.pixel(20, 20).alpha(), 0)   # 三角の中は消えた
        self.assertEqual(self.pixel(85, 85).rgba(), before_out)   # 三角の外（四角の中）は残る
        self.c.undo()
        self.assertEqual(self.pixel(20, 20).alpha(), 255)

    def test_lasso_drag_fill_copy_cut_paste(self):
        from PySide6.QtGui import QColor
        self.w.tool_actions["lasso"].trigger()
        pts = [(10, 10), (90, 10), (90, 50), (50, 90), (10, 50)]
        self.press("press", *pts[0])
        for p in pts[1:]:
            self.press("move", *p)
        self.press("release", *pts[-1])
        self.assertIsNotNone(self.c.selection_shape)
        self.assertFalse(self.c.sel_item.isVisible())
        self.assertTrue(self.c.sel_path_item.isVisible())
        self.c.color = QColor(0, 0, 255)
        self.w.shared["sel_fill"].trigger()
        self.assertEqual(self.pixel(30, 30).blue(), 255)
        self.assertNotEqual(self.pixel(88, 88).rgb(), QColor(0, 0, 255).rgb())   # 切った角の外は塗らない
        self.w.shared["copy"].trigger()
        n = len(self.c.layers)
        self.w.shared["paste"].trigger()
        self.assertEqual(len(self.c.layers), n + 1)
        self.assertEqual(self.c.current, len(self.c.layers) - 1)   # 貼った物は一番上で選んだ状態
        self.c.select(0)
        self.w.shared["cut"].trigger()
        self.assertEqual(self.pixel(30, 30).alpha(), 0)

    def test_ai_fix_uses_polygon_shape(self):
        self.triangle_by_polygon()
        regions = self.w.fix_regions("笑顔に")
        self.assertEqual(len(regions), 1)
        mask = regions[0][0]
        self.assertEqual(mask.getpixel((20, 20)), 255)
        self.assertEqual(mask.getpixel((85, 85)), 0)   # 三角の外は AI に渡さない

    def test_polygon_escape_and_short(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeyEvent
        self.w.tool_actions["polygon"].trigger()
        self.press("press", 10, 10)
        self.press("release", 10, 10)
        self.c.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.assertEqual(self.c.poly_points, [])
        self.assertIsNone(self.c.selection)

    def test_alpha_from_color_panel(self):
        """色の欄の透明度を 50% にすると、塗った所が半分透ける。見本の色を選び直しても透明度は残る"""
        from PySide6.QtGui import QColor
        cp = self.w.color_panel
        cp.set_color(QColor("#ff0000"))
        cp.alpha_box.setValue(50)
        self.assertEqual(cp.alpha_slider.value(), 50)
        self.assertEqual(cp.alpha_preview.color.alpha(), 128)
        cp.set_color(QColor("#0000ff"))   # 見本を押したのと同じ
        self.assertEqual(self.c.color.alpha(), 128)
        n = len(self.c.layers)
        self.c.add_layer()
        self.assertEqual(len(self.c.layers), n + 1)
        self.w.tool_actions["select"].trigger()
        self.press("press", 10, 10)
        self.press("move", 50, 50)
        self.press("release", 50, 50)
        self.w.shared["sel_fill"].trigger()
        px = self.pixel(30, 30)
        self.assertTrue(120 <= px.alpha() <= 136, px.alpha())
        cp.alpha_slider.setValue(100)
        self.assertEqual(self.c.color.alpha(), 255)

    def test_no_selection_tells(self):
        said = []
        self.w.notify = lambda *a, **k: said.append(a[0])
        self.w.shared["sel_fill"].trigger()
        self.assertTrue(said and "選択範囲" in said[0])


class EnglishTest(unittest.TestCase):
    """言語を English にして開くと、メニューの外（ボタン・欄・ツールチップ・ダイアログ・右クリック）も英語になるか。
    前はメニューだけが英語で、ほかは日本語のままだった"""

    def setUp(self):
        from atelier.ui import i18n
        from atelier.app.main_window import Window
        from atelier.app.settings import Settings
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.store = Settings()
        self.old = self.store.store.value("language")
        self.store.set("language", "English")
        i18n._ACTIVE.clear()   # アプリは開くたびに決め直す。前の試験の窓が決めた言語を引き継がない
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.show()
        self.qapp.processEvents()
        self.i18n = i18n

    def tearDown(self):
        if self.old is None:
            self.store.store.remove("language")
        else:
            self.store.set("language", self.old)
        self.w.dirty = False
        self.w.close()
        self.i18n.install(self.qapp, "日本語")
        self.tmp.cleanup()

    def test_widgets_tooltips_tabs(self):
        w = self.w
        tabs = w.ai_panel.tabs
        names = [tabs.tabText(i) for i in range(tabs.count())]
        self.assertIn("Prompt", names)
        self.assertEqual(w.tool_actions["lasso"].toolTip(), "Lasso Select (drag around) (L)")
        self.assertEqual(w.color_panel.alpha_slider.toolTip()[:13], "Color opacity")
        self.assertEqual(w.color_panel.tabs.tabText(0), "Color")
        # 保存する並びは日本語の名前のまま（英語の名前で残すと、日本語に戻したときに並びが戻らない）
        self.assertIn("指示", w.ai_tabs.order())

    def test_dialog_and_context_menu(self):
        from PySide6.QtWidgets import QMenu, QMessageBox
        box = QMessageBox(QMessageBox.Information, "パレット", "このファイルはパレットとして読めませんでした")
        box.show()
        self.qapp.processEvents()
        self.assertEqual(box.text(), "This file could not be read as a palette.")
        box.close()
        m = QMenu()
        m.addAction("レイヤーを足す")
        m.addAction("元に戻す（Ctrl+Z）")
        m.show()
        self.qapp.processEvents()
        self.assertEqual([a.text() for a in m.actions()], ["Add Layer", "Undo (Ctrl+Z)"])
        m.close()

    def test_no_japanese_left_in_window(self):
        """窓の言葉は、値として残す選ぶ欄・一覧の中身を除いて全部英語にする。言葉を足して英語を書き忘れると、ここで落ちる
        （前は 944 個のうち 687 個が日本語のまま残り、1 行の中で混ざる物もあった）"""
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import (QAbstractButton, QGroupBox, QLabel, QLineEdit, QPlainTextEdit, QSpinBox, QTabWidget, QWidget)
        left = set()

        def see(*texts):
            left.update(x for x in texts if self.i18n._JAPANESE.search(x))
        self.i18n.translate_widgets(self.w, "English")   # まだ開いていない隅の部品は、見える直前に換わる
        for x in self.w.findChildren(QWidget):
            see(x.toolTip())
            if isinstance(x, (QAbstractButton, QLabel)) and not x.property(self.i18n.USER_TEXT):
                see(x.text())
            elif isinstance(x, (QLineEdit, QPlainTextEdit)):
                see(x.placeholderText())
            elif isinstance(x, QGroupBox):
                see(x.title())
            elif isinstance(x, QSpinBox):
                see(x.prefix(), x.suffix())
            elif isinstance(x, QTabWidget):
                see(*(x.tabText(i) for i in range(x.count())))
        for a in self.w.findChildren(QAction):
            see(a.text(), a.toolTip(), a.statusTip())
        self.assertEqual(sorted(left), [])

    def test_choices_keep_their_values(self):
        """選ぶ欄とブラシの一覧は、見せる文字だけを英語にする（値まで換えると、設定の引き当てと保存が外れる）"""
        from PySide6.QtCore import QLocale
        from PySide6.QtWidgets import QComboBox
        box = next(b for b in self.w.findChildren(QComboBox) if b.findText("単色") >= 0)
        self.assertEqual(box.currentText(), "単色")
        self.assertEqual(box.view().itemDelegate().displayText("単色", QLocale()), "Single Color")
        names = self.w.brush_list
        self.assertEqual(names.item(0).text(), "ペン")
        self.assertEqual(names.itemDelegate().displayText("鉛筆", QLocale()), "Pencil")

    def test_leftover_tabs_are_hidden(self):
        """欄を並べ直したあとに Qt が残すタブの帯を、英語の画面でも隠す（残った帯だけが日本語の文字のままで、
        欄の名前と合わず、キャンバスの左の端からのぞいていた）"""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QDockWidget, QTabBar
        from tests.test_uifix import app
        a = app()
        self.w.resize(1500, 950)
        for _ in range(20):
            a.processEvents()
        docks = {self.i18n.t(d.windowTitle(), "English"): d for d in self.w.findChildren(QDockWidget)}
        for bar in self.w.findChildren(QTabBar, options=Qt.FindDirectChildrenOnly):
            names = [self.i18n.t(bar.tabText(i), "English") for i in range(bar.count())]
            if bar.isVisible() and bar.geometry().intersects(self.w.rect()):
                self.assertEqual([n for n in names if n not in docks or docks[n].isHidden()], [], f"使われていないタブが出ている: {names}")

    def test_late_text_and_mixed_lines(self):
        """出したあとに変わった言葉も英語になり、英語にしきれない行は日本語のまま残る（1 行の中で混ぜない）"""
        t = self.i18n.t
        label = self.w.layer_panel.active
        label.setText("選んでいるレイヤー: レイヤー 3")
        label.grab()
        self.assertEqual(label.text(), "Selected layer: Layer 3")
        self.assertEqual(t("工程 3/11 線画　累計 5 工程", "English"), "Stage 3/11 Line Art · 5 stages so far")
        self.assertEqual(t("経過 1分05秒　残り約 20秒", "English"), "Elapsed 1 min 05 s · about 20 s left")
        self.assertEqual(t("編成: 自分の組", "English"), "Model set: 自分の組")   # 利用者の付けた名前はそのまま
        self.assertEqual(t("元に戻す（表に無い補い）", "English"), "元に戻す（表に無い補い）")
        self.assertEqual(t("崩れ 2 件。一番上のレイヤーに置きました。見て決めてください", "English"),
                         "2 broken parts found. Placed on the top layer. Look and decide")

    def test_menu_order_kept_after_rename(self):
        """「ディレクトリを開く」を「フォルダーを開く」に直したあとも、前の名前で残したメニューの並びが効く"""
        import json

        from PySide6.QtCore import QSettings

        from atelier.ui import menu_editor
        store = QSettings(str(self.d / "old.ini"), QSettings.IniFormat)
        store.setValue(menu_editor.MENU_KEY, json.dumps({"ファイル": ["ディレクトリを開く"]}, ensure_ascii=False))
        self.assertEqual(menu_editor._load(store, menu_editor.MENU_KEY, {}), {"ファイル": ["フォルダーを開く"]})

    def test_key_names_same_in_both_languages(self):
        """キーの割り当ては日本語の名前で残す。英語で同じ名前になる操作（カラーと色）があり、英語の画面だけ別の名前で残っていた"""
        from atelier.app import key_bindings
        names = set(key_bindings.collect(self.w))
        self.assertIn("ウィンドウ/欄の位置/カラー/左", names)
        self.assertEqual([n for n in names if self.i18n._JAPANESE.search(n) is None and n in self.i18n.EN.values() and n not in self.i18n.EN], [])


if __name__ == "__main__":
    unittest.main()
