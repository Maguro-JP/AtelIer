"""ラフ画を、鉛筆だけで描き上げる鉛筆画にすること（rough_strokes.pencil_plan）。

輪郭の線だけのラフ画（outline_plan）は、物ごとの面と明暗が無く、何が描いてあるか読めなかった。手本を灰色にした絵と
ラフ画をぼかして比べた明暗の相関は -0.12〜0.61 だった（鉛筆画にした版は 0.85〜0.97）。ここでは本物の人物の絵 3 枚で、
明暗の配置が手本と合うこと、描く順と筆圧が人の鉛筆画と同じこと、画材が鉛筆のままであること、斜線が手本の暗い所に
入ること、窓で描き終えるコマの数が目安の内にあることを確かめる。
"""
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import rough_strokes  # noqa: E402
from atelier.paint import stroke_render  # noqa: E402

PICTURES = [ROOT / "tests/fixtures/yukionna.png", ROOT / "tests/fixtures/people/base-female.png",
            ROOT / "tests/fixtures/people/anime-ideal-female.png"]
TONE_CORR_LEAST = 0.8   # ぼかした明暗の相関の下限（鉛筆画の版は 0.853〜0.967。輪郭だけの版は -0.119〜0.61）
TONE_GAIN_LEAST = 0.2   # 輪郭だけの版より、相関がこれ以上高いこと
HATCH_DARK_LEAST = 0.85  # 調子の斜線の墨のうち、手本の暗い所（灰色が 1 段目の値より暗い所の近く）に乗る割合の下限
ORDER = ["当たり", "輪郭", "細部", "調子"]


def tone_corr(raw, pic):
    """手本の灰色とラフ画を、長い辺の 1.5% でぼかしてから比べた相関（線の 1 本ずつではなく、明暗の配置を比べる）"""
    r = max(2, 0.015 * max(raw.size))
    a = np.asarray(raw.convert("L").filter(ImageFilter.GaussianBlur(r)), float)
    b = np.asarray(pic.convert("L").resize(raw.size).filter(ImageFilter.GaussianBlur(r)), float)
    return float(np.corrcoef(a.ravel(), b.ravel())[0, 1])


class RoughPencilDrawingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.got = []
        for path in PICTURES:
            raw = Image.open(path).convert("RGB")
            strokes, info = rough_strokes.pencil_plan(raw)
            pic = stroke_render.render(strokes, raw.size)
            lines, _ = rough_strokes.outline_plan(raw)
            before = stroke_render.render(lines, raw.size)
            cls.got.append((path.name, raw, strokes, info, pic, before))

    def test_light_and_dark_match_the_picture(self):
        for name, raw, _strokes, _info, pic, before in self.got:
            after_c, before_c = tone_corr(raw, pic), tone_corr(raw, before)
            self.assertGreater(after_c, TONE_CORR_LEAST, (name, round(after_c, 3)))
            self.assertGreater(after_c - before_c, TONE_GAIN_LEAST, (name, round(before_c, 3), round(after_c, 3)))

    def test_drawn_in_the_order_of_a_pencil_drawing_with_rising_pressure(self):
        """当たり・大きい形（輪郭）・細部・調子の順に描き、段ごとの一番強い筆圧が上がっていく"""
        for name, _raw, strokes, info, _pic, _before in self.got:
            whats = [s["what"] for s in strokes]
            self.assertEqual(list(dict.fromkeys(whats)), ORDER, name)
            self.assertEqual(whats, sorted(whats, key=ORDER.index), name)   # 段は混ざらない
            self.assertGreater(info["stages"]["調子"], 0, name)
            self.assertGreater(info["stages"]["細部"], 0, name)
            highs = [max(p[2] for s in strokes if s["what"] == w for p in s["points"]) for w in ORDER]
            self.assertEqual(highs, sorted(highs), (name, highs))
            self.assertLess(highs[0], highs[-1], name)

    def test_medium_stays_pencil(self):
        """画材は鉛筆のまま（鉛筆の道具・灰色・筆圧で濃さが変わる）。墨は灰色で、真っ黒にならない"""
        for name, _raw, strokes, _info, pic, _before in self.got:
            self.assertEqual({s["tool"] for s in strokes}, {"pencil"}, name)
            self.assertEqual({s["color"] for s in strokes}, {rough_strokes.COLOR}, name)
            self.assertGreater(len({round(p[2], 2) for s in strokes for p in s["points"]}), 10, name)
            rgb = np.asarray(pic.convert("RGB"), int)
            self.assertLess(int(np.abs(rgb[..., 0] - rgb[..., 2]).max()), 8, name)   # 色が乗らない
            self.assertGreaterEqual(int(rgb.min()), rough_strokes.COLOR[0] - 30, name)

    def test_hatching_goes_into_the_dark_parts(self):
        from scipy import ndimage
        for name, raw, strokes, _info, _pic, _before in self.got:
            tone = [s for s in strokes if s["what"] == "調子"]
            ink = np.asarray(stroke_render.render(tone, raw.size).convert("L")) < 230
            dark = np.asarray(raw.convert("L").filter(ImageFilter.GaussianBlur(1.5))) < rough_strokes.TONE_STEPS[0][0]
            near = ndimage.binary_dilation(dark, iterations=max(2, round(0.012 * max(raw.size))))
            share = float((ink & near).sum() / max(1, ink.sum()))
            self.assertGreater(share, HATCH_DARK_LEAST, (name, round(share, 3)))

    def test_window_draws_it_within_the_frame_budget(self):
        """中身を削らず、窓の筆は 1 コマに進む道のりを延ばして目安のコマの数の前後で描き終える"""
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QApplication
        from atelier.paint.stroke_render import QUICK_FRAMES, Replay
        QApplication.instance() or QApplication([])
        for name, raw, strokes, _info, _pic, _before in self.got:
            paper = QImage(raw.width, raw.height, QImage.Format_ARGB32_Premultiplied)
            paper.fill(0xFFFFFFFF)
            replay, n = Replay(strokes, raw.size, paper, 1.0, transparent=True, quick=True), 0
            try:
                while True:
                    replay.frame()
                    n += 1
            except StopIteration:
                pass
            self.assertLess(n, QUICK_FRAMES * 1.5, name)
            ink = np.asarray(stroke_render.render(strokes, raw.size).convert("L"))
            shown = replay.ink.image
            from atelier.paint.stroke_render import _qimage_to_rgba
            alpha = np.asarray(_qimage_to_rgba(shown))[..., 3]
            self.assertEqual(int(((ink < 250) & (alpha == 0)).sum()), 0, name)   # 窓の筆も全部の線を描き終える


if __name__ == "__main__":
    unittest.main()
