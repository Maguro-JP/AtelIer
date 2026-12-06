"""絵が丸ごと替わる操作（作業の無い履歴の絵を出す、画像を開く、新しいキャンバス）をまたいで元に戻す・やり直すと、
赤ペンの印と保存先がそれぞれの絵の物に戻り、絵ごとの作業の印を空で上書きしないこと（B-102）。
前は替える前の絵を印と保存先の無い 1 手で積んだので、大きさの違う絵へ戻ると rebuild が印を消し、やり直しても戻らず、
戻った絵から別の絵へ移ると、その絵の作業の印が空で上書きされた（開いただけの絵なら作業のファイルごと消えた）"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")


class ReplaceUndoMarksTest(unittest.TestCase):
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
        self.a = self.picture("a.png", 30, 20, "blue")     # 作業の無い履歴の絵
        self.b = self.picture("b.png", 40, 30, "yellow")   # 大きさの違う絵
        self.c = self.picture("c.png", 50, 10, "green")    # 最後に移る別の絵

    def tearDown(self):
        self.w.dirty = False   # 閉じるときの「保存しますか」の窓で止めない
        self.w.close()
        self.tmp.cleanup()

    def picture(self, name: str, w: int, h: int, color: str) -> Path:
        from PySide6.QtGui import QColor, QImage
        img = QImage(w, h, QImage.Format_ARGB32)
        img.fill(QColor(color))
        path = self.dir / name
        img.save(str(path))
        return path

    def show(self, path: Path):
        from tests.test_draw import wait_bg
        self.w.show_history_image(str(path))
        wait_bg(self.app, self.w)

    def mark(self, note: str):
        """今の絵に赤ペンの形の印を 1 つ足し、指示を書く（四角の道具と同じ add_shape）"""
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        pen = self.w.canvas.redpen
        path = QPainterPath()
        path.addRect(QRectF(4, 4, 10, 8))
        n = pen.add_shape(path)
        self.assertTrue(n)
        pen.set_text(n, note)

    def press(self, name: str, size: tuple, notes: list, files: tuple):
        """元に戻す・やり直すを押し（メニューと Ctrl+Z と同じ操作）、戻った絵の大きさ・印・保存先を見る"""
        c = self.w.canvas
        self.w.shared[name].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), size)
        self.assertEqual(list(c.redpen.texts), notes, f"{name} で印が戻った絵の物にならない")
        self.assertEqual(self.w._files_now(), files, f"{name} で保存先が戻った絵の物にならない")

    def open(self, path: Path):
        from tests.test_draw import wait_bg
        self.w.open_path(str(path))
        wait_bg(self.app, self.w)

    def across(self, start, replace, b_size: tuple, files_a: tuple, files_b: tuple):
        """start で絵 A を出して印を付け、replace で大きさの違う絵 B に替えて印を付け、元に戻す・やり直すを行き来する"""
        start()
        self.mark("A の指示")
        self.assertEqual(self.w._files_now(), files_a)
        replace()
        self.assertEqual(self.w.canvas.size_px(), b_size)
        self.assertEqual(self.w._files_now(), files_b)
        self.mark("B の指示")
        self.w.canvas.set_tool("pen")
        # 赤ペンの印の操作は絵の操作と 1 つの並びで、どの道具でも新しい方から戻す。絵 B の指示の書き直しと印を先に戻す
        self.press("undo", b_size, [""], files_b)
        self.press("undo", b_size, [], files_b)
        self.press("undo", (30, 20), ["A の指示"], files_a)
        # やり直すで戻る絵 B は、元に戻す前の形（B の印はその前に戻してあるので無い）
        self.press("redo", b_size, [], files_b)
        self.press("undo", (30, 20), ["A の指示"], files_a)

    def check_kept_after_leaving(self):
        """元に戻すで戻った絵 A から別の絵へ移ったあと、A の隣の作業に A の印が残っていること"""
        from atelier.files import work_keep
        self.show(self.c)
        self.w.wait_io()
        state = work_keep.read(str(self.a))
        self.assertIsNotNone(state, "印を付けた絵の作業のファイルが消された")
        self.assertEqual(state["info"]["notes"], ["A の指示"], "絵の作業の印が空で上書きされた")

    def test_history_picture_without_work(self):
        """作業の無い履歴の絵どうし（replace_with_image）"""
        self.across(lambda: self.show(self.a), lambda: self.show(self.b), (40, 30), (None, None), (None, None))
        self.check_kept_after_leaving()

    def test_new_ai_picture(self):
        """作業の無い履歴の絵を、新しく描いた AI の絵で置き換える（place から place_result の replace）"""
        def draw_b():
            self.w.mode.setCurrentIndex(0)   # 新しく描く
            self.w.place(str(self.b))
        self.across(lambda: self.show(self.a), draw_b, (40, 30), (None, None), (None, None))
        self.check_kept_after_leaving()

    def test_open_image(self):
        """作業の無い履歴の絵から画像を開く（show_image）。元に戻すと開いた画像の場所も外れる"""
        self.across(lambda: self.show(self.a), lambda: self.open(self.b), (40, 30), (None, None), (None, str(self.b)))

    def test_new_canvas(self):
        """開いた画像から新しいキャンバスにする（new_blank）。元に戻すと開いた画像の場所も戻る"""
        self.across(lambda: self.open(self.a), lambda: self.w.new_blank(64, 48), (64, 48), (None, str(self.a)), (None, None))


if __name__ == "__main__":
    unittest.main()
