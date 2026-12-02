"""精度優先の工程が使う測り方（atelier/ai/phase_tools.py）を速くしても、数値と判定が変わらないことと、速くなったことを確かめる。
直す前の測り方を、ここに同じ形で残して比べる（直す前と後で結果が同じことを、試験で止める）"""
import time
import unittest

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import phase_tools as pt


def _old_blotch_mask(image):
    """直す前の blotch_mask。塊ごとに絵全体の配列を作り直していた（832x1216 の粒の多い絵で 37 秒）"""
    from scipy import ndimage
    flat = image.convert("RGB").filter(__import__("PIL.ImageFilter", fromlist=["x"]).ModeFilter(9))
    a = np.asarray(flat, np.int16)
    b = np.asarray(image.convert("RGB"), np.int16)
    cand = np.abs(a - b).max(axis=2) > 36
    lab, n = ndimage.label(cand)
    if not n:
        return None, 0
    lum = pt.luminance(image)
    keep = np.zeros(cand.shape, bool)
    count = 0
    for k in range(1, n + 1):
        comp = lab == k
        filled = ndimage.binary_fill_holes(comp)
        area = int(filled.sum())
        if area < 9 or area > 1024:
            continue
        if ndimage.distance_transform_edt(filled).max() < 3:
            continue
        px = b[filled]
        if px.min(axis=1).mean() > 240:
            continue
        if lum[filled].mean() < 50:
            continue
        keep |= filled
        count += 1
    if not count:
        return None, 0
    return Image.fromarray((keep * 255).astype("uint8")), count


def _spotted(w, h, noise, spots, seed):
    """下塗りの面に、塗った丸・輪・白・黒の斑点と、絵の端に掛かる斑点と、線を置いた絵"""
    rng = np.random.default_rng(seed)
    a = np.full((h, w, 3), (200, 180, 160), np.int16) + rng.integers(-noise, noise + 1, (h, w, 1))
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    for i in range(spots):
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        r = int(rng.integers(2, 14))
        c = (250, 250, 250) if i % 7 == 0 else (20, 20, 20) if i % 11 == 0 else tuple(int(v) for v in rng.integers(0, 256, 3))
        if i % 3:
            d.ellipse((x - r, y - r, x + r, y + r), fill=c)
        else:
            d.ellipse((x - r, y - r, x + r, y + r), outline=c, width=2)   # 輪（穴を埋めて測る形）
    d.ellipse((-6, -6, 6, 6), fill=(90, 40, 40))   # 絵の角に掛かる斑点（端では枠を広げない）
    d.line((0, 0, w, h), fill=(10, 10, 10), width=3)
    return im


class BlotchMaskSameTest(unittest.TestCase):
    def test_same_mask_and_count_as_before(self):
        for w, h, noise, spots, seed in ((64, 64, 20, 5, 1), (200, 150, 30, 40, 2), (160, 160, 40, 80, 3), (150, 90, 0, 30, 4)):
            im = _spotted(w, h, noise, spots, seed)
            m0, c0 = _old_blotch_mask(im)
            m1, c1 = pt.blotch_mask(im)
            self.assertEqual(c0, c1, (w, h))
            self.assertGreater(c1, 0)
            self.assertTrue(np.array_equal(np.asarray(m0), np.asarray(m1)), (w, h))

    def test_empty_tiny_and_clear_pictures(self):
        for im in (Image.new("RGB", (1, 1), "white"), Image.new("RGB", (5, 5)), Image.new("RGBA", (50, 50), (0, 0, 0, 0)),
                   Image.new("L", (30, 30), 128)):
            self.assertEqual(pt.blotch_mask(im), (None, 0))

    def test_faster_than_before(self):
        im = _spotted(160, 160, 40, 80, 3)
        t = time.perf_counter()
        _old_blotch_mask(im)
        old = time.perf_counter() - t
        t = time.perf_counter()
        pt.blotch_mask(im)
        new = time.perf_counter() - t
        # 160x160 で、直す前は約 1 秒、直したあとは約 0.05 秒（手元の値）
        self.assertLess(new, old / 5, (old, new))


