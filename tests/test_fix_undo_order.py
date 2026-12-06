"""赤ペンで直したあとの「元に戻す（Ctrl+Z）」と「やり直す（Ctrl+Y）」が、時間の順を逆にたどるかを、窓から押して確かめる（偽の模型）。
AI の結果は元に戻すで戻せる決まり（CLAUDE.md）と、赤ペンの印は元に戻す・やり直すができる決まり（依頼の K2）による。
直したあとは赤ペンの道具のままなので、Ctrl+Z は印の操作の並びと絵の履歴の両方にかかる。
- Ctrl+Z 1 回で直しが丸ごと戻る。直しのレイヤーが外れ、直しに使った印が指示ごと戻る（直す前の形）
- 直す前に描いた印・消した印・隠した印は、直しより前の操作なので、そのあとの Ctrl+Z で新しい物から戻る
- 「囲んだ所を直す」でも、印の右クリックの「印 n に修正依頼」（印 n だけを直す道）でも同じ"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, QRectF  # noqa: E402
from PySide6.QtGui import QPainterPath  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, assume_parts, wait_bg, wait_idle  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402
from tests.test_mark_fix_request import RECTS, find, submenu  # noqa: E402

NOTES = ("目を大きく", "口を小さく", "髪を整える")


class FixUndoOrderTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        assume_parts(self)   # 偽の描き手で直しを走らせる。torch の無い機械でも直しの道を通す
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.old_home = os.environ.get("ATELIER_HOME")
        os.environ["ATELIER_HOME"] = str(self.d / "home")   # 修正依頼の自分の指示は試験の置き場に読む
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
        for n, (x, y, ww, hh) in enumerate(RECTS, 1):
            path = QPainterPath()
            path.addRect(QRectF(x, y, ww, hh))
            self.assertEqual(pen.add_shape(path), n)
            pen.set_text(n, NOTES[n - 1])
        self.w.entry.setText("")
        self.layers0 = len(self.w.canvas.layers)

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        if self.old_home is None:
            os.environ.pop("ATELIER_HOME", None)
        else:
            os.environ["ATELIER_HOME"] = self.old_home
        self.tmp.cleanup()

    def wait(self):
        wait_idle(self.qapp, self.w, 60)
        wait_bg(self.qapp, self.w)
        self.assertIsNone(self.w.thread, "直しが終わらない")

    def fix(self):
        self.w.fix_marked()   # 「囲んだ所を直す」と同じ道
        self.wait()

    def request_on_mark(self, n, name):
        """印 n の番号の丸の上で右クリックし、「印 n に修正依頼」から name を選ぶ"""
        c = self.w.canvas
        r = 13 / max(0.05, c.zoom())
        at = c.viewport().mapToGlobal(c.mapFromScene(c.redpen.marks[n - 1][0] + QPointF(-r, -r)))
        self.menu = self.w.build_canvas_menu(at)   # メニューを持っておかないと、中の項目が消える
        act = find(submenu(self.menu, f"印 {n} に修正依頼"), name)
        self.assertIsNotNone(act, "印の上の右クリックに修正依頼が無い")
        act.trigger()
        self.wait()

    def fixes(self):
        """一番上に置いた赤ペンの直しのレイヤーの数"""
        return sum(1 for layer in self.w.canvas.layers if getattr(layer, "redpen", False))

    def ctrl_z(self):
        self.assertEqual(self.w.canvas.tool, "redpen")   # 直したあとも赤ペンの道具のまま押す
        self.w.shared["undo"].trigger()

    def test_one_undo_takes_back_the_fix(self):
        pen = self.w.canvas.redpen
        self.fix()
        self.assertEqual(self.fixes(), 1)
        self.assertEqual(pen.texts, [])
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0, "Ctrl+Z 1 回で直しのレイヤーが外れない")
        self.assertEqual(len(self.w.canvas.layers), self.layers0)
        self.assertEqual(pen.texts, list(NOTES))          # 直しに使った印が指示ごと戻る（直す前の形）
        self.assertEqual(pen.hidden, [False, False, False])
        self.ctrl_z()
        # 次は、直す前の最後の操作（印 3 に指示を書いた操作）が戻る。指示の書き直しは、印を足す操作とは別の 1 つの操作
        self.assertEqual(pen.texts, list(NOTES[:2]) + [""])
        self.ctrl_z()
        self.assertEqual(pen.texts, list(NOTES[:2]))      # その次に、直す前に最後に描いた印が外れる

    def test_redo_puts_the_fix_back(self):
        pen = self.w.canvas.redpen
        self.fix()
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0)
        self.w.shared["redo"].trigger()
        self.assertEqual(self.fixes(), 1, "Ctrl+Y で直しのレイヤーが戻らない")
        self.assertEqual(pen.texts, [])                   # 直しに使った印は、直したあとと同じく消えている
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0)
        self.assertEqual(pen.texts, list(NOTES))

    def test_mark_removed_before_fix_comes_back_after_the_fix(self):
        pen = self.w.canvas.redpen
        pen.remove(2)
        self.fix()
        self.assertEqual(pen.texts, [])
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0, "Ctrl+Z 1 回で直しのレイヤーが外れない")
        self.assertEqual(pen.texts, [NOTES[0], NOTES[2]])   # 直す前に消した印は消えたまま
        self.ctrl_z()
        self.assertEqual(pen.texts, list(NOTES))            # 次の Ctrl+Z で、直す前の「消す」が戻る

    def test_hidden_mark_stays_hidden_through_undo(self):
        pen = self.w.canvas.redpen
        pen.set_hidden(3, True)
        self.fix()
        self.assertEqual(pen.texts, [NOTES[2]])
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0, "Ctrl+Z 1 回で直しのレイヤーが外れない")
        self.assertEqual(pen.texts, list(NOTES))
        self.assertEqual(pen.hidden, [False, False, True])  # 隠した印は隠したまま

    def test_one_undo_takes_back_request_on_mark(self):
        pen = self.w.canvas.redpen
        self.request_on_mark(3, "指を 5 本に")
        self.assertEqual(self.fixes(), 1)
        self.assertEqual(pen.texts, [NOTES[0], NOTES[1]])
        self.ctrl_z()
        self.assertEqual(self.fixes(), 0, "Ctrl+Z 1 回で印 n の直しのレイヤーが外れない")
        self.assertEqual(pen.texts, [NOTES[0], NOTES[1], "指を 5 本に"])   # 直した印 3 が修正依頼の指示ごと戻る
        self.assertEqual(pen.shown(), [1, 2, 3])
        self.ctrl_z()
        # 次は、修正依頼で書き直した印 3 の指示が前の指示に戻る（指示の書き直しは 1 つの操作）
        self.assertEqual(pen.texts, list(NOTES))
        self.ctrl_z()
        self.ctrl_z()
        self.assertEqual(pen.texts, [NOTES[0], NOTES[1]])   # 印 3 に最初の指示を書いた操作を戻した次に、印 3 が外れる


if __name__ == "__main__":
    unittest.main()
