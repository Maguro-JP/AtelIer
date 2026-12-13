"""線画・清書のなぞる元の見張り（atelier/ai/ink_source.py）が、ラフ画とアタリの線の入った元を例外にするかを見る。

見張りが黙って通すと、なぞる元を選び直した直しのあとに別の道から目安の線が入り込んでも、だれも気づかない。
ここでは、元絵をなぞった線だけの絵は通し、ラフ画の線を重ねた絵・ラフ画の絵そのものは例外にすることを確かめる。
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import ink_source  # noqa: E402

W, H = 160, 200


def reference():
    ref = Image.new("RGB", (W, H), "#cfe3f0")
    d = ImageDraw.Draw(ref)
    d.ellipse([50, 40, 110, 100], fill="#f1d2b4", outline="#3a2a20", width=2)
    d.rectangle([60, 100, 100, 180], fill="#c84a5a")
    return ref


def rough():
    """ラフ画: 元絵の輪郭の近くの線と、元絵に線の無い空を走る線"""
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.ellipse([51, 41, 109, 99], outline=(90, 90, 90), width=2)
    d.line([(8, 10), (70, 22)], fill=(90, 90, 90), width=2)
    d.line([(120, 12), (150, 120)], fill=(90, 90, 90), width=2)
    return im


def traced():
    """元絵だけをなぞった線（顔の輪郭と体の四角）"""
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.ellipse([50, 40, 110, 100], outline=(20, 20, 20), width=2)
    d.rectangle([60, 100, 100, 180], outline=(20, 20, 20), width=2)
    return im


class InkSourceTest(unittest.TestCase):
    def test_reference_and_traced_lines_pass(self):
        ref = reference()
        self.assertEqual(ink_source.check(ref, guides=[rough()], what="線画", reference=ref), 0)
        self.assertLess(ink_source.check(traced(), guides=[rough()], what="線画の線", reference=ref), ink_source.LEAK_LEAST)

    def test_rough_strokes_in_the_source_raise(self):
        ref = reference()
        leaky = traced()
        leaky.paste(Image.new("RGB", (W, H), (90, 90, 90)), (0, 0), Image.eval(rough().convert("L"), lambda v: 255 if v < 160 else 0))
        with self.assertRaises(ink_source.GuideInkLeak):
            ink_source.check(leaky, guides=[rough()], what="線画の線", reference=ref)

    def test_the_rough_itself_raises(self):
        g = rough()
        with self.assertRaises(ink_source.GuideInkLeak):
            ink_source.check(g.copy(), guides=[g], what="清書", reference=reference())

    def test_clean_checked_against_line_layer(self):
        """清書は線画の線を元の線にして数える（元絵は使わない）"""
        line = traced()
        allowed = ink_source.ink(line)
        self.assertLess(ink_source.check(line.copy(), guides=[rough()], what="清書の線", allowed=allowed), ink_source.LEAK_LEAST)
        leaky = line.copy()
        ImageDraw.Draw(leaky).line([(120, 12), (150, 120)], fill=(0, 0, 0), width=3)
        with self.assertRaises(ink_source.GuideInkLeak):
            ink_source.check(leaky, guides=[rough()], what="清書の線", allowed=allowed)


class NearTest(unittest.TestCase):
    """near（numpy だけの r 画素以内の所）が、前に使っていた scipy.ndimage.distance_transform_edt(~mask) <= r と同じ画素を返す。
    見張りは窓の側で清書の手本を受け取るときに通るので scipy に頼らない形にしたが、数える画素は変えない"""
    def test_same_pixels_as_euclidean_distance(self):
        try:
            from scipy.ndimage import distance_transform_edt
        except ImportError:
            self.skipTest("比べる scipy が無い")
        from atelier.ai.ink_source import CLEAR, near
        import numpy as np
        rng = np.random.default_rng(20261213)
        for _ in range(40):
            h, w = (int(v) for v in rng.integers(1, 90, 2))
            m = rng.random((h, w)) < rng.choice([0.002, 0.02, 0.1, 0.4])
            if not m.any():
                continue
            for r in (0, 1, 3, CLEAR, 9):
                want = distance_transform_edt(~m) <= r
                self.assertTrue(np.array_equal(near(m, r), want), (h, w, r))

    def test_without_scipy(self):
        """scipy を読めなくしても測れる"""
        import builtins
        import numpy as np
        from atelier.ai.ink_source import near
        real = builtins.__import__

        def guarded(name, *a, **k):
            if name.split(".")[0] == "scipy":
                raise ImportError(name)
            return real(name, *a, **k)
        builtins.__import__ = guarded
        try:
            m = np.zeros((20, 20), bool)
            m[10, 10] = True
            got = near(m, 2)
        finally:
            builtins.__import__ = real
        self.assertEqual(int(got.sum()), 13)   # 半径 2 の円の中の画素


if __name__ == "__main__":
    unittest.main()
