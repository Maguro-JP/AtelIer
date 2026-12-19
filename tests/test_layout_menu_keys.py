"""配置のメニューの操作（寄せる・等分など）に割り当てたキーが、メニューを開き直しても同じ操作に残ること。
配置のメニューは開くたびに中身を並べ直すので、操作を作り直すと割り当てが新しい操作に引き継がれなかった（#523）"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from atelier.app import key_bindings as keys  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402


def _layout_action(window, text):
    return next(a for a in window.layout_menu.actions() if a.text() == text)


class LayoutMenuKeysTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.app = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        d = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), d))
        self.store = QSettings(str(d / "keys.ini"), QSettings.IniFormat)

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def test_key_survives_reopening_the_menu(self):
        dlg = keys.KeyDialog(self.w, self.store)
        name = next(n for n, a in dlg.actions.items() if a.text() == "左に寄せる")
        for r in range(dlg.table.rowCount()):
            if dlg.table.item(r, 0).data(Qt.UserRole) == name:
                dlg.table.item(r, 1).setData(Qt.UserRole, "Ctrl+Alt+Shift+F9")
        dlg.save()
        self.assertEqual(_layout_action(self.w, "左に寄せる").shortcut(), QKeySequence("Ctrl+Alt+Shift+F9"))
        self.w.layout_menu.aboutToShow.emit()   # メニューを開き直す
        self.assertEqual(_layout_action(self.w, "左に寄せる").shortcut(), QKeySequence("Ctrl+Alt+Shift+F9"))

    def test_saved_key_applies_after_restart_and_reopen(self):
        name = next(n for n, a in keys.collect(self.w).items() if a.text() == "左に寄せる")
        self.store.setValue(keys.PREFIX + name, "Ctrl+Alt+Shift+F8")
        keys.apply(self.w, self.store)   # 起動時に当てるのと同じ
        self.w.layout_menu.aboutToShow.emit()
        self.assertEqual(_layout_action(self.w, "左に寄せる").shortcut(), QKeySequence("Ctrl+Alt+Shift+F8"))

    def test_reopening_does_not_pile_up_actions(self):
        before = len(self.w.findChildren(type(_layout_action(self.w, "左に寄せる"))))
        for _ in range(3):
            self.w.layout_menu.aboutToShow.emit()
        self.assertEqual(len(self.w.findChildren(type(_layout_action(self.w, "左に寄せる")))), before)


if __name__ == "__main__":
    unittest.main()
