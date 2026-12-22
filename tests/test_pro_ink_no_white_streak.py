"""Pro の清書で、G ペンの線の中に紙の白い筋を残さないことを、実寸で数える試験（B-463）。

線の内側に残った紙（塗り残しの帯）を、描き足しが埋めきれなかった:
- 描き足しの線の道が、帯の真ん中ではなく縁（描いてある線の上）を通った。道は升（実寸で 4 画素）の重心をつなぐので、升より
  太い帯では片方の升の並びだけを通る
- 描き足しの太さの上限を回ごとに 1 画素まで下げたので、縁を通る細い線は帯に届かず、同じ所をなぞるだけで進みが止まった
直したあとは、線の内側の塗り残しを、帯の真ん中を通る線で押して埋める（refine_ops の内側の描き足し、line_ops の press）。
筆圧は切らない（入りと抜きと途中の強弱のある、塗りと同じ形）。

手本は、剣士の絵（tests/fixtures）の紙を灰色に塗り、線の芯だけを抜き出した清書の絵。利用者が使う 2 つの大きさで描く。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 見るのは描き終わりの線で、速さではない

import numpy as np  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402
from scipy import ndimage  # noqa: E402

from atelier.bench.hires_bench import FakePainter, defects, lum_of  # noqa: E402

PAPER = 190          # 灰色の紙
INNER_MOST = 0.02    # 線の内側（縁の 1 画素を除いた所）に紙が残ってよい割合。直す前は 832 で 22.1%、1024 で 8.5%、直したあとはどちらも 0%
BRIGHT = 12          # 手本の線のまわりのどの画素よりこれだけ明るい所を、手本では説明できない白い筋とみる
# 手本では離れている線の塊が、描いた絵でつながってよい数。直す前はどちらの大きさも 30、直したあとは 23（832×1216）と 22。
# 内側を埋める線の道を帯の真ん中へ寄せないと、832×1216 で 27 になる
JOINED_MOST = 26
# 手本の暗い画素の外に置いてよい暗い画素（線の太り）。直す前の数を超えない。直す前は 2,412（832×1216）と 5,430（1024×1536）、
# 直したあとは 2,200 と 4,970。内側を埋める線の穂先を線の縁の手前で控えないと（line_ops の RIM_KEEP を 0）、2,846 と 5,611
OUTSIDE_MOST = {(832, 1216): 2412, (1024, 1536): 5430}


def clean_lines(size) -> Image.Image:
    """灰色の紙の絵から、線の芯だけを抜き出した清書の絵"""
    from atelier.paint import pro_layers as pro
    a = np.asarray(FakePainter()._picture(size)).astype(np.float32)
    lab, _ = ndimage.label((lum_of(a) >= 235) & (a.max(2) - a.min(2) <= 20))
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    w8 = ndimage.gaussian_filter(np.isin(lab, list(edge)).astype(np.float32), 1.0)[..., None]
    pic = (a * (1 - w8) + PAPER * w8).clip(0, 255).astype(np.uint8)
    core = (pro.without_lines(pic) != pic).any(axis=2)
    ink = np.where(core[..., None], 20, 255).astype(np.uint8).repeat(3, axis=2)
    return Image.fromarray(ink).filter(ImageFilter.GaussianBlur(0.7))


def draw(sample):
    """清書の道具の頼みを、描き足しの進みが止まるまで描いた見え方（白い紙の上）と、描き足しの回の操作の列"""
    from atelier.paint.refine_ops import composite
    from atelier.paint.tool_player import ToolJob, ToolPlayer, layer_rgba
    from tests.test_pro_draw_with_tools import make_canvas
    topups = []

    class Job(ToolJob):
        def refine(self, layer, round_no, start=(0.0, 0.0)):
            ops = super().refine(layer, round_no, start)
            topups.extend(ops)
            return ops

    canvas = make_canvas(*sample.size)
    p = ToolPlayer(canvas, threaded=False)
    p.paced = False
    p.start(Job(sample, "line", "gpen", erase=False), canvas.current)
    while p.active():
        p.step(0.05)
    assert not p.error, p.error
    return composite(np.full((sample.height, sample.width, 3), 255, np.uint8), layer_rgba(canvas, canvas.current)), topups


def joined(want_dark: np.ndarray, got_dark: np.ndarray) -> int:
    """手本では離れている線の塊が、描いた絵で 1 つにつながった数（描いた塊 1 つに重なる手本の塊の数から 1 を引いて足す）"""
    eight = np.ones((3, 3), bool)
    sl, _ = ndimage.label(want_dark, eight)
    gl, gn = ndimage.label(got_dark, eight)
    both = want_dark & got_dark
    pairs = np.unique(np.stack([sl[both], gl[both]], 1), axis=0)
    return int(np.maximum(np.bincount(pairs[:, 1], minlength=gn + 1) - 1, 0).sum())


class InkNoWhiteStreakTest(unittest.TestCase):
    def check(self, size):
        sample = clean_lines(size)
        want = np.asarray(sample)
        got, topups = draw(sample)
        lw, lg = lum_of(want), lum_of(got)
        white = defects(got, want)["masks"]["white_line"]
        streak = int((white & (lg > ndimage.maximum_filter(lw, size=7) + BRIGHT)).sum())
        inner = ndimage.binary_erosion(lw < 128, np.ones((3, 3), bool))
        paper = int((inner & (lg > 200)).sum())
        bridges = joined(lw < 128, lg < 128)
        outside = int(((lg < 128) & (lw >= 128)).sum())
        # 押し切った一定の筆圧（1.0）で引いた描き足しの線。線の内側を埋める線も、入りと抜きと途中の強弱を持つ
        steady = sum(1 for o in topups if len(o.points) > 1 and float(np.ptp(o.pressures)) == 0.0 and float(np.max(o.pressures)) >= 0.999)
        print(f"\n{size[0]}×{size[1]}: 白い筋 {streak} 画素、線の内側 {int(inner.sum())} 画素のうち紙 {paper} 画素、"
              f"white_line_px {int(white.sum())}、つながった線の塊 {bridges}、手本の暗い画素の外の暗い画素 {outside}、"
              f"描き足し {len(topups)} 本のうち一定の筆圧 {steady} 本",
              file=sys.stderr)
        self.assertGreater(int(inner.sum()), 1000)
        self.assertEqual(0, streak)
        self.assertLessEqual(paper / int(inner.sum()), INNER_MOST)
        self.assertEqual(0, steady, "描き足しの線を一定の筆圧で引いた（筆圧を切らない）")
        self.assertLessEqual(bridges, JOINED_MOST, "描き足しの線が、手本では離れている線の間の紙を渡った")
        self.assertLessEqual(outside, OUTSIDE_MOST[size], "線の内側を埋める直しで、線が手本より太った")

    def test_1024x1536(self):
        self.check((1024, 1536))

    def test_832x1216(self):
        self.check((832, 1216))


class InnerStrokePathTest(unittest.TestCase):
    """線の内側を埋める線は、塗り残しの帯の真ん中を通り、筆圧を切らない（B-463 の原因と、直しの条件）。
    道が帯の縁へ寄ると、描いてある線の上をなぞるだけで帯が埋まらない。寄せる前の道は、幅 5 画素の帯の真ん中から
    水平の帯で 2.0 画素、斜めの帯で平均 1.5 画素ずれていた"""

    def strokes(self, slope: float):
        from atelier.paint import tool_motion
        from atelier.paint.line_ops import line_ops
        w, h = 832, 1216
        yy, xx = np.mgrid[0:h, 0:w]
        mid = 600.0 + slope * (xx - 100)
        line = (np.abs(yy - mid) <= 3.5) & (xx >= 100) & (xx < 700)   # 手本の線（幅 7 画素）
        band = (np.abs(yy - mid) <= 2.0) & (xx >= 110) & (xx < 690)   # その内側に残った紙（幅 5 画素）
        sample = np.full((h, w, 3), 255, np.uint8)
        sample[line] = 20
        hi = tool_motion.size_range_px("gpen", tool_motion.px_per_mm((w, h)))[1]
        ops = line_ops(sample, "gpen", color=(20, 20, 20), size_cap=hi, only=band, press=True)
        self.assertTrue(ops, "線の内側を埋める線が 1 本も無い")
        pts = np.concatenate([o.points for o in ops])
        pts = pts[(pts[:, 0] > 120) & (pts[:, 0] < 680)]   # 帯の端の丸みを除く
        return ops, pts[:, 1] - (600.0 + slope * (pts[:, 0] - 100))

    def check(self, slope: float):
        from atelier.paint.stroke_pressure import FILL_LOW
        ops, off = self.strokes(slope)
        self.assertLessEqual(abs(float(off.mean())), 0.5, f"道が帯の片側へ寄っている（平均 {off.mean():.2f} 画素）")
        self.assertLessEqual(float(np.abs(off).max()), 1.5, f"道が帯の真ん中から離れた（最大 {np.abs(off).max():.2f} 画素）")
        for o in ops:
            if len(o.points) > 1:
                self.assertGreater(float(np.ptp(o.pressures)), 0.0, "線の内側を埋める線の筆圧が一定")
            self.assertGreaterEqual(float(np.min(o.pressures)), FILL_LOW - 1e-9, "押して運ぶ線の筆圧を弱めすぎた（内側に紙が残る）")

    def test_level_band(self):
        self.check(0.0)

    def test_slanted_band(self):
        self.check(0.3)


if __name__ == "__main__":
    unittest.main()
