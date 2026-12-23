"""下塗りの斑点の直しが、暗い面の中の斑点を離れた明るい面の色で埋めて明るい塊を置かないこと（B-424）。
前は明るさ 80 以上の色だけを種にしたので、暗い毛・鎧の中の斑点が、近くの肌や背景の明るい色になった"""
import json
import os
import sys
import time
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
from atelier.ai.engine import Stopped  # noqa: E402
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

    def test_real_paintings_at_real_sizes_get_no_bright_lump_and_no_dark_speck(self):
        """実寸の本物の絵の下塗りで、斑点の所が土台から遠ざからず、前の埋め方より暗い画素も明るい画素も増えないこと。

        騎士は、白い鎧と薄い背景で中間の明るさが少なく、色の絵なのに line_like が True になる（線の絵とみて前の埋め方に
        戻し、暗い鎧に白い塊が残った）。雪女と点描のウーパールーパーは、斑点のすぐ外に墨のように暗い色があり、
        明るい所に暗い画素を増やした"""
        lib = ROOT / "library"
        axolotl = lib / "feedback/stylize/2026-10-19/axolotl-real/axolotl-real-pointillism-s1.jpg"
        knight = lib / "feedback/baseline/2026-10-18/knight/knight-stand-s5.jpg"
        yukionna = lib / "daily/2026-10-13/05-yukionna.png"
        for path, size in ((knight, (832, 1216)), (knight, (1024, 1536)), (yukionna, (1024, 1536)), (axolotl, (1536, 1024))):
            with self.subTest(path=path.name, size=size):
                ref = Image.open(path).convert("RGB").resize(size)
                coat = scene_strokes.flat_color(ref, size, stop=lambda: None, figure=True)[0].convert("RGB")
                mask = pt.new_blotch_mask(coat, ref)[0]
                out, filled = pt.mend_blotches(coat, ref)
                self.assertEqual(pt.new_blotch_mask(out, ref)[1], 0)   # 検品の数え方で、新しい斑点が残らない
                if mask is None:   # 土台のとおりに塗れている（騎士の鎧の光とベルト）。直しは 1 画素も変えない
                    self.assertIsNone(filled)
                    self.assertEqual(out.tobytes(), coat.tobytes())
                    continue
                m = np.asarray(filled) > 0

                def measure(im):
                    a, r = np.asarray(im.convert("RGB"), float), np.asarray(ref, float)
                    light = (pt.luminance(im).astype(float) - pt.luminance(ref).astype(float))[m]
                    return np.abs(a - r).max(axis=2)[m].mean(), (light < -60).sum(), (light > 60).sum()
                now, old, before = measure(out), measure(pt.area_fill(coat, mask)), measure(coat)
                self.assertLess(now[0], old[0] * .6)
                self.assertLess(now[0], before[0])
                self.assertLessEqual(now[1], old[1])
                self.assertLessEqual(now[2], old[2] * .2)

    def test_a_spot_inside_a_mark_of_the_reference_is_still_found_and_mended(self):
        """土台のとおりに塗った鎧の光は残し、その中と、薄い背景に置いた違う色の斑点は見つけて直す（B-495）。
        囲みの外は変えない"""
        ref = Image.open(ROOT / "library/feedback/baseline/2026-10-18/knight/knight-stand-s5.jpg").convert("RGB").resize((832, 1216))
        coat = scene_strokes.flat_color(ref, ref.size, stop=lambda: None, figure=True)[0].convert("RGB")
        lump, spots = coat.copy(), [(300, 556, 308, 564), (300, 200, 308, 208)]   # 籠手の光の中、背景
        for box in spots:
            lump.paste((150, 60, 150), box)
        self.assertEqual(pt.new_blotch_mask(lump, ref)[1], 2)
        out, filled = pt.mend_blotches(lump, ref)
        self.assertEqual(pt.new_blotch_mask(out, ref)[1], 0)
        for box in spots:
            gap = [np.abs(np.asarray(im.crop(box), int) - np.asarray(ref.crop(box), int)).mean() for im in (lump, out)]
            self.assertLess(gap[1], gap[0] * .3, box)
        outside = np.asarray(filled) == 0
        self.assertTrue((np.asarray(out)[outside] == np.asarray(lump)[outside]).all())

    def test_a_real_painting_painted_like_the_reference_gets_no_mend(self):
        """毛の細かい絵でも、土台のとおりに塗れた下塗りを斑点の直しが変えないこと（前の埋め方は斑点を 22 から 74 に増やした）"""
        size = (768, 512)
        ref = Image.open(ROOT / "library/feedback/kakou/2026-10-31/capybara/capybara-bloom-s1.jpg").convert("RGB").resize(size)
        coat = scene_strokes.flat_color(ref, size, stop=lambda: None, figure=True)[0].convert("RGB")
        out, filled = pt.mend_blotches(coat, ref)
        self.assertIsNone(filled)
        self.assertEqual(out.tobytes(), coat.tobytes())

    def test_without_colors_in_the_reference_the_area_color_is_used(self):
        """土台が無い・線の絵のときは、土台の紙の白を写さず、周りの面の色で埋める"""
        img = Image.new("RGB", (64, 96), "white")
        d = ImageDraw.Draw(img)
        d.rectangle([16, 12, 48, 84], fill=SKIN)
        clean = img.copy()
        d.rectangle([17, 40, 24, 47], fill=(120, 60, 50))   # 紙のすぐ隣の斑点
        self.assertEqual(pt.blotch_mask(img)[1], 1)
        line = Image.new("RGB", img.size, "white")
        ImageDraw.Draw(line).rectangle([16, 12, 48, 84], outline="black")
        for ref in (None, Image.new("RGB", img.size, "white"), line):
            self.assertEqual(np.asarray(pt.mend_blotches(img, ref)[0]).tolist(), np.asarray(clean).tolist())
        # 本物の線の絵: 線のそばだけは黒と白で絵と似て見えるが、そこでも紙の白を写さない（白い線が残る）
        folder, size = ROOT / "library/feedback/kakou/2026-10-31/capybara", (768, 512)
        color = Image.open(folder / "capybara-bloom-s1.jpg").convert("RGB").resize(size)
        line = Image.open(folder / "capybara-lineart-s1.jpg").convert("RGB").resize(size)
        coat = scene_strokes.flat_color(color, size, stop=lambda: None, figure=True)[0].convert("RGB")
        self.assertTrue(pt.line_like(line))
        want = pt.area_fill(coat, pt.new_blotch_mask(coat, line)[0])
        self.assertEqual(pt.mend_blotches(coat, line)[0].tobytes(), want.tobytes())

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

    def test_stop_works_all_through_the_mend(self):
        """止める合図を、数える間も埋める間も見ること。実寸では数秒かかり、前はその間「止める」が効かなかった。
        合図を見ない間（この処理が使った秒で測る）が、全体の一部にとどまることを見る"""
        size = (832, 1216)
        ref = Image.open(ROOT / "library/feedback/baseline/2026-10-18/knight/knight-stand-s5.jpg").convert("RGB")
        coat = scene_strokes.flat_color(ref, size, stop=lambda: None, figure=True)[0].convert("RGB")
        pt.mend_blotches(dark_figure((64, 96), SPOTS), dark_figure((64, 96)))   # 部品の読み込みの秒を外す
        seen = [time.thread_time()]
        pt.mend_blotches(coat, ref, stop=lambda: seen.append(time.thread_time()))
        seen.append(time.thread_time())
        self.assertLess(max(b - a for a, b in zip(seen, seen[1:])), (seen[-1] - seen[0]) / 4)

    def test_pressing_stop_during_the_mend_ends_the_drawing(self):
        """描く流れ（phases.draw）で、斑点を埋めている途中に「止める」を押したら、その直しを終えずに止まること"""
        class P(ColoringPainter):
            stop = False

            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                return dark_figure(kw.get("size") or (64, 96))

            def base_color(self, size):
                return dark_figure(size, SPOTS)
        painter, real, ended = P(), pt.blotch_fill, []

        def press(*a, **kw):
            painter.stop = True
            return real(*a, **kw)

        def mend(*a, _real=pt.mend_blotches, **kw):
            got = _real(*a, **kw)
            ended.append(got)
            return got

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "blotch_fill", press), mock.patch.object(pt, "mend_blotches", mend):
            with self.assertRaises(Stopped):
                phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=hand_only_checks(bad_times=0))
            state = json.loads((Path(d) / "k" / "phases.json").read_text())
        self.assertTrue(painter.stop)
        self.assertEqual(ended, [])
        self.assertTrue(state["stopped"])


if __name__ == "__main__":
    unittest.main()
