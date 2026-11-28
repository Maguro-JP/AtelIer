"""囲みの描き直しは、囲みを丸ごと消さずに元の絵を土台にする（run 46166441393: 丸ごと消して 0.45 で描くと、
頭が肌色の四角になった。消さずに描き直した絵だけが、元の髪・目のまま顔を描き直した）"""
import inspect
import unittest

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import engine


class RedrawKeepsTheOriginalTest(unittest.TestCase):
    def _picture(self):
        im = Image.new("RGB", (64, 96), (160, 150, 150))
        d = ImageDraw.Draw(im)
        d.ellipse([16, 8, 48, 40], fill=(30, 30, 50))       # 髪
        d.ellipse([22, 16, 42, 38], fill=(240, 210, 190))   # 顔
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rectangle([12, 4, 52, 44], fill=255)
        return im, mask

    def test_clean_does_not_wipe_the_box(self):
        im, mask = self._picture()
        for clean in (False, True):
            base = engine.redraw_base(im, mask, clean)
            self.assertTrue(np.array_equal(np.asarray(base), np.asarray(im)), clean)

    def test_redraw_uses_the_kept_base(self):
        """描き直しの道が、囲みを消す erase を土台に掛けていない（丸ごと消す形に戻さない）"""
        src = inspect.getsource(engine.Painter._redraw)
        self.assertIn("redraw_base(", src)
        self.assertNotIn("erase(image, mask)", src)


if __name__ == "__main__":
    unittest.main()
