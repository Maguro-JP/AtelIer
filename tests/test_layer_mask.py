"""レイヤーマスク。足す（全部見せる・選択範囲の外を隠す）・マスクに描く（ブラシで隠す・消しゴムで見せる・濃さで半分）・
一時的に無効にする・適用する・消すが、画面の表示・合成（flatten）・書き出し・作業ファイルの保存と読み込みで同じに効くこと、
元に戻す・やり直すで戻ること、マスクの無い前の版の作業ファイルがそのまま開けることを確かめる。
窓の試験は、本物の窓のメニュー「レイヤー」→「レイヤーマスク」から足し、絵の上をマウスでなぞって隠れることを見る"""
import json
import os
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, QRect, QRectF  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QStyleOptionGraphicsItem  # noqa: E402

from atelier.files import project_file  # noqa: E402
from atelier.paint.canvas import Canvas, Layer, blank  # noqa: E402

W, H = 80, 60


def rgba(img, x, y):
    return QColor.fromRgba(img.pixel(x, y)).getRgb()


def screen(c) -> QImage:
    """画面の部品（LayerItem.paint）で重ねた絵。flatten とは別の経路で、利用者が見ている物"""
    out = blank(W, H)
    p = QPainter(out)
    opt = QStyleOptionGraphicsItem()
    opt.exposedRect = QRectF(0, 0, W, H)
    for it in sorted(c.items, key=lambda x: x.zValue()):
        p.save()
        it.paint(p, opt)
        p.restore()
    p.end()
    return out


def stroke(c, tool, pts, opacity=1.0, size=12):
    """人の筆と同じ順（控え → 描き始め → なぞる → 離す）で描く"""
    c.tool = tool
    if tool == "pen":
        c.set_brush("ペン")
    c.size = size
    c.brush_opacity = opacity
    c.snapshot()
    c.begin_stroke()
    for a, b in zip(pts, pts[1:]):
        c.stroke(QPointF(*a), QPointF(*b))
    c.end_stroke()


class Base(unittest.TestCase):
    def setUp(self):
        self.qapp = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        self.c = c = Canvas()
        top = blank(W, H, QColor("red"))
        c._reset([Layer("白", blank(W, H, QColor("white"))), Layer("赤", top)], 1)

    def tearDown(self):
        self.tmp.cleanup()

    def same_everywhere(self, x, y, want):
        """画面・合成・書き出し（PSD の重ねた 1 枚）で同じ色"""
        c = self.c
        self.assertEqual(rgba(c.flatten(), x, y), want, "合成")
        self.assertEqual(rgba(screen(c), x, y), want, "画面")
        self.assertEqual(rgba(project_file.psd_snapshot(c)["merged"], x, y), want, "書き出し")
        layer = project_file.psd_snapshot(c)["layers"][1]
        self.assertEqual(rgba(layer.image, x, y)[3] == 0, want == (255, 255, 255, 255), "PSD のレイヤー")


