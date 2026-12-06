"""赤ペンで直したあとの「元に戻す（Ctrl+Z）」と「やり直す（Ctrl+Y）」を、窓から押して確かめる（偽の模型）。
AI の結果は元に戻すで戻せる決まりと、赤ペンの印は元に戻す・やり直すができる決まり（CLAUDE.md）による。
直したあとは赤ペンの道具のままなので、Ctrl+Z は印の操作の並びと絵の履歴の両方にかかる。
- Ctrl+Z 1 回で直しが丸ごと戻る。直しのレイヤーが外れ、直しに使った印が指示ごと戻る（直しで消した印を 1 つずつ戻さない）
- 直しのあとに別の道具で絵の履歴を進めたら（レイヤーを足した・直しのレイヤーを外した）、Ctrl+Z は先にそちらを戻す。
  直しのレイヤーを残したまま印だけを戻すと、次の「描く」で直した所をもう一度直す
- 直しのレイヤーを戻す記録が切れたら、Ctrl+Y で印だけを消さない"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtTest import QTest  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, assume_parts, wait_bg, wait_idle  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402
from tests.test_redpen_cleanup_after_fix import NOTES, RECTS, rect  # noqa: E402


class RedpenUndoAfterFixTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        assume_parts(self)   # 偽の描き手で直しを走らせる。torch の無い機械でも直しの道を通す
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.painter = FakePainter()
        self.w = Window(Studio(FakeWords(), self.painter, self.d))
        self.w.settings.set("output_dir", str(self.d / "out"))
        src = self.d / "a.png"
        figure().save(src)
        self.w.resize(1200, 800)
        self.w.show()
        self.w.canvas.replace_with_image(str(src))
        QTest.qWait(50)
        self.w.tool_actions["redpen"].trigger()
        pen = self.w.canvas.redpen
        for n, r in enumerate(RECTS, 1):
            self.assertEqual(pen.add_shape(rect(*r)), n)
            pen.set_text(n, NOTES[n - 1])
        self.w.entry.setText("")
        self.layers0 = len(self.w.canvas.layers)

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def wait(self):
        wait_idle(self.qapp, self.w, 60)
        wait_bg(self.qapp, self.w)
        self.assertIsNone(self.w.thread, "直しが終わらない")

    def fix(self):
        self.w.fix_marked()   # 「描く」を直すにして押すのと同じ道
        self.wait()
        self.assertEqual(self.fixes(), 1)

    def fixes(self):
        """置いた赤ペンの直しのレイヤーの数"""
        return sum(1 for layer in self.w.canvas.layers if getattr(layer, "redpen", False))

    def layers(self):
        return len(self.w.canvas.layers)

    def ctrl_z(self):
        self.w.tool_actions["redpen"].trigger()   # 赤ペンの道具で押す（直したあとの道具のまま）
        self.w.shared["undo"].trigger()

    def ctrl_y(self):
        self.w.tool_actions["redpen"].trigger()
        self.w.shared["redo"].trigger()

    def other_tool(self):
        self.w.tool_actions["pen"].trigger()   # 別の道具に替えて絵の操作をする（このあいだの Ctrl+Z は印に掛からない）

    def test_one_undo_takes_back_the_fix(self):
        pen = self.w.canvas.redpen
        self.fix()
        self.assertEqual(pen.texts, [])
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0, "Ctrl+Z 1 回で直しのレイヤーが外れない")
        self.assertEqual(self.layers(), self.layers0)
        self.assertEqual(pen.texts, list(NOTES))          # 直しに使った印が指示ごと戻る（直す前の形）
        self.assertEqual(pen.hidden, [False, False, False])
        self.ctrl_z()
        # 次は、直す前の最後の操作（印 3 に指示を書いた操作）が戻る。指示の書き直しは、印を足す操作とは別の 1 つの操作
        self.assertEqual(pen.texts, list(NOTES[:2]) + [""])
        self.ctrl_z()
        self.assertEqual(pen.texts, list(NOTES[:2]))      # その次に、直す前に最後に描いた印が外れる
        self.assertEqual(self.layers(), self.layers0)

    def test_redo_puts_the_fix_back(self):
        pen = self.w.canvas.redpen
        self.fix()
        self.ctrl_z()
        self.ctrl_y()
        self.assertEqual(self.fixes(), 1, "Ctrl+Y で直しのレイヤーが戻らない")
        self.assertEqual(pen.texts, [])                   # 直しに使った印は、直したあとと同じく消えている
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0)
        self.assertEqual(pen.texts, list(NOTES))

    def test_mark_removed_before_fix_comes_back_after_the_fix(self):
        pen = self.w.canvas.redpen
        pen.remove(2)
        self.fix()
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0)
        self.assertEqual(pen.texts, [NOTES[0], NOTES[2]])   # 直す前に消した印は消えたまま
        self.ctrl_z()
        self.assertEqual(pen.texts, list(NOTES))            # 次の Ctrl+Z で、直す前の「消す」が戻る

    def test_hidden_mark_stays_hidden_through_undo(self):
        pen = self.w.canvas.redpen
        pen.set_hidden(3, True)
        self.fix()
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0)
        self.assertEqual(pen.texts, list(NOTES))
        self.assertEqual(pen.hidden, [False, False, True])  # 隠した印は隠したまま

    def test_one_undo_takes_back_the_fix_of_one_mark(self):
        pen = self.w.canvas.redpen
        self.w.fix_with_text("目を大きく", mark=3)   # 印の右クリックの「言葉で指示…」と同じ道（印 3 だけを直す）
        self.wait()
        self.assertEqual(self.fixes(), 1)
        self.assertEqual(pen.texts, list(NOTES[:2]))
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0, "Ctrl+Z 1 回で印 3 の直しのレイヤーが外れない")
        self.assertEqual(pen.texts, list(NOTES))            # 直した印 3 が指示ごと戻る
        self.assertEqual(pen.shown(), [1, 2, 3])

    def test_layer_added_after_fix_is_undone_first(self):
        pen = self.w.canvas.redpen
        self.fix()
        fixed = self.layers()
        self.other_tool()
        self.w.canvas.add_layer()   # 直したあとに、利用者がレイヤーを足した
        self.assertEqual(self.layers(), fixed + 1)
        self.ctrl_z()
        self.assertEqual(self.layers(), fixed, "あとで足したレイヤーより先に、ほかの物を戻した")
        self.assertEqual(self.fixes(), 1)
        self.assertEqual(pen.texts, [], "直しのレイヤーを残したまま、直した所の上に印が戻った")
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0)
        self.assertEqual(self.layers(), self.layers0)
        self.assertEqual(pen.texts, list(NOTES))

    def test_fix_layer_removed_with_other_tool(self):
        pen = self.w.canvas.redpen
        self.fix()
        c = self.w.canvas
        self.other_tool()
        c.current = next(i for i, layer in enumerate(c.layers) if layer.redpen)
        c.delete_layer()   # 直しのレイヤーを、レイヤーの欄の「－」と同じ関数で外した
        self.assertEqual(self.fixes(), 0)
        self.assertEqual(self.layers(), self.layers0)
        self.ctrl_z()
        self.assertEqual(self.fixes(), 1, "Ctrl+Z が、直しのレイヤーを外した操作より先にほかの物を戻した")
        self.assertEqual(pen.texts, [])
        self.assertEqual(self.layers(), self.layers0 + 1)   # 直す前の利用者の手は外れていない
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0)
        self.assertEqual(self.layers(), self.layers0)
        self.assertEqual(pen.texts, list(NOTES))

    def test_no_redo_of_the_fix_after_drawing_more(self):
        pen = self.w.canvas.redpen
        self.fix()
        self.ctrl_z()
        self.assertEqual(pen.texts, list(NOTES))
        self.other_tool()
        self.w.canvas.add_layer()   # 直しを戻したあとに絵を変えた（直しのレイヤーを戻す記録が切れる）
        layers = self.layers()
        self.ctrl_y()
        self.assertEqual(pen.texts, list(NOTES), "直しのレイヤーが戻らないのに、印だけが消えた")
        self.assertEqual(self.fixes(), 0)
        self.assertEqual(self.layers(), layers)


if __name__ == "__main__":
    unittest.main()
