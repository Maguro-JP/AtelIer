"""大きな絵のゴミの点（atelier/ai/phase_tools.py の _dust_dots）。帳簿 B-445。

ゴミの面積の上限が 64 画素の決め打ちだったので、利用者の大きさの絵では、小さな絵の直径 3 画素と同じ見え方の点を見落とした。
上限を全部の塊で広げると、道具で引いた眉や服の短い線まで消えたので、丸い点を見つけることと、線を消さないことを一緒に確かめる。"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402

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


def coat(size):
    """閉じた頭の輪郭と、裾の開いた体の線 2 本。その間に、縦に並ぶ丸いボタン 3 つ。ボタンの中心の一覧も返す"""
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    w, h = size
    d.ellipse([w * 0.35, h * 0.1, w * 0.65, h * 0.35], outline=(0, 0, 0), width=6)
    d.line([(w * 0.4, h * 0.36), (w * 0.3, h * 0.9)], fill=(0, 0, 0), width=6)
    d.line([(w * 0.6, h * 0.36), (w * 0.7, h * 0.9)], fill=(0, 0, 0), width=6)
    return im, [dot(d, size, (0.5, y), share=5 / 256) for y in (0.5, 0.62, 0.74)]


def mark(im, at, shape):
    """効果の印（汗・星など）を 1 つ描く。dot は塗った点、ring は輪、cross は十字、joined は長い線とつながった点"""
    size = im.size
    d = ImageDraw.Draw(im)
    side = min(size)
    if shape == "dot":
        return dot(d, size, at, share=5 / 256)
    cx, cy, r = size[0] * at[0], size[1] * at[1], side * 7 / 512
    if shape == "ring":
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(0, 0, 0), width=4)
    elif shape == "cross":
        d.line([(cx - r, cy), (cx + r, cy)], fill=(0, 0, 0), width=4)
        d.line([(cx, cy - r), (cx, cy + r)], fill=(0, 0, 0), width=4)
    else:
        dot(d, size, at, share=5 / 256)
        d.line([(cx, cy), (size[0] * 0.7, cy)], fill=(0, 0, 0), width=6)
    return cx, cy


def hills(size):
    """紙の上に山の線を 1 本引いた風景"""
    im = Image.new("RGB", size, "white")
    w, h = size
    ImageDraw.Draw(im).line([(0, h * 0.8), (w * 0.3, h * 0.6), (w * 0.5, h * 0.75), (w * 0.8, h * 0.55), (w, h * 0.8)],
                            fill=(0, 0, 0), width=6)
    return im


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
        """ラフにあった主役の近くの丸い印（汗など）は、大きな絵でも清書で消さない。ラフに無かった隅の点は消す"""
        for size in SIZES:
            with self.subTest(size=size):
                im, d = open_head(size)
                dot(d, size, (0.8, 0.375), share=4 / 256)    # 頭の右のすぐ外
                rough = im.copy()
                corner = dot(d, size, (0.06, 0.05))
                self.assertEqual(pt.dust(im)["count"], 1, pt.dust(im))   # 主役の近くの大きい印は、土台を渡さなくても数えない
                m = np.asarray(pt.dust_mask(im, base=rough)) > 0
                self.assertTrue(m[int(corner[1]), int(corner[0])])
                self.assertFalse(m[int(size[1] * 0.375), int(size[0] * 0.8)])

    def test_buttons_between_open_body_lines_are_kept(self):
        """裾の開いた服のボタンは、下に線が無くてもゴミにしない。清書の消し方でも、線を重ねる見え方でも、黒いまま残す"""
        for size in SIZES:
            with self.subTest(size=size):
                im, at = coat(size)
                white = Image.new("RGB", size, "white")
                for name, base in (("base 無し", None), ("base 有り", im)):
                    self.assertEqual(pt.dust(im, base=base)["count"], 0, name)
                    out = pt.erase_fill(im, pt.dust_mask(im, base=base))
                    self.assertEqual([out.getpixel((int(x), int(y))) for x, y in at], [(0, 0, 0)] * 3, name)
                seen = pt.over_lines(white, im)
                self.assertEqual([seen.getpixel((int(x), int(y))) for x, y in at], [(0, 0, 0)] * 3)

    def test_pupil_in_a_head_open_below_is_kept(self):
        """あごの線の無い（下の開いた）頭の瞳は、base の有無によらずゴミにしない。弧の端より下にある瞳も同じ"""
        for size in SIZES:
            for y in (0.36, 0.44):
                with self.subTest(size=size, y=y):
                    w, h = size
                    im = Image.new("RGB", size, "white")
                    d = ImageDraw.Draw(im)
                    d.arc([w * 0.25, h * 0.2, w * 0.75, h * 0.6], 170, 370, fill=(0, 0, 0), width=6)
                    d.line([(w * 0.78, h * 0.45), (w * 0.8, h * 0.9)], fill=(0, 0, 0), width=6)
                    dot(d, size, (0.42, y), share=5 / 256)
                    self.assertEqual(pt.dust(im)["count"], 0)
                    self.assertEqual(pt.dust(im, base=im)["count"], 0)

    def test_mark_redrawn_in_another_shape_is_kept(self):
        """ラフにあった印は、清書で塗った点に形が変わってもゴミにしない。主役のそばの印と、主役から離れた印（遠くの鳥など）の両方で見る。
        ラフに無かった同じ点は、離れた所ではゴミに数える"""
        for size in SIZES:
            for at, far in (((0.8, 0.375), False), ((0.93, 0.5), True)):
                clean, _d = open_head(size)
                mark(clean, at, "dot")
                self.assertEqual(pt.dust(clean, base=open_head(size)[0])["count"], int(far))
                for shape in ("dot", "ring", "cross", "joined"):
                    with self.subTest(size=size, at=at, shape=shape):
                        rough, _d = open_head(size)
                        mark(rough, at, shape)
                        self.assertEqual(pt.dust(clean, base=rough)["count"], 0)

    def test_line_layer_marks_are_shown(self):
        """清書が残した離れた印は、隅の物も、線を重ねる見え方と線の戻しで残す"""
        for size in SIZES:
            with self.subTest(size=size):
                line, d = open_head(size)
                for x, y in (mark(line, (0.93, 0.5), "dot"), dot(d, size, (0.06, 0.05))):
                    seen = pt.over_lines(Image.new("RGB", size, "white"), line)
                    self.assertEqual(seen.getpixel((int(x), int(y))), (0, 0, 0))

    def test_sun_in_the_corner_of_the_base_is_kept(self):
        """土台にある隅の丸い物（太陽・月・風船）は、ゴミと見分けられないので消さない。土台に無かった同じ点はゴミに数える"""
        for size in SIZES + ((1216, 832),):
            with self.subTest(size=size):
                im = hills(size)
                x, y = dot(ImageDraw.Draw(im), size, (0.9, 0.08), share=8 / 256)
                self.assertEqual(pt.dust(im, base=im)["count"], 0)
                out = pt.erase_fill(im, pt.dust_mask(im, base=im))
                self.assertEqual(out.getpixel((int(x), int(y))), (0, 0, 0))
                self.assertEqual(pt.dust(im, base=hills(size))["count"], 1)

    def test_thing_of_the_base_redrawn_paler_or_moved_is_kept(self):
        """土台では紙との差がわずかな薄い月と、描き直しで 40/832 ずれた球は、初めからあった物とみて数えない。
        土台の球がそのまま残っているときの、近くの別の点はゴミに数える（1 つの印で 2 つを守らない）"""
        for size in SIZES:
            with self.subTest(size=size):
                now, pale, moved, both = (hills(size) for _ in range(4))
                shift = 40 / 832
                dot(ImageDraw.Draw(now), size, (0.5, 0.15), share=6 / 256)
                dot(ImageDraw.Draw(pale), size, (0.5, 0.15), share=6 / 256, fill=(243, 243, 243))   # 紙との差 21（BG_DIFF は 30）
                dot(ImageDraw.Draw(moved), size, (0.5 + shift, 0.15), share=6 / 256)
                self.assertEqual(pt.dust(now, origin=pale)["count"], 0)
                self.assertEqual(pt.dust(now, origin=moved)["count"], 0)
                for x in (0.5, 0.5 + shift):
                    dot(ImageDraw.Draw(both), size, (x, 0.15), share=6 / 256)
                self.assertEqual(pt.dust(both, origin=now)["count"], 1)

    def test_snow_of_mixed_sizes_is_a_pattern(self):
        """大きさの混ざった粒が散らばる絵（雪・星）は、大きい粒も小さい粒もゴミにしない"""
        for size in SIZES:
            with self.subTest(size=size):
                im = Image.new("RGB", size, "white")
                d = ImageDraw.Draw(im)
                w, h = size
                d.polygon([(w * 0.3, h * 0.95), (w * 0.5, h * 0.55), (w * 0.7, h * 0.95)], fill=(90, 110, 90))   # 山
                for i in range(12):   # 小さい粒
                    dot(d, size, (0.05 + 0.08 * i, 0.06 + 0.11 * (i % 4)), share=1.5 / 256, fill=(120, 150, 200))
                for i in range(10):   # 大きい粒
                    dot(d, size, (0.09 + 0.09 * i, 0.1 + 0.12 * (i % 3)), share=5 / 256, fill=(120, 150, 200))
                self.assertEqual(pt.dust(im)["count"], 0)

    def test_big_dots_of_the_base_do_not_change_how_small_specks_are_counted(self):
        """散らばる小さい粒を模様とみる真ん中の大きさは、土台に大きい点があっても変わらない。土台の大きい点と重なる粒を先に外すと
        真ん中がずれ、直す前は残していた粒（42 画素）を清書がゴミとして消した"""
        for size in SIZES:
            with self.subTest(size=size):
                w, h = size
                base, im = hills(size), hills(size)
                d = ImageDraw.Draw(im)
                specks = [(4, 5)] * 6 + [(5, 8), (6, 7)] + [(7, 7)] * 5   # 終わりの 5 つは、土台の大きい点と重なる粒
                for i, (a, b) in enumerate(specks):
                    x, y = round(w * (0.08 + 0.065 * i)), round(h * (0.06 + 0.13 * (i % 3)))
                    d.rectangle([x, y, x + a - 1, y + b - 1], fill=(0, 0, 0))
                    if (a, b) == (7, 7):
                        dot(ImageDraw.Draw(base), size, ((x + 3) / w, (y + 3) / h), share=5 / 256)
                self.assertEqual(pt.dust(im, base=base)["count"], 0)

    def test_part_near_the_mask_is_not_a_leftover(self):
        """囲みの中の線とつながっていた瞳は、線を描き直して離れても、後始末で消さない"""
        for size in SIZES:
            with self.subTest(size=size):
                w, h = size
                after, d = open_head(size)
                x, y = dot(d, size, (0.42, 0.4), share=5 / 256)
                r = min(size) * 5 / 512
                before = after.copy()
                ImageDraw.Draw(before).line([(x, y), (x, y - 5 * r)], fill=(0, 0, 0), width=4)   # 瞳とまつげをつなぐ線
                mask = Image.new("L", size, 0)
                ImageDraw.Draw(mask).rectangle([x - 5 * r, y - 6 * r, x + 5 * r, y - r - 2], fill=255)
                left = pt.edge_leftovers(before, after, mask)
                self.assertTrue(left is None or left.getpixel((int(x), int(y))) == 0)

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


class FinishedPictureTest(unittest.TestCase):
    """最初の絵と最後の絵の比べ（phases.measure_base と judge）が、大きい点を出どころで見分けるか。偽の模型で最後まで描く"""

    @classmethod
    def setUpClass(cls):
        from tests import test_phases
        cls.t = test_phases
        test_phases.setUpModule()

    @classmethod
    def tearDownClass(cls):
        cls.t.tearDownModule()

    def finish(self, size, first, spoil=None):
        """first の絵を描く偽の模型で最後まで描く。spoil は、下塗りより後の絵に手を加える関数（色の工程で点が増えた絵の代わり）"""
        t = self.t

        class P(t.ScenePainter):
            scene = staticmethod(first)

        real = pt.dust
        said = []

        def dust(image, *a, **kw):
            if spoil is not None and any("「下塗り」" in m for m in said):
                image = spoil(image.copy())
            return real(image, *a, **kw)

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _i: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "dust", dust):
            return phases.draw(P(), "mountain, field", 5, size, Path(d) / "k", checks=t._scene_checks(), say=said.append)

    def ball(self, size):
        im = self.t.figure(size)
        dot(ImageDraw.Draw(im), size, (0.88, 0.3), share=6 / 256, fill=(60, 60, 80))
        return im

    def test_picture_with_a_far_ball_is_complete(self):
        """最初の絵からある離れた丸い物は、最後の絵で崩れに数えない。数えると、正しく描き切った絵が
        「最初の絵より良くなっていない」になり、完成しなくなった"""
        for size in ((384, 512), (832, 1216)):
            with self.subTest(size=size):
                got = self.finish(size, self.ball)
                self.assertTrue(got["complete"], got.get("left"))

    def test_dot_added_while_drawing_is_reported(self):
        """最初の絵に無く、途中で増えた離れた点は、最後の判定で崩れとして残す"""
        size = (384, 512)

        def spoil(im):
            dot(ImageDraw.Draw(im), size, (0.1, 0.1), share=6 / 256)
            return im

        got = self.finish(size, self.ball, spoil)
        self.assertFalse(got["complete"])
        self.assertTrue(any("最初の絵より良くなっていない" in f for f in got["left"]), got["left"])


if __name__ == "__main__":
    unittest.main()
