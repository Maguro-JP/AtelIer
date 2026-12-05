"""サムネイルと土台の段階の、画素だけで測る検品（地平線の傾き・体から離れた物）が、崩れの無い絵を落とさないこと。

本物の模型の人物の絵（library の 305 枚）で、前の測り方は地平線の傾きで 168 枚、体から離れた物で 171 枚を落としていた。
地平線は列ごとに一番強い段（人物の縁・服の線）を拾い、体から離れた物は線だけのラフで服のしわ・背景の線を数えていた。
ここでは、取り違えの形を小さな絵で作り、落とさないことと、本当の崩れ（傾いた地平線、体から浮いた塊）は今まで通り落とすことを見る"""
import math
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from tests import test_finish_base as fb  # noqa: E402


def tilted(got):
    return bool(got.get("readable")) and abs(got["tilt"]) > pt.HORIZON_TILT_MOST


def scene(slope=0.0, size=(336, 512)):
    """上が明るい壁、下が暗い床の部屋。床の境（地平線）が slope だけ傾き、真ん中に人物が立つ"""
    w, h = size
    im = Image.new("RGB", size, (225, 225, 215))
    d = ImageDraw.Draw(im)
    for x in range(w):
        y = int(h * 0.6 + (x - w / 2) * slope)
        d.line([x, y, x, h], fill=(110, 90, 70))
    d.rectangle([w * 0.38, h * 0.15, w * 0.62, h * 0.95], fill=(40, 40, 60))   # 人物（地平線の真ん中を隠す）
    d.ellipse([w * 0.42, h * 0.04, w * 0.58, h * 0.17], fill=(230, 190, 170))
    return im


class HorizonTest(unittest.TestCase):
    def test_figure_edges_at_different_heights_are_not_a_tilted_horizon(self):
        """地平線の無い絵で、左右で高さの違う短い縁（服の線・背景の物）を傾いた地平線と取り違えない。
        前の測り方は列ごとに一番強い段の高さを左右で比べ、ここで 30 度を超える傾きを出した"""
        im = Image.new("RGB", (336, 512), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([10, 100, 100, 140], fill=(30, 30, 30))     # 左の物は上に
        d.rectangle([236, 380, 326, 420], fill=(30, 30, 30))    # 右の物は下に
        d.rectangle([130, 60, 206, 480], fill=(60, 60, 80))     # 人物
        self.assertFalse(tilted(pt.horizon(im)), pt.horizon(im))

    def test_level_floor_line_wins_over_a_slanted_table_edge(self):
        """水平な床の境があれば、遠近で斜めに見える机の縁を地平線にしない"""
        im = scene(0.0)
        d = ImageDraw.Draw(im)
        d.line([0, 380, 335, 470], fill=(20, 20, 20), width=3)   # 机の縁（絵の幅を斜めに渡る）
        got = pt.horizon(im)
        self.assertTrue(got["readable"], got)
        self.assertFalse(tilted(got), got)

    def test_level_scene_passes_and_tilted_scene_still_fails(self):
        """人物に真ん中を隠された地平線も読む。水平なら通し、傾いていれば今まで通り落とす"""
        flat = pt.horizon(scene(0.0))
        self.assertTrue(flat["readable"], flat)
        self.assertAlmostEqual(flat["tilt"], 0.0, places=1)
        for slope in (0.09, -0.09, 0.14):
            got = pt.horizon(scene(slope))
            self.assertTrue(tilted(got), (slope, got))
            self.assertEqual(got["tilt"] > 0, slope > 0, got)   # 右下がりは正
            self.assertLess(abs(got["tilt"] - math.degrees(math.atan(slope))), 1.0, got)

    def test_figure_only_has_no_horizon(self):
        im = Image.new("RGB", (336, 512), "white")
        ImageDraw.Draw(im).rectangle([130, 60, 206, 480], fill=(60, 60, 80))
        self.assertFalse(pt.horizon(im)["readable"])


def skirt_figure(size=(336, 512)):
    """枠の下で切れた人物（腰から下が絵の外に出る）。白いスカートの中に、しわの線が何本も浮いている"""
    w, h = size
    im = Image.new("RGB", size, (200, 205, 210))
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.4, h * 0.05, w * 0.6, h * 0.22], fill=(235, 200, 180))       # 顔
    d.rectangle([w * 0.3, h * 0.22, w * 0.7, h * 0.55], fill=(240, 240, 245))     # 白いブラウス
    d.polygon([(w * 0.3, h * 0.55), (w * 0.7, h * 0.55), (w * 0.8, h), (w * 0.2, h)], fill=(250, 250, 252))   # 白いスカート（下の枠で切れる）
    for i in range(5):
        x = w * (0.35 + 0.07 * i)
        d.line([x, h * 0.65, x + 8, h * 0.85], fill=(150, 150, 160), width=2)   # しわの線（スカートの中で浮いている）
    d.rectangle([w * 0.3, h * 0.53, w * 0.7, h * 0.56], fill=(20, 20, 20))       # 帯
    return im


class DetachedOnColorTest(unittest.TestCase):
    def test_folds_inside_a_cut_off_figure_are_not_detached_on_the_color_base(self):
        """色の絵では、服のしわは服の塊の中にあるので離れた物にならない。線だけのラフでは、しわが 1 本ずつ別の塊になり、
        枠で切れた人物は輪郭が閉じないので、しわを「体から離れた物」と数えていた（サムネイル・土台の取り違えの原因）"""
        im = skirt_figure()
        self.assertGreater(pt.detached(pt.rough_from(im))["count"], 0)   # ラフで測ると取り違える（測る絵を色の絵に替えた理由）
        self.assertEqual(pt.detached(im)["count"], 0, pt.detached(im))

    def test_floating_piece_near_the_body_is_still_found_on_the_color_base(self):
        """体の近くに浮いた塊（離れた手・持ち物）は、色の絵でも今まで通り落とす"""
        im = skirt_figure()
        ImageDraw.Draw(im).ellipse([20, 200, 60, 240], fill=(235, 200, 180))   # 体から離れて浮いた手
        self.assertEqual(pt.detached(im)["count"], 1, pt.detached(im))


class ThumbnailDetachedUsesBaseTest(unittest.TestCase):
    def test_base_and_thumbnail_measure_detached_on_the_color_base(self):
        """サムネイルの確かめ（m_thumbs）は、体から離れた物をラフではなく土台の色の絵で測る（土台の検品は離れた物を見ない）"""
        painter = fb.SeedPainter()
        bases = []
        paint = painter.paint

        def paint_and_keep(prompt, seed, on_step=None, **kw):
            im = paint(prompt, seed, on_step=on_step, **kw)
            if kw.get("base") is None:
                bases.append(im.tobytes())
            return im
        painter.paint = paint_and_keep
        seen = []

        def detached(image):
            seen.append(image.tobytes())
            return {"readable": True, "count": 0, "boxes": []}
        C = fb.tp.hand_only_checks(bad_times=0)   # 崩れの無い検品（この試験が見るのは、離れた物をどの絵で測るか）
        with mock.patch.object(pt, "detached", detached):
            self._draw(painter, C)
        self.assertGreaterEqual(len(seen), 1, len(seen))
        self.assertIn(seen[0], bases)   # 最初に測るのはサムネイルの確かめで、土台の色の絵で測る（後はアタリの絵）

    def _draw(self, painter, C):
        from tempfile import TemporaryDirectory
        from atelier.ai import phases
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            return phases.draw(painter, fb.PROMPT, fb.SEED, (64, 96), Path(d) / "k", checks=C, say=lambda _s: None)


if __name__ == "__main__":
    unittest.main()
