"""赤ペンの印の右クリックの「印 n の中の画風の変更」で置くレイヤー。囲みの中だけのレイヤーにし、
絵全体の写しを重ねない（「赤ペン n の中だけ加工」と同じ形）。重ねた絵が囲みの外で変わらないだけでは足りず、
レイヤーそのものが囲みの外で透明であることを見る"""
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

from PIL import Image, ImageChops  # noqa: E402

from atelier.ai import finishers  # noqa: E402
from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402


def fake_chain(steps, base, mask=None, say=None):
    """画風の模型の代わり: 絵全体を一色に描き替える（囲みを守るのは置く側の仕事なので、加工は囲みを見ない）"""
    finishers.LAST_CHAIN[:] = [{"name": steps[0], "rejected": False}]
    return Image.new("RGB", base.size, (0, 200, 0))


class StyleMarkLayerTest(unittest.TestCase):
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
        figure().save(src)
        self.w.edit_image(str(src))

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

    def mark(self, box):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        p = QPainterPath()
        p.addRect(QRectF(box[0], box[1], box[2] - box[0], box[3] - box[1]))
        self.w.canvas.redpen.add_shape(p)

    def test_style_from_mark_is_layer_of_region_only(self):
        from atelier.app.main_window import qimage_to_pil
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        c = self.w.canvas
        self.mark((10, 10, 40, 40))
        self.mark((50, 70, 90, 120))   # ほかの印には掛けない
        n = len(c.layers)
        picked = c.current
        with mock.patch.object(finishers, "run_chain", fake_chain), \
                mock.patch.object(type(self.w), "_finisher_ready", lambda *_: (True, "")):
            self.w.style_mark("style_anime", 1)
            self.wait()
        self.assertEqual(len(c.layers), n + 1)
        self.assertEqual(c.current, picked)   # 結果は一番上に置き、利用者の選んだレイヤーは動かさない
        self.assertEqual(c.layers[-1].name, "画風: アニメの塗り")
        alpha = qimage_to_pil_rgba(c.layers[-1].image).getchannel("A")
        inside = finishers.binary(qimage_to_pil(c.redpen.masks()[0]).convert("L"), alpha.size)
        outside = ImageChops.multiply(alpha, ImageChops.invert(inside))
        self.assertIsNone(outside.getbbox())                       # 囲みの外は透明（絵全体の写しを重ねない）
        self.assertEqual(alpha.getpixel((25, 25)), 255)            # 囲みの中は描き替えた絵
        self.assertEqual(getattr(self.w, "_mark_only", 0), 0)      # 印だけに掛ける印は、掛けたあとに戻す

    def test_style_from_mark_opens_whole_picture_in_separate_file(self):
        """設定「別ファイル」なら、今のキャンバスに触らずに、元の絵に囲みの中だけ画風を掛けた絵全体を別のウィンドウで開く。
        囲みの中だけのレイヤー（囲みの外が透明）を開くと、透明だらけの絵になる"""
        from atelier.app.main_window import qimage_to_pil
        c = self.w.canvas
        self.mark((10, 10, 40, 40))
        before = qimage_to_pil(c.flatten()).convert("RGB")
        inside = finishers.binary(qimage_to_pil(c.redpen.masks()[0]).convert("L"), before.size)
        self.w.settings.set("result_place", "別ファイル")
        names = [l.name for l in c.layers]
        with mock.patch.object(finishers, "run_chain", fake_chain), \
                mock.patch.object(type(self.w), "_finisher_ready", lambda *_: (True, "")), \
                mock.patch("PySide6.QtCore.QProcess.startDetached", return_value=(True, 1)) as start:
            self.w.style_mark("style_anime", 1)
            self.wait()
        self.assertEqual([l.name for l in c.layers], names)                    # 今のキャンバスには触らない
        self.assertTrue(start.called, "別ファイルで開いていません")
        args = start.call_args[0][1]
        self.assertEqual(args[-2], "--open")
        opened = Image.open(args[-1]).convert("RGBA")
        self.assertEqual(opened.getchannel("A").getextrema(), (255, 255))       # 透明だらけの絵を開かない
        opened = opened.convert("RGB")
        self.assertEqual(opened.getpixel((25, 25)), (0, 200, 0))                # 囲みの中は描き替えた絵
        outside = ImageChops.multiply(ImageChops.difference(before, opened).convert("L"), ImageChops.invert(inside))
        self.assertIsNone(outside.getbbox())                                    # 囲みの外は元の絵のまま


if __name__ == "__main__":
    unittest.main()
