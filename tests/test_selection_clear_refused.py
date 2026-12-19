"""ロック・非表示のレイヤーで「選択範囲の中を消す」を押したとき、消していないのに「消しました（Ctrl+Z で戻せます）」と出さない。

前は窓が選択範囲の有無だけを見て成功の案内を出していた。キャンバスは画素も元に戻すの履歴も変えないので、
案内どおりに Ctrl+Z を押すと、直前の別の操作が戻った（Issue #547）。隣の「塗る」は戻り値を見て出している。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRect  # noqa: E402

DONE = "選択範囲の中を消しました"


class SelectionClearRefusedTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app, figure
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.resize(900, 640)
        self.w.show()
        src = self.d / "a.png"
        figure().save(src)
        self.w.edit_image(str(src))
        self.qapp.processEvents()
        self.addCleanup(self._close)
        c = self.w.canvas
        c.set_selection(QRect(4, 4, 24, 24))
        self.w.statusBar().clearMessage()

    def _close(self):
        self.w.dirty = False
        self.w.closing_checked = True
        self.w.close()

    def _refused(self, hide):
        c = self.w.canvas
        layer = c.layers[c.current]
        if hide:
            layer.visible = False
        else:
            layer.locked = True
        pixels = layer.image.copy()
        undo = len(c.undo_stack)
        self.w.selection_clear()
        self.assertEqual(layer.image, pixels, "消せないレイヤーの画素が変わった")
        self.assertEqual(len(c.undo_stack), undo, "消せないのに元に戻すの履歴が増えた")
        self.assertNotIn(DONE, self.w.statusBar().currentMessage(), "消していないのに消したと出た")

    def test_locked_layer_does_not_say_cleared(self):
        self._refused(hide=False)

    def test_hidden_layer_does_not_say_cleared(self):
        self._refused(hide=True)

    def test_editable_layer_clears_and_undo_restores(self):
        c = self.w.canvas
        layer = c.layers[c.current]
        pixels = layer.image.copy()
        undo = len(c.undo_stack)
        self.w.selection_clear()
        self.assertNotEqual(layer.image, pixels, "選択範囲の中が消えていない")
        self.assertEqual(len(c.undo_stack), undo + 1)
        self.assertIn(DONE, self.w.statusBar().currentMessage())
        c.undo()
        self.assertEqual(c.layers[c.current].image, pixels, "Ctrl+Z で今回の消去が戻らない")


if __name__ == "__main__":
    unittest.main()


class AgentCommandRefusedTest(unittest.TestCase):
    def test_chat_command_does_not_claim_erased_on_refusal(self):
        """AI のコマンドの「中を消して」も、消せなかったときは「消しました」と返さない（#547）"""
        from types import SimpleNamespace
        from atelier.agent import commands
        w = SimpleNamespace(canvas=SimpleNamespace(clear_selection_area=lambda: False))
        c = commands.BY_NAME["clear_selection"]
        self.assertEqual(commands.handle(w, "中を消して", picked=(c, "")), commands.REFUSED_CLEAR)
        w.canvas.clear_selection_area = lambda: True
        self.assertEqual(commands.handle(w, "中を消して", picked=(c, "")), c.say)
