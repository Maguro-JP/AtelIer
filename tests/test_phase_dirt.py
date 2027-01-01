"""汚れの物差し（atelier/ai/phase_dirt.py）と、前より汚い絵を次へ渡さない門（atelier/ai/phases.py の admit）。

本物の工程の絵で見つけた崩れの形を、合成の絵で作り直して確かめる（本物の絵は大きいのでリポジトリに入れない。
本物の絵での数字は docs/knowledge/phase-dirt.md）:
- 線の強弱が、薄い線の外の輪郭を四角く広げて一色で塗り、縁が階段の輪のような跡になった
- 線をそろえる処理が、線の縁の中間の明るさまで黒にして、線が太り、縁が階段になった
- 描き重ねが、斑点や粒をまいた絵を返しても、そのまま次の工程へ渡った"""
import os
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phase_dirt as pd  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402

SIZE = (256, 384)


def line_figure(size=SIZE, ink=0, extra=False):
    """白い紙に、縁のなめらかな線で描いた人の形（頭・体・手の指・内側の線）。4 倍で描いて縮めるので、縁に中間の明るさがある。
    ink は線の明るさ（0 が黒、110 なら模型が薄く描いた線）。extra は正しい描き足し（長い線を 1 本）"""
    from PIL import Image, ImageDraw
    k = 4
    w, h = size[0] * k, size[1] * k
    im = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(im)
    t = 2 * k
    d.ellipse([w * 0.36, h * 0.08, w * 0.64, h * 0.30], outline=ink, width=t)                     # 頭
    d.line([(w * 0.40, h * 0.30), (w * 0.30, h * 0.90), (w * 0.70, h * 0.90), (w * 0.60, h * 0.30)], fill=ink, width=t, joint="curve")   # 体
    for j in range(4):                                                                              # 手の指（外の輪郭から出る細い形）
        x = w * (0.72 + 0.04 * j)
        d.line([(x, h * 0.42), (x + w * 0.01, h * 0.30), (x + w * 0.025, h * 0.42)], fill=ink, width=t, joint="curve")
    d.line([(w * 0.72, h * 0.42), (w * 0.86, h * 0.42)], fill=ink, width=t)
    d.line([(w * 0.60, h * 0.45), (w * 0.72, h * 0.42)], fill=ink, width=t)
    d.line([(w * 0.60, h * 0.50), (w * 0.86, h * 0.44)], fill=ink, width=t)
    d.arc([w * 0.42, h * 0.14, w * 0.48, h * 0.20], 180, 360, fill=ink, width=t)                    # 目（内側の線）
    d.arc([w * 0.52, h * 0.14, w * 0.58, h * 0.20], 180, 360, fill=ink, width=t)
    d.line([(w * 0.40, h * 0.60), (w * 0.60, h * 0.60)], fill=ink, width=t)                         # 服の線
    if extra:
        d.line([(w * 0.10, h * 0.95), (w * 0.90, h * 0.95)], fill=ink, width=t)                     # 床の線
    return im.resize(size, Image.LANCZOS).convert("RGB")


def color_figure(size=SIZE, shadow=False, catch=False):
    """色を塗った人の形（背景・服・肌・髪の面と、縁のなめらかな境目）。shadow は正しい描き足し（服の片側のなめらかな影）、
    catch は目の光の小さな点 2 つ"""
    from PIL import Image, ImageDraw, ImageFilter
    k = 4
    w, h = size[0] * k, size[1] * k
    im = Image.new("RGB", (w, h), (200, 170, 140))
    d = ImageDraw.Draw(im)
    d.polygon([(w * 0.40, h * 0.30), (w * 0.30, h * 0.90), (w * 0.70, h * 0.90), (w * 0.60, h * 0.30)], fill=(40, 50, 90))
    d.ellipse([w * 0.36, h * 0.08, w * 0.64, h * 0.30], fill=(235, 200, 180))
    d.pieslice([w * 0.36, h * 0.08, w * 0.64, h * 0.30], 180, 360, fill=(50, 35, 30))
    d.ellipse([w * 0.43, h * 0.20, w * 0.47, h * 0.24], fill=(60, 30, 20))
    d.ellipse([w * 0.53, h * 0.20, w * 0.57, h * 0.24], fill=(60, 30, 20))
    if shadow:
        soft = Image.new("L", (w, h), 0)
        ImageDraw.Draw(soft).polygon([(w * 0.50, h * 0.32), (w * 0.50, h * 0.88), (w * 0.69, h * 0.88), (w * 0.60, h * 0.32)], fill=110)
        soft = soft.filter(ImageFilter.GaussianBlur(3 * k))
        im = Image.composite(Image.new("RGB", (w, h), (15, 20, 40)), im, soft)
        d = ImageDraw.Draw(im)
    if catch:
        r = k * 0.9
        for cx in (w * 0.445, w * 0.545):
            d.ellipse([cx - r, h * 0.21 - r, cx + r, h * 0.21 + r], fill=(250, 250, 250))
    return im.resize(size, Image.LANCZOS)


