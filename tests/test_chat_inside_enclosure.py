"""チャットの直し・ぼかしは、囲んだ所（見分けた背景）の中だけを変え、絵全体を描き直さない・ぼかさない。

利用者の決まり（CLAUDE.md「ユーザーの決めたこと」）: AI の直しは囲んだ所の中だけを少しずつ直し、絵全体を描き直さない。
直すのは言われた所だけ。チャットの「右手を下げて」で囲みが無いと絵全体を選んで描き直し、「背景をぼかして」で
人物を見分けられないと人物ごと絵全体をぼかしていた。囲みが無いときは何も変えずに、囲めばできることを 1 行で返す。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtCore import QRect, QRectF  # noqa: E402
from PySide6.QtGui import QPainterPath  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.agent import chat_ops  # noqa: E402
from atelier.paint import adjust  # noqa: E402


class ChatInsideEnclosureTest(unittest.TestCase):
    def setUp(self):
        from tests.test_draw import FakePainter, FakeWords
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio

        class NoWords(FakeWords):
            def ready(self):
                return False
        self.app = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        self.w = Window(Studio(NoWords(), FakePainter(), Path(self.tmp.name)))
        self.w.entry.setText("赤いマフラーの少女")
        self.said = []
        add = self.w.chat.add
        self.w.chat.add = lambda who, text, *a, **k: (self.said.append((who, text)), add(who, text, *a, **k))[1]

    def tearDown(self):
        from tests.test_draw import sweep_windows
        sweep_windows()
        self.tmp.cleanup()

    def _settle(self):
        for _ in range(50):
            self.app.processEvents()
            time.sleep(0.01)

    def _open(self, img: Image.Image):
        pic = Path(self.tmp.name) / "pic.png"
        img.save(pic)
        self.w.canvas.replace_with_image(str(pic), "絵")

    def _ai_lines(self):
        return [t for who, t in self.said if who != "user"]

    def _record_draw(self):
        """描く入口（_draw_now）に渡った頼みと、そのときのモードと選択を残す（模型は動かさない）"""
        got = []
        w = self.w
        w._draw_now = lambda text: got.append((text, w.mode.currentIndex(), w.canvas.selection))
        return got

    # ---- 直す ----
    def test_fix_without_enclosure_does_not_redraw_the_whole_picture(self):
        """囲み（赤ペンの印・選択）が無い直しの頼みは、絵全体を選んで描き直さない。赤ペンにして 1 行で返す"""
        w = self.w
        self._open(Image.new("RGB", (64, 96), (200, 180, 160)))
        got = self._record_draw()
        for text in ("右手を下げて", "目を大きくして"):
            with self.subTest(text=text):
                self.assertEqual(chat_ops.by_rules(text).kind, "fix")   # この頼みは直しの操作として読まれる
                w.canvas.tool = "pen"
                self.said.clear()
                layers = len(w.canvas.layers)
                w.chat_send(text)
                self._settle()
                self.assertEqual(got, [])                         # 描き直しを始めない
                self.assertIsNone(w.canvas.selection)             # 絵全体を選んだ形を作らない
                self.assertEqual(len(w.canvas.layers), layers)    # 絵は変えない
                self.assertEqual(w.canvas.tool, "redpen")         # 囲めるように赤ペンにする
                lines = self._ai_lines()
                self.assertEqual(len(lines), 1, lines)
                self.assertIn("囲", lines[0])
                self.assertNotIn("絵全体", lines[0])
                self.assertEqual(w.entry.text(), "赤いマフラーの少女")   # 描くワードの欄は変えない

    def test_fix_with_redpen_mark_fixes_inside_the_mark(self):
        """赤ペンの印があれば、絵全体の選択を作らずに「直す」で頼む（印の中だけを直す道）"""
        w = self.w
        self._open(Image.new("RGB", (64, 96), (200, 180, 160)))
        path = QPainterPath()
        path.addRect(QRectF(10, 10, 20, 20))
        self.assertEqual(w.canvas.redpen.add_shape(path), 1)
        got = self._record_draw()
        w.chat_send("右手を下げて")
        self._settle()
        self.assertEqual(got, [("右手を下げて", 2, None)])

    def test_fix_with_selection_fixes_inside_the_selection(self):
        """選択があれば、その選択のまま「直す」で頼む（絵全体に広げない）"""
        w = self.w
        self._open(Image.new("RGB", (64, 96), (200, 180, 160)))
        w.canvas.set_selection(QRect(0, 0, 10, 10))
        got = self._record_draw()
        w.chat_send("目を大きくして")
        self._settle()
        self.assertEqual(got, [("目を大きくして", 2, QRect(0, 0, 10, 10))])

    # ---- 背景をぼかす ----
    @staticmethod
    def _corners_differ() -> Image.Image:
        """四隅まで描き込まれ、四隅の色がどれも違う絵（地の色が分からず、人物を見分けられない）"""
        img = Image.new("RGB", (64, 96))
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, 31, 47), fill=(220, 40, 40))
        d.rectangle((32, 0, 63, 47), fill=(40, 200, 60))
        d.rectangle((0, 48, 31, 95), fill=(40, 60, 220))
        d.rectangle((32, 48, 63, 95), fill=(240, 240, 240))
        return img

    def test_blur_without_subject_keeps_the_picture(self):
        """人物を見分けられないときは、絵全体をぼかさない。囲めば囲みの中だけをぼかせることを 1 行で返す"""
        w = self.w
        img = self._corners_differ()
        self.assertIsNone(adjust.subject_mask(img.convert("RGBA")))   # この絵では人物を見分けられない
        self._open(img)
        layers = len(w.canvas.layers)
        w.chat_send("背景をぼかして")
        self._settle()
        self.assertEqual(len(w.canvas.layers), layers)   # ぼかした絵のレイヤーを置かない
        lines = self._ai_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("見分けられ", lines[0])
        self.assertIn("囲", lines[0])
        self.assertNotIn("ぼかしました", lines[0])

        # 返した 1 行のとおり、囲めば囲みの中だけをぼかす（囲みの外は透明で、下の元の絵のまま）
        w.canvas.set_selection(QRect(24, 40, 16, 16))
        w.chat_send("背景をぼかして")
        self._settle()
        self.assertEqual(len(w.canvas.layers), layers + 1)
        top = w.canvas.layers[-1].image
        self.assertGreater(top.pixelColor(31, 47).alpha(), 0)
        self.assertEqual(top.pixelColor(5, 5).alpha(), 0)

    def test_blur_with_subject_keeps_the_person(self):
        """人物を見分けられたときは、人物の画素を変えずに背景だけをぼかす"""
        w = self.w
        img = Image.new("RGB", (64, 96), (230, 230, 230))
        ImageDraw.Draw(img).rectangle((20, 20, 43, 75), fill=(180, 60, 60))
        img.putpixel((32, 48), (20, 20, 20))   # 人物の中の細かい所（ぼかすと周りの色に混ざる）
        self.assertIsNotNone(adjust.subject_mask(img.convert("RGBA")))
        self._open(img)
        layers = len(w.canvas.layers)
        w.chat_send("背景をぼかして")
        self._settle()
        self.assertEqual(len(w.canvas.layers), layers + 1)
        top = w.canvas.layers[-1].image
        c = top.pixelColor(32, 48)
        self.assertEqual((c.red(), c.green(), c.blue()), (20, 20, 20))   # 人物の中はそのまま


if __name__ == "__main__":
    unittest.main()
