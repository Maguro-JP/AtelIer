"""ラフ画は鉛筆で、形の当たりを少ない線でさっと描くこと（rough_strokes.pencil_plan）。

0.1.27x の鉛筆画のラフ画は、手本の暗さの段ごとに斜線（調子）を引き、背景の暗い絵（雪女）では余白まで斜線で
埋め尽くした。主役の外の画素の 67% に墨が乗り、筆圧 1.0 の重ねた斜線がペンで塗りつぶしたように見えた。
ラフ画に要るのは形の当たりなので、当たりの線と大きい形の線だけを鉛筆で描き、斜線の調子と細部は描かない。
"""
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import rough_strokes  # noqa: E402
from atelier.paint import stroke_render  # noqa: E402

PICTURES = [ROOT / "tests/fixtures/yukionna.png", ROOT / "tests/fixtures/people/base-female.png",
            ROOT / "tests/fixtures/people/anime-ideal-female.png"]
OUTSIDE_INK_MOST = 0.03   # 主役の外（余白）で墨の乗る画素の割合の上限。斜線で埋めた版は雪女で 0.67、形の線だけの版は 0.01 前後
QUICK_STROKES_MOST = 120  # ラフ画の線の本数の上限。斜線と細部を入れた版は雪女で 590 本、形の線だけの版は 78 本


def outside_share(raw, pic):
    """主役の塊（rough_strokes.subject_mask）を長い辺の 3% 太らせた外で、墨の乗った画素の割合"""
    from scipy import ndimage
    from skimage import color
    edges, _k = rough_strokes.outline_edges(raw)
    small, _ = rough_strokes._work_image(raw)
    sub = rough_strokes.subject_mask(color.rgb2lab(np.asarray(small, np.float32) / 255.0), edges)
    sub = np.asarray(Image.fromarray(sub.astype(np.uint8) * 255).resize(raw.size, Image.NEAREST)) > 0
    near = ndimage.binary_dilation(sub, iterations=max(2, round(0.03 * max(raw.size))))
    ink = np.asarray(pic.convert("L")) < 240
    return float((ink & ~near).sum() / max(1, (~near).sum()))


class RoughQuickPencilTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.got = []
        for path in PICTURES:
            raw = Image.open(path).convert("RGB")
            strokes, info = rough_strokes.pencil_plan(raw)
            cls.got.append((path.name, raw, strokes, info, stroke_render.render(strokes, raw.size)))

    def test_every_line_is_the_pencil(self):
        for name, _raw, strokes, _info, _pic in self.got:
            self.assertTrue(strokes, name)
            self.assertEqual({s["tool"] for s in strokes}, {"pencil"}, name)

    def test_margin_is_not_filled_with_hatching(self):
        for name, raw, strokes, _info, pic in self.got:
            self.assertNotIn("調子", {s["what"] for s in strokes}, name)
            share = outside_share(raw, pic)
            self.assertLess(share, OUTSIDE_INK_MOST, (name, round(share, 4)))

    def test_few_quick_lines(self):
        for name, _raw, strokes, _info, _pic in self.got:
            self.assertLessEqual(len(strokes), QUICK_STROKES_MOST, (name, len(strokes)))


if __name__ == "__main__":
    unittest.main()
