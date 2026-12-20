"""Pro モードの色の工程が、前の工程の綺麗な所を壊さない試験。

下塗りでは、線画の線を塗りの上に残す（前は土台から描き重ねた色の絵の線をそのまま使い、線画の線のうち
暗いまま残ったのは 42% だった）。ディテールの描き重ねでは、線と顔を元の絵のままにする
（描き重ねは絵全体を描き直すので、線をぼかし顔を描き替えて絵を汚した）。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402


class BaseCoatLinesTest(unittest.TestCase):
    def test_line_pixels_survive_the_base_coat(self):
        """色の絵が埋めた線画の線を、塗りの上に戻す。線画の線は崩れない"""
        from atelier.ai import phase_tools as pt
        line = Image.new("RGB", (200, 200), "white")
        ImageDraw.Draw(line).ellipse((30, 30, 170, 170), outline="black", width=3)
        color = Image.new("RGB", (200, 200), (230, 190, 170))
        ImageDraw.Draw(color).ellipse((36, 34, 176, 174), outline=(40, 30, 30), width=3)   # 色の絵の線はずれている
        out = pt.restore_lost_lines(color, line)
        lm = np.asarray(line.convert("L")) < 100
        kept = float((np.asarray(out.convert("L"))[lm] < 100).mean())
        self.assertGreaterEqual(kept, 0.95, f"線画の線のうち暗いまま残ったのは {kept:.0%}")
        self.assertEqual(pt.line_loss(line, out), 0.0)

    def test_lines_already_kept_are_not_touched(self):
        """線が残っている色の絵は 1 画素も変えない（乗せ直すと線が太って顔と輪郭を潰した）"""
        from atelier.ai import phase_tools as pt
        line = Image.new("RGB", (200, 200), "white")
        ImageDraw.Draw(line).ellipse((30, 30, 170, 170), outline="black", width=3)
        color = Image.new("RGB", (200, 200), (230, 190, 170))
        ImageDraw.Draw(color).ellipse((30, 30, 170, 170), outline=(40, 30, 30), width=3)
        self.assertIs(pt.restore_lost_lines(color, line), color)


class DetailKeepsCleanTest(unittest.TestCase):
    def test_detail_does_not_touch_lines_or_face(self):
        """描き重ねがぼかしと粒を足しても、線と顔の枠の中は 1 画素も変わらない。ほかには質感が入る"""
        from atelier.ai import phase_tools as pt
        img = Image.new("RGB", (200, 200), (230, 200, 180))
        d = ImageDraw.Draw(img)
        d.ellipse((40, 40, 160, 160), outline="black", width=3)
        d.ellipse((80, 80, 92, 92), fill=(60, 40, 30))
        rng = np.random.default_rng(1)
        noisy = np.asarray(img.filter(ImageFilter.GaussianBlur(1.5)), np.float32) + rng.normal(0, 10, (200, 200, 3))
        out = pt.keep_clean(img, Image.fromarray(np.clip(noisy, 0, 255).astype("uint8")), (70, 70, 130, 130))
        a, b = np.asarray(img, np.int16), np.asarray(out, np.int16)
        line = np.asarray(img.convert("L")) < 80
        self.assertEqual(int(np.abs(a - b)[line].max()), 0)
        self.assertEqual(int(np.abs(a - b)[70:130, 70:130].max()), 0)
        self.assertGreater(int(np.abs(a - b)[5:30, 5:30].max()), 0)


class NewMarksTest(unittest.TestCase):
    def test_restores_few_new_marks_without_erasing_existing_ink_or_tint(self):
        from atelier.ai import phase_tools as pt
        before = Image.new("RGB", (96, 96), (200, 180, 155))
        ImageDraw.Draw(before).line((20, 10, 20, 80), fill="black", width=2)
        after = before.point(lambda v: min(255, v + 4))
        draw = ImageDraw.Draw(after)
        draw.rectangle((35, 35, 37, 37), fill=(20, 20, 20))
        draw.rectangle((55, 55, 57, 57), fill=(235, 125, 160))

        out = pt.restore_new_marks(before, after)

        self.assertEqual(out.getpixel((36, 36)), before.getpixel((36, 36)))
        self.assertEqual(out.getpixel((56, 56)), before.getpixel((56, 56)))
        self.assertEqual(out.getpixel((20, 40)), after.getpixel((20, 40)))
        self.assertEqual(out.getpixel((75, 75)), after.getpixel((75, 75)))

    def test_blotch_repair_keeps_a_colored_eye(self):
        from atelier.ai import phase_tools as pt

        img = Image.new("RGB", (80, 80), "white")
        draw = ImageDraw.Draw(img)
        draw.rectangle((10, 10, 70, 70), fill=(210, 177, 155))
        draw.rectangle((25, 20, 32, 27), fill=(40, 105, 170))
        draw.rectangle((45, 55, 52, 62), fill=(40, 105, 170))
        self.assertEqual(pt.blotch_mask(img)[1], 2)
        mask, count = pt.blotch_mask(img, protect_boxes=[(24, 19, 34, 29)])
        self.assertEqual(count, 1)

        repaired = pt.area_fill(img, mask)
        self.assertEqual(repaired.getpixel((28, 23)), img.getpixel((28, 23)))
        self.assertEqual(repaired.getpixel((48, 58)), img.getpixel((48, 70)))

    def test_blotch_in_dark_fur_is_filled_with_the_fur_not_a_light_area(self):
        """B-424: 暗い毛（明るさ 80 未満の広い面）の中の斑点は、その毛の色で埋める。前は暗い画素をすべて種から外したので、
        近くの明るい面の色で埋め、下塗りに明るい塊を置いた。細い黒い線は前のまま種にしない"""
        from atelier.ai import phase_tools as pt

        img = Image.new("RGB", (80, 80), "white")
        draw = ImageDraw.Draw(img)
        draw.rectangle((10, 10, 70, 70), fill=(70, 45, 30))       # 暗い毛の体
        draw.rectangle((10, 10, 70, 18), fill=(225, 160, 90))     # 明るい毛（頭の上）
        draw.line((10, 40, 70, 40), fill=(0, 0, 0), width=1)      # 細い線
        draw.rectangle((40, 28, 47, 35), fill=(40, 105, 170))     # 斑点
        mask, count = pt.blotch_mask(img)
        self.assertEqual(count, 1)
        repaired = pt.area_fill(img, mask)
        self.assertEqual(repaired.getpixel((43, 31)), (70, 45, 30))


if __name__ == "__main__":
    unittest.main()
