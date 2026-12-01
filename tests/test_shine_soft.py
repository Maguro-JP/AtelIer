"""艶・光の直しが絵を壊さない: 格子の点や縁の硬い帯を付けず、色の面の外は 1 画素も変えず、つやの検品は通る"""
import unittest

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import phase_tools as pt


def leaf_picture():
    im = Image.new("RGB", (160, 120), (235, 230, 220))
    d = ImageDraw.Draw(im)
    d.ellipse((20, 20, 90, 100), fill=(60, 140, 60))
    d.ellipse((95, 30, 150, 95), fill=(50, 120, 55))
    d.rectangle((0, 105, 160, 120), fill=(200, 60, 60))   # 葉ではない所
    return im


def water_picture():
    im = Image.new("RGB", (160, 120), (230, 220, 200))
    ImageDraw.Draw(im).rectangle((0, 64, 160, 120), fill=(40, 70, 150))
    return im


def max_step(a, mask):
    """色の面の内側（縁から 2 画素より内）で、隣の画素との明るさの差の一番大きい値（縁の硬い帯・格子の点の粒）"""
    from scipy import ndimage
    L = a.astype(np.float32).mean(axis=2)
    inner = ndimage.binary_erosion(mask, iterations=2)
    dx = np.abs(np.diff(L, axis=1))[inner[:, 1:] & inner[:, :-1]]
    dy = np.abs(np.diff(L, axis=0))[inner[1:, :] & inner[:-1, :]]
    return max(float(dx.max(initial=0)), float(dy.max(initial=0)))


class ShineSoft(unittest.TestCase):
    def check(self, im, fn, mask_fn, measure, least):
        out, hit = fn(im)
        a, b = np.asarray(im), np.asarray(out)
        m = mask_fn(im)
        self.assertGreater(hit, 0)
        self.assertTrue((a[~m] == b[~m]).all(), "色の面の外を変えた")
        self.assertLess(max_step(b, m), 12, "格子の点や縁の硬い帯が出た")
        self.assertGreater(measure(out)["spread"], least)

    def test_leaf_gloss_is_soft(self):
        self.check(leaf_picture(), pt.shine_leaf, pt.leaf_mask, pt.leaf_gloss, pt.LEAF_GLOSS_LEAST)

    def test_water_light_is_soft(self):
        self.check(water_picture(), pt.shine_water, pt.water_mask, pt.water_light, pt.WATER_LIGHT_LEAST)


if __name__ == "__main__":
    unittest.main()


class CatchlightTest(unittest.TestCase):
    def test_dot_only_inside_eye_box_and_measured(self):
        im = Image.new("RGB", (120, 80), (180, 150, 130))   # 目の囲みに 200 を超える画素が無い（検品が目の光が無いと言う絵）
        d = ImageDraw.Draw(im)
        d.ellipse((20, 30, 40, 50), fill=(40, 30, 60))
        d.ellipse((70, 30, 90, 50), fill=(40, 30, 60))
        boxes = [(15, 25, 45, 55), (65, 25, 95, 55)]
        out, hit = pt.add_catchlights(im, boxes)
        self.assertGreater(hit, 0)
        a, b = np.asarray(im), np.asarray(out)
        inside = np.zeros(a.shape[:2], bool)
        for x0, y0, x1, y1 in boxes:
            inside[y0:y1, x0:x1] = True
        self.assertTrue((a[~inside] == b[~inside]).all(), "目の囲みの外を変えた")
        for x0, y0, x1, y1 in boxes:
            self.assertGreaterEqual(int(np.asarray(out.convert("L"))[y0:y1, x0:x1].max()), pt.CATCHLIGHT)
        self.assertLess(hit, 0.1 * sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in boxes), "点ではなく目を塗り替えた")

    def test_eye_with_light_is_left_alone(self):
        im = Image.new("RGB", (60, 60), (240, 220, 200))
        ImageDraw.Draw(im).ellipse((20, 20, 40, 40), fill=(40, 30, 60))
        im.putpixel((26, 25), (255, 255, 255))
        out, hit = pt.add_catchlights(im, [(15, 15, 45, 45)])
        self.assertEqual(hit, 0)
        self.assertEqual(out.tobytes(), im.tobytes())

    def test_face_top_box_puts_dots_on_eyes_not_on_hair(self):
        """囲みが顔の上半分のとき（動物など）、光の点は髪や毛の大きな暗い塊ではなく、目の大きさの塊に置く"""
        im = Image.new("RGB", (120, 120), (190, 160, 140))
        d = ImageDraw.Draw(im)
        d.rectangle((20, 10, 100, 30), fill=(30, 20, 20))
        d.ellipse((35, 40, 47, 52), fill=(40, 30, 60))
        d.ellipse((73, 40, 85, 52), fill=(40, 30, 60))
        out, hit = pt.add_catchlights(im, [(20, 10, 100, 60)], eye_sized=True)
        self.assertGreater(hit, 0)
        ys, xs = np.nonzero(np.abs(np.asarray(out).astype(int) - np.asarray(im).astype(int)).sum(axis=2))
        self.assertGreaterEqual(int(ys.min()), 40, "髪の上に光の点を置いた")
        self.assertTrue((xs < 60).any() and (xs > 60).any(), "両目に置いていない")
        only_hair = Image.new("RGB", (120, 120), (190, 160, 140))
        ImageDraw.Draw(only_hair).rectangle((20, 10, 100, 30), fill=(30, 20, 20))
        self.assertEqual(pt.add_catchlights(only_hair, [(20, 10, 100, 60)], eye_sized=True)[1], 0)

    def test_box_on_bangs_and_brow_gets_no_dot(self):
        """目の囲みが眉や前髪の高さにずれたとき（体の点はアニメの顔で目を高く読む）、髪や眉に光の点を置かない"""
        im = Image.new("RGB", (80, 80), (190, 160, 140))
        d = ImageDraw.Draw(im)
        d.polygon([(20, 0), (60, 0), (60, 28), (45, 40), (20, 22)], fill=(30, 20, 25))   # 囲みの上から下がる前髪
        d.line((26, 48, 40, 46), fill=(30, 20, 25), width=3)                            # 眉（横に細長い）
        out, hit = pt.add_catchlights(im, [(22, 20, 56, 54)])
        self.assertEqual(hit, 0, "瞳の無い囲みに光の点を置いた")
        self.assertEqual(out.tobytes(), im.tobytes())
