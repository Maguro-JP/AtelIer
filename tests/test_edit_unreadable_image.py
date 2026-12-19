"""「直す絵を開く」で、ファイルはあるが読めない絵（壊れた PNG）を選んだとき（#501）。

作業の残っていない絵は replace_with_image で読み、読めないと ValueError が呼ぶ側まで抜けて、
「開けませんでした」の知らせが出なかった。今の絵と直す形の状態に触らずに知らせることを確かめる。"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402


class EditUnreadableImageTest(unittest.TestCase):
    def test_broken_png_is_notified_and_canvas_kept(self):
        from atelier.app.main_window import Window
        app()
        with TemporaryDirectory() as t:
            d = Path(t)
            w = Window(Studio(FakeWords(), FakePainter(), d))
            try:
                src = d / "a.png"
                figure().save(src)
                w.edit_image(str(src))
                before = w.canvas.flatten().copy()
                fix_from, source = w._fix_from, w.source_path
                bad = d / "broken.png"
                bad.write_bytes(b"\x89PNG\r\n\x1a\n" + b"not a picture" * 10)
                seen = []
                w.notify = lambda title, kind="ok", detail="", on_click=None: seen.append((title, kind, detail))
                w.edit_image(str(bad))   # 前は ValueError がここから抜けた
                self.assertEqual(seen and seen[-1][:2], ("開けませんでした", "error"))
                self.assertIn(str(bad), seen[-1][2])
                self.assertEqual(w.canvas.flatten(), before)
                self.assertEqual((w._fix_from, w.source_path), (fix_from, source))
            finally:
                w.dirty = False
                w.close()


if __name__ == "__main__":
    unittest.main()
