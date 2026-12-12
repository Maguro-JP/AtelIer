"""「ちびキャラに」を窓から押すと、加工が始まって最後まで動くか。

窓は役目ごとの mixin を重ねて作る。描く仕事を始めるメソッドと、加工の仕事を始めるメソッドが、別々の mixin に同じ名前で
あると、並びの先の方だけが残り、もう片方の呼び手は引数の合わない関数に当たって落ちる。ボタンから呼ばれた所で落ちても
窓は閉じないので、押しても何も起きないように見えた。
絵の模型と言葉の模型は偽物にし、画面の無い窓でボタンを押して、結果が一番上の新しいレイヤーに置かれるまでを確かめる"""
import inspect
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

from atelier.ai.engine import Studio  # noqa: E402
from tests import model_parts  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, sweep_windows  # noqa: E402


def setUpModule():
    model_parts.assume_installed()   # 偽の描き手で流すので、描く部品の無い機械でも入り口の確かめ（部品の有無）を通す


def picture(size=(96, 128)) -> Image.Image:
    im = Image.new("RGB", size, (240, 230, 220))
    d = ImageDraw.Draw(im)
    d.ellipse((20, 10, 76, 120), fill=(200, 80, 80), outline=(20, 20, 20), width=3)
    return im


class Base(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        from atelier.app.main_window import Window
        self.app = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        d = Path(self.tmp.name)
        self.src = d / "a.png"
        picture().save(self.src)
        self.painter = FakePainter()
        self.w = Window(Studio(FakeWords(), self.painter, d))
        self.w.closing_checked = True
        self.w.settings.set("output_dir", str(d / "out"))

    def tearDown(self):
        self.wait()
        sweep_windows()
        self.tmp.cleanup()

    def wait(self, sec: float = 120):
        """裏の仕事（描く・加工する）と、画面に答えを返す処理が終わるまで待つ"""
        end = time.time() + sec
        while time.time() < end:
            self.app.processEvents()
            if self.w.thread is None and not getattr(self.w, "bg_pending", 0):
                return
            time.sleep(0.02)
        self.fail("処理が終わりませんでした")

    def layer_bytes(self, i: int) -> bytes:
        from atelier.app.main_window import qimage_to_pil_rgba
        return qimage_to_pil_rgba(self.w.canvas.layers[i].image).tobytes()


class ChibiButtonTest(Base):
    def test_button_starts_chibi_and_puts_result_on_top_layer(self):
        """AI の欄の「ちびキャラに」を押すと、今の絵を模型が描き直し、結果を一番上の新しいレイヤーに置く。元の絵は残す。
        利用者の選んだレイヤーは動かさない"""
        from atelier.ai import post_effects as postfx
        w = self.w
        w.edit_image(str(self.src))
        n = len(w.canvas.layers)
        picked = w.canvas.current
        below = [self.layer_bytes(i) for i in range(n)]
        w.ai_panel.chibi_button.click()
        self.assertIsNotNone(w.thread, "押しても加工が始まっていません")
        self.wait()
        self.assertEqual([c[0] for c in self.painter.calls], ["redraw"])   # 模型に 1 回だけ描き直させる
        self.assertIn(postfx.CHIBI_TAGS, self.painter.calls[0][1])          # ちびキャラの言葉が模型に届く
        self.assertEqual(len(w.canvas.layers), n + 1)
        top = len(w.canvas.layers) - 1
        self.assertEqual(w.canvas.layers[top].name, "ちびキャラ")
        self.assertEqual(w.canvas.current, picked)                           # 結果は一番上に置き、選択は動かさない
        self.assertTrue(w.canvas.layers[top].visible)
        self.assertEqual([self.layer_bytes(i) for i in range(n)], below)     # 元の絵は下にそのまま残る
        self.assertTrue(w.button.isEnabled())                                # 終わったら次を頼める

    def test_drawn_picture_can_be_made_chibi(self):
        """描いた絵をそのままちびキャラにする。描く仕事と加工の仕事は、同じ窓でどちらも始まる"""
        w = self.w
        w.entry.setText("雪の城の前の騎士")
        w.send()
        self.wait()
        drawn = len(self.painter.calls)
        self.assertGreaterEqual(drawn, 1)
        self.assertNotIn("redraw", [c[0] for c in self.painter.calls])       # 新しく描いた（描き直しではない）
        self.assertEqual(len(w.images), 1)
        n = len(w.canvas.layers)
        picked = w.canvas.current
        w.ai_panel.chibi_button.click()
        self.wait()
        self.assertEqual([c[0] for c in self.painter.calls[drawn:]], ["redraw"])
        self.assertEqual(len(w.canvas.layers), n + 1)
        self.assertEqual(w.canvas.layers[-1].name, "ちびキャラ")
        self.assertEqual(w.canvas.current, picked)   # 選択は動かさない


class MixinNamesTest(unittest.TestCase):
    def test_no_method_is_hidden_by_another_mixin(self):
        """窓の mixin は、1 つの窓を役目ごとのファイルに分けた物で、上書きし合う関係は無い。同じ名前のメソッドが 2 つあると、
        並びの後ろの方は呼ばれなくなり、その呼び手は別の関数に当たる（その入口が、押しても動かなくなる）"""
        from atelier.app.main_window import Window
        owners: dict[str, list[str]] = {}
        for cls in Window.__mro__:
            if not cls.__module__.startswith("atelier."):
                continue   # Qt の側（QMainWindow など）のメソッドの上書きは、わざと行う物なので見ない
            for name, value in vars(cls).items():
                if inspect.isfunction(value) or isinstance(value, (property, staticmethod, classmethod)):
                    owners.setdefault(name, []).append(cls.__name__)
        hidden = {name: found for name, found in owners.items() if len(found) > 1}
        self.assertEqual(hidden, {}, "同じ名前のメソッドが窓の class に 2 つ以上あります（先に書いた class の物だけが呼ばれます）")


if __name__ == "__main__":
    unittest.main()
