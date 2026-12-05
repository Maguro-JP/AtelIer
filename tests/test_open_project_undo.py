"""作業ファイル（.atelier）を「開く」（Ctrl+O）で開いても、前に描いていた保存していない絵が「元に戻す」で戻ること。
前は開くと元に戻すの記録ごと消え、確かめの窓も出ないまま描いた絵が捨てられた。開いたあとは保存していない扱いも外れるので、
閉じるときにも聞かれず、描いた絵がどこにも残らなかった。
赤ペンの印も絵と一緒に替わる。戻したときに、開いた作業ファイルの印が前の絵の上に残らず、前の絵の印に戻ること。
保存先も絵と一緒に替わる。戻したときに保存先が開いた作業ファイルのまま残ると、続けて保存（Ctrl+S、閉じるときの「保存しますか」）で
開いた作業ファイルを前の絵で確かめも無く上書きし、やり直すの記録も消えるので、開いた作業ファイルが戻らなくなる"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")


class OpenProjectUndoTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.app = app()
        self.tmp = TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.dir))
        self.w.tour_first = lambda *a, **k: False   # 機能ごとの案内は、この試験で確かめる中身ではない

    def tearDown(self):
        self.w.dirty = False   # 閉じるときの「保存しますか」の窓で止めない
        self.w.close()
        self.tmp.cleanup()

    def mark(self, x: int, y: int, note: str):
        """赤ペンの印を 1 つ足して指示を書く（四角の印。利用者が囲んで書くのと同じ中身）"""
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        path = QPainterPath()
        path.addRect(QRectF(x, y, 12, 10))
        pen = self.w.canvas.redpen
        pen.set_text(pen.add_shape(path), note)

    def make_project(self, size: tuple[int, int], name: str = "work", color: str = "blue") -> Path:
        """色を塗った絵に「目を直す」の印を付けた作業ファイルを作る"""
        from PySide6.QtGui import QColor
        from atelier.files import project_file as project
        c = self.w.canvas
        c.new_canvas(*size)
        c.layers[1].image.fill(QColor(color))
        self.mark(2, 2, "目を直す")
        path = self.dir / (name + project.SUFFIX)
        project.save(c, path)
        return path

    def open(self, path: Path):
        from PySide6.QtWidgets import QFileDialog
        from tests.test_draw import wait_bg
        with mock.patch.object(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), "")):
            self.w.shared["open"].trigger()   # メニューの「開く…」と Ctrl+O と同じ操作
        wait_bg(self.app, self.w)   # 読むのは裏の糸

    def draw_unsaved(self):
        """作業ファイルとは別に、保存していない絵を描いて印を付ける"""
        c = self.w.canvas
        c.new_canvas(64, 48)
        self.w.dirty = False
        c.draw_stroke([(5, 5), (60, 40)], color="#e02030", size=5)   # 人の筆と同じ経路の 1 本
        self.mark(30, 20, "髪を直す")
        self.app.processEvents()
        self.assertTrue(self.w.dirty)
        return c.flatten()

    def open_and_check_back(self, project_size: tuple[int, int]):
        from PySide6.QtWidgets import QFileDialog
        from tests.test_draw import wait_bg
        path = self.make_project(project_size)
        kept = path.read_bytes()
        drawn = self.draw_unsaved()
        c = self.w.canvas
        self.open(path)
        self.assertEqual(c.size_px(), project_size)
        self.assertEqual(c.flatten().pixelColor(1, 1).name(), "#0000ff")
        self.assertEqual(c.redpen.texts, ["目を直す"])
        self.assertEqual(self.w.project_path, str(path))
        self.assertFalse(self.w.dirty)   # 開いたばかりの作業ファイルは保存したのと同じ

        self.w.shared["undo"].trigger()   # メニューと Ctrl+Z と同じ操作
        self.app.processEvents()
        self.assertEqual(c.size_px(), (64, 48))
        self.assertEqual(c.flatten(), drawn)            # 描いていた絵に戻る
        self.assertEqual(c.redpen.texts, ["髪を直す"])   # 開いた作業ファイルの印を前の絵の上に残さない
        self.assertTrue(self.w.dirty)                   # 戻した絵は保存していないので、閉じるときに聞かれる
        self.assertIsNone(self.w.project_path)          # 前の絵はまだ保存していない絵。保存先を開いた作業ファイルにしない

        asked = []   # 保存の置き場を聞く窓。前の絵に保存先は無いので聞く。ここでは選ばずに閉じる
        with mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: (asked.append(1), ("", ""))[1]):
            self.w.shared["save"].trigger()   # メニューの「保存」と Ctrl+S と同じ操作
        wait_bg(self.app, self.w)
        self.assertEqual(asked, [1])
        self.assertEqual(path.read_bytes(), kept)   # 開いた作業ファイルを前の絵で上書きしない

        self.w.shared["redo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), project_size)
        self.assertEqual(c.flatten().pixelColor(1, 1).name(), "#0000ff")
        self.assertEqual(c.redpen.texts, ["目を直す"])   # やり直すで開いた作業ファイルの印も戻る
        self.assertEqual(self.w.project_path, str(path))   # やり直すで保存先も開いた作業ファイルに戻る

    def test_open_project_keeps_drawn_picture_in_undo(self):
        self.open_and_check_back((30, 20))

    def test_open_same_size_project_swaps_marks_on_undo(self):
        """同じ大きさの絵では、大きさが替わったことで印が消えることも無いので、印の入れ替えを確かめられる"""
        self.open_and_check_back((64, 48))

    def test_save_after_undo_goes_to_project_opened_before(self):
        """作業ファイル A を開いて描き足し、作業ファイル B を開いてから元に戻すと、保存先は A に戻る。
        保存すると A に描き足した絵が入り、B はそのまま残る。やり直すで保存先は B に戻る"""
        from atelier.files import project_file as project
        from tests.test_draw import wait_bg
        first = self.make_project((40, 30), "first", "green")
        second = self.make_project((30, 20), "second", "blue")
        kept = second.read_bytes()
        c = self.w.canvas
        self.open(first)
        self.assertEqual(self.w.project_path, str(first))
        c.draw_stroke([(5, 5), (35, 25)], color="#e02030", size=5)
        self.app.processEvents()
        drawn = c.flatten()
        self.assertTrue(self.w.dirty)
        self.open(second)
        self.assertEqual(self.w.project_path, str(second))

        self.w.shared["undo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.flatten(), drawn)
        self.assertEqual(self.w.project_path, str(first))   # 前の絵の保存先に戻る
        self.w.shared["save"].trigger()
        wait_bg(self.app, self.w)
        self.assertEqual(second.read_bytes(), kept)   # 開いた作業ファイルを前の絵で上書きしない
        manifest, parts = project.read(first)
        self.assertEqual((parts[0][1].width(), parts[0][1].height()), (40, 30))
        self.assertEqual(parts[1][1].pixelColor(20, 15).name(), "#e02030")   # 描き足した線は前の作業ファイルに入る

        self.w.shared["redo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), (30, 20))
        self.assertEqual(self.w.project_path, str(second))

    def show_history_after_project(self, kept_work: bool) -> Path:
        """作業ファイルを開いたまま履歴の絵を出し、保存（Ctrl+S）を押す。保存先は出した絵に替わって無くなり、置き場を聞くこと。
        保存先が作業ファイルのまま残ると、出している履歴の絵で作業ファイルを確かめも無く上書きした"""
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtWidgets import QFileDialog
        from atelier.files import work_keep
        from tests.test_draw import wait_bg
        c = self.w.canvas
        img = QImage(30, 20, QImage.Format_ARGB32)
        img.fill(QColor("yellow"))
        png = self.dir / "history.png"
        img.save(str(png))
        if kept_work:   # 履歴の絵の隣に作業を残す（アプリが書くのと同じ形）
            c.show_image(str(png))
            c.draw_stroke([(2, 2), (20, 14)], color="#20c040", size=3)
            work_keep.write(work_keep.capture(c), str(png))
        path = self.make_project((40, 30))
        kept = path.read_bytes()
        self.open(path)
        self.assertEqual(self.w.project_path, str(path))
        self.w.show_history_image(str(png))
        wait_bg(self.app, self.w)
        self.assertEqual(c.size_px(), (30, 20))
        self.assertIsNone(self.w.project_path)   # 出した履歴の絵は作業ファイルではない

        asked = []
        with mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: (asked.append(1), ("", ""))[1]):
            self.w.shared["save"].trigger()   # メニューの「保存」と Ctrl+S と同じ操作
        wait_bg(self.app, self.w)
        self.w.wait_io()
        self.assertEqual(asked, [1])
        self.assertEqual(path.read_bytes(), kept, "開いていた作業ファイルが、出した履歴の絵で上書きされた")
        return path

    def test_history_picture_with_work_does_not_overwrite_project(self):
        """作業の残っている履歴の絵（work_open で戻す）。元に戻すで作業ファイルの絵と保存先に戻り、やり直すで保存先がまた外れること"""
        path = self.show_history_after_project(kept_work=True)
        c = self.w.canvas
        c.set_tool("pen")   # 赤ペンのままだと、元に戻すが印の取り消しに回る
        self.w.shared["undo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), (40, 30))
        self.assertEqual(self.w.project_path, str(path))
        self.w.shared["redo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), (30, 20))
        self.assertIsNone(self.w.project_path)

    def test_history_picture_without_work_does_not_overwrite_project(self):
        """作業の無い履歴の絵（絵だけを置く replace_with_image）"""
        self.show_history_after_project(kept_work=False)


    def test_new_ai_picture_does_not_overwrite_project(self):
        """作業ファイルを開いたまま AI が新しい絵を描いてキャンバスを置き換え（place）、保存（Ctrl+S）を押す。
        保存先が作業ファイルのまま残ると、新しい絵で作業ファイルを確かめも無く上書きした。
        元に戻すで作業ファイルの絵と保存先に戻り、やり直すで保存先がまた外れること"""
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtWidgets import QFileDialog
        from tests.test_draw import wait_bg
        c = self.w.canvas
        path = self.make_project((40, 30))
        kept = path.read_bytes()
        self.open(path)
        self.assertEqual(self.w.project_path, str(path))
        img = QImage(30, 20, QImage.Format_ARGB32)
        img.fill(QColor("yellow"))
        png = self.dir / "new_ai.png"
        img.save(str(png))
        self.w.mode.setCurrentIndex(0)   # 新しく描く（キャンバスを置き換える道）
        self.w.place(str(png))
        wait_bg(self.app, self.w)
        self.assertEqual(c.size_px(), (30, 20))
        self.assertIsNone(self.w.project_path)   # 新しく描いた絵は作業ファイルではない

        asked = []
        with mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: (asked.append(1), ("", ""))[1]):
            self.w.shared["save"].trigger()   # メニューの「保存」と Ctrl+S と同じ操作
        wait_bg(self.app, self.w)
        self.w.wait_io()
        self.assertEqual(asked, [1])
        self.assertEqual(path.read_bytes(), kept, "開いていた作業ファイルが、新しく描いた絵で上書きされた")

        c.set_tool("pen")   # 赤ペンのままだと、元に戻すが印の取り消しに回る
        self.w.shared["undo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), (40, 30))
        self.assertEqual(self.w.project_path, str(path))
        self.w.shared["redo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), (30, 20))
        self.assertIsNone(self.w.project_path)


if __name__ == "__main__":
    unittest.main()