class MaskCanvasTest(Base):
    def test_without_mask_nothing_changes(self):
        # マスクの無いレイヤーは前と同じ画素（足す前の合成と比べる）
        self.assertEqual(rgba(self.c.flatten(), 40, 30), (255, 0, 0, 255))
        self.assertEqual(rgba(screen(self.c), 40, 30), (255, 0, 0, 255))

    def test_reveal_all_then_brush_hides_eraser_reveals(self):
        c = self.c
        self.assertTrue(c.add_mask())
        self.assertTrue(c.editing_mask())
        self.same_everywhere(40, 30, (255, 0, 0, 255))   # 全部見せるマスクは何も隠さない
        stroke(c, "pen", [(10, 30), (70, 30)])
        self.same_everywhere(40, 30, (255, 255, 255, 255))   # ブラシで描いた所は隠れて下の白が見える
        self.same_everywhere(40, 5, (255, 0, 0, 255))
        self.assertEqual(rgba(c.layers[1].image, 40, 30), (255, 0, 0, 255))   # 絵の画素は変えていない
        stroke(c, "eraser", [(30, 30), (50, 30)])
        self.same_everywhere(40, 30, (255, 0, 0, 255))   # 消しゴムで消すと見える
        self.same_everywhere(12, 30, (255, 255, 255, 255))   # 消しゴムの穂先（太さの 2 倍）の外

    def test_half_opacity_hides_half(self):
        c = self.c
        c.add_mask()
        stroke(c, "pen", [(10, 30), (70, 30)], opacity=0.5)
        r, g, b, _a = rgba(c.flatten(), 40, 30)
        self.assertEqual((r, b), (255, g))
        self.assertTrue(100 < g < 160, g)   # 赤と白の中ほど
        self.assertEqual(rgba(screen(c), 40, 30), rgba(c.flatten(), 40, 30))

    def test_outside_selection_and_toggle_apply_delete(self):
        c = self.c
        c.set_selection(QRect(0, 0, 40, H))
        self.assertTrue(c.add_mask(outside_selection=True))
        c.set_selection(None)
        self.same_everywhere(10, 30, (255, 0, 0, 255))
        self.same_everywhere(70, 30, (255, 255, 255, 255))
        self.assertTrue(c.set_mask_enabled(False))
        self.same_everywhere(70, 30, (255, 0, 0, 255))   # 無効の間は全部見せる
        self.assertTrue(c.set_mask_enabled(True))
        self.same_everywhere(70, 30, (255, 255, 255, 255))
        self.assertTrue(c.apply_mask())
        self.assertIsNone(c.layers[1].mask)
        self.assertEqual(rgba(c.layers[1].image, 70, 30)[3], 0)   # 焼き込んで透明
        self.same_everywhere(70, 30, (255, 255, 255, 255))
        c.undo()
        self.assertIsNotNone(c.layers[1].mask)
        self.assertEqual(rgba(c.layers[1].image, 70, 30), (255, 0, 0, 255))
        self.assertTrue(c.delete_mask())
        self.same_everywhere(70, 30, (255, 0, 0, 255))
        c.undo()
        self.same_everywhere(70, 30, (255, 255, 255, 255))

    def test_outside_selection_needs_selection(self):
        self.assertFalse(self.c.add_mask(outside_selection=True))
        self.assertIsNone(self.c.layers[1].mask)

    def test_undo_redo_of_mask_strokes(self):
        c = self.c
        c.add_mask()
        stroke(c, "pen", [(10, 30), (70, 30)])
        self.assertEqual(rgba(c.flatten(), 40, 30), (255, 255, 255, 255))
        c.undo()
        self.assertEqual(rgba(c.flatten(), 40, 30), (255, 0, 0, 255))
        c.redo()
        self.assertEqual(rgba(c.flatten(), 40, 30), (255, 255, 255, 255))
        c.undo()
        c.undo()   # マスクを足す前
        self.assertIsNone(c.layers[1].mask)
        c.redo()
        self.assertIsNotNone(c.layers[1].mask)

    def test_picture_mode_draws_on_picture(self):
        c = self.c
        c.add_mask()
        c.set_mask_edit(False)
        self.assertFalse(c.editing_mask())
        c.color = QColor("blue")
        stroke(c, "pen", [(10, 30), (70, 30)])
        self.assertEqual(rgba(c.layers[1].image, 40, 30)[:3], (0, 0, 255))
        self.assertEqual(rgba(c.flatten(), 40, 30)[:3], (0, 0, 255))

    def test_selection_fill_hides_and_clear_reveals_on_mask(self):
        c = self.c
        c.add_mask()
        c.set_selection(QRect(50, 0, 30, H))
        self.assertTrue(c.fill_selection())   # マスクに塗ると隠す
        self.same_everywhere(60, 30, (255, 255, 255, 255))
        self.assertEqual(rgba(c.layers[1].image, 60, 30), (255, 0, 0, 255))
        c.set_selection(QRect(55, 0, 10, H))
        self.assertTrue(c.clear_selection_area())   # マスクの中を消すと見せる
        c.set_selection(None)
        self.same_everywhere(60, 30, (255, 0, 0, 255))
        self.same_everywhere(75, 30, (255, 255, 255, 255))
        c.undo()
        self.same_everywhere(60, 30, (255, 255, 255, 255))

    def test_merge_down_bakes_mask(self):
        c = self.c
        c.add_mask()
        stroke(c, "pen", [(10, 30), (70, 30)])
        before = c.flatten()
        self.assertTrue(c.merge_down())
        self.assertEqual(len(c.layers), 1)
        self.assertEqual(rgba(c.flatten(), 40, 30), rgba(before, 40, 30))
        self.assertEqual(rgba(c.flatten(), 40, 5), rgba(before, 40, 5))


