"""設定の「ショートカットキー」の使う・使わない。使わない間はメニューの操作のキーが空になり、戻すと元のキーに戻ること、
設定が保存されて次の起動でも当たること、使わない間も入力欄に文字を打ててコピー・貼り付けができること、緊急停止は効くことを確かめる"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtGui import QAction, QShortcut  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from atelier.app import shortcut_switch  # noqa: E402
from atelier.app import settings as st  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402


def _keys(window) -> dict:
    """窓の中の、キーの付いた操作とそのキー"""
    found = {a: a.shortcut().toString() for a in window.findChildren(QAction) if not a.shortcut().isEmpty()}
    found.update({s: s.key().toString() for s in window.findChildren(QShortcut) if not s.key().isEmpty()})
    return found


class ShortcutSwitchTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.app = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        d = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), d))
        self.w.settings = st.Settings(QSettings(str(d / "s.ini"), QSettings.IniFormat))
        self.w.show()

    def tearDown(self):
        shortcut_switch.apply_all(shortcut_switch.ON)   # アプリ全体のキーの止めを残さない（ほかの試験に響く）
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def _choose(self, value: str):
        """設定の窓で選んで保存したのと同じ道を通す（open_settings が開いた窓で値を選び、保存を押す）"""
        def exec_(dlg):
            dlg.inputs["shortcuts"][1].setCurrentText(value)
            dlg.save()
            return True
        with mock.patch.object(st.SettingsDialog, "exec", exec_), \
                mock.patch.object(type(self.w), "storage_changed", lambda *a: None):
            self.w.open_settings()

    def test_menu_keys_go_empty_and_come_back(self):
        self.assertEqual(self.w.settings.get("shortcuts"), "使う")   # 既定は使う
        before = _keys(self.w)
        settings_act = next(a for a in before if isinstance(a, QAction) and a.text() == "設定…")
        self.assertEqual(before[settings_act], "Ctrl+,")
        self.assertGreater(len(before), 20)
        self._choose("使わない")
        after = _keys(self.w)
        self.assertEqual(settings_act.shortcut().toString(), "")
        self.assertEqual(set(after), {self.w.emergency_stop})   # 残るのは緊急停止だけ
        self.assertEqual(self.w.emergency_stop.shortcut().toString(), "Shift+Esc")
        self._choose("使う")
        self.assertEqual(_keys(self.w), before)   # QAction も QShortcut も、元のキーに戻る

    def test_setting_is_saved_and_applied_on_next_start(self):
        self._choose("使わない")
        reopened = st.Settings(QSettings(self.w.settings.store.fileName(), QSettings.IniFormat))
        self.assertEqual(reopened.get("shortcuts"), "使わない")
        field = next(f for f in st.FIELDS if f[0] == "shortcuts")
        dlg = st.SettingsDialog(reopened)
        self.assertEqual(dlg.inputs["shortcuts"][1].toolTip(), field[5])   # 説明はツールチップで出す
        self.assertIn("緊急停止", field[5])
        dlg.close()
        # 次の起動と同じ: キーを戻した窓に、保存した値を当てると外れる
        shortcut_switch.apply(self.w, shortcut_switch.ON)
        self.assertGreater(len(_keys(self.w)), 1)
        shortcut_switch.apply(self.w, reopened.get("shortcuts"))
        self.assertEqual(set(_keys(self.w)), {self.w.emergency_stop})

    def test_typing_and_copy_paste_in_entry_while_off(self):
        self._choose("使わない")
        entry = self.w.entry
        entry.setFocus()
        entry.clear()
        QTest.keyClicks(entry, "abc")
        self.assertEqual(entry.text(), "abc")
        QTest.keyClick(entry, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClick(entry, Qt.Key_C, Qt.ControlModifier)
        self.assertEqual(QApplication.clipboard().text(), "abc")
        QTest.keyClick(entry, Qt.Key_End)
        QTest.keyClick(entry, Qt.Key_V, Qt.ControlModifier)
        self.assertEqual(entry.text(), "abcabc")

    def test_key_dialog_shows_real_keys_while_off(self):
        from atelier.app import key_bindings as keys
        self._choose("使わない")
        seen = {}

        def exec_(dlg):
            seen.update({n: a.shortcut().toString() for n, a in dlg.actions.items()})
            return False
        with mock.patch.object(keys.KeyDialog, "exec", exec_):
            self.w.open_keys()
        self.assertIn("Ctrl+,", seen.values())   # 窓の中は本来のキー
        self.assertEqual(set(_keys(self.w)), {self.w.emergency_stop})   # 閉じたらまた外れる


if __name__ == "__main__":
    unittest.main()
