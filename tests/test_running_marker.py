"""起動中の印（running）: 2 つ目の起動（--open で開いた起動を含む）を閉じても、動いている 1 つ目の起動の印を消さない。

印は共有の QSettings に 1 つだけあり、次の起動が「前の回が正しく閉じたか」を見るのに使う（自動保存を戻すかを聞く、
落ちた記録を知らせる）。前は、2 つ目の起動が 1 つ目の番号を自分の番号で上書きし、閉じるときは自分の番号かを見ずに
0 を書いていた。そのため 2 つ目を閉じたあとに 1 つ目が落ちると、次の起動で戻すかを聞かず、落ちた記録も知らせなかった"""
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("ATELIER_CHECK", "off")

from PySide6.QtCore import QSettings  # noqa: E402

from atelier.app.window.files import FilesMixin  # noqa: E402
from atelier.app.window.process_check import crashed_before  # noqa: E402

RESTORE = "前回は正しく閉じられませんでした。自動保存した絵を開きますか。"
CRASH_NOTE = "前に落ちたときの記録があります"


def other_launch():
    """動いている 1 つ目の起動の代わり。印に書かれる番号を持つ、生きている別のプロセス"""
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])


def crash(proc):
    """1 つ目の起動が落ちたのと同じにする（印に番号を残したまま居なくなる）"""
    if proc.poll() is None:
        proc.kill()
    proc.wait(60)


class FakeLaunch(FilesMixin):
    """main() が起動のときに呼ぶ窓の口だけを持つ。印は本物の offer_restore で書く（別のプロセスの代わりに、
    起動ごとに同じ置き場を別の QSettings で開く）"""
    mode_tour = None

    def __init__(self, ini: Path):
        self.layout_store = QSettings(str(ini), QSettings.IniFormat)
        self.notes, self.opened = [], None

    def show(self): pass
    def ask_models(self): pass
    def ask_words_once(self): pass
    def upgrade_models(self): pass
    def check_ai(self): pass
    def offer_paused(self): return False
    def start_mode(self, ask=None): return ""
    def maybe_tour(self): pass
    def check_update(self): pass

    def open_path(self, path, restore=False):
        self.opened = path

    def notify(self, text, kind="info", detail="", on_click=None):
        self.notes.append(text)


class MainLaunchTest(unittest.TestCase):
    """本物の main() を、窓とアプリの外側だけ差し替えて起動ごとに流す"""

    def setUp(self):
        from tests.test_editing import app
        app()   # main() の QTimer.singleShot が動く Qt の土台
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        self.ini, self.log, self.autosave = d / "atelier.ini", d / "crash.log", d / "autosave.atelier"
        self.log.write_text("==== 起動 ====\n", encoding="utf-8")
        self.autosave.write_bytes(b"autosave")   # 1 つ目の起動の絵の自動保存

    def launch(self, argv):
        """1 回の起動。閉じるときに呼ばれる aboutToQuit の処理を返す（呼ぶと閉じたのと同じ）"""
        from atelier.app import main_window as mw
        app, w = mock.MagicMock(), FakeLaunch(self.ini)
        with mock.patch.object(sys, "argv", argv), mock.patch.object(mw, "QApplication", return_value=app), \
                mock.patch.object(mw, "Window", return_value=w), mock.patch.object(mw, "dark"), \
                mock.patch("atelier.app.crash_log.install"), \
                mock.patch("atelier.app.crash_log.path", return_value=self.log), \
                mock.patch("atelier.ui.window_fit.install"), \
                mock.patch("atelier.ai.logo_maker.icon_png", return_value=None), \
                mock.patch("atelier.extensions.load_bundled"), mock.patch("atelier.extensions.load_dropins"), \
                mock.patch("atelier.extensions.load_entry_points"), \
                mock.patch("atelier.app.migrate_dialog.offer_on_start"), \
                mock.patch("atelier.files.project_file.autosave_path", return_value=self.autosave), \
                mock.patch("atelier.app.window.files.QMessageBox") as box, mock.patch("sys.exit"):
            mw.main()
        w.asked = [c.args[2] for c in box.call_args_list if len(c.args) > 2]
        quits = [c.args[0] for c in app.aboutToQuit.connect.call_args_list]
        self.assertTrue(quits)   # 閉じるときの処理が付いている（付いていなければ試験の意味が無い）
        return w, lambda: [f() for f in quits]

    def mark(self) -> int:
        return int(QSettings(str(self.ini), QSettings.IniFormat).value("running", 0) or 0)

    def first_launch(self):
        """動いている 1 つ目の起動。offer_restore で書いた印と、前に見た落ちた記録の位置を置く"""
        a = other_launch()
        self.addCleanup(crash, a)
        s = QSettings(str(self.ini), QSettings.IniFormat)
        s.setValue("running", a.pid)
        s.setValue("crashlog_size", self.log.stat().st_size)
        s.sync()
        return a

    def crash_and_relaunch(self, a):
        """1 つ目の起動が落ちたあとの次の起動で、戻すかを聞き、落ちた記録を知らせる"""
        with open(self.log, "a", encoding="utf-8") as f:
            f.write("Fatal Python error: Segmentation fault\n")
        crash(a)
        c, close_c = self.launch(["atelier"])
        self.assertIn(RESTORE, c.asked)   # 自動保存を戻すかを聞く
        self.assertIn(CRASH_NOTE, c.notes)   # 落ちた記録を知らせる
        self.assertEqual(int(c.layout_store.value("running")), os.getpid())   # 落ちた起動の印は引き継ぐ
        close_c()
        self.assertEqual(self.mark(), 0)   # 自分の印は、正しく閉じたら 0 にする

    def test_closing_open_launch_keeps_first_launch_mark(self):
        a = self.first_launch()
        picture = Path(self.tmp.name) / "result.png"
        o, close_o = self.launch(["atelier", "--open", str(picture)])   # AI の結果を別ファイルで開いた起動
        self.assertEqual(o.opened, str(picture))
        self.assertEqual(o.asked, [])
        close_o()
        self.assertEqual(self.mark(), a.pid)   # 閉じても、ほかの起動の印を消さない
        self.crash_and_relaunch(a)

    def test_closing_second_launch_keeps_first_launch_mark(self):
        a = self.first_launch()
        b, close_b = self.launch(["atelier"])   # 2 つ目の起動（普通の起動）
        self.assertEqual(b.asked, [])   # 1 つ目は動いているので、落ちた扱いにしない
        self.assertEqual(int(b.layout_store.value("running")), a.pid)   # 動いている起動の印を上書きしない
        close_b()
        self.assertEqual(self.mark(), a.pid)
        self.crash_and_relaunch(a)

    def test_own_launch_marks_and_clears(self):
        b, close_b = self.launch(["atelier"])
        self.assertEqual(int(b.layout_store.value("running")), os.getpid())
        close_b()
        self.assertEqual(self.mark(), 0)
        c, _ = self.launch(["atelier"])
        self.assertEqual(c.asked, [])   # 正しく閉じた次は聞かない
        self.assertNotIn(CRASH_NOTE, c.notes)


