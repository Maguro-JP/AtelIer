"""モードを選ぶ窓の試験。起動したときにモードを選ぶ形（初めの 1 回だけ聞き、「次から聞かない」を初めから入れる）と、
大きなボタンの中に説明を書かずツールチップに出す形を、本物の窓と起動の関数（start_mode）で確かめる"""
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

from tests.test_editing import app  # noqa: E402

# 起動のたびに読む鍵。試験の前後で消し、ほかの試験に残さない（置き場は試験の間で共有）
KEYS = ("mode/current", "mode/ask", "mode/tour_illustrator", "mode/tour_logo")


class Base(unittest.TestCase):
    def setUp(self):
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        from atelier.files import paths
        self.patches = [mock.patch.object(paths, "data_home", lambda: self.d / "data"),
                        mock.patch.object(paths, "LLM_HOME", self.d / "LLM"),
                        mock.patch.object(paths, "HOME", self.d / "home")]
        for p in self.patches:
            p.start()
        self.windows = []
        from PySide6.QtCore import QSettings
        store = QSettings("AtelIer", "atelier")
        for k in KEYS:
            store.remove(k)
        # モードのツアーは済みにしておく（この試験で見るのはモードの窓だけ）
        store.setValue("mode/tour_illustrator", 1)
        store.setValue("mode/tour_logo", 1)
        store.sync()

    def tearDown(self):
        for w in self.windows:
            w.dirty = False
            w.closing_checked = True
            w.close()
        self.qapp.processEvents()
        from PySide6.QtCore import QSettings
        store = QSettings("AtelIer", "atelier")
        for k in KEYS:
            store.remove(k)
        store.sync()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def launch(self, answer):
        """起動を 1 回まねる。窓を作り、main と同じく start_mode を呼ぶ。answer(dlg) が窓での答え（選んだモードの鍵、閉じたら ""）"""
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        w = Window(Studio(FakeWords(), FakePainter(), self.d / "out"))
        w.show()
        self.qapp.processEvents()
        self.windows.append(w)
        self.asked = []

        def ask(dlg):
            self.asked.append(dlg.dont_ask.isChecked())
            return answer(dlg)
        w.start_mode(ask=ask)
        w.layout_store.sync()
        return w


def pick(key, dont_ask=None):
    def answer(dlg):
        if dont_ask is not None:
            dlg.dont_ask.setChecked(dont_ask)
        dlg.pick(key)
        return dlg.choice
    return answer


def close(dlg):
    return ""


class FirstLaunchTest(Base):
    def test_first_launch_asks_once_with_dont_ask_checked(self):
        """初めての起動ではモードを選ぶ窓が出て、「次から聞かない」が初めから入っている。選んだモードで開き、次の起動では聞かない"""
        w = self.launch(pick("logo"))
        self.assertEqual(self.asked, [True])
        self.assertEqual(w.app_mode, "logo")
        self.assertFalse(w.mode_ask_action.isChecked())   # 「表示」の「モード」の「起動したときにモードを聞く」も外れている
        w = self.launch(pick("illustrator"))
        self.assertEqual(self.asked, [])                  # 2 回目の起動では窓を出さない
        self.assertEqual(w.app_mode, "logo")              # 覚えたモードで開く
        self.assertFalse(w.mode_ask_action.isChecked())

    def test_closed_first_time_is_not_asked_again(self):
        """初めての窓を閉じたら、初めのモードで開く。聞くのは初めの 1 回だけなので、次の起動でも出さない。メニューの印も実際と合う"""
        w = self.launch(close)
        self.assertEqual(self.asked, [True])
        from atelier.app import modes
        self.assertEqual(w.app_mode, modes.DEFAULT)
        self.assertFalse(w.mode_ask_action.isChecked())
        self.launch(close)
        self.assertEqual(self.asked, [])

    def test_unchecked_keeps_asking(self):
        """「次から聞かない」を外して選んだら、次の起動でも聞く（利用者の選んだ答えを覚える）。そのときは印を外したまま出す"""
        w = self.launch(pick("logo", dont_ask=False))
        self.assertTrue(w.mode_ask_action.isChecked())
        w = self.launch(pick("illustrator", dont_ask=False))
        self.assertEqual(self.asked, [False])
        self.assertEqual(w.app_mode, "illustrator")
        w = self.launch(pick("logo"))                      # 外したままなら、また聞く
        self.assertEqual(self.asked, [False])
        self.assertEqual(w.app_mode, "logo")

    def test_menu_turns_asking_on(self):
        """「起動したときにモードを聞く」を利用者が入れたら、覚えたモードがあっても次の起動で聞く"""
        w = self.launch(pick("logo"))
        w.mode_ask_action.setChecked(True)
        w = self.launch(pick("illustrator", dont_ask=False))
        self.assertEqual(self.asked, [False])
        self.assertEqual(w.app_mode, "illustrator")


