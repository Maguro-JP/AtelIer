"""直しが、描き終えたほかのレイヤーを壊さない。

- 影・仕上げの直しは、同じ工程から分けたレイヤー（落ち影・トーン）の下に差し込む。確かめが上のレイヤーを含む見え方を工程の手本と
  比べると、描き終えた落ち影を「手本に無い暗い所」と読み、その下を明るく塗って落ち影を薄くした（B-530）
- 線画の直しは、間違えた線を紙の色で覆う。清書で線画と一緒に覆いも薄くすると、覆った線がもう一度見えた（B-531）
"""
import unittest

import numpy as np
from PIL import Image, ImageDraw

from tests.test_pro_rejected_stage_canvas import _Window as Window, base, shade
from tests.test_pro_tool_layers import figure, W, H

CAST = (45, 50, 85, 75)      # 落ち影を描いた所
FIXED = (40, 145, 85, 175)   # 影の直しで変わる所（落ち影とは離れている）


def darker(im, box, k):
    x0, y0, x1, y1 = box
    a = np.asarray(im).astype(float)
    a[y0:y1, x0:x1] *= k
    return Image.fromarray(a.astype(np.uint8))


class MendUnderUpperLayerTest(Window):
    def bright(self, box) -> float:
        x0, y0, x1, y1 = box
        return float(np.asarray(self.flat().convert("RGB").resize((W, H)), float)[y0 + 3:y1 - 3, x0 + 3:x1 - 3].mean())

    def test_shadow_mend_keeps_the_drawn_cast_shadow(self):
        self.begin_run()
        self.send("清書", figure(4, (0, 0, 0)), 1)
        self.send("下塗り", base(), 2)
        form = shade(base())
        self.send("影", form, 3, {"layer": "影", "tool": "brush"})
        self.send("影", darker(form, CAST, 0.6), 3, {"layer": "落ち影", "tool": "brush"})
        drawn = self.bright(CAST)
        self.send("影", darker(form, FIXED, 0.7), 3, {"layer": "影", "tool": "brush"})
        self.assertLess(abs(self.bright(CAST) - drawn), 3, "影の直しで、描き終えた落ち影が薄くなりました")
        self.assertFalse(getattr(self.w, "_pro_confirm", []), "描き終えた落ち影を、手本と違う所と読みました")

    def test_covered_wrong_line_stays_covered_when_the_line_art_is_faded(self):
        def lines(x):
            im = Image.new("RGB", (W, H), "white")
            g = ImageDraw.Draw(im)
            g.ellipse([20, 15, 108, 100], outline=(0, 0, 0), width=3)
            g.line([x, 115, x, 180], fill=(0, 0, 0), width=3)
            return im
        self.begin_run()
        self.send("線画", lines(40), 1)
        before = next(x for x in self.w.canvas.layers if x.name == "線画").image.copy()
        self.send("線画", lines(80), 1)
        self.send("清書", lines(80), 2)
        wrong = np.asarray(self.flat().convert("RGB").resize((W, H)), int)[120:175, 34:47]
        self.assertGreater(int(wrong.min()), 245, "直しで覆った間違いの線が、清書でもう一度見えました")
        layer = next(x for x in self.w.canvas.layers if x.name == "線画")
        self.assertEqual(layer.image, before, "線画のレイヤーの画素が変わりました")


if __name__ == "__main__":
    unittest.main()
