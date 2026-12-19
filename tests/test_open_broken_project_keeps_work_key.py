"""壊れた作業ファイルを開いて読めなかったとき、画面に残った前の絵の保存の対象（絵ごとの作業の置き場の鍵）を外さない（#506）。
前は読む前に鍵を外したので、読めなかったあとに描き足した線が、別の絵に替えるときの作業の保存を通らなかった。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
os.environ.setdefault("ATELIER_HOME", tempfile.mkdtemp(prefix="atelier-test-home-"))
os.environ.setdefault("LLM_HOME", tempfile.mkdtemp(prefix="atelier-test-llm-"))


class OpenBrokenProjectTest(unittest.TestCase):
    def setUp(self):
        from tempfile import mkdtemp, mktemp
        from PySide6.QtCore import QSettings
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtWidgets import QApplication
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        self.app = QApplication.instance() or QApplication([])
        self.dir = Path(mkdtemp())
        self.w = Window(Studio(FakeWords(), FakePainter(), self.dir))
        self.w.layout_store = QSettings(mktemp(suffix=".ini"), QSettings.IniFormat)
        self.w.layout_store.setValue("feature_tours", 0)
        self.pic = self.dir / "made.png"
        img = QImage(64, 48, QImage.Format_ARGB32)
        img.fill(QColor("white"))
        self.assertTrue(img.save(str(self.pic)))
        self.w.canvas.show_image(str(self.pic))
        # 履歴・ライブラリーから出した作品と同じ状態（絵ごとの作業の置き場の鍵と、描いた言葉がある）
        self.w.work_key = str(self.pic)
        self.w.inspect_prompt = "a cat"
        self.w._fix_from = None

    def tearDown(self):
        from tests.test_draw import wait_bg
        wait_bg(self.app, self.w)
        self.w.dirty = False
        self.w.close()

    def test_broken_project_keeps_work_key(self):
        from tests.test_draw import wait_bg
        broken = self.dir / "A.atelier"
        broken.write_bytes(b"not a project file")
        before = self.w.canvas.flatten()
        with mock.patch.object(self.w, "notify") as told:
            self.w.open_path(str(broken))
            wait_bg(self.app, self.w)
        self.assertEqual(told.call_args.args[1], "error")                 # 開けなかったことを知らせる
        self.assertEqual(self.w.canvas.flatten(), before)                  # 前の絵が残る
        self.assertEqual(self.w.work_key, str(self.pic))                   # 前の絵の保存の対象を外さない
        self.assertEqual(self.w.inspect_prompt, "a cat")
        self.assertIsNone(self.w._fix_from)
        # 描き足して別の絵に替えるとき、絵ごとの作業の保存を通る
        self.w.canvas.draw_stroke([(5, 5), (60, 40)], color="#e02030", size=5)
        with mock.patch.object(self.w, "_work_keep") as kept:
            self.w.work_save(wait=True)
        self.assertEqual(kept.call_count, 1)
        self.assertEqual(kept.call_args.args[0], str(self.pic))


if __name__ == "__main__":
    unittest.main()
