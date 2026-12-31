"""赤ペンの直しは利用者の指示なので、直したあとの検品で崩れが見つかっても、直しを捨てて直す前の絵に戻さない。
直したレイヤーを「崩れあり」として一番上に置き、崩れを会話に出して、出来たかどうかの判断を利用者に渡す
（docs/knowledge/decisions.md の 2026-10-24「直したあとに崩れの検査を通す」と 2026-12-01「赤ペンの直しは門に掛けない」）。
崩れで直しを捨てると、利用者の指示が AI の検品の判定で無効になり、中身が元の絵と同じレイヤーに「直しを重ねました」と
出て、直ったように見えてしまう。

経路は本物と同じ（赤ペンで囲む → Window.send の直す形 → 裏の糸の Job → Studio.fix → 窓がレイヤーに置く）で、
崩れの検品も本物の engine.flaws を使う。描き直しだけを、囲みの中を消すだけの偽の模型にする（中のきめと線が消える崩れが出る）"""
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

from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402
from PySide6.QtCore import QPointF  # noqa: E402

from atelier.ai.engine import Studio, erase  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, assume_parts  # noqa: E402
from tests.test_editing import app  # noqa: E402


class Erases(FakePainter):
    """囲みの中を消して周りの色で埋めるだけの描き直し（囲みを横切る線ときめが消える）"""
    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.calls.append(("redraw", prompt, seed))
        return erase(image, mask)


def striped(size=(200, 160)) -> Image.Image:
    """髪の毛のような斜めの線が、赤ペンで囲む所を横切る絵"""
    im = Image.new("RGB", size, (235, 190, 170))
    d = ImageDraw.Draw(im)
    for x in range(0, size[0], 9):
        d.line((x, 0, x + 40, size[1]), fill=(90, 50, 40), width=2)
    return im


class RedPenFlawsKeptTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        from atelier.files.library import Library
        self.qapp = app()
        assume_parts(self)   # 偽の描き手で直しを走らせる。torch の無い機械でも直しの道を通す
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.home = mock.patch("atelier.files.paths.HOME", self.d / "home")
        self.home.start()
        out = self.d / "out"
        out.mkdir()
        self.painter = Erases()
        self.w = Window(Studio(FakeWords(), self.painter, out))
        self.old_place = self.w.settings.store.value("result_place")
        self.w.settings.set("result_place", "上のレイヤー")
        self.w.library = Library(self.d / "lib")
        src = self.d / "a.png"
        striped().save(src)
        self.w.canvas.replace_with_image(str(src))
        self.qapp.processEvents()

    def tearDown(self):
        if self.old_place is None:
            self.w.settings.store.remove("result_place")
        else:
            self.w.settings.set("result_place", self.old_place)
        self.w.dirty = False
        self.w.close()
        self.home.stop()
        self.tmp.cleanup()

    def wait(self, sec=120):
        end = time.time() + sec
        while (self.w.thread is not None or getattr(self.w, "bg_pending", 0)) and time.time() < end:
            self.qapp.processEvents()
            time.sleep(0.01)
        self.qapp.processEvents()

    def test_fix_with_flaws_is_kept_and_flaws_go_to_chat(self):
        from atelier.app.main_window import qimage_to_pil
        w, c = self.w, self.w.canvas
        before = qimage_to_pil(c.flatten()).convert("RGB")
        n = len(c.layers)
        c.set_tool("redpen")
        pen = c.redpen
        pen.begin(QPointF(60, 40))
        for x, y in ((130, 40), (130, 110), (60, 110), (60, 41)):
            pen.add(QPointF(x, y))
        pen.end()
        pen.set_text(1, "目を閉じて")
        mask = w.fix_regions("")[0][0].convert("L").resize(before.size)
        said, ended = [], []
        real_say, real_end = w.say, w.activity.end
        w.say = lambda text, *a, **k: (said.append(text), real_say(text, *a, **k))[1]
        w.activity.end = lambda result, *a, **k: (ended.append(result), real_end(result, *a, **k))[1]
        w.mode.setCurrentIndex(2)
        w.entry.setText("目を閉じて")
        with mock.patch.object(w, "_keep_original", lambda text: text):
            w.send()
        self.wait()
        self.assertIsNone(w.thread, "直しが終わらない")

        flaws = list(w.studio.last_flaws)
        self.assertTrue(flaws, said)                                        # 本物の検品が崩れを見つけている
        self.assertEqual(len([x for x in self.painter.calls if x[0] == "redraw"]), 2)   # 直し直したが、偽の模型では崩れが減らないので止めた
        self.assertEqual(len(c.layers), n + 1, [l.name for l in c.layers])
        top = c.layers[-1]
        self.assertEqual(c.current, len(c.layers) - 1)                      # 一番上に置いて選ぶ
        self.assertIn("崩れあり", top.name)                                 # 崩れのある直しだと分かる名前
        self.assertTrue(top.visible)
        after = qimage_to_pil(c.flatten()).convert("RGB")
        diff = ImageChops.difference(before, after).convert("L").point(lambda v: 255 if v else 0)
        self.assertIsNotNone(diff.getbbox(), "直しが捨てられ、直す前の絵のままになっている")
        # 囲みは目印で、直した形とそのつなぎが囲みの縁を数画素またぐのは正しい。つながりに関係の無い所は 1 画素も変えない
        near = mask.point(lambda v: 255 if v > 127 else 0).filter(ImageFilter.MaxFilter(25))
        self.assertIsNone(ImageChops.multiply(diff, ImageChops.invert(near)).getbbox())
        for f in flaws:                                                     # 崩れは会話に出して判断を渡す
            self.assertTrue(any(f in s for s in said), (f, said))
        self.assertFalse([s for s in said if "戻しました" in s], said)      # 直しを捨てて戻さない
        self.assertIn("直しを重ねました（崩れあり）", ended)


if __name__ == "__main__":
    unittest.main()
