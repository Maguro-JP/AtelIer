"""筆が今の工程を描いている間に、次の工程の線を裏で作っておく（B-782）。

前は、筆が工程を描き終えてから次の工程の線をなぞり始めたので、工程の切り替わりで何も動かない時間ができた。
ここで確かめるのは、筆が描いている間に計算が始まることと、渡る線と絵が前と同じであること。
"""
import os
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases, plus_pipeline, rough_strokes, scene_strokes, trace_lines  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402

BRUSH = 60   # 筆が描いている時間の上限（秒）。計算が始まればすぐ終わる


def guide(size=(200, 300)):
    w, h = size
    im = Image.new("RGB", size, (238, 236, 230))
    d = ImageDraw.Draw(im)
    d.ellipse((w * .3, h * .1, w * .7, h * .37), fill=(240, 200, 180), outline=(60, 40, 40), width=3)
    d.rectangle((w * .33, h * .37, w * .67, h * .95), fill=(90, 120, 190), outline=(40, 40, 60), width=3)
    return im


class ProTracesWhileTheBrushDrawsTest(unittest.TestCase):
    def test_the_line_art_is_traced_while_the_detail_rough_is_drawn(self):
        started, seen, traced = threading.Event(), {}, []
        real, drawing = trace_lines.paths, threading.current_thread()

        def paths(raw, *args, **kw):
            if not args:   # 小さい絵を大きくしてなぞり直す内側の呼び出しは数えない
                traced.append(raw.tobytes())
                if threading.current_thread() is not drawing:   # 描く側の糸は筆を待っているので、なぞるのは別の糸
                    started.set()
            return real(raw, *args, **kw)

        class Painter(Rec):
            def paint(self, *args, **kw):
                super().paint(*args, **kw)
                return guide()

        painter = Painter()

        def brush(image):
            layer = image.info[phases.PHASE_TAG]["layer"]
            if layer == "描き込みラフ" and "while" not in seen:
                seen["while"] = started.wait(BRUSH)
                seen["count"] = len(traced)
            if layer == "線画":
                seen.setdefault("after", len(traced))
                painter.stop = True

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), patch.object(trace_lines, "paths", paths):
            pro_stop.draw(painter, "1girl, solo, red scarf", 7, (200, 300), Path(d) / "s", checks=Clean, prefer_quality=True, on_preview=brush)
        self.assertTrue(seen.get("while"), "筆が描き込みラフを描いている間に、線画のなぞりが始まらない")
        self.assertEqual(seen["after"], seen["count"], "先に作った線を使わずに、同じ絵をもう一度なぞっている")


