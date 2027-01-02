"""囲みの直し（Painter.redraw）は、消してから描く指定（clean）でも、元の絵をそのまま土台にして、
呼んだ側の強さ（Pro モードでは FIXES の 0.45〜0.6）で少しずつ直す。

直しは鉛筆と消しゴムと同じで、間違えた線だけを消し、そこだけを描き直す。広く消すと物が変わる
（CLAUDE.md の「ユーザーの決めたこと」、decisions.md の 2026-10-24 の強さ 0.45 と継ぎ目の消し方、
2026-11-28 の面で消さない決まり）。囲みの中を周りの色で丸ごと埋めてから強さ 0.9 で描くと、
髪の色が変わり囲みの縁が見えた（run 46166441393）。

ここでは本物の Painter._redraw を通し、模型（inpaint の描き方）と torch だけを偽物にして、
模型に渡る土台と強さを確かめる。"""
import sys
import types
import unittest
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import engine

SDXL = "Laxhar/noobai-XL-Vpred-1.0"   # 範囲の直しができる世代（sdxl）の模型


def picture():
    """髪と顔のある作り絵と、頭を囲む四角の囲み（白が直す所）"""
    im = Image.new("RGB", (64, 96), (160, 150, 150))
    d = ImageDraw.Draw(im)
    d.ellipse([16, 8, 48, 40], fill=(30, 30, 50))       # 髪
    d.ellipse([22, 16, 42, 38], fill=(240, 210, 190))   # 顔
    d.line([(26, 26), (30, 26)], fill=(20, 20, 20))     # 目の線
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rectangle([12, 4, 52, 44], fill=255)
    return im, mask


class FakeInpaint:
    """模型の代わり。渡された土台と引数を覚え、土台をそのまま返す"""

    def __init__(self):
        self.calls = []

    def __call__(self, image, mask_image, width, height, **kw):
        self.calls.append(dict(image=image.copy(), mask=mask_image.copy(), **kw))
        return types.SimpleNamespace(images=[image])


def run_redraw(clean, strength=0.45):
    im, mask = picture()
    p = engine.Painter(model=SDXL)
    fake = FakeInpaint()
    p._inpaint = fake                                   # 読んだ模型の代わり（diffusers を読まない）
    p.load = lambda size=None: types.SimpleNamespace(tokenizer=None)
    p.redraw_scale = lambda size, b=None, most=None: 1.0           # メモリの予算を見ずに、広げない
    gen = types.SimpleNamespace(manual_seed=lambda s: s)
    with mock.patch.dict(sys.modules, {"torch": types.SimpleNamespace(Generator=lambda d: gen)}), \
            mock.patch.object(engine, "trained_area_of", lambda *a, **k: None):
        p.redraw("1girl, face", 7, im, mask, strength=strength, clean=clean, max_scale=1.0)
    return im, mask, fake.calls


class RedrawKeepsTheOriginalBase(unittest.TestCase):
    def test_clean_redraw_gets_the_original_picture_inside_the_box(self):
        """消してから描く指定でも、囲みの中を周りの色で丸ごと埋めた土台を模型に渡さない（物が変わる）"""
        im, mask, calls = run_redraw(clean=True)
        self.assertEqual(len(calls), 1)
        base = np.asarray(calls[0]["image"].crop((0, 0) + im.size))
        self.assertTrue(np.array_equal(base, np.asarray(im)),
                        "囲みの中の髪・顔・目の線が消されて模型に渡った")

    def test_clean_redraw_keeps_the_callers_strength(self):
        """消してから描く指定でも、強さを 0.9 などへ引き上げず、呼んだ側の低い強さのまま少しずつ直す"""
        for strength in (0.45, 0.6):
            _im, _mask, calls = run_redraw(clean=True, strength=strength)
            self.assertEqual(calls[0]["strength"], strength)

    def test_clean_and_plain_redraw_send_the_same_base_and_strength(self):
        """clean の有無で、模型に渡る土台と強さが変わらない（囲みの中を丸ごと消す道を残さない）"""
        _im, _mask, a = run_redraw(clean=True)
        _im, _mask, b = run_redraw(clean=False)
        self.assertEqual(a[0]["strength"], b[0]["strength"])
        self.assertEqual(a[0]["image"].tobytes(), b[0]["image"].tobytes())


if __name__ == "__main__":
    unittest.main()