class WindowCloseTest(unittest.TestCase):
    """本物の窓の offer_restore と closeEvent"""

    def window(self, tmp):
        from PySide6.QtWidgets import QApplication
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        app()
        w = Window(Studio(FakeWords(), FakePainter(), Path(tmp)))
        w.resize(1000, 700)
        w.show()
        QApplication.processEvents()
        return w

    def close(self, w):
        s = w.layout_store
        s.remove("geometry9")
        w.dirty = False
        w.close()
        self.assertIsNotNone(s.value("geometry9"))   # closeEvent を通った（閉じるときに並びを書く）

    def test_closing_window_keeps_other_launch_mark(self):
        a = other_launch()
        self.addCleanup(crash, a)
        with TemporaryDirectory() as tmp:
            w = self.window(tmp)
            s = w.layout_store
            s.setValue("running", a.pid)   # 1 つ目の起動が印を持っている（--open の起動は印を書かない）
            self.close(w)
            self.assertEqual(int(s.value("running")), a.pid)
            crash(a)
            self.assertTrue(crashed_before(s))   # 1 つ目が落ちたら、次の起動で落ちた扱いにする

    def test_second_window_does_not_take_running_launch_mark(self):
        a = other_launch()
        self.addCleanup(crash, a)
        with TemporaryDirectory() as tmp, \
                mock.patch("atelier.files.project_file.autosave_path", return_value=Path(tmp) / "none.atelier"):
            w = self.window(tmp)
            s = w.layout_store
            s.setValue("running", a.pid)
            w.offer_restore()   # 2 つ目の起動
            self.assertEqual(int(s.value("running")), a.pid)
            self.close(w)
            self.assertEqual(int(s.value("running")), a.pid)

    def test_own_window_clears_mark_on_close(self):
        with TemporaryDirectory() as tmp, \
                mock.patch("atelier.files.project_file.autosave_path", return_value=Path(tmp) / "none.atelier"):
            w = self.window(tmp)
            s = w.layout_store
            s.setValue("running", 2 ** 22 + 12345)   # 前に落ちて居なくなった起動の印
            w.offer_restore()
            self.assertEqual(int(s.value("running")), os.getpid())
            self.close(w)
            self.assertEqual(int(s.value("running") or 0), 0)   # 正しく閉じた印
            self.assertFalse(crashed_before(s))


if __name__ == "__main__":
    unittest.main()
