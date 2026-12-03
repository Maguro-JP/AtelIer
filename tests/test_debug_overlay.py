"""土台の絵は窓で表示しない: 受け渡しは preview と別の通り道で、窓は受け取っても捨てる"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from atelier.app.window.settings_and_debug import SettingsAndDebugMixin   # noqa: E402


class BaseHandoverTest(unittest.TestCase):
    """土台の絵は preview（見せる絵の通り道）とは別の通り道で渡る:
    Job の on_base → base_thumb シグナル → 窓の _stash_base。
    preview に混ぜると、受け側の見落としで土台が画面に出る（0.1.28 で起きた）。
    窓は土台を受け取っても表示しない（デバッグモードで薄く重ねて出す仕組みは、
    土台を表に出すこと自体が改悪として利用者の指示で取り除いた）"""

    def test_job_hands_base_over_on_base_not_preview(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from atelier.app.window.jobs import Job

        with TemporaryDirectory() as d:
            path = Path(d) / "p.png"
            Image.new("RGB", (2, 2), "white").save(path)

            class Studio:
                painter = None

                def draw(self, text, seed, **kw):
                    kw["on_base"](Image.new("RGB", (2, 2), (255, 0, 255)))
                    return "x", str(path)

            job = Job(Studio(), "x", [1])
            bases, previews = [], []
            job.base_thumb.connect(bases.append)
            job.preview.connect(previews.append)
            job._draw_one(1)
        self.assertEqual(len(bases), 1)
        self.assertEqual(bases[0].getpixel((0, 0)), (255, 0, 255))
        self.assertEqual(previews, [])   # 土台は preview には出ない

    def test_window_discards_base_without_showing(self):
        win = SettingsAndDebugMixin.__new__(SettingsAndDebugMixin)
        img = Image.new("RGB", (2, 2), (255, 0, 255))
        win._stash_base(img)   # 受け取っても取っておかず、表示もしない
        self.assertIsNone(win._base_thumb)

    def test_no_base_overlay_display_remains(self):
        # 土台を薄く重ねて出す表示の仕組みが残っていないこと
        self.assertFalse(hasattr(SettingsAndDebugMixin, "_refresh_base_overlay"))
        self.assertFalse(hasattr(SettingsAndDebugMixin, "_toggle_base_overlay"))


if __name__ == "__main__":
    unittest.main()