class PlusTracesWhileTheBrushDrawsTest(unittest.TestCase):
    def run_plus(self, on_stage, inspected=None):
        class Painter:
            model = ""

            def paint(self, *args, **kw):
                return guide()

        with TemporaryDirectory() as d:
            plus_pipeline.run(Painter(), "1girl, solo", 7, (200, 300), Path(d), on_stage=on_stage,
                              be_inspected=inspected or (lambda im, requested, stop=None: plus_pipeline.Inspection(unknown=("試験",))))

    def test_the_next_lines_are_made_while_the_first_rough_is_drawn(self):
        started, seen = threading.Event(), []
        real = plus_pipeline.trace_progress

        def trace(*args, **kw):
            started.set()
            yield from real(*args, **kw)

        def brush(image, row):
            if row["numbers"].get("display_layer") == "構図ラフ":
                seen.append(started.wait(BRUSH))

        with patch.object(plus_pipeline, "trace_progress", trace):
            self.run_plus(brush)
        self.assertEqual(seen, [True], "筆が構図ラフを描いている間に、線画のなぞりが始まらない")

    def test_the_first_rough_does_not_wait_for_the_detail_lines(self):
        """構図ラフの筆は、描き込みラフの線（細部と調子）が出来るのを待たずに動き始める。線は 1 度に作った物と同じ"""
        made, seen, real = threading.Event(), [], rough_strokes._tone_lines

        def tone(*args, **kw):
            made.set()
            return real(*args, **kw)

        with patch.object(rough_strokes, "_tone_lines", tone):
            stages = plus_pipeline.sketch_progress(guide(), person=None)
            _image, rough, layer, _tool = next(stages)
            seen.append(made.is_set())
            rest = {name: ops for _i, ops, name, _t in stages}
        self.assertEqual("構図ラフ", layer)
        self.assertEqual([False], seen, "描き込みラフの線まで作り終えてから、最初の線を渡している")
        whole, _info = rough_strokes.pencil_plan(guide())
        self.assertEqual([s for s in whole if s["what"] not in phases.ROUGH_DETAIL_ONLY], rough)
        self.assertEqual([s for s in whole if s["what"] in phases.ROUGH_DETAIL_ONLY], rest["描き込みラフ"])

    def test_the_lines_wait_for_the_inspection_but_never_hold_the_brush(self):
        """線を引く順は検品の読んだ部位で決まるので、検品の間は始めない。検品が長引いても、筆が求めたら作る"""
        order, shown = [], threading.Event()
        real = plus_pipeline.trace_progress

        def trace(*args, **kw):
            order.append("なぞり")
            yield from real(*args, **kw)

        def inspected(image, requested, stop=None):
            shown.wait(BRUSH)
            return plus_pipeline.Inspection(unknown=("試験",))

        def brush(image, row):
            layer = row["numbers"].get("display_layer")
            if layer:
                order.append(layer)
            if layer == "線画":
                shown.set()

        with patch.object(plus_pipeline, "trace_progress", trace):
            self.run_plus(brush, inspected)
        self.assertLess(order.index("構図ラフ"), order.index("なぞり"), order)
        self.assertLess(order.index("なぞり"), order.index("線画"), order)

    def test_a_broken_trace_is_told_where_it_is_needed(self):
        def trace(*args, **kw):
            raise ValueError("なぞれない")
            yield

        shown = []
        with patch.object(plus_pipeline, "trace_progress", trace), self.assertRaisesRegex(ValueError, "なぞれない"):
            self.run_plus(lambda image, row: shown.append(row["numbers"].get("display_layer")))
        self.assertIn("構図ラフ", shown)


class OuterWeightIsMeasuredOnceTest(unittest.TestCase):
    def test_the_shape_is_measured_once_for_all_the_outer_lines(self):
        """清書の外の輪郭が何本あっても、形の外向きを測るのは 1 枚に 1 回。線は 1 本ずつ測ったときと同じ"""
        from scipy import ndimage
        size = (300, 300)
        rings = [[(x + 30 * a, y + 30 * b) for a, b in ((0, 0), (1, 0), (2, 0), (2, 1), (2, 2), (1, 2), (0, 2), (0, 1), (0, 0))]
                 for x in (20, 120, 220) for y in (20, 120, 220)]
        paper = Image.new("RGB", size, "white")
        real, real_weight, calls, lines = ndimage.distance_transform_edt, scene_strokes._outer_weight, [], []

        def measured(*args, **kw):
            calls.append(1)
            return real(*args, **kw)

        def weight(*args):
            lines.append(1)
            return real_weight(*args)

        with patch.object(ndimage, "distance_transform_edt", measured), patch.object(scene_strokes, "_outer_weight", weight):
            once = scene_strokes.ink(paper, rings, "gpen", major_count=9, reference=paper)
        with patch.object(scene_strokes, "_outer_weight", lambda *a: real_weight(*a[:5])):
            each = scene_strokes.ink(paper, rings, "gpen", major_count=9, reference=paper)
        self.assertGreater(len(lines), 3, "外の輪郭の線が無く、確かめになっていない")
        self.assertLess(len(calls), 2 * len(lines), "線 1 本ごとに同じ形を測り直している")
        self.assertEqual([s["points"] for s in once], [s["points"] for s in each])


if __name__ == "__main__":
    unittest.main()
