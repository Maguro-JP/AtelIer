"""奇麗な線を最初から出し、後の工程で壊さず、塗って汚してから塗り直さない（F61）を、偽の描き手で確かめる。

- 清書の線の強弱は、外の輪郭の強弱が足りないときだけ足す（足りている線を太らせない）
- 線画から後の工程が線画の線を消したら、その工程の出力を採らない（線の所は線画の線を正とする）
- 下塗りの粒を平らにするのは、この塗りで増えた粒だけ（土台が初めから持っている質感を、塗ったあとで消し直さない）
- 線が残る割合の物差し（pt.line_kept）は、同じ所の線と、ずれた線・塗りつぶされた線を見分ける
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_atari_first import base_checks  # noqa: E402
from tests.test_phases import CLEAN_HAND, Painter  # noqa: E402

SIZE = (128, 192)


def outlines(size=SIZE):
    """白い紙に黒い線で描いた人物（線画）"""
    w, h = size
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    d.ellipse([w * .35, h * .05, w * .65, h * .25], outline=(0, 0, 0), width=2)
    d.rectangle([w * .3, h * .25, w * .7, h * .9], outline=(0, 0, 0), width=2)
    d.line([w * .3, h * .55, w * .7, h * .55], fill=(0, 0, 0), width=2)
    return im


def painted(size=SIZE, grain=0.0):
    """同じ線の上に色を塗った絵。grain は粒（画素ごとの明るさのばらつき）の割合"""
    w, h = size
    im = outlines(size)
    d = ImageDraw.Draw(im)
    d.ellipse([w * .35 + 3, h * .05 + 3, w * .65 - 3, h * .25 - 3], fill=(230, 185, 150))
    d.rectangle([w * .3 + 3, h * .25 + 3, w * .7 - 3, h * .55 - 2], fill=(200, 60, 60))
    d.rectangle([w * .3 + 3, h * .55 + 2, w * .7 - 3, h * .9 - 3], fill=(60, 70, 160))
    if grain:
        a = np.asarray(im, np.int16)
        rng = np.random.default_rng(1)
        hit = rng.random(a.shape[:2]) < grain
        a[hit] += rng.integers(-60, 60, (int(hit.sum()), 1))
        im = Image.fromarray(np.clip(a, 0, 255).astype("uint8"))
    return im


class LinePainter(Painter):
    """土台は色の絵、ラフ・線の描き重ねは線の絵、下塗りの描き重ねは色の絵を返す描き手"""
    base = staticmethod(painted)

    def paint(self, prompt, seed, on_step=None, **kw):
        self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
        self.calls.append((prompt, seed))
        return self.base(kw.get("size") or SIZE)

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.log.append(("refine", seed, strength, prompt))
        if strength == phases.BASE_OVER:
            return image.convert("RGB").copy()   # 下塗り: 土台（色の絵）をそのまま返す
        return outlines(image.size)


def run(painter, said, patches=(), lines=None, prompt="1girl, red dress"):
    lines = lines or (lambda _im: {"readable": True, "gap": 0.0})
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lines), mock.patch.object(pt, "parts", lambda _im: None):
        for pa in patches:
            pa.start()
        try:
            return phases.draw(painter, prompt, 5, SIZE, Path(d) / "k", say=said.append,
                               checks=base_checks(lambda _im: dict(CLEAN_HAND)))
        finally:
            for pa in patches:
                pa.stop()


class CleanLinesFirstTest(unittest.TestCase):
    def test_weight_only_where_lacking(self):
        """外の輪郭の強弱が足りている線画には、線の強弱（weight_lines）を掛けない。足りないときだけ足す"""
        for weight, want in ((0.9, 0), (0.1, 1)):
            spy = mock.patch.object(pt, "weight_lines", wraps=pt.weight_lines)
            said = []
            with spy as w:
                with mock.patch.object(pt, "outline_weight", lambda _im, x=weight: x):
                    run(LinePainter(), said)
                self.assertEqual(bool(w.call_count), bool(want), (weight, w.call_count))


class LineGuardTest(unittest.TestCase):
    def test_shadow_that_erases_lines_is_not_taken(self):
        """線を強調する画風（漫画）の頼みで、影の工程の出力が線画の線を消したら（色の側が線を上書き）、その出力を採らず前の絵で進む。
        線を強調しない画風では、線は下絵で色で消えてよいので採る（tests/test_lines_as_sketch.py）"""
        def wipe(image, lit, keep=None, subject=None):
            a = np.asarray(image.convert("RGB")).copy()
            dark = pt.luminance(image) < 80
            a[dark] = (200, 60, 60)   # 線を周りの色で塗りつぶす
            return Image.fromarray(a), int(dark.sum())
        said = []
        self.assertTrue(phases.wants_strong_lines("1girl, manga, red dress"))
        got = run(LinePainter(), said, [mock.patch.object(pt, "shade_second", wipe)], prompt="1girl, manga, red dress")
        self.assertTrue(any("「影」で線画の線が消えたので" in m for m in said), [m for m in said if "影" in m][:10])
        self.assertGreater(pt.line_kept(outlines(), got["image"]), 0.9)

    def test_line_kept_tells_kept_moved_and_covered_lines(self):
        line, color = outlines(), painted()
        self.assertGreater(pt.line_kept(line, color), 0.95)
        self.assertLess(pt.line_kept(ImageChops.offset(line, 9, 9), color), 0.6)
        a = np.asarray(color).copy()
        a[pt.luminance(color) < 80] = (200, 60, 60)   # 線を周りの色で塗りつぶした絵
        self.assertLess(pt.line_kept(line, Image.fromarray(a)), 0.6)
        self.assertEqual(pt.line_kept(line, Image.new("RGB", SIZE, "white")), 0.0)


class NoDirtyThenRepaintTest(unittest.TestCase):
    def test_base_grain_is_not_flattened_again(self):
        """土台が初めから持っている粒（質感）を、下塗りのあとで平らにし直さない。この塗りで増えた粒だけを消す"""
        class P(LinePainter):
            base = staticmethod(lambda size: painted(size, grain=0.2))
        self.assertGreater(pt.grain(painted(SIZE, grain=0.2)), phases.BASE_GRAIN_MOST)
        said = []
        run(P(), said)
        self.assertFalse(any("下塗りの色に粒が出たので" in m for m in said))

    def test_new_grain_is_still_flattened(self):
        """この塗りで粒が増えたときは、今までどおり平らにする（消す処理は、最初の塗りで出た汚れが残ったときだけ）"""
        class P(LinePainter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                if strength == phases.BASE_OVER:
                    return painted(image.size, grain=0.2)
                return super().refine(prompt, seed, image, strength, on_step, on_preview)
        said = []
        run(P(), said)
        self.assertTrue(any("下塗りの色に粒が出たので" in m for m in said))


if __name__ == "__main__":
    unittest.main()
