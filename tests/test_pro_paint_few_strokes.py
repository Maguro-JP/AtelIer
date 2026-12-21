"""Pro の色の工程の筆の運び（human_paint.plan）が、人の効率の良い塗り方（大きく塗ってから、残りだけを少ない手数で直す）で
塗ることを、ストロークの数で止める試験。

前の運びは、太い筆のあとに細い筆 2 段を重ね、一番細い筆の短いストロークを何百本も置いて手本に合わせた
（この試験の絵で、下塗り 680 本、影 1219 本）。大きく塗って直す運びでは 121 本と 141 本になった。
2026-12-18 から、1 本のストロークは 1 色だけを置く（色を選んで面ごとに塗る。#432）。前の 121〜141 本は、筆の丸の中に
画素ごとの手本の色を写していた本数で、1 色ずつの筆では手本の粒（±5）と面の縁を同じ色の細い筆で塗る分だけ増える
（1,214 本と 1,280 本）。2026-12-21 から、筆の太さを塗る場所の幅で選ぶ（幅 8 画素未満の所を細い筆で塗る。
tests/test_pro_paint_brush_size）。細い所は細い筆の丸に収まる分しか 1 本で塗れないので、2,008 本と 1,760 本になる。
上限は 2,500 本に置く（細い筆で画素ごとに点で合わせる運びにすると、この絵で 1 万本を超えた）。
ストロークを減らしても、塗る所を塗り残さないこと（置いた見え方が手本から LEFT より離れた画素が 0）も見る。
置いた色は、そのストロークの筆の色（e[4]）。
手本は模型の絵に近づけるため、ぼかしと粒（±5）を入れる。
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 描く様子は高速モード（16 倍）で流す。見るのは筆の動き・レイヤー・出来た絵で、速さではない

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from atelier.paint import human_paint  # noqa: E402

W, H = 256, 384
MOST = 2500   # 1 工程のストロークの数の上限（場所の幅に合わせた 1 色ずつの筆で 1,760〜2,008 本）
LEFT = 16     # 塗り残しとみる手本との差（1 色の筆は粒の 1 画素までは写さない）


def _flat():
    im = Image.new("RGB", (W, H), (235, 240, 250))
    d = ImageDraw.Draw(im)
    d.polygon([(70, 384), (95, 230), (165, 230), (190, 384)], fill=(200, 40, 50))
    d.rectangle((92, 130, 166, 210), fill=(250, 222, 200))
    d.chord((62, 60, 196, 180), 180, 360, fill=(110, 62, 40))
    d.ellipse((102, 145, 120, 168), fill=(50, 90, 170))
    return im


def _grain(a, seed):
    return Image.fromarray(np.clip(a + np.random.default_rng(seed).integers(-5, 6, a.shape), 0, 255).astype(np.uint8))


def _pictures():
    base = np.asarray(_flat().filter(ImageFilter.GaussianBlur(1)), np.float32)
    m = np.zeros((H, W), np.uint8)
    m[:, W // 2:] = 255
    m = np.asarray(Image.fromarray(m).filter(ImageFilter.GaussianBlur(6)), np.float32) / 255
    shade = base * (1 - 0.3 * m[..., None])
    painted = _grain(base, 1)
    return {"塗り": (Image.new("RGB", (W, H), "white"), painted), "影": (painted, _grain(shade, 2))}


class ProPaintFewStrokesTest(unittest.TestCase):
    def test_big_strokes_then_few_mends(self):
        radius = max(2, round(min(W, H) / 15))
        for kind, (before, target) in _pictures().items():
            cur = np.asarray(before, np.int16).copy()
            goal = np.asarray(target, np.int16)
            flat = cur.reshape(-1, 3)
            strokes, radii = 1, []
            for e in human_paint.plan(before, target, radius):
                if e[0] == "lift":
                    strokes += 1
                    continue
                radii.append(e[1][2])
                flat[e[2]] = e[4][:3]
            with self.subTest(kind=kind):
                self.assertLessEqual(strokes, MOST, f"{kind}のストロークが多い（細い筆を積み上げて合わせている）")
                self.assertGreater(radii[0], radii[-1], "大きい筆から塗っていない")
                left = int((np.abs(cur - goal).max(axis=2) > LEFT).sum())
                self.assertEqual(0, left, f"{kind}で塗り残した画素")


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    unittest.main()
