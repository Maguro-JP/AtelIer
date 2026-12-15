"""赤ペンで直したあとの印の片付けを、窓から直して確かめる（偽の模型）。
赤ペンの印は、隠す・1 つずつ消す・元に戻すができる形にする決まり（CLAUDE.md、依頼の K2）なので、直したあとは
直しに使った印だけを外す。
- 直す前に 1 つずつ消した印は、直したあとも消えたまま（戻って次の直しで直されない）
- 隠した印は直していないので、直したあとも隠したまま残る"""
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

NOTES = ("目を大きく", "口を小さく", "髪を整える")


class RedpenFixCleanupTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        assume_parts(self)   # 偽の描き手で直しを走らせる。torch の無い機械でも直しの道を通す
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.painter = FakePainter()
        # この試験は、どの印を直すかを描き直しの回数で数える。崩れの直し直し（tests/test_fix_responsibility.py）を
        # 数に混ぜないよう、崩れの検品は「崩れ無し」にする
        from unittest import mock
        flaws_off = mock.patch("atelier.ai.engine.flaws", lambda *a, **k: [])
        flaws_off.start()
        self.addCleanup(flaws_off.stop)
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
        for n, (x, y, ww, hh) in enumerate(((4, 4, 24, 24), (36, 4, 24, 24), (60, 86, 30, 34)), 1):
            path = QPainterPath()
            path.addRect(QRectF(x, y, ww, hh))
            self.assertEqual(pen.add_shape(path), n)
            pen.set_text(n, NOTES[n - 1])
        self.w.entry.setText("")

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def fix(self):
        self.w.fix_marked()
        wait_idle(self.qapp, self.w, 60)
        wait_bg(self.qapp, self.w)
        self.assertIsNone(self.w.thread, "直しが終わらない")
        return [c for c in self.painter.calls if c[0] == "redraw"]

    def test_removed_mark_stays_removed_after_fix(self):
        pen = self.w.canvas.redpen
        pen.remove(2)
        self.assertEqual(pen.texts, [NOTES[0], NOTES[2]])
        fixes = self.fix()
        self.assertEqual(len(fixes), 2)   # 残っていた印 1 と印 3 の 2 か所を直した
        # 消した「口を小さく」の印が戻ると、次の直しで利用者が消した所まで直される
        self.assertEqual(pen.texts, [])
        self.assertEqual(len(pen.marks), 0)

    def test_hidden_mark_stays_hidden_after_fix(self):
        pen = self.w.canvas.redpen
        pen.set_hidden(3, True)
        fixes = self.fix()
        self.assertEqual(len(fixes), 2)   # 隠した印は直さない
        self.assertEqual(pen.texts, [NOTES[2]])   # 隠した印は直していないので残す
        self.assertEqual(pen.hidden, [True])      # 隠したまま（直したあとに絵の上へ赤い線を出さない）


if __name__ == "__main__":
    unittest.main()
