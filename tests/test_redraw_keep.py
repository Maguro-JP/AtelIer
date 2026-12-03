"""囲みの描き直しは、消してから描く（利用者の規則、2026-11-27。2026-12-03 に再確認:
実測上の都合で指示を無効化しない。利用者の指示が優先する）。

clean の直しでは囲みの中を消しゴム（erase: 周りの色を内へ広げて埋める）で消してから描き直し、
消さない直しでは元の絵をそのまま土台にする。前は描き手側が clean を無視して元の絵を土台にして
いた（run 46166441393: 丸ごと消して低い強さ 0.45〜0.6 で描くと、模型が消した跡をほとんど
動かせず、頭が肌色の四角になった）。消した土台で描けないのは消すこと自体の問題ではなく強さの
問題なので、消すのは字義どおりに戻し、強さは _redraw で CLEAN_STRENGTH まで上げて解く。
縁の見え方は hires_inpaint の内側のなじませと、描き直し後の検品の門（平らな塗り・縁の段差・
線の切れ）で受ける"""
import inspect
import unittest

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import engine


class EraseThenDrawTest(unittest.TestCase):
    def _picture(self):
        im = Image.new("RGB", (64, 96), (160, 150, 150))
        d = ImageDraw.Draw(im)
        d.ellipse([16, 8, 48, 40], fill=(30, 30, 50))       # 髪
        d.ellipse([22, 16, 42, 38], fill=(240, 210, 190))   # 顔
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rectangle([12, 4, 52, 44], fill=255)
        return im, mask

    def test_without_clean_the_base_is_the_picture(self):
        im, mask = self._picture()
        base = engine.redraw_base(im, mask, False)
        self.assertTrue(np.array_equal(np.asarray(base), np.asarray(im)))

    def test_clean_erases_inside_and_keeps_outside(self):
        im, mask = self._picture()
        base = engine.redraw_base(im, mask, True)
        a, o, m = np.asarray(base), np.asarray(im), np.asarray(mask) > 127
        self.assertTrue(np.array_equal(a[~m], o[~m]))                            # 囲みの外は 1 画素も変えない
        inside = a[m].reshape(-1, 3)
        self.assertFalse(any((c == [30, 30, 50]).all() for c in inside))        # 髪の色は残らない
        self.assertFalse(any((c == [240, 210, 190]).all() for c in inside))     # 顔の色も残らない（薄く残して描くごまかしをしない）

    def test_erased_base_spreads_the_surroundings(self):
        """消した跡は、消した物の色（肌色）で平らに塗った物ではなく、周りの色が内へ広がった物になる"""
        im = Image.new("RGB", (64, 96), (200, 200, 200))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 31, 95], fill=(60, 60, 90))      # 左半分は暗い色
        d.ellipse([22, 16, 42, 38], fill=(240, 210, 190))   # 顔
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rectangle([16, 8, 48, 44], fill=255)
        base = engine.redraw_base(im, mask, True)
        a, m = np.asarray(base), np.asarray(mask) > 127
        inside = a[m]
        self.assertGreater(len(np.unique(inside.reshape(-1, 3), axis=0)), 1)    # 1 色の平らな塗りではない
        rows = inside.reshape(37, 33, 3)
        self.assertLess(rows[:, :8].reshape(-1, 3).mean(), rows[:, -8:].reshape(-1, 3).mean())   # 左は暗く右は明るい（周りが広がっている）

    def test_redraw_raises_strength_for_an_erased_base(self):
        """消した土台は低い強さでは描けず平らな色面が返る（run 46166441393 の記録では 0.9 で描けた）ので、
        clean の描き直しでは強さを CLEAN_STRENGTH まで上げる"""
        self.assertGreaterEqual(engine.CLEAN_STRENGTH, 0.9)
        src = inspect.getsource(engine.Painter._redraw)
        self.assertIn("redraw_base(", src)
        self.assertIn("CLEAN_STRENGTH", src)


if __name__ == "__main__":
    unittest.main()
