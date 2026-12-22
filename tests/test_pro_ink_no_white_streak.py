"""Pro の清書で、G ペンの太さより太い線の中に紙の白い筋を残さないことを、実寸で数える試験（B-463）。

G ペンの一番太い太さ（1024×1536 で 6.0 画素）より太い線は、何本か並べて引く。前は、線と線の間に残った紙を描き足しが埋めきれなかった:
- 内側の 1 画素幅の抜けは切れ切れの塊になり、紙の目（refine_ops.HOLE_MOST より小さい抜け）とみて引かなかった
- 描き足しの線にも G ペンの入り抜き（端は太さの 1 割）と強弱を付け、回ごとに 1 画素まで細くしたので、足りない所が埋まらなかった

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
INNER_MOST = 0.02    # 線の内側（縁の 1 画素を除いた所）に紙が残ってよい割合。直す前は 832 で 22.1%、1024 で 8.5%、直したあとは 1.0% と 0.5%
BRIGHT = 12          # 手本の線のまわりのどの画素よりこれだけ明るい所を、手本では説明できない白い筋とみる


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


def draw(sample) -> np.ndarray:
    """清書の道具の頼みを、描き足しの進みが止まるまで描いた見え方（白い紙の上）"""
    from atelier.paint.refine_ops import composite
    from atelier.paint.tool_player import ToolJob, ToolPlayer, layer_rgba
    from tests.test_pro_draw_with_tools import make_canvas
    canvas = make_canvas(*sample.size)
    p = ToolPlayer(canvas, threaded=False)
    p.paced = False
    p.start(ToolJob(sample, "line", "gpen", erase=False), canvas.current)
    while p.active():
        p.step(0.05)
    assert not p.error, p.error
    return composite(np.full((sample.height, sample.width, 3), 255, np.uint8), layer_rgba(canvas, canvas.current))


class InkNoWhiteStreakTest(unittest.TestCase):
    def check(self, size):
        sample = clean_lines(size)
        want = np.asarray(sample)
        got = draw(sample)
        lw, lg = lum_of(want), lum_of(got)
        white = defects(got, want)["masks"]["white_line"]
        streak = int((white & (lg > ndimage.maximum_filter(lw, size=7) + BRIGHT)).sum())
        inner = ndimage.binary_erosion(lw < 128, np.ones((3, 3), bool))
        paper = int((inner & (lg > 200)).sum())
        print(f"\n{size[0]}×{size[1]}: 白い筋 {streak} 画素、線の内側 {int(inner.sum())} 画素のうち紙 {paper} 画素、"
              f"white_line_px {int(white.sum())}", file=sys.stderr)
        self.assertGreater(int(inner.sum()), 1000)
        self.assertEqual(0, streak)
        self.assertLessEqual(paper / int(inner.sum()), INNER_MOST)

    def test_1024x1536(self):
        self.check((1024, 1536))

    def test_832x1216(self):
        self.check((832, 1216))


if __name__ == "__main__":
    unittest.main()
