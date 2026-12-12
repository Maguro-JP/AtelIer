"""加工の「背景を消す」の結果の置き場。背景を消すのは大きさの変わらない加工なので、透過と同じく
一番上の新しいレイヤーに置いて選び、利用者のレイヤーと赤ペンの印はそのまま残す。設定「AI の結果の置き場」が
「別ファイル」なら、今のキャンバスには触らずに別のウィンドウで開く"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402
from tests.test_editing import app  # noqa: E402


def picture(size=(96, 128)) -> Image.Image:
    """一色の地の上の人物（四隅から続く地の色が背景）"""
    im = Image.new("RGB", size, (240, 230, 220))
    ImageDraw.Draw(im).ellipse((20, 10, 76, 120), fill=(200, 80, 80), outline=(20, 20, 20), width=3)
    return im


class RemoveBackgroundLayerTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.old_place = self.w.settings.store.value("result_place")
        self.w.settings.set("result_place", "上のレイヤー")
        self.w.settings.set("output_dir", str(self.d / "out"))
        src = self.d / "a.png"
        picture().save(src)
        self.w.edit_image(str(src))
        from PySide6.QtGui import QColor
        c = self.w.canvas
        c.select(len(c.layers) - 1)
        c.add_layer()                                 # 開いた絵の上に、利用者が線を描いたレイヤー
        c.layers[-1].name = "自分の線"
        for x in range(30, 60):
            c.layers[-1].image.setPixelColor(x, 100, QColor(20, 20, 200))
        c.rebuild()

    def tearDown(self):
        self.wait()
        if self.old_place is None:
            self.w.settings.store.remove("result_place")
        else:
            self.w.settings.set("result_place", self.old_place)
        self.w.dirty = False
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def wait(self, sec: float = 60):
        end = time.time() + sec
        while time.time() < end:
            self.qapp.processEvents()
            if self.w.thread is None and not getattr(self.w, "bg_pending", 0):
                return
            time.sleep(0.02)
        self.fail("処理が終わりませんでした")

    def mark(self):
        """左上の隅を囲む赤ペンの印（囲みの中だけ背景を消す）"""
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        p = QPainterPath()
        p.addRect(QRectF(0, 0, 30, 30))
        self.w.canvas.redpen.add_shape(p)

    def test_result_is_new_top_layer_and_keeps_user_layers(self):
        c = self.w.canvas
        names = [l.name for l in c.layers]
        images = [l.image.copy() for l in c.layers]
        picked = c.current
        self.w.remove_background()
        self.wait()
        self.assertEqual([l.name for l in c.layers], names + ["背景を消した絵"])   # 利用者のレイヤーは潰さない
        self.assertEqual(c.current, picked)                                    # 結果は一番上に置き、選択は動かさない
        for layer, img in zip(c.layers, images):
            self.assertEqual(layer.image, img, layer.name)                      # 元のレイヤーの画素はそのまま
        top = c.layers[-1].image
        self.assertEqual(top.pixelColor(1, 1).alpha(), 0)                       # 背景は透明
        self.assertEqual(top.pixelColor(48, 64).alpha(), 255)                   # 人物は残る
        c.undo()                                                                # 元に戻すで置く前に戻る
        self.assertEqual([l.name for l in c.layers], names)

    def test_red_pen_marks_stay(self):
        c = self.w.canvas
        self.mark()
        names = [l.name for l in c.layers]
        self.w.remove_background()
        self.wait()
        self.assertEqual(len(c.redpen.marks), 1)                               # 囲んだ印と指示は消さない
        self.assertEqual([l.name for l in c.layers], names + ["背景を消した絵"])
        top = c.layers[-1].image
        self.assertEqual(top.pixelColor(2, 2).alpha(), 0)                       # 囲みの中の背景は透明
        self.assertEqual(top.pixelColor(93, 125).alpha(), 255)                  # 囲みの外の背景は残る

    def test_separate_file_leaves_canvas(self):
        c = self.w.canvas
        self.mark()
        self.w.settings.set("result_place", "別ファイル")
        names = [l.name for l in c.layers]
        with mock.patch("PySide6.QtCore.QProcess.startDetached", return_value=True) as start:
            self.w.remove_background()
            self.wait()
        self.assertEqual([l.name for l in c.layers], names)                    # 今のキャンバスには触らない
        self.assertEqual(len(c.redpen.marks), 1)
        self.assertTrue(start.called, "別ファイルで開いていません")
        args = start.call_args[0][1]
        self.assertEqual(args[-2], "--open")
        self.assertEqual(Image.open(args[-1]).getpixel((2, 2))[3], 0)          # 開いたのは背景を消した絵

    def test_separate_file_failed_does_not_say_opened(self):
        """別のウィンドウを開けなかったときは、開けなかったことだけを知らせ、開いたとは知らせない。
        PySide6 の静的な startDetached は (成否, pid) の組を返す（開けないと (False, -1)）"""
        c = self.w.canvas
        self.w.settings.set("result_place", "別ファイル")
        names = [l.name for l in c.layers]
        with mock.patch("PySide6.QtCore.QProcess.startDetached", return_value=(False, -1)), \
                mock.patch.object(self.w, "notify") as said:
            self.w.remove_background()
            self.wait()
        self.assertEqual([l.name for l in c.layers], names)                    # 今のキャンバスには触らない
        kinds = [(a.args[0], a.args[1] if len(a.args) > 1 else a.kwargs.get("kind", "info")) for a in said.call_args_list]
        self.assertIn(("別ファイルで開けませんでした", "error"), kinds)
        self.assertEqual([k for k in kinds if k[1] == "ok"], [])                 # 開けなかったのに開いたと知らせない


if __name__ == "__main__":
    unittest.main()
