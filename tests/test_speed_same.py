"""速くした所が、前の作りと画素まで同じ結果を返すか。前の作りはこの試験の中に写して持ち、同じ入力で比べる。
速さのために出る絵や検品の数字を変えない（docs/knowledge/speed-memory.md）"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402

from atelier.ai import morphology, phases, post_effects, seam_fix, to_3d, two_stage  # noqa: E402


def figure(size=(160, 240), paper=(250, 248, 240)):
    im = Image.new("RGB", size, paper)
    d = ImageDraw.Draw(im)
    w, h = size
    d.rectangle([w * 0.35, h * 0.25, w * 0.5, h * 0.95], fill=(60, 60, 80))
    d.rectangle([w * 0.5, h * 0.25, w * 0.65, h * 0.95], fill=(150, 150, 170))
    d.ellipse([w * 0.38, h * 0.05, w * 0.62, h * 0.25], fill=(120, 100, 90))
    d.line([0, h * 0.6, w, h * 0.55], fill=(30, 30, 30), width=3)   # 紙を 2 つに分ける線（隅ごとに塗りが分かれる）
    return im


def masks(size):
    w, h = size
    out = []
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rectangle([w * 0.3, h * 0.3, w * 0.6, h * 0.6], fill=255)
    out.append(m)
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).ellipse([-10, -10, w * 0.4, h * 0.3], fill=255)   # 絵の端にかかる囲み
    out.append(m)
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).ellipse([w * 0.1, h * 0.7, w * 0.3, h * 0.8], fill=200)
    ImageDraw.Draw(m).rectangle([w * 0.7, h * 0.1, w * 0.9, h * 0.2], fill=255)   # 離れた 2 つ
    out.append(m)
    return out


def old_flood(rgba, key, tolerance):
    flood = rgba.copy()
    w, h = rgba.size
    for corner in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if flood.getpixel(corner)[3] != 0:
            ImageDraw.floodfill(flood, corner, key, thresh=tolerance)
    return flood


def old_blur(a, r):
    a = np.asarray(a, dtype=np.float32)
    k = max(1, int(round(r * 0.9)))
    out = a
    for axis in (0, 1):
        for _ in range(3):
            pad = [(0, 0)] * out.ndim
            pad[axis] = (k + 1, k)
            c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis, dtype=np.float64)
            hi = np.take(c, np.arange(2 * k + 1, c.shape[axis]), axis=axis)
            lo = np.take(c, np.arange(0, c.shape[axis] - 2 * k - 1), axis=axis)
            out = ((hi - lo) / (2 * k + 1)).astype(np.float32)
    return out


def old_depth(mask):
    w, h = mask.size
    dist = [[0] * w for _ in range(h)]
    cur, step = mask, 0
    while cur.getextrema()[1] and step < max(w, h):
        step += 1
        px = cur.load()
        for y in range(h):
            row = dist[y]
            for x in range(w):
                if px[x, y]:
                    row[x] = step
        cur = cur.filter(ImageFilter.MinFilter(3))
    top = max(1, step)
    return [[(d / top) ** 0.5 for d in row] for row in dist]


class MorphologyTest(unittest.TestCase):
    def test_same_as_pil_filters(self):
        rng = np.random.default_rng(3)
        for shape in ((7, 9), (40, 31), (120, 90)):
            sparse = ((rng.random(shape) > 0.95) * 255).astype(np.uint8)
            gray = rng.integers(0, 256, shape, dtype=np.uint8)
            for size in (3, 5, 7, 9, 13, 25):
                if size > min(shape):
                    continue
                for a in (sparse, gray):
                    im = Image.fromarray(a)
                    self.assertTrue(np.array_equal(morphology.max_filter(a, size), np.asarray(im.filter(ImageFilter.MaxFilter(size)))),
                                    (shape, size, "max"))
                    self.assertTrue(np.array_equal(morphology.min_filter(a, size), np.asarray(im.filter(ImageFilter.MinFilter(size)))),
                                    (shape, size, "min"))

    def test_phase_grow_same(self):
        for m in masks((160, 240)):
            for r in (1, 4, 12, 24):
                self.assertEqual(phases._grow(m, r).tobytes(), m.filter(ImageFilter.MaxFilter(2 * r + 1)).tobytes(), r)
        self.assertIs(phases._grow(m, 0), m)

    def test_seam_dilate_erode_same(self):
        for m in masks((160, 240)):
            b = np.asarray(m) > 127
            for r in (1, 2, 4, 5):
                old_d = np.asarray(Image.fromarray((b * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * r + 1))) > 127
                old_e = np.asarray(Image.fromarray((b * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(2 * r + 1))) > 127
                self.assertTrue(np.array_equal(seam_fix._dilate(b, r), old_d))
                self.assertTrue(np.array_equal(seam_fix._erode(b, r), old_e))


class FloodTest(unittest.TestCase):
    def test_paper_to_alpha_same_as_floodfill(self):
        key = (255, 0, 255, 0)
        cases = [figure(), figure(paper=(255, 255, 255)), figure(paper=(255, 0, 255))]   # 紙が key と同じ色の回も
        half = figure().convert("RGBA")
        half.putpixel((0, 0), (10, 10, 10, 0))   # 透明な隅は塗らない
        cases.append(half)
        noisy = Image.fromarray(np.random.default_rng(5).integers(200, 256, (90, 70, 3), dtype=np.uint8))
        cases.append(noisy)
        for im in cases:
            rgba = im.convert("RGBA")
            for tol in (0, 24, 80):
                self.assertEqual(post_effects._flood_corners(rgba, key, tol).tobytes(), old_flood(rgba, key, tol).tobytes(), tol)

    def test_pixel_art_unchanged(self):
        im = figure()
        with mock.patch.object(post_effects, "_flood_corners", old_flood):
            before = post_effects.pixel_art(im)
        self.assertEqual(post_effects.pixel_art(im).tobytes(), before.tobytes())


class SeamTest(unittest.TestCase):
    def test_blur_same(self):
        rng = np.random.default_rng(7)
        for a in (rng.random((50, 40)).astype(np.float32) * 255, rng.random((30, 60, 3)).astype(np.float32) * 255):
            for r in (1.5, 3, 6):
                self.assertTrue(np.array_equal(seam_fix._blur(a, r), old_blur(a, r)))

    def test_measure_crop_same_as_whole(self):
        before = figure()
        after = ImageChops.add(figure().rotate(3), Image.new("RGB", before.size, (9, 4, 0)))
        for m in masks(before.size):
            self.assertEqual(seam_fix.measure(before, after, m), seam_fix._measure(before, after, m))
        empty = Image.new("L", before.size, 0)
        self.assertEqual(seam_fix.measure(before, after, empty), seam_fix._measure(before, after, empty))

    def test_settle_and_whole_check_unchanged(self):
        before = figure()
        after = ImageChops.add(figure().rotate(3), Image.new("RGB", before.size, (9, 4, 0)))
        for m in masks(before.size):
            got, tries = seam_fix.settle(before, after, m)
            with mock.patch.object(seam_fix, "measure", seam_fix._measure):
                old, old_tries = seam_fix.settle(before, after, m)
                old_whole = seam_fix.whole_check(before, after, m)
            self.assertEqual(got.tobytes(), old.tobytes())
            self.assertEqual(tries, old_tries)
            self.assertEqual(seam_fix.whole_check(before, after, m), old_whole)


class DepthTest(unittest.TestCase):
    def test_to_3d_depth_same(self):
        m = to_3d.cutout(figure()).resize((60, 90), Image.NEAREST)
        self.assertEqual(to_3d._depth(m), old_depth(m))


class PoseKeepTest(unittest.TestCase):
    def test_same_image_not_read_again_after_release(self):
        """手の検品が VitPose を離したあとでも、画素まで同じ絵なら読み直さない。少しでも違う絵は読み直す"""
        calls = []

        class Proc:
            def __call__(self, image, boxes=None, return_tensors=None):
                return {}

            def post_process_pose_estimation(self, out, boxes=None):
                return [[{"keypoints": np.zeros((17, 2)), "scores": np.ones(17)}]]

        def load():
            calls.append(1)
            return Proc(), (lambda **k: None)

        torch = mock.MagicMock()
        im = figure()
        other = im.copy()
        other.putpixel((5, 5), (0, 0, 0))   # 32x32 に縮めると同じに見える、1 画素だけ違う絵
        with mock.patch.dict(sys.modules, {"torch": torch}), mock.patch.object(two_stage, "_vitpose", load), \
                mock.patch.object(two_stage, "_KEPT_POSE", (None, None)), mock.patch.object(two_stage, "_LAST_POSE", (None, None)):
            two_stage.keypoints(im)
            two_stage.release_pose()
            two_stage.keypoints(im)
            two_stage.pose_map(im)
            self.assertEqual(len(calls), 1)
            two_stage.release_pose()
            two_stage.keypoints(other)
            self.assertEqual(len(calls), 2)


class CanvasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _canvas(self):
        from PySide6.QtGui import QColor
        from atelier.paint.canvas import Canvas
        c = Canvas()
        c.new_canvas(64, 48)
        c.add_layer()
        c.layers[0].image.fill(QColor(200, 30, 30, 255))
        c.layers[1].image.fill(QColor(20, 30, 230, 120))
        c.layers[1].opacity = 0.7
        return c

    def test_undo_restores_same_pixels(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QPainter
        c = self._canvas()
        want = [layer.image.copy() for layer in c.layers]
        c.snapshot_all()
        c.snapshot()
        p = QPainter(c.layers[c.current].image)   # 控えと共有している絵に描く（描いた方だけが変わる）
        p.fillRect(0, 0, 30, 30, QColor(0, 255, 0, 255))
        p.end()
        c.add_layer()
        c.layers[c.current].image.fill(QColor(1, 2, 3, 255))
        c.undo()
        c.undo()
        c.undo()
        self.assertEqual([layer.image for layer in c.layers], want)
        c.redo()
        c.redo()
        self.assertNotEqual(c.layers[c.current].image, want[c.current])   # やり直すで描いた所が戻る
        self.assertEqual(c.layers[c.current].image.pixelColor(1, 1), QColor(0, 255, 0, 255))
        c.pick(QPointF(2, 2))

    def test_shared_history_counted_once(self):
        c = self._canvas()
        c.undo_stack.clear()   # 塗る前の控え（塗ったので別の画素）を外し、塗ったあとの控えだけを数える
        for _ in range(5):
            c.snapshot_all()
        one = sum(layer.image.sizeInBytes() for layer in c.layers)
        self.assertEqual(c._held_bytes(), one)   # 描いていないので、5 回分の控えは今の絵と同じ画素を共有する

    def test_pick_same_as_whole_flatten(self):
        from PySide6.QtCore import QPointF
        c = self._canvas()
        whole = c.flatten()
        for x, y in ((0, 0), (10, 20), (63, 47)):
            c.pick(QPointF(x, y))
            want = whole.pixelColor(x, y)
            want.setAlpha(255)
            self.assertEqual(c.color, want)


if __name__ == "__main__":
    unittest.main()
