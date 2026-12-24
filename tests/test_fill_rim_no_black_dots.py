"""塗りの手本の外の縁を埋める処理が、紙の上に黒い点を置かないことを数える試験（B-407）。

0.1.432（#584、B-370）で、塗りの手本（pro_layers.layer_target の「塗り」）と Plus の塗りの段（reach_rim）は、人物の外の縁で
固有色の絵が紙の色にまとめた画素を、いちばん近い面の色で埋めるようにした。外の縁の画素は、外の線か、面と紙の間のぼけで、
暗い面（黒い髪・黒い袖）の外の明るいぼけ（元の絵では明るさ 200 を超える灰）まで暗い面の色で埋め、塗りの段ごとに
紙の上に黒い点が並んだ（Pro も Plus も、仕上げまで残る）。
ここでは剣士の絵（tests/fixtures/swordswoman-front.png の 0.4 倍）で、外の縁を埋める処理が置いた画素のうち、
元の絵より 100 以上暗く、周りの 7×7 の中央値より 100 以上暗く、紙のまま残すより元の絵の色から遠い画素（黒い点）を数える。直す前（0.1.448）は layer_target が 48、reach_rim が 40 で、
直したあとは 0。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

W8 = np.array([0.299, 0.587, 0.114], np.float32)
DARK = 100   # 黒い点とみる暗さ（元の絵と周りより、明るさ 0〜255 でこれ以上暗い）


def picture():
    src = Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png").convert("RGB")
    return src.resize((228, 280), Image.LANCZOS)


def black_dots(made, unfilled, source) -> int:
    """made（埋めたあとの絵）の画素のうち、埋める前の絵 unfilled から変わり、元の絵 source と周りの両方より DARK 以上暗く、
    埋める前の紙の色より元の絵の色から遠い画素（元の絵では紙に近い明るいぼけに置いた黒い点）の数。
    元の絵で面と紙のちょうど間の灰（面の色の方が近い）に面の色を置くのは、面の端として数えない"""
    from scipy import ndimage
    made = np.asarray(made, np.int16)
    unfilled = np.asarray(unfilled, np.int16)
    src_rgb = np.asarray(source, np.int16)
    g = made.astype(np.float32) @ W8
    changed = np.abs(made - unfilled).max(axis=-1) > 0
    worse = np.abs(made - src_rgb).max(axis=-1) > np.abs(unfilled - src_rgb).max(axis=-1)
    med = ndimage.median_filter(g, size=7)
    src = src_rgb.astype(np.float32) @ W8
    return int((changed & worse & (g < med - DARK) & (g < src - DARK)).sum())


class FillRimNoBlackDotsTest(unittest.TestCase):
    def test_layer_target_rim_puts_no_black_dots(self):
        from PIL import ImageFilter
        from atelier.ai import light_steps
        from atelier.paint import pro_layers as pro
        pic = picture()
        paper = Image.new("RGB", pic.size, "white")   # 清書の線が届いていない外の縁（下が紙）
        got = np.asarray(pro.layer_target("塗り", pic, paper, pic))
        # 外の縁を埋める前の塗りの手本（layer_target と同じ手順の、縁を埋める前まで）
        a = np.asarray(pic, np.int16)
        m = np.asarray(pic.filter(ImageFilter.MedianFilter(3)), np.int16)
        calm = np.where((np.abs(m - a).max(axis=2) <= pro.GRAIN_MOST)[..., None], m, a).astype(np.uint8)
        unfilled = pro.without_lines(np.asarray(light_steps.base_split(Image.fromarray(calm), ink=paper)["flat"].convert("RGB")))
        self.assertGreater(int((got != unfilled).any(axis=-1).sum()), 0, "外の縁を埋めていない（試せていない）")
        self.assertEqual(black_dots(got, unfilled, pic), 0, "塗りの手本の外の縁に黒い点を置いた")

    def test_reach_rim_puts_no_black_dots(self):
        from atelier.ai import light_steps
        from atelier.paint import pro_layers as pro
        pic = picture()
        flat = light_steps.base_split(pic)["flat"].convert("RGB")
        got = np.asarray(pro.reach_rim(flat, pic))
        self.assertGreater(int((got != np.asarray(flat)).any(axis=-1).sum()), 0, "外の縁を埋めていない（試せていない）")
        self.assertEqual(black_dots(got, flat, pic), 0, "Plus の塗りの段の外の縁に黒い点を置いた")


if __name__ == "__main__":
    unittest.main()
