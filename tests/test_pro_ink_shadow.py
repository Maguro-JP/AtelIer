"""Pro の線画の影・明暗のペンの斜線（atelier/ai/ink_shadow.py）の試験。

0.1.270 で線画から影の斜線を外したら、利用者から「線画での影とか明暗とかトーンとかなくなった」と報告があった（デグレ）。
実寸の剣士の絵（tests/fixtures/swordswoman-front.png、570×700）で、0.1.269 の線画には 78 本 5004 画素あった影の斜線が 0 になっていた。
ここでは、実寸の絵の暗い面に斜線が引かれること（消えたら落ちる）、平らな暗い服を影と読まないこと、頼みが影を断ったら描かないことを見る。
工程を通して線画のレイヤーに斜線が載り、清書に載らないことは tests/test_shade_layers.py が見る。
"""
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import ink_shadow, phase_tools as pt
from atelier.paint.stroke_render import render

ROOT = Path(__file__).resolve().parents[1]
SWORDSWOMAN = ROOT / "tests" / "fixtures" / "swordswoman-front.png"


class ProInkShadowTest(unittest.TestCase):
    def test_real_size_picture_gets_pen_shading(self):
        """実寸の剣士の絵: 暗い面にペンの斜線が引かれ、紙（背景）には引かない（0.1.269 は 78 本 5004 画素、外した版は 0）"""
        ref = Image.open(SWORDSWOMAN).convert("RGB")
        ink = Image.new("RGB", ref.size, "white")
        marks = ink_shadow.plan_any(ref, ink, pt.parts(ref))
        self.assertGreaterEqual(len(marks), 40, len(marks))
        self.assertEqual({m["tool"] for m in marks}, {"pen"})
        self.assertEqual({m["what"] for m in marks}, {"線で入れる影"})
        drawn = np.asarray(render(marks, ref.size).convert("L")) < 250
        self.assertGreaterEqual(int(drawn.sum()), 2500, int(drawn.sum()))
        # 斜線は絵の描いてある所（紙でない所）にだけ乗る
        a = np.asarray(ref, np.int16)
        paper = (np.abs(a - a[:8, :8].reshape(-1, 3).mean(0)).max(axis=2) < 12)
        self.assertLess(float((drawn & paper).sum()) / drawn.sum(), 0.05)

    def test_plan_does_not_treat_a_flat_dark_coat_as_shadow(self):
        """平らな暗い服は影ではないので引かない。服の中の、より暗い面にだけ引く"""
        ink = Image.new("RGB", (120, 160), "white")
        src = Image.new("RGB", ink.size, "white")
        labels = np.zeros((160, 120), dtype="uint8")
        labels[30:130, 20:100] = 4
        pen = ImageDraw.Draw(src)
        pen.rectangle((20, 30, 99, 129), fill=(71, 71, 71))
        self.assertFalse(ink_shadow.plan(src, ink, labels))
        pen.polygon([(24, 60), (95, 80), (75, 122), (24, 110)], fill=(35, 35, 35))
        strokes = ink_shadow.plan(src, ink, labels)
        self.assertTrue(strokes)
        for line in strokes:
            for x, y, _ in line["points"]:
                self.assertEqual(labels[round(y), round(x)], 4)

    def test_declined_only_when_the_request_refuses_shadows(self):
        for text in ("ハッチングなし", "影なし", "ink, no hatching", "without shadows"):
            self.assertTrue(ink_shadow.declined(text), text)
        for text in ("1girl, swordswoman", "manga, hatching", "陰影を付けて", "bird hatchling"):
            self.assertFalse(ink_shadow.declined(text), text)

    def test_declined_reads_the_negations_written_in_other_words(self):
        """#421: 言い方の違う否定（「影を入れないで」「斜線なし」）でも斜線を止める。「影を入れて」は止めない"""
        for text in ("影はなしで", "影を入れないで", "斜線なし", "ハッチングは入れないで", "輪郭だけ、陰影は描かない",
                     "影を付けずに", "no shading"):
            self.assertTrue(ink_shadow.declined(text), text)
        for text in ("影を入れて", "斜線で影を付けて", "影のある顔", "影がない所に光を足して"):
            self.assertFalse(ink_shadow.declined(text), text)


if __name__ == "__main__":
    unittest.main()