class MenuDialogTest(Base):
    """「表示」の「モード」の「モードを選ぶ…」（choose_mode）で開く窓。起動のときと同じ窓なので、
    「次から聞かない」の印は今の設定（mode/ask）を映し、選んだら次の起動に効く"""

    def open_from_menu(self, w, key, dont_ask=None):
        """メニューから窓を開いて key を選ぶ（key が "" なら閉じる）。窓に出た印の状態を返す"""
        from atelier.app import modes
        shown = []

        def fake_exec(dlg):
            shown.append(dlg.dont_ask.isChecked())
            if dont_ask is not None:
                dlg.dont_ask.setChecked(dont_ask)
            if key:
                dlg.pick(key)
            return dlg.choice
        with mock.patch.object(modes.ModeDialog, "exec", fake_exec):
            w.choose_mode()
        w.layout_store.sync()
        return shown

    def test_shows_asking_setting(self):
        """「起動したときにモードを聞く」を入れた利用者には印を外して出し、触らずに選んでも次の起動でまた聞く"""
        w = self.launch(close)
        w.mode_ask_action.setChecked(True)
        self.assertEqual(self.open_from_menu(w, "logo"), [False])
        self.assertTrue(w.mode_ask_action.isChecked())
        self.assertEqual(w.app_mode, "logo")
        self.launch(pick("illustrator"))
        self.assertEqual(self.asked, [False])

    def test_shows_not_asking_setting(self):
        """聞かない設定なら印を入れて出し、触らずに選んでも次の起動では聞かない"""
        w = self.launch(pick("logo"))
        self.assertEqual(self.open_from_menu(w, "illustrator"), [True])
        self.assertFalse(w.mode_ask_action.isChecked())
        w = self.launch(pick("logo"))
        self.assertEqual(self.asked, [])
        self.assertEqual(w.app_mode, "illustrator")

    def test_checkbox_takes_effect(self):
        """メニューから開いた窓で印を入れて選べば次から聞かず、外して選べば次から聞く。メニューの印も合わせる"""
        w = self.launch(close)
        w.mode_ask_action.setChecked(True)
        self.open_from_menu(w, "logo", dont_ask=True)
        self.assertFalse(w.mode_ask_action.isChecked())
        w = self.launch(pick("illustrator"))
        self.assertEqual(self.asked, [])
        self.open_from_menu(w, "illustrator", dont_ask=False)
        self.assertTrue(w.mode_ask_action.isChecked())
        self.launch(pick("logo"))
        self.assertEqual(self.asked, [False])

    def test_closing_changes_nothing(self):
        """閉じたら今のモードのまま。印を触っていても、聞くかどうかの設定は変えない（起動のときと同じ）"""
        w = self.launch(pick("logo"))
        self.open_from_menu(w, "", dont_ask=False)
        self.assertEqual(w.app_mode, "logo")
        self.assertFalse(w.mode_ask_action.isChecked())
        self.launch(pick("illustrator"))
        self.assertEqual(self.asked, [])


class ButtonTextTest(Base):
    def test_buttons_show_only_the_name(self):
        """大きなボタンの中には名前だけを書き、説明（ひとこと・使い方）はカーソルを合わせたときのツールチップに出す"""
        from atelier.app import modes
        w = self.launch(close)
        dlg = modes.ModeDialog(w, "logo")
        self.assertEqual(list(dlg.buttons), list(modes.MODES))
        for key, b in dlg.buttons.items():
            m = modes.MODES[key]
            self.assertEqual(b.text(), m["name"])
            self.assertNotIn("\n", b.text())
            self.assertIn(m["sub"], b.toolTip())
            self.assertIn(m["tip"], b.toolTip())
        dlg.d.show()
        self.qapp.processEvents()
        for b in dlg.buttons.values():   # 名前が幅で切れていない
            self.assertGreaterEqual(b.width(), b.fontMetrics().horizontalAdvance(b.text()))
        dlg.d.close()


if __name__ == "__main__":
    unittest.main()