def with_specks(image, count=60, seed=1, dark=70):
    """斑点（3 画素の暗い点）をまいた絵"""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(seed)
    a = np.asarray(image.convert("RGB")).astype(np.int16).copy()
    for _ in range(count):
        x, y = int(rng.integers(6, a.shape[1] - 8)), int(rng.integers(6, a.shape[0] - 8))
        a[y:y + 3, x:x + 3] = np.clip(a[y:y + 3, x:x + 3] - dark, 0, 255)
    return Image.fromarray(a.astype("uint8"))


def with_grain(image, sigma=7.0, seed=2):
    """粒（色むら）を乗せた絵"""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(seed)
    a = np.asarray(image.convert("RGB")).astype(np.float32)
    return Image.fromarray(np.clip(a + rng.normal(0, sigma, a.shape), 0, 255).astype("uint8"))


def worse(before, after, skip=()):
    return pd.worse(pd.dirt(before), pd.dirt(after), skip)


class DirtMeasureTest(unittest.TestCase):
    """物差し: 同じ絵なら増えない、汚れが増えたら増える、正しい描き足しでは増えない"""

    def test_same_picture_is_not_dirtier(self):
        for im in (line_figure(), color_figure()):
            self.assertEqual(worse(im, im), [])
            self.assertEqual(pd.dirt(im), pd.dirt(im.copy()))

    def test_line_and_color_are_told_apart(self):
        self.assertTrue(pd.dirt(line_figure())["line"])
        self.assertFalse(pd.dirt(color_figure())["line"])
        self.assertFalse(pd.comparable(pd.dirt(line_figure()), pd.dirt(color_figure())))

    def test_right_additions_are_not_dirt(self):
        self.assertEqual(worse(line_figure(), line_figure(extra=True)), [], "線を 1 本引いた")
        self.assertEqual(worse(color_figure(), color_figure(shadow=True)), [], "なめらかな影を置いた")
        self.assertEqual(worse(color_figure(), color_figure(catch=True)), [], "目の光の点を置いた")

    def test_specks_are_dirt_on_lines_and_on_color(self):
        for im in (line_figure(), color_figure()):
            why = worse(im, with_specks(im))
            self.assertTrue(any("斑点" in x for x in why), why)

    def test_grain_is_dirt(self):
        why = worse(color_figure(), with_grain(color_figure()))
        self.assertTrue(any("色むら" in x or "斑点" in x for x in why), why)

    def test_broken_line_is_dirt(self):
        """線の途切れ（破線）: 1 本の線を短い欠片に切ると、孤立した欠片が増える"""
        import numpy as np
        from PIL import Image
        im = line_figure(extra=True)
        a = np.asarray(im).copy()
        y = int(SIZE[1] * 0.95)
        for x in range(30, 226, 14):
            a[y - 4:y + 5, x:x + 6] = 255   # 床の線を 14 画素ごとに 6 画素切る
        why = worse(im, Image.fromarray(a))
        self.assertTrue(any("斑点" in x for x in why), why)

    def test_jagged_fat_ring_is_dirt(self):
        """外の輪郭を四角く広げて一色で塗った輪（直す前の線の強弱の形）は、縁のギザギザか線の太りとして出る"""
        import numpy as np
        from PIL import Image
        from scipy import ndimage
        im = line_figure(ink=110)
        a = np.asarray(im).copy()
        core = a[..., 0] < 170
        ring = ndimage.binary_dilation(core, structure=np.ones((5, 5), bool)) & ~core
        a[ring] = 90
        why = worse(im, Image.fromarray(a))
        self.assertTrue(any("ギザギザ" in x or "太り" in x for x in why), why)

    def test_double_contour_is_dirt(self):
        """二重の輪郭: 同じ線を 4 画素ずらして重ねる"""
        from PIL import ImageChops
        im = line_figure()
        why = worse(im, ImageChops.darker(im, ImageChops.offset(im, 4, 0)))
        self.assertTrue(any("二重" in x for x in why), why)

    def test_a_moved_line_is_not_a_spot(self):
        """描き直した指の線は、前の線の隣に切れ端の塊を作る。それを斑点と数えて、直った手と顔を全部捨てていた（B-508）"""
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools

        def fingers(shift, dots=0):
            img = Image.new("RGB", (256, 256), (236, 205, 190))
            d = ImageDraw.Draw(img)
            for k in range(14):
                x = 20 + 16 * k
                d.line([(x + shift * ((y // 20) % 2), y) for y in range(20, 200, 4)], fill=(60, 40, 40), width=2)
            for k in range(dots):   # 点どうしは 4 画素しか離れていない（つながった 1 つの印と数えると見逃す）
                d.rectangle((20 + 6 * k, 224, 21 + 6 * k, 225), fill=(10, 10, 10))
            return img
        before, moved, dotted = fingers(0), fingers(4), fingers(4, dots=14)
        self.assertGreater(phase_tools.new_specks(before, moved), 8)   # 前の物差しでは捨てていた絵
        self.assertEqual(pd.spots_added(before, moved), 0)
        self.assertEqual(pd.spots_added(before, dotted), 14)
        cleaned = pd.without_new_spots(before, dotted)
        self.assertEqual(pd.spots_added(before, cleaned), 0)
        self.assertEqual(cleaned.crop((0, 0, 256, 210)).tobytes(), moved.crop((0, 0, 256, 210)).tobytes())   # 線は 1 画素も戻さない

    def test_a_line_that_got_crisper_is_not_spots_but_added_dots_are(self):
        """窓枠の線がくっきりして、所々だけ暗さの境目（80）を越えても斑点ではない。同じ絵に足した点は斑点（B-885）"""
        from PIL import Image, ImageDraw

        def frame(dark, dots=0):
            img = Image.new("RGB", (256, 256), (170, 150, 140))
            d = ImageDraw.Draw(img)
            for x in range(20, 240, 40):
                for y in range(10, 200, 10):
                    c = dark if y % 20 == 0 else 92
                    d.rectangle((x, y, x + 2, y + 9), fill=(c, c, c))
            for k in range(dots):
                d.rectangle((20 + 16 * k, 224, 22 + 16 * k, 226), fill=(30, 25, 25))
            return img
        before, crisp, dotted = frame(92), frame(70), frame(70, dots=12)
        self.assertGreater(pd.spots_added(before, crisp), 8)   # 暗さだけで切ると、汚れの無い絵を捨てる
        self.assertEqual(pd.loose_spots_added(before, crisp), 0)
        self.assertEqual(pd.loose_spots_added(before, dotted), 12)

    def test_a_mark_that_only_got_darker_is_not_an_added_spot_but_a_dot_on_a_flat_place_is(self):
        """前の絵の薄い点（瞳の点、まつ毛の先）が濃くなっただけでは、足された斑点ではない。平らな所に足した点は斑点（B-888）"""
        from PIL import Image, ImageDraw

        def picture(mark, dots=0):
            img = Image.new("RGB", (256, 256), (200, 190, 180))
            d = ImageDraw.Draw(img)
            for k in range(10):
                d.rectangle((20 + 22 * k, 40, 22 + 22 * k, 42), fill=(mark, mark, mark))
            for k in range(dots):
                d.rectangle((20 + 16 * k, 200, 22 + 16 * k, 202), fill=(30, 25, 25))
            return img
        before, darker, dotted = picture(120), picture(40), picture(40, dots=12)
        self.assertEqual(pd.loose_spots(darker)[1] - pd.loose_spots(before)[1], 10)   # 数の差で比べると、汚れの無い絵を捨てる
        self.assertEqual(pd.loose_spots_added(before, darker), 0)
        self.assertEqual(pd.loose_spots_added(before, dotted), 12)

    def test_lines_that_got_crisper_are_not_added_thin_lines_but_a_new_line_on_a_flat_place_is(self):
        """前の絵の線が細くくっきりしただけでは、足された 1 画素の線ではない。線の無かった所に出た 1 画素の線は数える（B-888）"""
        from PIL import Image, ImageDraw, ImageFilter

        def picture(crisp, extra=False):
            img = Image.new("RGB", (256, 256), (200, 190, 180))
            d = ImageDraw.Draw(img)
            for y in range(30, 150, 24):
                d.line((20, y, 236, y + 8), fill=(30, 30, 30) if crisp else (110, 110, 110), width=1 if crisp else 3)
            if not crisp:
                img = img.filter(ImageFilter.GaussianBlur(1.0))
            if extra:
                ImageDraw.Draw(img).line((28, 200, 228, 200), fill=(30, 30, 30), width=1)
            return img
        before, crisp, lined = picture(False), picture(True), picture(True, extra=True)
        self.assertGreater(pd.dirt(crisp)["thin"] - pd.dirt(before)["thin"], 500)   # 絵の全体で数えると、門の上限を超える
        self.assertEqual(pd.thin_added(before, crisp), 0)
        self.assertGreaterEqual(pd.thin_added(before, lined), 190)

    def test_a_faint_line_on_a_dark_floor_is_not_a_new_speck_but_an_ink_dot_is(self):
        """暗い床（明るさ 84）に描き足した薄い床板の線（71〜79）は、暗さの境目（80）をまたいだだけで、黒い斑点ではない。
        本物の回の細部の工程で 51 個の斑点に数えられ（下がりは 1〜13）、検品を通らず、描き足した線を消す直しまで走った（B-890）。
        同じ床に落ちた墨の点（明るさ 30）は、今まで通り数えて消す"""
        from PIL import Image, ImageDraw
        floor = Image.new("RGB", (320, 240), (84, 84, 84))
        lined = floor.copy()
        pen = ImageDraw.Draw(lined)
        for k, x in enumerate(range(12, 300, 26)):   # 境目を途切れ途切れにまたぐ、薄い線の切れ端
            pen.line((x, 120, x + 12, 120), fill=(71 + k % 9,) * 3)
        self.assertEqual(0, pt.new_specks(floor, lined))
        self.assertEqual(lined.tobytes(), pt.restore_new_marks(floor, lined).tobytes(), "描き足した薄い線を消した")
        self.assertEqual(lined.tobytes(), pt.revert_new_specks(floor, lined)[0].tobytes(), "描き足した薄い線を消した")
        dotted = lined.copy()
        ImageDraw.Draw(dotted).ellipse((60, 60, 63, 63), fill=(30, 30, 30))
        self.assertEqual(1, pt.new_specks(floor, dotted))
        self.assertEqual((84, 84, 84), pt.restore_new_marks(floor, dotted).getpixel((61, 61)), "墨の点を消さなかった")
        self.assertEqual((71, 71, 71), pt.restore_new_marks(floor, dotted).getpixel((14, 120)), "墨の点と一緒に、薄い線まで消した")

    def test_small_pictures_are_not_compared(self):
        """短い辺が SIDE_LEAST 未満の絵は比べない（線 1 本が数画素の絵では物差しが絵の中身で揺れる）"""
        small = line_figure((64, 96))
        out, why, _n = pd.admit(small, with_specks(small, 30))
        self.assertEqual(why, [])
        self.assertIsNot(out, small)


class AdmitTest(unittest.TestCase):
    """門: 汚れが増えた出力は前の絵を返し、正しい描き足しは通す"""

    def test_dirtier_output_returns_the_picture_before(self):
        before = color_figure()
        out, why, _n = pd.admit(before, with_specks(before))
        self.assertIs(out, before)
        self.assertTrue(why)

    def test_unreadable_repair_does_not_replace_the_original(self):
        before = color_figure()
        after = with_specks(before)
        measurement = pd.dirt(before)
        with mock.patch.object(pd, "dirt", side_effect=[measurement, ValueError("cannot inspect candidate")]):
            out, why, numbers = pd.admit(before, after)

        self.assertIs(out, before)
        self.assertIn("検品できませんでした", why[0])
        self.assertTrue(numbers["unreadable"])

    def test_measurement_timeout_can_pause_pro_processing(self):
        before = color_figure()
        after = with_specks(before)
        with mock.patch.object(pd, "dirt", side_effect=TimeoutError("inspection timed out")):
            with self.assertRaises(TimeoutError):
                pd.admit(before, after)

    def test_equal_brightness_color_grain_is_rejected(self):
        import numpy as np
        from PIL import Image
        before = color_figure()
        colors = np.asarray(before).copy()
        patch = colors[30:310, 10:55]
        grain = np.random.default_rng(8).choice([-1, 1], size=patch.shape[:2])
        patch[:] = patch + grain[..., None] * np.array([18, -9, -1])

        out, why, _n = pd.admit(before, Image.fromarray(colors))

        self.assertIs(out, before)
        self.assertTrue(any("色むら" in reason for reason in why), why)

    def test_equal_brightness_color_boundary_passes(self):
        import numpy as np
        from PIL import Image
        before = color_figure()
        colors = np.asarray(before).copy()
        colors[:, :40] = (236, 152, 138)
        after = Image.fromarray(colors)

        out, why, _n = pd.admit(before, after)

        self.assertIs(out, after, why)

    def test_right_addition_passes(self):
        before, after = color_figure(), color_figure(shadow=True)
        out, why, _n = pd.admit(before, after)
        self.assertIs(out, after)
        self.assertEqual(why, [])

    def test_first_color_on_lines_is_compared_with_the_reference(self):
        """線の絵に初めて色を塗った絵は、線の絵とは比べない。比べる相手（同じ構図の色の絵）を渡したときだけ比べる"""
        line, color = line_figure(), color_figure()
        dirty = with_specks(color)
        self.assertIs(pd.admit(line, dirty)[0], dirty)                 # 種類が違うので比べない
        self.assertIs(pd.admit(line, dirty, ref=color)[0], line)      # 色の絵と比べて、汚ければ前の絵
        self.assertIs(pd.admit(line, color, ref=color)[0], color)


class LineToolsStayCleanTest(unittest.TestCase):
    """汚していた後処理そのものの直し。直す前はどれも落ちた"""

    def test_weight_lines_does_not_leave_a_jagged_ring(self):
        """線の強弱を薄い線に掛けても、縁のギザギザ・二重の輪郭・斑点が増えない（直す前は、四角く広げて一色で塗った輪になり、
        縁のギザギザが増えた）"""
        im = line_figure(ink=110)
        out, hit = pt.weight_lines(im)
        self.assertGreater(hit, 0)
        self.assertEqual(worse(im, out, skip=("width",)), [])

    def test_weight_lines_makes_the_weight_check_pass(self):
        """線の強弱を付けた線は、線の強弱の検品（lines の weight）を通り、輪郭が途切れたと読まれない。前は検品が 20 パーセント点だけで
        線を数え、外の輪郭を太く濃くするほど点が芯と縁の間で切れて weight が下がり（0.14〜0.30）、直しが毎回捨てられ、
        線の強弱の崩れは清書で直せないまま仕上げへ持ち越された"""
        for size in ((256, 384), (832, 1216)):
            for ink in (0, 110):
                im = line_figure(size=size, ink=ink)
                self.assertLess(pt.outline_weight(im), pt.LINE_WEIGHT_LEAST, (size, ink))   # 細い線は強弱が無いと読む
                out, hit = pt.weight_lines(im)
                self.assertGreater(hit, 0)
                before, after = pt.lines(im), pt.lines(out)
                self.assertGreaterEqual(after["weight"], pt.LINE_WEIGHT_LEAST, (size, ink, after))
                self.assertLessEqual(after["gap"], max(before["gap"], pt.LINE_GAP_MOST), (size, ink, before, after))

    def test_painted_outline_with_uneven_ink_is_not_a_gap(self):
        """塗った絵で、太い線が形の 2 割を超えても、少し薄い同じ輪郭の線を途切れと読まない。前は 20 パーセント点が一番濃い線の中で切れ
        （点 6.2）、右の輪郭の線（明るさ 20 前後）を線でないと数え、最終検品が「線が途中でずれている 0.378」を出した"""
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (64, 96), (255, 255, 255))
        d = ImageDraw.Draw(im)
        d.rectangle((20, 14, 42, 90), fill=(150, 150, 170))       # 塗り
        d.rectangle((22, 14, 30, 90), fill=(70, 70, 90))          # 暗い塗り（線ではない）
        d.rectangle((20, 14, 23, 90), fill=(4, 4, 4))             # 左の太い線（一番濃い）
        d.rectangle((20, 14, 42, 16), fill=(4, 4, 4))             # 上の線
        d.rectangle((20, 88, 42, 90), fill=(4, 4, 4))             # 下の線
        d.rectangle((40, 14, 42, 90), fill=(20, 20, 20))          # 右の線（同じ墨で少し薄い）
        m = pt.lines(im)
        self.assertLessEqual(m["max_gap"], pt.LINE_MAX_GAP_MOST, m)
        self.assertLessEqual(m["gap"], pt.LINE_GAP_MOST, m)

    def test_weight_lines_keeps_soft_edges(self):
        """太らせた所の縁に中間の明るさが残る（1 色のベタで塗らない）"""
        import numpy as np
        im = line_figure(ink=110)
        out, _hit = pt.weight_lines(im)
        a, b = np.asarray(im.convert("L")).astype(int), np.asarray(out.convert("L")).astype(int)
        changed = b < a - 8
        self.assertTrue(changed.any())
        values = np.unique(b[changed])
        self.assertGreater(len(values), 12, "太らせた所が 1 色のベタ")

    def test_ink_levels_does_not_fatten_lines(self):
        """薄い線を黒まで引き上げても、線が太らず、縁が階段にならない（直す前は縁の中間の明るさまで黒にした）"""
        im = line_figure(ink=150)
        out = pt.ink_levels(im)
        self.assertEqual(worse(im, out), [])
        import numpy as np
        self.assertLess(int(np.asarray(out.convert("L")).min()), 40, "線の芯は黒まで上がる")

    def test_ink_levels_does_not_blacken_faint_specks(self):
        """孤立した薄い欠片は黒い斑点にしない（直す前は、薄くて目立たなかった欠片が黒くなった）"""
        import numpy as np
        from PIL import Image
        im = line_figure(ink=0)
        a = np.asarray(im).copy()
        rng = np.random.default_rng(4)
        spots = [(int(rng.integers(10, 60)), int(rng.integers(10, 370))) for _ in range(25)]
        for x, y in spots:
            a[y:y + 2, x:x + 3] = 190   # 紙の上の薄い点（紙との差 65。線の黒との差は 190）
        dotted = Image.fromarray(a)
        out = np.asarray(pt.ink_levels(dotted).convert("L"))
        darkest = min(int(out[y:y + 2, x:x + 3].min()) for x, y in spots)
        self.assertGreaterEqual(darkest, 150, "薄い点が黒い斑点になった")


class _Clean:
    """崩れを出さない偽の検品（門だけを確かめる）"""

    @staticmethod
    def request(image, prompt):
        return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

    @staticmethod
    def body(image, prompt, tags=None):
        return {"readable": True, "bad": [], "avoid": []}

    @staticmethod
    def points(image):
        return {"readable": True, "points": {}}

    @staticmethod
    def pose(image):
        return {"readable": True, "bad": [], "map": image}

    @staticmethod
    def hands(image, prompt):
        return {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []}


class _Painter:
    """偽の描き手。白紙からは色の絵を描き、描き重ね（refine）と囲みの描き直し（redraw）は spoil で絵を変える"""
    model = "fake"
    abilities = (True, True)
    steps = 20

    def __init__(self, spoil):
        self.spoil = spoil
        self.calls = 0

    def ready(self):
        return True

    def paint(self, prompt, seed, on_step=None, **kw):
        return color_figure(kw.get("size") or SIZE)

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.calls += 1
        return self.spoil(image, self.calls)

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.calls += 1
        return self.spoil(image, self.calls)


def _draw(painter):
    said = []
    with TemporaryDirectory() as d:
        got = phases.draw(painter, "landscape, mountain", 5, SIZE, Path(d) / "k", say=said.append, checks=_Clean, only_draw=True)
        saved = sorted(p.name for p in (Path(d) / "k").glob("*.png"))
    return got, said, saved


class GateInPhasesTest(unittest.TestCase):
    """工程の流れの中で、汚れを増やす描き手の出力が次の工程へ渡らない。正しい描き足しは渡る"""

    def test_dirty_painter_output_never_reaches_the_next_phase(self):
        painter = _Painter(lambda im, n: with_specks(im, 80, seed=n, dark=120))
        got, said, _saved = _draw(painter)
        self.assertGreater(painter.calls, 0)
        notes = [m for m in said if "前の絵より汚れが増えるので" in m]
        self.assertTrue(notes, said)
        self.assertTrue(got["gate"])
        # 最後の絵は、描き手が白紙から描いた色の絵（下塗りの描き重ねの土台）より汚くない
        self.assertEqual(worse(color_figure(), got["image"]), [], pd.dirt(got["image"]))
        self.assertLessEqual(pd.dirt(got["image"])["specks"], pd.dirt(color_figure())["specks"] + 10)

    def test_painter_that_does_not_spoil_is_taken(self):
        """絵を汚さない描き重ね（少しだけ締める）は採る。門が正しい出力まで止めない"""
        from PIL import ImageEnhance
        painter = _Painter(lambda im, n: ImageEnhance.Contrast(im).enhance(1.03))
        got, said, _saved = _draw(painter)
        self.assertEqual([m for m in said if "前の絵より汚れが増えるので" in m], [])
        self.assertEqual(got["gate"], [])
        self.assertFalse(pd.dirt(got["image"])["line"], "色の絵まで進む")

    def test_dirty_mend_is_not_taken(self):
        """直し（囲みの描き直し）が斑点をまいた絵を返しても採らない。線の絵の直しでも、1 枚ずつ測る物差しで見分ける。
        描くのは止まらず、最後の工程まで進む"""
        seen = {"hands": 0}

        class Checks(_Clean):
            @staticmethod
            def hands(image, prompt):
                seen["hands"] += 1
                if seen["hands"] <= 40:
                    return {"readable": True, "bad": ["手 1: 指が 6 本"], "feet": [], "faces": [],
                            "hands": [{"box": [150, 100, 240, 190], "bad": ["指が 6 本"], "seen": True}]}
                return {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []}

        class P(_Painter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                return image.copy()

        painter = P(lambda im, n: with_specks(im, 400, seed=n, dark=120))
        said = []
        with TemporaryDirectory() as d:
            got = phases.draw(painter, "1girl, red scarf", 5, SIZE, Path(d) / "k", say=said.append, checks=Checks)
        self.assertGreater(painter.calls, 0)
        self.assertTrue([g for g in got["gate"] if "直し" in g["where"]], got["gate"])
        self.assertTrue([m for m in said if "直し: 前の絵より汚れが増えるので" in m])
        self.assertLessEqual(pd.dirt(got["image"])["specks"], 10)
        self.assertIsNone(got.get("asked"))

    def test_every_exit_goes_through_the_gate(self):
        """絵を次へ渡す所（st["image"] への代入）は、門（admit）を通した絵か、直す前の絵へ戻す所か、
        門の外と理由を書いた所だけ。通していない出口が増えたら落ちる"""
        src = (ROOT / "atelier" / "ai" / "phases.py").read_text(encoding="utf-8")
        loose = []
        for no, line in enumerate(src.splitlines(), 1):
            if re.search(r'st\["image"\]\s*=[^=]', line):
                if "admit(" in line or "memo[(" in line or "門" in line:
                    continue
                loose.append(f"{no}: {line.strip()}")
        self.assertEqual(loose, [])

    def test_post_processes_are_wrapped_by_the_gate(self):
        """絵を変える後処理（線の強弱、線をそろえる、ゴミ消し、線を戻す・乗せる、影、粒を平らにする）の呼び出しは、
        描く工程の中では門に渡す形で書く"""
        src = (ROOT / "atelier" / "ai" / "phases.py").read_text(encoding="utf-8")
        body = src[src.index("    def draft_from(img, v):"):src.index("    def draws(i):")]
        for call in ("pt.ink_levels(", "pt.over_lines(", "pt.restore_lost_lines(", "pt.erase_fill("):
            for line in body.splitlines():
                if call in line and not line.strip().startswith("#"):
                    self.assertTrue("admit(" in line or "門の外" in line, line.strip())
        for call, name in (("pt.weight_lines(", "清書（線の強弱）"), ("pt.shade_second(", "影"), ("pt.flatten_base(", "下塗り（粒を平らにする）")):
            self.assertIn(call, body)
            self.assertIn(f'"{name}")', body)


if __name__ == "__main__":
    unittest.main()