def _old_dark_blobs(image, lum_max=50):
    """直す前の _dark_blobs（タイヤの丸みと左右対称が使う）。塊ごとに絵全体の配列を作り直していた"""
    from scipy import ndimage
    L = pt.luminance(image)
    h, w = L.shape
    lower = np.zeros((h, w), bool)
    lower[h // 3:, :] = True
    lab, n = ndimage.label((L < lum_max) & lower)
    out = []
    for k in range(1, n + 1):
        comp = ndimage.binary_fill_holes(lab == k)
        area = int(comp.sum())
        if area < 50 or area > h * w * 0.15:
            continue
        ys, xs = np.nonzero(comp)
        cy, cx = ys.mean(), xs.mean()
        er = ndimage.binary_erosion(comp)
        by, bx = np.nonzero(comp & ~er)
        if len(bx) < 8:
            continue
        r = np.hypot(bx - cx, by - cy)
        cv = float(r.std() / max(r.mean(), 1))
        out.append({"area": area, "cv": round(cv, 3), "box": (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)})
    return out


def _wheels(w, h, seed):
    """輪のタイヤ（中に穴）、潰れたタイヤ、絵の下の端と右の端に掛かる塊、線の欠片の多い絵"""
    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (w, h), (230, 230, 225))
    d = ImageDraw.Draw(im)
    d.ellipse((20, h - 70, 80, h - 10), fill=(15, 15, 15))
    d.ellipse((38, h - 52, 62, h - 28), fill=(180, 180, 180))   # ハブ（穴）
    d.ellipse((w - 90, h - 60, w - 10, h - 25), fill=(20, 20, 20))   # 潰れたタイヤ
    d.rectangle((w // 2, h - 12, w // 2 + 30, h + 5), fill=(10, 10, 10))   # 下の端に掛かる塊
    d.rectangle((w - 8, h // 2, w + 5, h // 2 + 30), fill=(10, 10, 10))   # 右の端に掛かる塊
    for _ in range(120):
        x, y = int(rng.integers(0, w)), int(rng.integers(h // 3, h))
        d.line((x, y, x + int(rng.integers(-15, 16)), y + int(rng.integers(-15, 16))), fill=(25, 25, 25), width=int(rng.integers(1, 5)))
    return im


class DarkBlobsSameTest(unittest.TestCase):
    def test_same_tires_as_before(self):
        for w, h, seed in ((200, 160, 1), (320, 240, 2), (90, 120, 3)):
            im = _wheels(w, h, seed)
            old = _old_dark_blobs(im)
            self.assertTrue(old)
            self.assertEqual(pt._dark_blobs(im), old, (w, h))
            self.assertEqual(pt.tire_roundness(im)["worst"], max(t["cv"] for t in old))

    def test_faster_than_before(self):
        im = _wheels(320, 240, 2)
        t = time.perf_counter()
        _old_dark_blobs(im)
        old = time.perf_counter() - t
        t = time.perf_counter()
        pt._dark_blobs(im)
        new = time.perf_counter() - t
        self.assertLess(new, old, (old, new))


class TinyPictureTest(unittest.TestCase):
    """小さすぎる絵で落ちて、工程ごと止まらない"""

    def test_horizon_on_one_row(self):
        self.assertEqual(pt.horizon(Image.new("RGB", (1, 1))), {"readable": False})
        self.assertEqual(pt.horizon(Image.new("RGB", (40, 1))), {"readable": False})

    def test_restore_border_wider_than_picture(self):
        im, ref = Image.new("RGB", (3, 3), "white"), Image.new("RGB", (3, 3), "red")
        out = pt.restore_border(im, ref, 2)
        self.assertEqual(out.getpixel((1, 1)), (255, 0, 0))   # 全部が縁なので前の絵に戻る
        big = pt.restore_border(Image.new("RGB", (64, 64), "white"), Image.new("RGB", (64, 64), "red"), 2)
        self.assertEqual(big.getpixel((32, 32)), (255, 255, 255))   # 内側は今の絵のまま（前と同じ）


if __name__ == "__main__":
    unittest.main()
