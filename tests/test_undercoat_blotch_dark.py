"""下塗りの斑点の直しが、暗い面の中の斑点を離れた明るい面の色で埋めて明るい塊を置かないこと（B-424）。
前は明るさ 80 以上の色だけを種にしたので、暗い毛・鎧の中の斑点が、近くの肌や背景の明るい色になった"""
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
from atelier.ai import phases, scene_strokes  # noqa: E402
from tests.test_phases import ColoringPainter, hand_only_checks  # noqa: E402

DARK, SKIN, SPOT = (62, 44, 36), (205, 175, 155), (125, 95, 80)


def dark_figure(size, spots=()):
    """白い紙に、明るい頭と暗い胴の主役。spots は胴の中に置く斑点の左上（絵の割合）"""
    w, h = size
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    d.rectangle([w * .25, h * .12, w * .75, h * .35], fill=SKIN)
    d.rectangle([w * .25, h * .35, w * .75, h * .88], fill=DARK)
    for x, y in spots:
        x, y = int(w * x), int(h * y)
        d.rectangle([x, y, x + 7, y + 7], fill=SPOT)
    return im


SPOTS = ((.35, .45), (.55, .6), (.38, .72))


class UndercoatBlotchDarkTest(unittest.TestCase):
    def test_spots_in_a_dark_area_take_the_dark_color_at_real_sizes(self):
        for size in ((832, 1216), (1024, 1536)):
            ref, img = dark_figure(size), dark_figure(size, SPOTS)
            self.assertEqual(pt.new_blotch_mask(img, ref)[1], len(SPOTS))
            out, _filled = pt.mend_blotches(img, ref)
            self.assertEqual(np.abs(np.asarray(out, int) - np.asarray(ref, int)).max(), 0, size)

    def test_real_painting_does_not_drift_from_the_reference(self):
        """本物の絵から取った下塗りで、斑点の所が土台から遠ざからず、新しい斑点は減ること（前の埋め方は 22 → 74）"""
        size = (768, 512)
        path = ROOT / "library/feedback/kakou/2026-10-31/capybara/capybara-bloom-s1.jpg"
        ref = Image.open(path).convert("RGB").resize(size)
        coat = scene_strokes.flat_color(ref, size, stop=lambda: None, figure=True)[0].convert("RGB")
        mask, n = pt.new_blotch_mask(coat, ref)
        self.assertGreater(n, 5)
        m = np.asarray(mask) > 0

        def off(im):
            return np.abs(np.asarray(im, int) - np.asarray(ref, int)).max(axis=2)[m].mean()
        out, filled = pt.mend_blotches(coat, ref)
        self.assertLess(off(out), off(coat) * 1.1)
        self.assertLessEqual(pt.blotch_mask(out)[1], pt.blotch_mask(ref)[1])   # 検品の境（土台の数）まで 1 回の直しで減る
        outside = np.asarray(filled) == 0
        self.assertTrue((np.asarray(out)[outside] == np.asarray(coat)[outside]).all())   # 囲みの外は変えない

    def test_without_colors_in_the_reference_the_area_color_is_used(self):
        """土台が無い・線の絵のときは、土台の紙の白を写さず、周りの面の色で埋める"""
        img = Image.new("RGB", (64, 96), "white")
        d = ImageDraw.Draw(img)
        d.rectangle([16, 12, 48, 84], fill=SKIN)
        clean = img.copy()
        d.rectangle([17, 40, 24, 47], fill=(120, 60, 50))   # 紙のすぐ隣の斑点
        self.assertEqual(pt.blotch_mask(img)[1], 1)
        for ref in (None, Image.new("RGB", img.size, "white")):
            self.assertEqual(np.asarray(pt.mend_blotches(img, ref)[0]).tolist(), np.asarray(clean).tolist())

    def test_drawing_mends_dark_spots_without_a_bright_lump(self):
        """描く流れ（phases.draw）の下塗りの直しを通して、暗い胴の斑点が胴の色に戻ること"""
        class P(ColoringPainter):
            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                return dark_figure(kw.get("size") or (64, 96))

            def base_color(self, size):
                return dark_figure(size, SPOTS)

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(P(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=hand_only_checks(bad_times=0))
            mends = [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "斑点" and m.get("changed")]
            self.assertTrue(mends)
            img = Image.open(mends[0]["image"]).convert("RGB")
        for x, y in SPOTS:
            self.assertEqual(img.getpixel((int(64 * x) + 3, int(96 * y) + 3)), DARK)


if __name__ == "__main__":
    unittest.main()
