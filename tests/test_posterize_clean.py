"""色の差の直し（色を寄せる）が絵を汚さないこと。前は寄せるまとまりの全部の画素を 1 つの平均の色で塗りつぶし、
陰影が段になって肌や服に輪と縁のギザギザが出た（直すための処理が絵を汚していた）"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_dirt  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402


def shaded_figure(size=(384, 576)):
    """白い紙に、なめらかな陰影の付いた人型（陰影で色の数が多くなる、普通の塗りの絵）"""
    w, h = size
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    d.ellipse([w * .35, h * .08, w * .65, h * .3], fill=(235, 200, 180), outline=(40, 30, 30), width=3)
    d.rectangle([w * .3, h * .3, w * .7, h * .75], fill=(60, 70, 130), outline=(40, 30, 30), width=3)
    d.rectangle([w * .36, h * .75, w * .48, h * .95], fill=(235, 200, 180), outline=(40, 30, 30), width=3)
    d.rectangle([w * .52, h * .75, w * .64, h * .95], fill=(235, 200, 180), outline=(40, 30, 30), width=3)
    a = np.asarray(im).astype(np.float32)
    yy, xx = np.mgrid[:h, :w]
    shade = 0.55 + 0.45 * (xx / w)                       # 左から右へなめらかに明るくなる陰影
    body = a.min(axis=2) < 245
    a[body] *= shade[body][:, None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


class PosterizeCleanTest(unittest.TestCase):
    def test_shaded_picture_is_not_banded(self):
        """陰影のある絵に色を寄せても、汚れ（斑点・縁・二重・むら）が増えない。陰影は段にならない"""
        im = shaded_figure()
        out = pt.posterize_base(im, 4)
        self.assertFalse(phase_dirt.worse(phase_dirt.dirt(im), phase_dirt.dirt(out)))
        # 陰影の階調が残る（前は平らな色の段になり、同じ行の明るさの種類が数個に減った）
        r = int(576 * .5)
        a0 = np.asarray(im)[r, int(384 * .32):int(384 * .68)]
        a1 = np.asarray(out)[r, int(384 * .32):int(384 * .68)]
        n0, n1 = len({tuple(p) for p in a0.tolist()}), len({tuple(p) for p in a1.tolist()})
        self.assertGreaterEqual(n1, n0 * 0.6, (n0, n1))

    def test_outside_and_kept_color_do_not_move(self):
        """紙（主役の外）は 1 画素も変えない"""
        im = shaded_figure()
        out = pt.posterize_base(im, 4)
        a, b = np.asarray(im, np.int16), np.asarray(out, np.int16)
        paper = np.asarray(im).min(axis=2) >= 250
        self.assertEqual(int(np.abs(a - b)[paper].max()), 0)

    def test_scattered_specks_are_merged(self):
        """近い色が小さな欠片で散った塗り（色が散っている絵）は、欠片だけが周りの色に寄り、面の色は動かない"""
        im = shaded_figure()
        a = np.asarray(im).copy()
        rng = np.random.default_rng(3)
        ys, xs = np.nonzero(np.asarray(im).min(axis=2) < 245)
        pick = rng.choice(len(ys), 400, replace=False)
        for y, x in zip(ys[pick], xs[pick]):
            a[y:y + 2, x:x + 2] = np.clip(a[y, x].astype(int) + (28, -18, 22), 0, 255)   # 近い色の小さな欠片
        speckled = Image.fromarray(a)
        out = pt.posterize_base(speckled, 4)
        d0, d1 = phase_dirt.dirt(speckled), phase_dirt.dirt(out)
        self.assertFalse(phase_dirt.worse(d0, d1))
        moved = np.abs(np.asarray(out, np.int16) - np.asarray(speckled, np.int16)).max(axis=2) > 0
        self.assertLess(float(moved.mean()), 0.05)   # 動かしたのは欠片とそのまわりだけ


class ColorCountTest(unittest.TestCase):
    """色の数え方（下塗りの「色が散っている」の物差し）。中央値切りの区分を 1 つずつ数えると、太い線の黒が濃さのわずかに違う
    区分へ細かく割られ、3 色の塗りが 20 色に数えられて、色を寄せる直しでは減らない崩れになった"""

    def test_thick_black_line_is_one_color(self):
        im = Image.new("RGB", (64, 96), "white")
        d = ImageDraw.Draw(im)
        d.rectangle((14, 10, 50, 90), fill=(158, 158, 178))
        d.rectangle((14, 10, 30, 90), fill=(68, 68, 88))
        d.ellipse((22, 2, 42, 22), fill=(124, 107, 100))
        a = np.asarray(im).copy()
        rng = np.random.default_rng(5)
        edge = np.zeros(a.shape[:2], bool)
        edge[10:91, 14:20] = True
        edge[10:91, 45:51] = True
        edge[10:16, 14:51] = True
        edge[85:91, 14:51] = True
        a[edge] = rng.integers(2, 22, size=(int(edge.sum()), 1)).repeat(3, axis=1)   # 濃さの揺れた太い黒い線
        im = Image.fromarray(a.astype(np.uint8))
        self.assertLessEqual(pt.color_count(im), 5)

    def test_scattered_colors_are_still_many(self):
        """本当に散った色（はっきり違う 16 色の格子）は、まとめずに 14 色を超えて数える（物差しを緩めない）"""
        im = Image.new("RGB", (64, 96), "white")
        d = ImageDraw.Draw(im)
        for k in range(16):
            x, y = 8 + (k % 4) * 12, 16 + (k // 4) * 16
            d.rectangle((x, y, x + 11, y + 15), fill=((k * 53) % 256, (k * 97 + 40) % 256, (k * 151 + 80) % 256))
        self.assertGreater(pt.color_count(im), 14)


class NewBlotchMaskTest(unittest.TestCase):
    """斑点の直しが、土台からある斑点を消さないこと。検品は土台の分を差し引いて数えるので、
    直しも新しい分だけを対象にする（土台の質感まで消すと、直しが絵を変える）"""

    def _image(self, spots):
        im = Image.new("RGB", (64, 96), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([16, 12, 48, 84], fill=(205, 175, 155))
        for (x, y) in spots:
            d.rectangle([x, y, x + 7, y + 7], fill=(120, 60, 50))
        return im

    def test_only_new_blotches_are_returned(self):
        ref = self._image(((36, 44), (36, 66)))
        img = self._image(((36, 44), (36, 66), (20, 40)))
        mask, n = pt.new_blotch_mask(img, ref)
        self.assertEqual(n, 1)
        a = np.asarray(mask) > 0
        self.assertTrue(a[44, 24])   # 新しい斑点（20,40）の中心は囲みに入る
        self.assertFalse(a[48, 40])   # 土台からある斑点（36,44）は入らない
        self.assertFalse(a[70, 40])   # 土台からある斑点（36,66）は入らない

    def test_no_ref_returns_all_blotches(self):
        img = self._image(((36, 44), (20, 40)))
        _mask, n = pt.new_blotch_mask(img, None)
        self.assertEqual(n, 2)


if __name__ == "__main__":
    unittest.main()
