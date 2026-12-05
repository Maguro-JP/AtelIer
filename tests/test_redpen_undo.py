"""赤ペンの印の操作（足す・1 つ消す・全部消す・指示の書き直し）を、元に戻す・やり直すで戻せるか。
赤ペンの印は「隠す・全部消す・1 つずつ消す・元に戻す・やり直す」ができる形にする（CLAUDE.md の「ユーザーの決めたこと」）。
前は全部消すが元に戻すの記録を残さず、道具が赤ペンでないと消した印も書き直した指示も戻せなかった。
どちらも元に戻すが印の代わりに絵の操作（前に足したレイヤー）を戻していたので、絵の操作の数も見る。
押す所は利用者と同じ（赤ペンの道具で描く、レイヤーの欄の右クリックと「－」、キャンバスの右クリック、編集メニュー、元に戻す・やり直すの操作）"""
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
from tests.test_autosel import mouse  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402

NOTES = ["目を大きく", "口を閉じる"]


class RedPenUndoTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.show()
        self.c, self.lp = self.w.canvas, self.w.layer_panel
        self.pump()

    def tearDown(self):
        self.w.dirty = False
        self.w.close()
        self.tmp.cleanup()

    def pump(self):
        for _ in range(3):
            self.qapp.processEvents()
        self.lp.refresh()

    def open_and_add_layer(self):
        """絵を開いてレイヤーを 1 枚足す。元に戻すが印の代わりに絵の操作を戻すと、このレイヤーが消える"""
        src = self.d / "a.png"
        figure((160, 120)).save(src)
        self.w.edit_image(str(src))
        self.pump()
        self.lp.buttons["add"].click()
        self.pump()

    def draw_marks(self, count=2):
        """赤ペンの道具で印を描き、開いた指示の欄に書いて確定する（利用者と同じ経路）"""
        self.w.tool_actions["redpen"].trigger()
        self.pump()
        for k in range(count):
            x = 20 + 60 * k
            mouse(self.c, [(x, 20), (x + 30, 25), (x + 35, 60), (x + 5, 70), (x + 2, 30)])
            self.pump()
            self.assertTrue(self.w.note_box.isVisible(), "印を描いても指示の欄が開かない")
            self.w.note_edit.setText(NOTES[k])
            self.w.note_ok.click()
            self.pump()
        self.assertEqual(self.c.redpen.texts, NOTES[:count])

    def state(self):
        """印と指示、絵のレイヤーの数、絵の元に戻すの数"""
        pen = self.c.redpen
        return len(pen.marks), list(pen.texts), len(self.c.layers), len(self.c.undo_stack)

    def undo(self):
        self.w.shared["undo"].trigger()   # 編集メニューの元に戻す（Ctrl+Z）
        self.pump()

    def redo(self):
        self.w.shared["redo"].trigger()
        self.pump()

    def pen_row(self, n):
        return next(r for r in range(self.lp.list.count()) if self.lp.list.item(r).text().startswith(f"赤ペン {n}"))

    def layer_menu(self, row, text):
        item = self.lp.list.item(row)
        pos = self.lp.list.visualItemRect(item).center()
        acts = [x for x in self.lp.context_menu(pos).actions() if x.text().startswith(text)]
        self.assertTrue(acts, text)
        acts[0].trigger()
        self.pump()

    # ---- 全部消す ----
    def clear_case(self, how):
        self.open_and_add_layer()
        self.draw_marks()
        before = self.state()
        if how == "layer":     # レイヤーの欄の赤ペンの行の右クリック
            self.layer_menu(self.pen_row(1), "赤ペンの印を全部消す")
        elif how == "canvas":  # キャンバスの右クリック
            acts = [a for a in self.w.build_canvas_menu(None).actions() if a.text() == "赤ペンの印を消す"]
            self.assertTrue(acts)
            acts[0].trigger()
            self.pump()
        else:                  # 編集メニュー（Ctrl+Shift+Backspace）
            self.w.shared["redpen_clear"].trigger()
            self.pump()
        cleared = (0, [], before[2], before[3])
        self.assertEqual(self.state(), cleared)
        self.undo()
        self.assertEqual(self.state(), before, "全部消した印と指示が元に戻すで戻らない（絵の操作が戻った）")
        self.redo()
        self.assertEqual(self.state(), cleared, "やり直すで印がまた消えない")
        self.undo()
        self.assertEqual(self.state(), before)

    def test_clear_all_from_layer_panel_undo_redo(self):
        self.clear_case("layer")

    def test_clear_all_from_canvas_menu_undo_redo(self):
        self.clear_case("canvas")

    def test_clear_all_from_edit_menu_undo_redo(self):
        self.clear_case("edit")

    # ---- どの道具でも戻せる ----
    def test_removed_mark_comes_back_with_brush_tool(self):
        """筆の道具のまま、レイヤーの欄で「赤ペン 2」を選んで「－」で消し、元に戻すで印が戻る"""
        self.open_and_add_layer()
        self.draw_marks()
        before = self.state()
        self.w.tool_actions["pen"].trigger()
        self.pump()
        self.assertNotEqual(self.c.tool, "redpen")
        self.lp.list.setCurrentRow(self.pen_row(2))
        self.lp.buttons["delete"].click()
        self.pump()
        removed = (1, NOTES[:1], before[2], before[3])
        self.assertEqual(self.state(), removed)
        self.undo()
        self.assertEqual(self.state(), before, "道具が赤ペンでないと、消した印が戻らない（絵の操作が戻った）")
        self.redo()
        self.assertEqual(self.state(), removed)

    def test_rewritten_note_comes_back_with_undo(self):
        """レイヤーの欄の「赤ペン 1」の行で指示を書き直し、元に戻すで前の指示に戻る"""
        self.open_and_add_layer()
        self.draw_marks(1)
        before = self.state()
        self.w.tool_actions["pen"].trigger()
        self.pump()
        self.lp.list.item(self.pen_row(1)).setText("赤ペン 1: 手を直して")
        self.pump()
        self.assertEqual(self.c.redpen.texts, ["手を直して"])
        self.undo()
        self.assertEqual(self.state(), before, "書き直した指示が元に戻すで戻らない")
        self.redo()
        self.assertEqual(self.c.redpen.texts, ["手を直して"])
        self.assertEqual(self.state()[2:], before[2:])

    def test_undo_follows_order_of_operations(self):
        """印の操作と絵の操作は 1 つの並びで、新しい方から戻す（赤ペンの道具の間も、あとで足したレイヤーを先に戻す）"""
        self.open_and_add_layer()
        self.draw_marks(1)
        marked = self.state()
        self.lp.buttons["add"].click()   # 印のあとの絵の操作
        self.pump()
        self.assertEqual(self.c.tool, "redpen")
        self.undo()
        self.assertEqual(self.state()[:3], marked[:3], "あとで足したレイヤーより先に、前の印が戻された")
        self.redo()
        self.assertEqual(self.state()[:3], (1, NOTES[:1], marked[2] + 1))

    def test_canvas_menu_undo_enabled_for_mark_operations(self):
        """絵の操作が無くても、印の操作があればキャンバスの右クリックの元に戻す・やり直すを押せる（道具によらない）"""
        self.assertFalse(self.c.undo_stack)   # 起動したときの白いキャンバス
        self.draw_marks(1)
        self.w.tool_actions["pen"].trigger()
        self.pump()
        self.layer_menu(self.pen_row(1), "赤ペン 1 を消す")
        self.assertEqual(len(self.c.redpen.marks), 0)

        def item(label):
            return next(a for a in self.w.build_canvas_menu(None).actions() if a.text() == label)
        undo = item("元に戻す（Ctrl+Z）")
        self.assertTrue(undo.isEnabled(), "印を消したのに元に戻すを押せない")
        undo.trigger()
        self.pump()
        self.assertEqual(self.c.redpen.texts, NOTES[:1])
        redo = item("やり直す（Ctrl+Y）")
        self.assertTrue(redo.isEnabled(), "印を戻したのにやり直すを押せない")
        redo.trigger()
        self.pump()
        self.assertEqual(len(self.c.redpen.marks), 0)

    # ---- 新しい操作で並びの先が切れる ----
    def brush_stroke(self):
        """筆の道具で線を 1 本引く（新しい絵の操作）"""
        self.w.tool_actions["pen"].trigger()
        self.pump()
        n = len(self.c.undo_stack)
        mouse(self.c, [(30, 90), (60, 95), (90, 100), (120, 98)])
        self.pump()
        self.assertEqual(len(self.c.undo_stack), n + 1, "筆の線が元に戻すの並びに入らない")

    def test_new_picture_operation_drops_undone_marks(self):
        """印を元に戻したあとに筆で線を引けば、やり直すで前の印も指示も戻らない（1 つの並びの先が切れる）"""
        self.open_and_add_layer()
        self.draw_marks(1)
        self.undo()   # 指示の書き直しを戻す
        self.undo()   # 印を戻す
        self.assertEqual(len(self.c.redpen.marks), 0)
        self.brush_stroke()
        after = self.state()
        self.redo()
        self.assertEqual(self.state(), after, "新しい操作のあとのやり直すで、前に元に戻した印や指示が戻った")

    def test_click_without_mark_does_not_come_back_with_redo(self):
        """赤ペンで押しただけの点は印にしない。道具を替えてやり直すを押しても、筆で線を引いてから押しても、印として出ない"""
        self.open_and_add_layer()
        self.w.tool_actions["redpen"].trigger()
        self.pump()
        mouse(self.c, [(40, 40)])
        self.pump()
        self.assertEqual(len(self.c.redpen.marks), 0)
        self.w.tool_actions["pen"].trigger()
        self.pump()
        clicked = self.state()
        self.redo()
        self.assertEqual(self.state(), clicked, "押しただけの点が、やり直すで印として出た")
        self.brush_stroke()
        after = self.state()
        self.redo()
        self.assertEqual(self.state(), after, "押しただけの点が、やり直すで印として出た")

    # ---- 検品が足した印 ----
    def test_flaw_mark_and_its_note_undo_at_once(self):
        """検品が足した崩れの印は、印と最初の指示が 1 つの操作。元に戻す 1 回で両方消え、やり直す 1 回で両方戻る"""
        self.open_and_add_layer()
        self.w.tool_actions["pen"].trigger()
        self.pump()
        before = self.state()
        n = self.w.add_flaw_mark((40, 30, 90, 80), "指の数を直す")   # 検品（inspect_now）が崩れごとに呼ぶ所
        self.assertEqual(n, 1)
        marked = self.state()
        self.assertEqual(marked[:2], (1, ["指の数を直す"]))
        self.undo()
        self.assertEqual(self.state(), before, "元に戻す 1 回で、検品の印と指示が一緒に消えない")
        self.redo()
        self.assertEqual(self.state(), marked, "やり直す 1 回で、検品の印と指示が一緒に戻らない")


if __name__ == "__main__":
    unittest.main()
