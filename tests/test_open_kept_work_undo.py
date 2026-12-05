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


if __name__ == "__main__":
    unittest.main()
