"""ラフ画を、鉛筆でさっと描く形の当たりにすること（rough_strokes.pencil_plan）。

2026-12-12 の版は鉛筆画として細部の境目と斜線の調子まで重ね、背景の暗い絵で余白まで斜線で埋めた（2026-12-13 に外した。
余白と線の本数は tests/test_rough_quick_pencil.py が見る）。ここでは本物の人物の絵 3 枚で、描く順と筆圧が人の下書きと
同じこと（薄い当たりから形の線へ）、画材が鉛筆のままであること、窓で描き終えるコマの数が目安の内にあることを確かめる。
"""
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import rough_strokes  # noqa: E402
from atelier.paint import stroke_render  # noqa: E402

PICTURES = [ROOT / "tests/fixtures/yukionna.png", ROOT / "tests/fixtures/people/base-female.png",
            ROOT / "tests/fixtures/people/anime-ideal-female.png"]
ORDER = ["当たり", "輪郭"]


class RoughPencilDrawingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.got = []
        for path in PICTURES:
            raw = Image.open(path).convert("RGB")
            strokes, info = rough_strokes.pencil_plan(raw)
            pic = stroke_render.render(strokes, raw.size)
            cls.got.append((path.name, raw, strokes, info, pic, None))

    def test_drawn_in_the_order_of_a_pencil_drawing_with_rising_pressure(self):
        """薄い当たりから大きい形（輪郭）の順に描き、段ごとの一番強い筆圧が上がっていく"""
        for name, _raw, strokes, info, _pic, _before in self.got:
            whats = [s["what"] for s in strokes]
            self.assertEqual(list(dict.fromkeys(whats)), ORDER, name)
            self.assertEqual(whats, sorted(whats, key=ORDER.index), name)   # 段は混ざらない
            self.assertGreater(info["stages"]["当たり"], 0, name)
            self.assertGreater(info["stages"]["形"], 0, name)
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
