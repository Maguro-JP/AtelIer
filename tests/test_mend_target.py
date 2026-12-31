"""赤ペンの囲みは「どれを直すか」の目印で、直すのは中の対象（手、線など）の形だけ。

前は囲みの中を全部描き直したので、手の後ろの柱が囲みの縁で段になり、隣の線まで引き直された。模型の無い機械でも同じ選び方をする。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage  # noqa: E402

from atelier.ai import engine, mend_target  # noqa: E402
from tests import model_parts  # noqa: E402
from tests.test_draw import FakeWords  # noqa: E402


def setUpModule():
    model_parts.assume_installed()


def circle(size, x, y, r):
    c = Image.new("L", size)
    ImageDraw.Draw(c).ellipse((x - r, y - r, x + r, y + r), fill=255)
    return c


def ball(shift=0):
    """柱の前の赤い球。返すのは (絵, 球の範囲)"""
    im = Image.new("RGB", (320, 320), (226, 206, 170))
    pen = ImageDraw.Draw(im)
    pen.rectangle((150, 0, 176, 320), fill=(96, 80, 74))
    box = (120 + shift, 120, 200 + shift, 200)
    pen.ellipse(box, fill=(206, 60, 70), outline=(70, 20, 26), width=3)
    solid = Image.new("L", im.size)
    ImageDraw.Draw(solid).ellipse(box, fill=255)
    return im, np.asarray(solid) > 0


def hatch():
    """等間隔の斜めの線 5 本。真ん中の 1 本は (160, 160) を通る"""
    im = Image.new("RGB", (320, 320), "white")
    for k in range(-2, 3):
        ImageDraw.Draw(im).line((100 + 44 * k, 250, 220 + 44 * k, 70), fill=(20, 20, 20), width=4)
    return im


class ChooseTest(unittest.TestCase):
    def choose(self, image, ring, note=""):
        return mend_target.choose(image, ring, note, use_model=False)

    def test_the_thing_in_front_is_chosen_not_the_whole_circle(self):
        im, solid = ball()
        got = np.asarray(self.choose(im, circle(im.size, 160, 160, 75)).mask) > 127
        self.assertGreater((got & solid).sum(), .97 * solid.sum())
        self.assertLess((got & ~ndimage.binary_dilation(solid, iterations=8)).sum(), 10)

    def test_a_thing_that_leaves_the_circle_is_followed(self):
        im, solid = ball()
        got = np.asarray(self.choose(im, circle(im.size, 145, 150, 52)).mask) > 127
        self.assertGreater((got & solid).sum(), .95 * solid.sum())

    def test_one_line_is_chosen_among_its_neighbours(self):
        im = hatch()
        got = self.choose(im, circle(im.size, 160, 160, 55), "線がずれている")
        self.assertEqual(got.how, "line")
        m = np.asarray(got.mask) > 127
        ink = np.asarray(im.convert("L")) < 128
        lab, n = ndimage.label(ink)
        touched = np.unique(lab[m & ink])
        self.assertEqual([lab[160, 160]], [v for v in touched if v])

    def test_a_circle_on_nothing_selects_nothing_or_only_what_is_under_it(self):
        im = Image.new("RGB", (200, 200), "white")
        ring = circle(im.size, 100, 100, 40)
        got = self.choose(im, ring, "手を直して")
        if got is not None:
            self.assertFalse((mend_target.array(got.mask) & ~mend_target.array(ring)).any())


class ShapeTest(unittest.TestCase):
    """描けた絵から、対象の新しい形だけを足す"""

    def test_the_repainted_ground_and_a_scrap_are_not_the_thing(self):
        """薄い肌色の指が動き、似た色の壁が少し違う色で描かれ、袖口に黒い切れ端が描かれた。足すのは指だけ"""
        import numpy as np
        from PIL import Image, ImageDraw
        from atelier.ai import mend_target
        before = Image.new("RGB", (300, 300), (236, 204, 160))
        drawn = Image.new("RGB", (300, 300), (244, 220, 184))
        old, may = Image.new("L", (300, 300), 0), Image.new("L", (300, 300), 0)
        for pic, tone, x in ((before, (240, 190, 175), 120), (drawn, (250, 226, 220), 135), (old, 255, 120)):
            d = ImageDraw.Draw(pic)
            d.rectangle((90, 150, 200, 230), fill=tone)       # 手のひら
            d.rectangle((x, 80, x + 22, 150), fill=tone)      # 指
        ImageDraw.Draw(drawn).rectangle((201, 200, 215, 225), fill=(20, 22, 40))
        ImageDraw.Draw(may).rectangle((50, 40, 250, 260), fill=255)
        got = np.asarray(mend_target.shape(before, drawn, old, may)) > 127
        new = got & ~(np.asarray(old) > 127)
        self.assertGreater(new[90:145, 145:155].mean(), .95)     # 動いた先の指
        self.assertLess(new[90:140, 60:115].mean(), .02)         # 塗り替わった壁
        self.assertLess(new[203:222, 206:215].mean(), .05)       # 黒い切れ端


class Shift:
    """囲みの中の全部（対象も、後ろの柱も）を 6 画素ずらして描く模型の代わり"""
    model = "fake"

    def __init__(self):
        self.calls = 0

    def ready(self):
        return True

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.calls += 1
        a = np.asarray(image.convert("RGB"), np.float32)
        gy, gx = np.mgrid[:a.shape[0], :a.shape[1]].astype(np.float32)
        slide = 6 * np.exp(-(((gx - 160) / 70) ** 2 + ((gy - 160) / 70) ** 2))
        b = np.stack([ndimage.map_coordinates(a[..., c], [gy, gx - slide], order=1, mode="nearest") for c in range(3)], 2)
        m = np.asarray(mask.convert("L").resize(image.size))[..., None] / 255
        return Image.fromarray(np.clip(a * (1 - m) + b * m, 0, 255).astype(np.uint8))


class RedPenTargetTest(unittest.TestCase):
    def fix(self, ring_mark):
        im, solid = ball()
        area = circle(im.size, 160, 160, 75)
        area.ring = ring_mark
        said, painter = [], Shift()
        with TemporaryDirectory() as d, patch.object(engine, "flaws", lambda *a, **k: []):
            studio = engine.Studio(FakeWords(), painter, Path(d))
            _words, path = studio.fix(im, [(area, "直して")], 5, said.append)
            out = Image.open(path)
            out = Image.alpha_composite(im.convert("RGBA"), out.convert("RGBA")).convert("RGB")
        changed = np.abs(np.asarray(out).astype(int) - np.asarray(im)).max(2) > 0
        return changed, solid, said, painter, studio

    def test_the_pillar_behind_is_not_touched(self):
        changed, solid, said, _painter, _studio = self.fix(True)
        self.assertGreater((changed & solid).sum(), 500, said)                              # 対象は直っている
        self.assertEqual(int((changed & ~ndimage.binary_dilation(solid, iterations=14)).sum()), 0)   # 囲みの中でも、対象でない所は変えない

    def test_when_nothing_can_be_chosen_the_circle_is_not_filled(self):
        with patch.object(mend_target, "choose", lambda *a, **k: None):
            changed, _solid, said, painter, studio = self.fix(True)
        self.assertFalse(changed.any())
        self.assertEqual(painter.calls, 0)
        self.assertTrue([s for s in said if "選べなかった" in s], said)
        self.assertTrue(studio.last_flaws)      # 直していないことを隠さない

    def test_a_flat_picture_is_still_mended(self):
        """形を選べない所を囲んでも、囲みの中を直す。前は囲みが 1 画素ずれただけで、何も描かずに終わることがあった"""
        im = Image.new("RGB", (320, 320), (200, 180, 160))
        with patch.object(mend_target, "_surface", lambda *a: None):
            got = mend_target.choose(im, circle(im.size, 160, 160, 60), "直して", use_model=False)
        self.assertEqual(got.how, "ring")
        self.assertIn("選びきれなかった", got.told)
        self.assertGreater(got.mask.histogram()[255], 10000)


if __name__ == "__main__":
    unittest.main()
