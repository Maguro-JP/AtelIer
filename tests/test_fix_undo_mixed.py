"""赤ペンで直したあとに、ほかの絵の操作やほかの道具の「元に戻す（Ctrl+Z）」「やり直す（Ctrl+Y）」が混ざっても、
直しのレイヤーと直しに使った印が組で戻り、関係の無い操作と一緒に戻らないかを、窓から押して確かめる（偽の模型）。
AI の結果は元に戻すで戻せる決まり（CLAUDE.md）と、赤ペンの印は元に戻す・やり直すができる決まり（依頼の K2）による。
- 直したあとに別の絵の操作（印の右クリックの「囲んだ物を消す」）を挟むと、Ctrl+Z はその操作を先に戻し、
  次の Ctrl+Z で直しのレイヤーと印を組で戻す（直しの印が、別の操作のレイヤーと一緒に戻らない）
- 直したあとにペンへ持ち替えて Ctrl+Z を押しても、直しのレイヤーと直しに使った印が組で戻る。赤ペンに戻して押す
  Ctrl+Z は印を外すだけで、直す前の別の絵の操作（レイヤーを足す）を戻さない
- ペンのまま Ctrl+Y を押すと、直しのレイヤーが戻り、直しに使った印もまた消える"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QPainterPath  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, assume_parts, wait_bg, wait_idle  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402
from tests.test_mark_fix_request import RECTS  # noqa: E402

NOTES = ("目を大きく", "口を小さく", "髪を整える")


class FixUndoMixedTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        assume_parts(self)   # 偽の描き手で直しを走らせる。torch の無い機械でも直しの道を通す
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.old_home = os.environ.get("ATELIER_HOME")
        os.environ["ATELIER_HOME"] = str(self.d / "home")
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.settings.set("output_dir", str(self.d / "out"))
        src = self.d / "a.png"
        figure().save(src)
        self.w.resize(1200, 800)
        self.w.show()
        self.w.canvas.replace_with_image(str(src))
        QTest.qWait(50)
        self.w.entry.setText("")

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        if self.old_home is None:
            os.environ.pop("ATELIER_HOME", None)
        else:
            os.environ["ATELIER_HOME"] = self.old_home
        self.tmp.cleanup()

    def mark(self, rect, note):
        pen = self.w.canvas.redpen
        path = QPainterPath()
        path.addRect(QRectF(*rect))
        n = pen.add_shape(path)
        self.assertTrue(n)
        pen.set_text(n, note)

    def fix(self):
        """赤ペンの道具で印 3 つを描き、「囲んだ所を直す」と同じ道で直す"""
        self.w.tool_actions["redpen"].trigger()
        for rect, note in zip(RECTS, NOTES):
            self.mark(rect, note)
        self.w.fix_marked()
        wait_idle(self.qapp, self.w, 60)
        wait_bg(self.qapp, self.w)
        self.assertIsNone(self.w.thread, "直しが終わらない")
        self.assertEqual(self.names()[-1], "赤ペンの直し 1")
        self.assertEqual(self.w.canvas.redpen.texts, [])

    def names(self):
        return [layer.name for layer in self.w.canvas.layers]

    def press(self, tool, key):
        self.w.tool_actions[tool].trigger()
        self.assertEqual(self.w.canvas.tool, tool)
        self.w.shared[key].trigger()

    def test_later_canvas_op_is_undone_before_the_fix(self):
        from atelier.ai import fix_menu
        pen = self.w.canvas.redpen
        self.fix()
        fixed = self.names()
        self.mark(RECTS[2], "")   # 直したあとに印を 1 つ描き、その印の右クリックの「囲んだ物を消す」を掛ける
        self.assertTrue(fix_menu.apply_tool(self.w, "erase", 1))
        self.assertEqual(self.names(), fixed + ["囲んだ物を消す"])
        self.press("redpen", "undo")   # 1 回目: 最後に描いた印が外れる
        self.assertEqual(self.names(), fixed + ["囲んだ物を消す"])
        self.assertEqual(pen.texts, [])
        self.press("redpen", "undo")   # 2 回目: 直しのあとの「囲んだ物を消す」が外れる。直しの印はまだ戻らない
        self.assertEqual(self.names(), fixed, "直しのあとの操作より先に、直しが戻った")
        self.assertEqual(pen.texts, [], "直しの印が、別の操作のレイヤーと一緒に戻った")
        self.press("redpen", "undo")   # 3 回目: 直しのレイヤーと直しに使った印が組で戻る
        self.assertEqual(self.names(), fixed[:-1])
        self.assertEqual(pen.texts, list(NOTES))

    def test_undo_with_other_tool_takes_back_the_fix(self):
        pen = self.w.canvas.redpen
        self.w.canvas.add_layer()   # 直す前の別の絵の操作
        added = self.names()
        self.fix()
        self.press("pen", "undo")
        self.assertEqual(self.names(), added, "ペンの Ctrl+Z で直しのレイヤーが外れない")
        self.assertEqual(pen.texts, list(NOTES), "ペンの Ctrl+Z で直しのレイヤーは外れたのに、印が戻らない")
        self.press("redpen", "undo")   # 赤ペンに戻した Ctrl+Z は、直す前に最後に描いた印だけを外す
        self.assertEqual(self.names(), added, "赤ペンの Ctrl+Z で、直す前のレイヤーを足す操作まで戻った")
        self.assertEqual(pen.texts, list(NOTES[:2]))

    def test_redo_with_other_tool_puts_the_fix_back(self):
        pen = self.w.canvas.redpen
        self.fix()
        fixed = self.names()
        self.press("pen", "undo")
        self.assertEqual(pen.texts, list(NOTES))
        self.press("pen", "redo")
        self.assertEqual(self.names(), fixed, "ペンの Ctrl+Y で直しのレイヤーが戻らない")
        self.assertEqual(pen.texts, [], "ペンの Ctrl+Y で直しのレイヤーは戻ったのに、直しに使った印が残る")
        self.press("redpen", "undo")   # 戻した直しも、赤ペンの Ctrl+Z 1 回で組で戻る
        self.assertEqual(self.names(), fixed[:-1])
        self.assertEqual(pen.texts, list(NOTES))


if __name__ == "__main__":
    unittest.main()
