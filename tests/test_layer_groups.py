"""レイヤーのグループ。作る・解く・名前・開く閉じる・隠す・ロック・不透明度・動かす・複製・消す・出し入れが
元に戻す・やり直すで戻ること、隠したグループが合成に入らないこと、作業ファイルに残って読み直せること、
グループの無い前の版の作業ファイルがそのまま読めること、グループが有っても無くても書き出した絵の画素が同じことを、
キャンバスとレイヤーの欄（利用者と同じ経路: 欄のボタン・右クリック・Ctrl を押した行の押し・ドラッグの並べ替え）で確かめる"""
import json
import os
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.files import project_file  # noqa: E402
from atelier.paint import pro_guard  # noqa: E402
from atelier.paint.canvas import Canvas, Layer, blank  # noqa: E402
from atelier.panels import layer_group_rows as group_rows  # noqa: E402
from atelier.panels.layer_panel import LayerPanel  # noqa: E402

W, H = 64, 48
COLORS = ("white", "red", "lime", "blue", "yellow")


def pixel(img, x=W // 2, y=H // 2):
    return QColor(img.pixel(x, y))


def names(c):
    return [(layer.name, layer.group.name if layer.group else None) for layer in c.layers]


class Base(unittest.TestCase):
    def setUp(self):
        self.qapp = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        self.c = c = Canvas()
        # 下から 白・赤・緑・青・黄。上のレイヤーほど小さい四角にして、隠すと下の色が見えるようにする
        layers = [Layer("白", blank(W, H, QColor("white")))]
        for k, color in enumerate(COLORS[1:], 1):
            img = blank(W, H)
            img.fill(Qt.transparent)
            from PySide6.QtGui import QPainter
            p = QPainter(img)
            p.fillRect(k * 4, k * 3, W - k * 8, H - k * 6, QColor(color))
            p.end()
            layers.append(Layer(color, img))
        c._reset(layers, 4)

    def tearDown(self):
        self.tmp.cleanup()


class CanvasGroupTest(Base):
    def test_make_gathers_and_undo_redo(self):
        c = self.c
        before = names(c)
        g = c.group_layers([1, 3])   # 離れた赤と青。一番上の選んだレイヤー（青）の所へ寄せる
        self.assertEqual(names(c), [("白", None), ("lime", None), ("red", g.name), ("blue", g.name), ("yellow", None)])
        self.assertIs(c.layers[2].group, c.layers[3].group)
        self.assertEqual(c.layers[c.current].name, "yellow")   # 描くレイヤーは変えない
        c.undo()
        self.assertEqual(names(c), before)
        c.redo()
        self.assertIs(c.layers[2].group, c.layers[3].group, "やり直したあとも同じグループの物を 1 つにまとめ直す")

    def test_hidden_group_leaves_composite_and_blocks_drawing(self):
        c = self.c
        g = c.group_layers([3, 4])   # 青と黄
        self.assertEqual(pixel(c.flatten()), QColor("yellow"))
        c.set_group_visible(g.id, False)
        self.assertEqual(pixel(c.flatten()), QColor("lime"), "隠したグループは合成に入らない")
        self.assertTrue(c.layers[4].visible, "中のレイヤーの表示の値は書き換えない")
        refused = []
        c.refused.connect(refused.append)
        self.assertFalse(c.editable(4))
        self.assertIn("グループ", refused[-1])
        c.undo()
        self.assertEqual(pixel(c.flatten()), QColor("yellow"))
        c.set_group_locked(g.id, True)
        self.assertFalse(c.editable(3))
        c.undo()
        self.assertTrue(c.editable(3))

    def test_group_opacity_multiplies(self):
        c = self.c
        g = c.group_layers([4])
        c.set_group_opacity(g.id, 0.5)
        mid = pixel(c.flatten())
        ref = Canvas()
        ref._reset([layer.copy() for layer in c.layers], 0)
        for layer in ref.layers:
            layer.group = None
        ref.layers[4].opacity = 0.5
        ref.rebuild()
        self.assertEqual(mid, pixel(ref.flatten()), "グループの不透明度は中のレイヤーの不透明度に掛ける")
        c.undo()
        self.assertEqual(pixel(c.flatten()), QColor("yellow"))

    def test_ungroup_keeps_look(self):
        c = self.c
        g = c.group_layers([3, 4])
        c.set_group_opacity(g.id, 0.5)
        look = c.flatten()
        self.assertTrue(c.ungroup(g.id))
        self.assertTrue(all(layer.group is None for layer in c.layers))
        self.assertEqual(c.flatten(), look, "解いても見え方は変わらない（表示と不透明度を中のレイヤーに焼き込む）")
        c.undo()
        self.assertEqual(names(c)[3:], [("blue", g.name), ("yellow", g.name)])

    def test_move_duplicate_delete_rename_open(self):
        c = self.c
        g = c.group_layers([1, 2])
        c.rename_group(g.id, "地面")
        self.assertEqual(c.layers[1].group.name, "地面")
        self.assertTrue(c.move_group(g.id, 1))   # 青の上へ
        self.assertEqual([n for n, _ in names(c)], ["白", "blue", "red", "lime", "yellow"])
        c.undo()
        self.assertEqual([n for n, _ in names(c)], ["白", "red", "lime", "blue", "yellow"])
        ng = c.duplicate_group(g.id)
        self.assertEqual(len(c.layers), 7)
        self.assertEqual([layer.group.id for layer in c.layers[3:5]], [ng.id, ng.id])
        self.assertNotEqual(ng.id, g.id)
        c.undo()
        self.assertEqual(len(c.layers), 5)
        c.set_group_open(g.id, False)
        self.assertFalse(c.layers[1].group.open)
        c.undo()
        self.assertTrue(c.layers[1].group.open)
        c.delete_group(g.id)
        self.assertEqual([n for n, _ in names(c)], ["白", "blue", "yellow"])
        c.undo()
        self.assertEqual([n for n, _ in names(c)], ["白", "red", "lime", "blue", "yellow"])
        self.assertEqual(c.layers[1].group.name, "地面")

    def test_move_in_and_out_and_add_inside(self):
        c = self.c
        g = c.group_layers([1, 2])
        c.select(3)
        c.move_layer(-1)   # 青を下へ: 並びは替えずにグループへ入る
        self.assertIs(c.layers[3].group, c.layers[1].group)
        c.move_layer(1)    # 上へ: グループから出る
        self.assertIsNone(c.layers[3].group)
        c.move_layer_to(4, 2, group=c.layers[1].group)   # ドラッグで黄をグループの中へ
        self.assertEqual(names(c)[2], ("yellow", g.name))
        c.undo()
        self.assertEqual(names(c)[4], ("yellow", None))
        c.select(1)
        c.add_layer()      # グループの中で足したレイヤーは同じグループ
        self.assertEqual(c.layers[2].group.id, g.id)

    def test_pickup_and_redpen_untouched(self):
        c = self.c
        c.set_front(4)
        c.group_layers([3, 4])
        self.assertEqual(c.front_index(), 4, "ピックアップは同じレイヤーに付いたまま")
        self.assertEqual(c.redpen.marks, [])

    def test_blocked_while_pro_draws(self):
        c = self.c
        refused = []
        c.refused.connect(refused.append)
        with pro_guard.drawing(c):
            self.assertIsNone(c.group_layers([1, 2]))
        self.assertTrue(refused)
        self.assertTrue(all(layer.group is None for layer in c.layers))


class FileGroupTest(Base):
    def test_round_trip(self):
        c = self.c
        g = c.group_layers([2, 3])
        c.rename_group(g.id, "まとめ")
        c.set_group_opacity(g.id, 0.4)
        c.set_group_open(g.id, False)
        c.set_group_locked(g.id, True)
        path = Path(self.tmp.name) / "a.atelier"
        project_file.save(c, path)
        d = Canvas()
        project_file.load(d, path)
        self.assertEqual(names(d), names(c))
        got = d.layers[2].group
        self.assertIs(got, d.layers[3].group)
        self.assertEqual((got.name, got.opacity, got.open, got.locked, got.visible), ("まとめ", 0.4, False, True, True))
        self.assertEqual(d.flatten(), c.flatten())
        self.assertEqual(project_file.preview(path), c.flatten())

    def test_old_file_without_groups(self):
        """グループの無い前の版の作業ファイル（行に group が無い）"""
        c = self.c
        path = Path(self.tmp.name) / "old.atelier"
        project_file.save(c, path)
        with zipfile.ZipFile(path) as z:
            manifest = json.loads(z.read("manifest.json"))
        self.assertFalse(any("group" in row for row in manifest["layers"]), "グループの外のレイヤーは前の版と同じ行")
        d = Canvas()
        project_file.load(d, path)
        self.assertTrue(all(layer.group is None for layer in d.layers))
        self.assertEqual(d.flatten(), c.flatten())

    def test_export_same_pixels_with_or_without_groups(self):
        c = self.c
        plain = c.flatten()
        psd_plain = Path(self.tmp.name) / "plain.psd"
        project_file.export_psd(c, psd_plain)
        c.group_layers([1, 2])
        c.group_layers([4])
        self.assertEqual(c.flatten(), plain)
        psd_grouped = Path(self.tmp.name) / "grouped.psd"
        project_file.export_psd(c, psd_grouped)
        self.assertEqual(psd_plain.read_bytes()[-W * H * 3:], psd_grouped.read_bytes()[-W * H * 3:],
                         "PSD の重ねた 1 枚も同じ画素")

    def test_work_keep_round_trip(self):
        from atelier.files import work_keep
        c = self.c
        g = c.group_layers([1, 2])
        c.set_group_visible(g.id, False)
        state = work_keep.capture(c)
        key = str(Path(self.tmp.name) / "pic.png")
        blank(W, H, QColor("white")).save(key)
        work_keep.write(state, key)
        got = work_keep.read(key)
        self.assertEqual([(layer.group.id if layer.group else None) for layer in got["layers"]], [None, g.id, g.id, None, None])
        self.assertFalse(got["layers"][1].group.visible)


class PanelGroupTest(Base):
    def setUp(self):
        super().setUp()
        self.lp = LayerPanel(self.c)
        self.lp.resize(300, 420)
        self.lp.show()
        self.qapp.processEvents()

    def tearDown(self):
        self.lp.close()
        super().tearDown()

    def rows(self):
        lst = self.lp.list
        return [lst.item(r) for r in range(lst.count())]

    def header(self):
        return next(it for it in self.rows() if it.data(group_rows.ROLE_GROUP) is not None)

    def test_ctrl_click_then_button_makes_group(self):
        lp, c = self.lp, self.c
        target = next(it for it in self.rows() if it.data(Qt.UserRole) == 2)
        QTest.mouseClick(lp.list.viewport(), Qt.LeftButton, Qt.ControlModifier, lp.list.visualItemRect(target).center())
        self.assertEqual(c.current, 4, "Ctrl を押した押しでは描くレイヤーを替えない")
        lp.buttons["group_make"].click()
        # 緑（2）と選んでいる黄（4）をまとめ、緑を黄の所へ寄せる
        self.assertEqual([layer.name for layer in c.layers], ["白", "red", "blue", "lime", "yellow"])
        self.assertEqual([layer.group is not None for layer in c.layers], [False, False, False, True, True])
        self.assertEqual(self.header().text(), c.layers[3].group.name)
        self.assertTrue(all(it.data(group_rows.ROLE_DEPTH) for it in self.rows() if it.data(Qt.UserRole) in (3, 4)))
        lp.buttons["group_break"].click()
        self.assertTrue(all(layer.group is None for layer in c.layers))
        self.assertFalse(any(it.data(group_rows.ROLE_GROUP) for it in self.rows()))

    def test_header_check_name_fold_menu(self):
        lp, c = self.lp, self.c
        g = c.group_layers([3, 4])
        lp.refresh()
        head = self.header()
        head.setCheckState(Qt.Unchecked)
        self.qapp.processEvents()
        self.assertFalse(c.layers[3].group.visible)
        head = self.header()
        head.setText("上の物")
        self.qapp.processEvents()
        self.assertEqual(c.layers[3].group.name, "上の物")
        head = self.header()
        rect = lp.list.visualItemRect(head)
        QTest.mouseClick(lp.list.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(rect.left() + 8, rect.center().y()))   # 三角
        self.assertFalse(c.layers[3].group.open)
        self.assertTrue(all(it.isHidden() for it in self.rows() if it.data(Qt.UserRole) in (3, 4)), "閉じたら中の行をたたむ")
        m = lp.context_menu(lp.list.visualItemRect(self.header()).center())
        texts = [a.text() for a in m.actions()]
        for want in ("グループの名前を変える", "グループを開く", "グループを隠す", "グループをロックする", "グループを複製",
                     "グループを中のレイヤーごと消す"):
            self.assertIn(want, texts)
        self.assertFalse(any(t.startswith("このレイヤーを消す") for t in texts), "見出しの右クリックにレイヤーの項目を出さない")
        next(a for a in m.actions() if a.text() == "グループを複製").trigger()
        self.assertEqual(len(c.layers), 7)
        c.undo()
        self.assertEqual(len(c.layers), 5)
        self.assertEqual(c.layers[3].group.id, g.id)

    def test_header_focus_routes_opacity_and_delete(self):
        lp, c = self.lp, self.c
        g = c.group_layers([3, 4])
        lp.refresh()
        lp.list.setCurrentItem(self.header())
        lp.opacity.setValue(30)
        self.assertAlmostEqual(c.layers[3].group.opacity, 0.3)
        self.assertEqual(c.layers[3].opacity, 1.0, "見出しを選んでいる間は、グループの不透明度を変える")
        lp.list.setCurrentItem(self.header())
        lp._delete()
        self.assertEqual(len(c.layers), 3)
        c.undo()
        self.assertEqual(c.layers[4].group.id, g.id)

    def drag(self, src_row: int, dest_row: int):
        """一覧の行を動かす（ドラッグで落としたときと同じく、一覧の model の rowsMoved を通す）"""
        from PySide6.QtCore import QModelIndex
        self.assertTrue(self.lp.list.model().moveRow(QModelIndex(), src_row, QModelIndex(), dest_row))
        self.qapp.processEvents()

    def test_drag_layer_in_and_out_and_header(self):
        lp, c = self.lp, self.c
        g = c.group_layers([1, 2])   # 赤・緑
        lp.refresh()
        rows = self.rows()
        yellow = next(r for r, it in enumerate(rows) if it.data(Qt.UserRole) == 4)
        head = next(r for r, it in enumerate(rows) if it.data(group_rows.ROLE_GROUP))
        self.drag(yellow, head + 1)   # 見出しのすぐ下へ: グループに入る
        self.assertEqual(names(c)[3], ("yellow", g.name))
        c.undo()
        self.assertEqual(names(c)[4], ("yellow", None))
        lp.refresh()
        rows = self.rows()
        red = next(r for r, it in enumerate(rows) if it.data(Qt.UserRole) == 1)
        self.drag(red, 0)             # 一番上へ: グループから出る
        self.assertEqual(names(c)[-1], ("red", None))
        c.undo()
        lp.refresh()
        rows = self.rows()
        head = next(r for r, it in enumerate(rows) if it.data(group_rows.ROLE_GROUP))
        self.drag(head, 0)            # 見出しを一番上へ: グループを丸ごと
        self.assertEqual([n for n, _ in names(c)], ["白", "blue", "yellow", "red", "lime"])
        c.undo()
        self.assertEqual([n for n, _ in names(c)], ["白", "red", "lime", "blue", "yellow"])


if __name__ == "__main__":
    unittest.main()
