"""案内の札の見た目の試験（札が透けて、下の欄の文字と重なった）"""
import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402


class TourCardTest(unittest.TestCase):
    def test_card_paints_its_own_background(self):
        """案内の札は、テーマの見た目が当たっていなくても地を塗る（透けて下の欄の文字と重なった）"""
        from PySide6.QtWidgets import QMainWindow
        from atelier.ui.tour import Tour, Step
        app = QApplication.instance() or QApplication([])
        win = QMainWindow()
        win.resize(600, 400)
        win.show()
        t = Tour(win, [Step(lambda: None, "見出し", "説明")])
        t.start()
        end = time.time() + 0.8   # 出てくる動きが終わるまで
        while time.time() < end:
            app.processEvents()
            time.sleep(0.02)
        self.assertTrue(t.card.autoFillBackground())
        self.assertEqual(t.card.palette().color(t.card.backgroundRole()).alpha(), 255)
        t.finish()
        win.close()


if __name__ == "__main__":
    unittest.main()
