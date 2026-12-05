"""作業の残っている絵（隣に .layers.ora と .work.json がある絵）を履歴や「画像を開いて直す」で開いても、
前に描いていた保存していない絵（新しいキャンバス・手元の絵など、絵ごとの作業に残していない物）が「元に戻す」で戻ること。
前は作業を戻すときに元に戻すの記録ごと消え、全部元に戻しても描いた線が戻らなかった"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")


class OpenKeptWorkUndoTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtGui import QColor, QImage
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.app = app()
        self.tmp = TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.dir))
        self.w.tour_first = lambda *a, **k: False   # 機能ごとの案内は、この試験で確かめる中身ではない
        img = QImage(30, 20, QImage.Format_ARGB32)
        img.fill(QColor("blue"))
        self.png = self.dir / "kept.png"
        img.save(str(self.png))
        other = QImage(40, 30, QImage.Format_ARGB32)
        other.fill(QColor("yellow"))
        self.local = self.dir / "local.png"
        other.save(str(self.local))

    def tearDown(self):
        self.w.dirty = False   # 閉じるときの「保存しますか」の窓で止めない
        if not getattr(self, "closed", False):
            self.w.close()
        self.tmp.cleanup()

    def keep_work_on_disk(self):
        """kept.png に線を描いた作業を、アプリが書くのと同じ形（work_keep.write）で絵の隣に置く。
        アプリを開き直したときと同じく、覚えている元に戻すの記録は無い"""
        from atelier.files import work_keep
        c = self.w.canvas
        c.show_image(str(self.png))
        c.draw_stroke([(2, 2), (20, 14)], color="#20c040", size=3)
        work_keep.write(work_keep.capture(c), str(self.png))
        self.assertIsNotNone(work_keep.read(str(self.png)))

    def draw_unsaved(self):
        """絵ごとの作業に残していない新しいキャンバス（Ctrl+N と同じ new_blank）に線を描く（保存しない）"""
        c = self.w.canvas
        self.w.new_blank(64, 48)
        self.assertFalse(getattr(self.w, "work_key", None))
        c.draw_stroke([(5, 5), (60, 40)], color="#e02030", size=5)   # 人の筆と同じ経路の 1 本
        self.app.processEvents()
        return c.flatten()

    def undo_all(self) -> list:
        """「元に戻す」を記録が尽きるまで押し、通った絵を順に返す（メニューと Ctrl+Z と同じ操作）"""
        c = self.w.canvas
        seen = []
        for _ in range(100):
            if not c.undo_stack:
                break
            self.w.shared["undo"].trigger()
            self.app.processEvents()
            seen.append(c.flatten())
        return seen

    def check_opened_then_back(self, drawn):
        """作業の残っていた絵が出ていて、元に戻すで描いていた絵に戻り、やり直すで作業の絵にまた進めること"""
        from tests.test_draw import wait_bg
        c = self.w.canvas
        wait_bg(self.app, self.w)
        self.assertEqual(c.size_px(), (30, 20))
        self.assertEqual(c.flatten().pixelColor(28, 2).name(), "#0000ff")
        self.w.shared["undo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), (64, 48))
        self.assertEqual(c.flatten(), drawn)
        self.w.shared["redo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), (30, 20))
        self.assertEqual(c.flatten().pixelColor(28, 2).name(), "#0000ff")

    def test_history_open_keeps_unsaved_picture_in_undo(self):
        self.keep_work_on_disk()
        drawn = self.draw_unsaved()
        self.w.show_history_image(str(self.png))
        self.check_opened_then_back(drawn)

    def test_open_to_edit_keeps_unsaved_picture_in_undo(self):
        self.keep_work_on_disk()
        drawn = self.draw_unsaved()
        self.w.edit_image(str(self.png))
        self.check_opened_then_back(drawn)

    def test_reopen_remembered_work_keeps_unsaved_picture_in_undo(self):
        """アプリを開いている間に覚えている作業（元に戻すの記録ごと）へ戻るときも、描いていた絵が元に戻すの先に残ること。
        戻った絵の元に戻すの記録も消さない"""
        from tests.test_draw import wait_bg
        w, c = self.w, self.w.canvas
        w.show_history_image(str(self.png))
        c.draw_stroke([(2, 2), (20, 14)], color="#20c040", size=3)
        with_line = c.flatten()
        w.open_path(str(self.local))   # 手元の絵は絵ごとの作業に残さない
        wait_bg(self.app, w)
        self.assertFalse(getattr(w, "work_key", None))
        c.draw_stroke([(3, 3), (35, 25)], color="#e02030", size=5)
        self.app.processEvents()
        drawn = c.flatten()
        w.show_history_image(str(self.png))
        wait_bg(self.app, w)
        self.assertEqual(c.flatten(), with_line)
        seen = self.undo_all()
        self.assertTrue(seen)
        self.assertNotEqual(seen[0], with_line)   # 1 回目は戻った絵の線を外す（戻った絵の記録が残っている）
        self.assertTrue(any(img == drawn for img in seen), "全部元に戻しても、描いていた絵に戻らない")

    def kept_size_on_disk(self, key) -> tuple | None:
        """key の絵の隣に残っている作業の大きさ（無ければ None）"""
        from atelier.files import work_keep
        self.w.wait_io()
        state = work_keep.read(str(key))
        return tuple(state["info"]["size"]) if state else None

    def open_then_undo_back(self):
        """描いていた絵から作業の残っている絵を開き、元に戻すで描いていた絵へ戻る（戻ったあとも描き続ける）"""
        from tests.test_draw import wait_bg
        c = self.w.canvas
        self.keep_work_on_disk()
        self.draw_unsaved()
        self.w.show_history_image(str(self.png))
        wait_bg(self.app, self.w)
        self.assertEqual(c.size_px(), (30, 20))
        self.w.shared["undo"].trigger()
        self.app.processEvents()
        self.assertEqual(c.size_px(), (64, 48))
        c.draw_stroke([(8, 30), (50, 10)], color="#2040e0", size=4)
        self.app.processEvents()
        return c.flatten()

    def test_undo_back_then_open_other_keeps_kept_work(self):
        """元に戻すで描いていた絵へ戻ってから別の絵へ移っても、作業の残っていた絵の作業を描いていた絵で上書きしないこと。
        別の絵（作業の無い絵）にも描いていた絵を書かず、描いていた絵は元に戻すで戻ること"""
        from tests.test_draw import wait_bg
        drawn = self.open_then_undo_back()
        self.w.show_history_image(str(self.local))
        wait_bg(self.app, self.w)
        self.assertEqual(self.kept_size_on_disk(self.png), (30, 20), "作業の残っていた絵の作業が、描いていた絵で上書きされた")
        self.assertEqual(self.w.canvas.size_px(), (40, 30))
        self.w.shared["undo"].trigger()
        self.app.processEvents()
        self.assertEqual(self.w.canvas.flatten(), drawn)
        self.w.show_history_image(str(self.png))   # 作業の残っていた絵を出し直すと、残っていた作業が出る
        wait_bg(self.app, self.w)
        self.assertEqual(self.w.canvas.size_px(), (30, 20))
        self.assertIsNone(self.kept_size_on_disk(self.local), "作業の無い絵に、描いていた絵を作業として書いた")

    def test_undo_back_then_close_keeps_kept_work(self):
        """元に戻すで描いていた絵へ戻ってからアプリを閉じても、作業の残っていた絵の作業を上書きしないこと"""
        self.open_then_undo_back()
        self.w.dirty = False   # 閉じるときの「保存しますか」の窓で止めない
        self.w.close()
        self.closed = True
        self.assertEqual(self.kept_size_on_disk(self.png), (30, 20), "閉じると、作業の残っていた絵の作業が描いていた絵で上書きされた")

    def test_new_canvas_after_history_picture_keeps_line_in_undo(self):
        """履歴の絵を出してから新しいキャンバスに線を描き、作業の残っている絵を開いても、元に戻すで線に戻り、
        前に出した履歴の絵の作業を新しいキャンバスで上書きしないこと"""
        from tests.test_draw import wait_bg
        w, c = self.w, self.w.canvas
        self.keep_work_on_disk()
        w.show_history_image(str(self.local))   # 作業の無い履歴の絵を出す
        wait_bg(self.app, w)
        self.assertEqual(c.size_px(), (40, 30))
        drawn = self.draw_unsaved()
        w.show_history_image(str(self.png))
        wait_bg(self.app, w)
        self.assertEqual(c.size_px(), (30, 20))
        seen = self.undo_all()
        self.assertTrue(any(img == drawn for img in seen), "全部元に戻しても、新しいキャンバスに描いた線に戻らない")
        self.assertNotEqual(self.kept_size_on_disk(self.local), (64, 48), "前に出した履歴の絵の作業を、新しいキャンバスで上書きした")
        self.assertEqual(self.kept_size_on_disk(self.png), (30, 20))

    def mark(self, note: str, x: int = 4, y: int = 4):
        """今の絵に赤ペンの形の印を 1 つ足し、指示を書く（四角の道具と同じ add_shape）"""
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        pen = self.w.canvas.redpen
        path = QPainterPath()
        path.addRect(QRectF(x, y, 10, 8))
        n = pen.add_shape(path)
        self.assertTrue(n)
        pen.set_text(n, note)

    def notes_now(self) -> list:
        return list(self.w.canvas.redpen.texts)

    def check_marks_follow_undo(self, kept_note: str, drawn_note: str):
        """作業の残っていた絵を出したら、その絵の印に替わり、元に戻すで描いていた絵の印に、やり直すで作業の絵の印に戻ること。
        印を積まないと、大きさの違う絵へ戻ると rebuild が印を消し、やり直しても戻らず、次に別の絵へ移ると作業の印が空で上書きされた"""
        from tests.test_draw import wait_bg
        wait_bg(self.app, self.w)
        self.assertEqual(self.notes_now(), [kept_note])
        # 印のある絵を出すと道具が赤ペンになり、元に戻すが印の取り消しに回る。絵の元に戻すを使うのはペンに持ち替えたとき
        self.w.canvas.set_tool("pen")
        self.w.shared["undo"].trigger()
        self.app.processEvents()
        self.assertEqual(self.notes_now(), [drawn_note] if drawn_note else [])
        self.w.shared["redo"].trigger()
        self.app.processEvents()
        self.assertEqual(self.notes_now(), [kept_note])

    def keep_marked_work_on_disk(self, note: str):
        """kept.png に印を 1 つ付けた作業を、アプリが書くのと同じ形で絵の隣に置く"""
        from atelier.files import work_keep
        c = self.w.canvas
        c.show_image(str(self.png))
        self.mark(note)
        work_keep.write(work_keep.capture(c), str(self.png))
        self.assertEqual(work_keep.read(str(self.png))["info"]["notes"], [note])

    def test_history_open_keeps_marks_of_both_pictures(self):
        """描いていた絵（印あり）から、印の付いた作業の残っている絵を開いて、元に戻す・やり直すを行き来しても、どちらの印も消えないこと"""
        self.keep_marked_work_on_disk("開いた絵の指示")
        self.draw_unsaved()
        self.mark("描いていた絵の指示", 20, 20)
        self.w.show_history_image(str(self.png))
        self.check_marks_follow_undo("開いた絵の指示", "描いていた絵の指示")

    def test_history_open_keeps_marks_without_marks_before(self):
        """印の無い描いていた絵から開いても、やり直すで開いた絵の印が戻り、別の絵へ移ったあとも作業の印が空で上書きされないこと"""
        from tests.test_draw import wait_bg
        from atelier.files import work_keep
        self.keep_marked_work_on_disk("開いた絵の指示")
        self.draw_unsaved()
        self.w.show_history_image(str(self.png))
        self.check_marks_follow_undo("開いた絵の指示", "")
        self.w.show_history_image(str(self.local))
        wait_bg(self.app, self.w)
        self.w.wait_io()
        self.assertEqual(work_keep.read(str(self.png))["info"]["notes"], ["開いた絵の指示"], "作業の印が空で上書きされた")

    def test_same_size_open_does_not_leave_opened_marks_on_drawn_picture(self):
        """同じ大きさの絵どうしでも、元に戻したあと描いていた絵に開いた絵の印が残らないこと（残ると、直すがその囲みで描いていた絵を直す）"""
        from PySide6.QtGui import QColor, QImage
        img = QImage(64, 48, QImage.Format_ARGB32)
        img.fill(QColor("blue"))
        img.save(str(self.png))
        self.keep_marked_work_on_disk("開いた絵の指示")
        self.draw_unsaved()
        self.w.show_history_image(str(self.png))
        self.check_marks_follow_undo("開いた絵の指示", "")


if __name__ == "__main__":
    unittest.main()
