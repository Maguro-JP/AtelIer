"""大きな絵のゴミの点（atelier/ai/phase_tools.py の _dust_dots）。帳簿 B-445。

ゴミの面積の上限が 64 画素の決め打ちだったので、利用者の大きさの絵では、小さな絵の直径 3 画素と同じ見え方の点を見落とした。
上限を全部の塊で広げると、道具で引いた眉や服の短い線まで消えたので、丸い点を見つけることと、線を消さないことを一緒に確かめる。"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402

SIZES = ((832, 1216), (1024, 1536))


def swordswoman(size):
    """剣士の絵を白い紙の真ん中に置く（窓の品質台の偽の模型と同じ置き方。左右と上に紙の余りを残す）"""
    src = Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png").convert("RGB")
    k = min(size[0] * 0.8 / src.width, size[1] * 0.8 / src.height)
    src = src.resize((round(src.width * k), round(src.height * k)), Image.LANCZOS)
    out = Image.new("RGB", size, "white")
    out.paste(src, ((size[0] - src.width) // 2, (size[1] - src.height) // 2))
    return out


def dot(d, size, at, share=3 / 256, fill=(0, 0, 0)):
    """絵の幅の share の直径の丸。囲みを返す"""
    side = min(size)
    cx, cy, r = size[0] * at[0], size[1] * at[1], side * share / 2
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)
    return cx, cy


def open_head(size):
    """輪郭が途切れた頭の線（右下が開いている）と、その中の右の眉・瞳。線の太さは画素で決まり、絵の大きさに比例しない"""
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    w, h = size
    d.arc([w * 0.25, h * 0.2, w * 0.75, h * 0.55], 80, 400, fill=(0, 0, 0), width=6)
    d.line([(w * 0.5, h * 0.55), (w * 0.5, h * 0.95)], fill=(0, 0, 0), width=6)
    d.line([(w * 0.56, h * 0.33), (w * 0.56 + 34, h * 0.33 - 6)], fill=(0, 0, 0), width=7)   # 眉
    return im, d


class BigDotTest(unittest.TestCase):
    def test_big_round_dots_are_dust(self):
        for size in SIZES:
            with self.subTest(size=size):
                im = swordswoman(size)
                first = pt.dust(im)["boxes"]   # 剣士の絵が元から持つ 64 画素以下の欠片
                clean = np.asarray(im)
                d = ImageDraw.Draw(im)
                at = [dot(d, size, p) for p in ((0.06, 0.05), (0.94, 0.3), (0.05, 0.93))]
                got = pt.dust(im)
                self.assertEqual(got["count"], len(first) + 3, got)
                self.assertLessEqual(set(first), set(got["boxes"]))
                m = np.asarray(pt.dust_mask(im)) > 0
                for x0, y0, x1, y1 in first:
                    m[y0:y1, x0:x1] = False
                for x, y in at:
                    self.assertTrue(m[int(y), int(x)])
                self.assertEqual(int((m & (np.asarray(im) == clean).all(axis=2)).sum()), 0)   # 点のほかは囲まない

    def test_short_strokes_are_not_dust(self):
        """線の塊は 64 画素を超えたら、主役の外にあってもゴミにしない（眉とマフラーの短い線を消した前の直しの再発を止める）"""
        for size in SIZES:
            with self.subTest(size=size):
                im, d = open_head(size)
                w, h = size
                d.line([(w * 0.85, h * 0.7), (w * 0.85 + 24, h * 0.7 + 20)], fill=(0, 0, 0), width=6)   # 頭の外の短い線
                d.line([(w * 0.1, h * 0.7), (w * 0.1, h * 0.7 + 22)], fill=(0, 0, 0), width=8)
                self.assertEqual(pt.dust(im)["count"], 0, pt.dust(im))

    def test_round_pupil_in_open_outline_is_not_dust(self):
        for size in SIZES:
            with self.subTest(size=size):
                im, d = open_head(size)
                dot(d, size, (0.42, 0.4), share=5 / 256)
                self.assertEqual(pt.dust(im)["count"], 0, pt.dust(im))

    def test_mark_near_the_subject_in_base_is_kept(self):
        """ラフにあった主役の近くの丸い印（汗など）は、大きな絵でも清書で消さない。隅の点は消す"""
        for size in SIZES:
            with self.subTest(size=size):
                im, d = open_head(size)
                dot(d, size, (0.8, 0.375), share=4 / 256)    # 頭の右のすぐ外
                corner = dot(d, size, (0.06, 0.05))
                self.assertEqual(pt.dust(im)["count"], 2, pt.dust(im))
                m = np.asarray(pt.dust_mask(im, base=im)) > 0
                self.assertTrue(m[int(corner[1]), int(corner[0])])
                self.assertFalse(m[int(size[1] * 0.375), int(size[0] * 0.8)])

    def test_round_leftover_at_the_edge_of_a_mask(self):
        """消して描き直した囲みの縁の外に残った、丸い欠片を拾う"""
        for size in SIZES:
            with self.subTest(size=size):
                before = swordswoman(size)
                d = ImageDraw.Draw(before)
                w, h = size
                y, r = int(h * 0.05), round(w * 5 / 256 / 2)
                x = int(w * 0.1)
                d.ellipse([x - r, y - r, x + r, y + r], fill=(0, 0, 0))
                d.rectangle([x + r - 1, y - 2, x + 6 * r, y + 2], fill=(0, 0, 0))   # 囲みへ続く柄
                mask = Image.new("L", size, 0)
                box = [x + r + 1, y - 3 * r, x + 7 * r, y + 3 * r]
                ImageDraw.Draw(mask).rectangle(box, fill=255)
                after = before.copy()
                ImageDraw.Draw(after).rectangle(box, fill=(255, 255, 255))
                left = pt.edge_leftovers(before, after, mask)
                self.assertIsNotNone(left)
                self.assertEqual(left.getpixel((x, y)), 255)


if __name__ == "__main__":
    unittest.main()
