"""レイヤーのピックアップ（F144）。並びを動かさず画面の重ね順だけを一番上にする機能なので、
画面の絵は変わり、並び・作業ファイル・書き出し・合成・元に戻すの履歴は変わらないこと、
チェックを外すと前の見え方に戻ることを、欄の右クリックと行の右端のチェックボックス（利用者と同じ経路）で確かめる"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.files import project_file  # noqa: E402
from atelier.panels.layer_panel import ROLE_FRONT, LayerPanel, front_rect  # noqa: E402
from atelier.paint.canvas import Canvas, Layer, blank  # noqa: E402

W, H = 120, 80


def screen(c: Canvas) -> QImage:
    """画面に出ているレイヤーの重なり（場面を絵の大きさで描かせる）"""
    img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.white)
    p = QPainter(img)
    c.scene().render(p, QRectF(0, 0, W, H), QRectF(0, 0, W, H))
    p.end()
    return img


class LayerPickupTest(unittest.TestCase):
    def setUp(self):
        self.qapp = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        self.c = c = Canvas()
        c._reset([Layer("下の赤", blank(W, H, QColor("red"))), Layer("上の青", blank(W, H, QColor("blue")))], 1)
        self.lp = LayerPanel(c)
        self.lp.resize(260, 300)
        self.lp.show()
        self.qapp.processEvents()

    def tearDown(self):
        self.lp.close()
        self.tmp.cleanup()

    def item(self, name):
        lst = self.lp.list
        return next(lst.item(r) for r in range(lst.count()) if lst.item(r).text() == name)

    def menu(self, name, checked):
        rect = self.lp.list.visualItemRect(self.item(name))
        acts = [a for a in self.lp.context_menu(rect.center()).actions() if a.text() == "ピックアップ"]
        self.assertEqual(len(acts), 1, "右クリックに「ピックアップ」が 1 つだけ無い")
        self.assertTrue(acts[0].isCheckable())
        self.assertEqual(acts[0].isChecked(), checked, "右クリックのチェックが今の状態と違う")
        acts[0].trigger()
        self.qapp.processEvents()

    def click_mark(self, name):
        lst = self.lp.list
        QTest.mouseClick(lst.viewport(), Qt.LeftButton, pos=front_rect(lst.visualItemRect(self.item(name)), lst.font()).center())
        self.qapp.processEvents()

    def state(self):
        c = self.c
        path = Path(self.tmp.name) / f"w{len(os.listdir(self.tmp.name))}.atelier"
        project_file.save(c, path)
        _manifest, layers = project_file.read(path)
        return ([layer.name for layer in c.layers], [(n, img, v, o) for n, img, v, o in layers], c.flatten(),
                c.merged_image(), len(c.undo_stack), len(c.redo_stack))

    def test_pickup_changes_screen_only(self):
        c = self.c
        before_screen, before = screen(c), self.state()
        self.assertEqual(before_screen.pixelColor(10, 10), QColor("blue"))
        self.menu("下の赤", False)
        self.assertEqual(c.front_index(), 0)
        self.assertEqual(screen(c).pixelColor(10, 10), QColor("red"), "ピックアップしても画面が変わらない")
        after = self.state()
        self.assertEqual(after[0], before[0], "レイヤーの順番が変わった")
        self.assertEqual(after[1], before[1], "作業ファイルの中身が変わった")
        self.assertEqual(after[2], before[2], "書き出しの絵（重ねた絵）が変わった")
        self.assertEqual(after[3], before[3], "合成した絵が変わった")
        self.assertEqual(after[4:], before[4:], "元に戻すの履歴が変わった")
        self.assertTrue(self.item("下の赤").data(ROLE_FRONT), "行にピックアップの印が付かない")
        self.menu("下の赤", True)
        self.assertEqual(c.front_index(), -1)
        self.assertEqual(screen(c), before_screen, "チェックを外しても前の見え方に戻らない")

    def test_row_mark_hidden_layer_and_swap(self):
        c = self.c
        c.set_visible(0, False)
        c.select(1)
        before_screen = screen(c)
        self.click_mark("下の赤")
        self.assertEqual(c.front_index(), 0, "行の右端のチェックボックスでピックアップできない")
        self.assertEqual(c.current, 1, "チェックを入れたら描くレイヤーが替わった")
        self.assertEqual(screen(c).pixelColor(10, 10), QColor("red"), "隠したレイヤーをピックアップしても見えない")
        self.assertFalse(c.layers[0].visible, "表示の切り替えが変わった")
        self.assertEqual(c.flatten().pixelColor(10, 10), QColor("blue"), "隠したレイヤーが書き出しの絵に入った")
        self.click_mark("上の青")   # 別のレイヤーにすると入れ替わる（1 枚だけ）
        self.assertEqual(c.front_index(), 1)
        self.assertEqual(sum(it.front for it in c.items), 1)
        self.click_mark("上の青")   # 外すと戻る
        self.assertEqual(c.front_index(), -1)
        self.assertEqual(screen(c), before_screen)

    def test_follows_layer_through_reorder_undo_delete(self):
        c = self.c
        c.set_front(0)
        c.select(0)
        c.move_layer(1)   # ピックアップは並びの番号ではなくレイヤーに付く
        self.assertEqual(c.front_index(), 1)
        c.undo()
        self.assertEqual(c.front_index(), 0, "元に戻すでピックアップが外れた")
        c.select(0)
        c.delete_layer()
        self.assertEqual(c.front_index(), -1, "消したレイヤーがピックアップに残った")

    def test_same_name_layers_keep_pickup_through_undo(self):
        """同じ名前のレイヤーが 2 枚あっても、元に戻す・やり直すでピックアップが別の同名レイヤーへ移らず、
        ピックアップしたレイヤーが無くなったら同名の残りへ移さずに外す（#575）"""
        c = self.c
        c.select(0)
        c.duplicate_layer()   # 1 枚目の「下の赤 のコピー」
        c.layers[c.current].image.fill(QColor("green"))
        c.select(0)
        c.duplicate_layer()   # 2 枚目の「下の赤 のコピー」（1 枚目の下に入る）
        c.layers[c.current].image.fill(QColor("yellow"))
        names = [layer.name for layer in c.layers]
        self.assertEqual(names.count("下の赤 のコピー"), 2)

        def picked():
            i = c.front_index()
            return c.layers[i].image.pixelColor(0, 0).name() if i >= 0 else None

        c.set_front(max(i for i, n in enumerate(names) if n == "下の赤 のコピー"))   # 並びで後ろの方（緑）
        self.assertEqual(picked(), QColor("green").name())
        c.add_layer()
        c.undo()
        self.assertEqual(picked(), QColor("green").name(), "元に戻すでピックアップが同じ名前の別のレイヤーへ移った")
        c.redo()
        self.assertEqual(picked(), QColor("green").name(), "やり直すでピックアップが同じ名前の別のレイヤーへ移った")
        c.undo()

        c.set_front(names.index("下の赤 のコピー"))   # 並びで前の方（黄）
        self.assertEqual(picked(), QColor("yellow").name())
        c.undo()   # 黄のコピーを足す前に戻すと、黄は無くなる
        self.assertEqual(c.front_index(), -1, "無くなったレイヤーのピックアップが同じ名前のレイヤーへ移った")

if __name__ == "__main__":
    unittest.main()
