"""Pro の描き終わりの絵（模型の結果）を置くとき、結果を一度に貼らず、置く前の絵から筆で描き込む様子をキャンバスに出すかを確かめる。

覗く窓（キャンバスに重ねる途中の絵）を外したあと、描き終わりの絵はレイヤーに置いた瞬間にそのまま見え、
筆は先の印だけが動いて何も描かなかった（いきなり画像生成の結果が出る。前の工程の絵が消えて白紙に結果を貼ったように見えた）。
筆が描いている間の絵をキャンバスのレイヤーに描き込み、描き終えたらレイヤーを置いた絵に戻す形にした。
"""
from __future__ import annotations

import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

W, H = 160, 240


def _lines():
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([30, 20, 130, 110], outline=(0, 0, 0), width=3)
    g.rectangle([45, 110, 115, 220], outline=(0, 0, 0), width=3)
    return im


def _final():
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([30, 20, 130, 110], fill=(240, 200, 170), outline=(0, 0, 0), width=3)
    g.rectangle([45, 110, 115, 220], fill=(60, 80, 200), outline=(0, 0, 0), width=3)
    return im


class ProFinalLiveTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.tour_first = lambda *a, **k: False
        self.w.resize(1000, 700)
        self.w.show()
        self.qapp.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        p = getattr(self.w, "_phase_player", None)
        if p is not None:
            p.finish()
        self.w.thread = None
        self.w.dirty = False
        self.w.close()

    def visible(self):
        from atelier.app.window.image_convert import qimage_to_pil
        return np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB"), np.int16)

    def test_final_is_drawn_live_from_the_previous_picture(self):
        from atelier.app.window.image_convert import qimage_from_pil
        from atelier.paint import pro_layers as pro
        from atelier.paint.brush_reveal import Player
        from atelier.paint.canvas import Layer
        from PySide6.QtGui import QImage
        w, c = self.w, self.w.canvas
        w.new_blank(W, H)
        w._pro_reset()
        line = Layer("線画", qimage_from_pil(pro.line_layer(_lines())).convertToFormat(QImage.Format_ARGB32_Premultiplied))
        c.layers.append(line)
        c.rebuild()
        w._pro_layers = {"線画": line}
        before = self.visible()
        path = self.d / "final.png"
        _final().save(path)
        with mock.patch.object(Player, "PHASE_RATE", 6.0):
            self.assertTrue(w._put_pro_final(str(path), replace=True, reveal=True))
            placed = self.visible()
            # 置いた瞬間には結果を出さない（置く前の絵のまま。筆がこれから描く）
            self.assertLess(float(np.abs(placed - before).mean()), 1.0, "描き終わりの絵を一度に貼った")
            frames, t = [], time.time()
            player = w._phase_player
            while player.active() and time.time() - t < 60:
                self.qapp.processEvents()
                time.sleep(0.01)
                frames.append(self.visible())
            self.qapp.processEvents()
        self.assertFalse(player.active(), "筆が描き終わらない")
        final = np.asarray(_final(), np.int16)
        # 途中のコマで、置く前の絵とも最後の絵とも違う絵（筆が描き進めている所）が見えた
        mid = [f for f in frames if np.abs(f - before).mean() > 1.0 and np.abs(f - final).mean() > 1.0]
        self.assertGreater(len(mid), 3, "筆が描き込む途中の絵がキャンバスに出なかった")
        # 描き終えたら最後の絵が見え、レイヤーは紙と工程のレイヤーの形のまま（筆の途中の絵をレイヤーに残さない）
        self.assertLess(float(np.abs(self.visible() - final).mean()), 3.0)
        self.assertEqual([l.name for l in c.layers][:2], [pro.PAPER, "線画"])
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        top = np.asarray(qimage_to_pil_rgba(c.layers[-1].image))
        self.assertLess(int((top[..., 3] == 255).sum()), W * H, "一番上のレイヤーに筆の途中の絵（白い紙ごと）が残った")

    def test_undo_while_the_final_is_being_drawn_goes_back_to_the_picture_before(self):
        """前からある「塗り」に描き終わりの絵を筆で見せている途中に、元に戻す。戻した絵の上に、置いた絵を書き直さない"""
        from atelier.paint.brush_reveal import Player
        w, c = self.w, self.w.canvas
        w.new_blank(W, H)
        w._pro_reset()
        w._pro_put(_lines(), "塗り")
        before = self.visible()
        path = self.d / "final.png"
        _final().save(path)
        with mock.patch.object(Player, "PHASE_RATE", 1.0):
            self.assertTrue(w._put_pro_final(str(path), replace=False, reveal=True))
            player = w._phase_player
            self.assertTrue(player.active(), "筆で見せていない")
            c.undo()
            t = time.time()
            while player.active() and time.time() - t < 60:
                self.qapp.processEvents()
                time.sleep(0.01)
            self.qapp.processEvents()
        self.assertEqual(0, int(np.abs(self.visible() - before).max()), "元に戻した絵の上に、置いた絵を書いた")


if __name__ == "__main__":
    unittest.main()