class MaskFileTest(Base):
    def test_save_and_reopen_same(self):
        c = self.c
        c.add_mask()
        stroke(c, "pen", [(10, 30), (70, 30)], opacity=0.5)
        c.set_selection(None)
        before = c.flatten()
        path = Path(self.tmp.name) / "a.atelier"
        project_file.save(c, path)
        with zipfile.ZipFile(path) as z:
            row = json.loads(z.read("manifest.json"))["layers"][1]
            self.assertEqual(row["mask"], "layers/001.mask.png")
            gray = QImage.fromData(z.read(row["mask"]), "PNG")
        self.assertEqual(QColor(gray.pixel(40, 5)).value(), 255)   # 白が見せる
        self.assertLess(QColor(gray.pixel(40, 30)).value(), 200)    # 濃いほど隠す
        d = Canvas()
        project_file.load(d, path)
        self.assertIsNotNone(d.layers[1].mask)
        self.assertEqual(d.flatten(), before)   # 開き直しても画素が全部同じ
        self.assertEqual(project_file.preview(path), before)
        # 無効にしたことも残る
        d.set_mask_enabled(False)
        project_file.save(d, path)
        e = Canvas()
        project_file.load(e, path)
        self.assertFalse(e.layers[1].mask_on)
        self.assertEqual(rgba(e.flatten(), 40, 30), (255, 0, 0, 255))

    def test_old_project_without_mask_opens(self):
        # マスクの行の無い前の版の作業ファイル（行に mask が無い）
        path = Path(self.tmp.name) / "old.atelier"
        project_file.save(self.c, path)
        with zipfile.ZipFile(path) as z:
            rows = json.loads(z.read("manifest.json"))["layers"]
        self.assertTrue(all("mask" not in r for r in rows))
        d = Canvas()
        project_file.load(d, path)
        self.assertTrue(all(layer.mask is None for layer in d.layers))
        self.assertEqual(d.flatten(), self.c.flatten())

    def test_work_keep_round_trip(self):
        from atelier.files import work_keep
        c = self.c
        c.add_mask()
        stroke(c, "pen", [(10, 30), (70, 30)])
        state = work_keep.capture(c)
        key = str(Path(self.tmp.name) / "pic.png")
        blank(W, H, QColor("white")).save(key)
        work_keep.write(state, key)   # 絵の隣（一時のフォルダー）に書く
        got = work_keep.read(key)
        self.assertIsNotNone(got)
        self.assertIsNotNone(got["layers"][1].mask)
        self.assertTrue(work_keep.same(state, work_keep.capture(c)))
        d = Canvas()
        work_keep.apply(d, got)
        self.assertEqual(d.flatten(), c.flatten())


class MaskWindowTest(unittest.TestCase):
    """本物の窓で、メニューからマスクを足し、絵の上をマウスでなぞって隠れることを見る"""

    def test_menu_add_and_draw_hides(self):
        from tests.test_brushtools import drag, window
        from tests.test_layertools import menu_action
        w = window()
        c = w.canvas
        c.layers[c.current].image.fill(QColor("red"))
        c.changed.emit()
        a = menu_action(w, "レイヤー", "マスクを足す（全部見せる）")
        self.assertIsNotNone(a)
        self.assertTrue(a.toolTip())
        self.assertTrue(a.isEnabled())
        a.trigger()
        self.assertIsNotNone(c.layers[c.current].mask)
        self.assertTrue(c.editing_mask())
        self.assertTrue(menu_action(w, "レイヤー", "マスクに描く").isChecked())
        QApplication.processEvents()
        self.assertIn("マスクに描いています", w.layer_panel.active.text())   # 描く先が見て分かる
        x, y = c.size_px()[0] // 2, c.size_px()[1] // 2
        under = rgba(c.flatten(without=c.layers[c.current]), x, y)
        w.tool_actions["pen"].trigger()
        drag(c, [(x - 30, y), (x - 10, y), (x + 10, y), (x + 30, y)])
        self.assertEqual(rgba(c.flatten(), x, y), under)   # なぞった所は隠れて下が見える
        self.assertEqual(rgba(c.layers[c.current].image, x, y)[:3], (255, 0, 0))   # 絵は残っている
        w.tool_actions["eraser"].trigger()
        drag(c, [(x - 30, y), (x - 10, y), (x + 10, y), (x + 30, y)])
        self.assertEqual(rgba(c.flatten(), x, y)[:3], (255, 0, 0))   # 消しゴムで見せる
        c.undo()
        self.assertEqual(rgba(c.flatten(), x, y), under)
        menu_action(w, "レイヤー", "マスクを有効にする").trigger()   # チェックを外す
        self.assertFalse(c.layers[c.current].mask_on)
        self.assertEqual(rgba(c.flatten(), x, y)[:3], (255, 0, 0))
        menu_action(w, "レイヤー", "マスクを消す").trigger()
        self.assertIsNone(c.layers[c.current].mask)
        self.assertFalse(menu_action(w, "レイヤー", "マスクを消す").isEnabled())
        w.dirty = False
        w.close()


if __name__ == "__main__":
    unittest.main()
