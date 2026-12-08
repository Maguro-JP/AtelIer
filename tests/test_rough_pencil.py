"""ラフ画を模型が鉛筆（頼みに画材の指定があればその画材）で描くこと（B-144）。

v0.1.25〜v0.1.29 はラフ画を模型がラフの画材の言葉で描いていた（v0.1.28:atelier/ai/phases.py:660）。v0.1.30 で
白紙から描くのをやめ、土台から機械で抜いたラフ（rough_from）だけにしたので、ラフ画の工程で模型が鉛筆で描かなくなり、
頼みの画材の指定もラフ画に効かなくなった。白紙から描くと灰色の紙に破線の絵になり土台と別の構図になったので、
抜いたラフを下敷きに 1 回だけ描き重ねる形で戻す。ここでは偽の描き手で、呼ぶ順と回数と言葉と守りを確かめる。
"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests.test_phases import Painter, hand_only_checks  # noqa: E402

PROMPT = "1girl, red scarf"


class RefinePainter(Painter):
    """描き重ねのできる偽の描き手。呼んだ順に (種類, 言葉, 種, 強さ) を残す。ラフの言葉の描き重ねは線を少し濃くする"""

    wash = False   # True なら、ラフの描き重ねが紙を灰色にする（白紙から描いた v0.1.29 までの壊れ方）

    def __init__(self):
        super().__init__()
        self.trace = []

    def paint(self, prompt, seed, on_step=None, **kw):
        self.trace.append(("paint", prompt, seed, kw.get("strength"), kw.get("base") is not None))
        return super().paint(prompt, seed, on_step=on_step, **kw)

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.trace.append(("refine", prompt, seed, strength, image.convert("RGB").tobytes()))
        from PIL import Image, ImageChops
        if strength == phases.REFINE and "sketch" in prompt:
            if self.wash:   # 線の消えた灰色の紙（色合わせでは戻らない）
                return Image.new("RGB", image.size, (150, 150, 150))
            return ImageChops.subtract(image.convert("RGB"), image.convert("RGB").point(lambda v: 12 if v < 250 else 0))
        return image.convert("RGB").copy()


class RoughPencilTest(unittest.TestCase):
    def run_draw(self, painter, prompt):
        said, shown = [], []

        def say(text):
            said.append(text)
            painter.trace.append(("say", text))

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", say=say,
                              checks=hand_only_checks(bad_times=0), on_preview=shown.append)
        return got, said, shown

    @staticmethod
    def rough_phase(calls):
        """最初の土台描画からラフ画の内部処理の終了までに模型へ渡った呼び出し"""
        start = next(k for k, c in enumerate(calls) if c[0] == "paint")
        end = next(k for k, c in enumerate(calls) if c[0] == "say" and c[1].startswith("ラフ画を直接描きました"))
        return [c for c in calls[start:end] if c[0] != "say"]

    def test_pro_figure_reviews_the_pencil_marks_it_actually_drew(self):
        from atelier.ai import rough_strokes
        from atelier.bench.phase_bench import DrawChecks
        from atelier.paint.stroke_render import render

        size = (64, 96)
        strokes = [{"tool": "pencil", "color": (40, 40, 40), "width": 4.0, "what": "肩から胴",
                    "points": [(12, 25, 0.85), (28, 18, 0.9), (42, 25, 0.85), (46, 60, 0.85)]}]
        expected = render(strokes, size).tobytes()
        shown, measured = [], []

        class Checks(DrawChecks):
            @staticmethod
            def request(image, prompt):
                measured.append(image.convert("RGB").tobytes())
                return {"readable": True, "missing": [], "extra": [], "people": []}

        painter = RefinePainter()

        def say(text):
            painter.trace.append(("say", text))

        with TemporaryDirectory() as tmp, mock.patch.object(
                rough_strokes, "plan", return_value=(strokes, {"source": "parts", "drawn": ["肩から胴"], "unread": {}})):
            result = phases.draw(painter, PROMPT, 5, size, Path(tmp), checks=Checks,
                                 only_draw=True, prefer_quality=True, say=say, on_preview=shown.append)
            with Image.open(Path(tmp) / "layer-03-ラフ.png") as saved_rough:
                self.assertEqual(saved_rough.tobytes(), expected)
        self.assertEqual([call[0] for call in self.rough_phase(painter.trace)], ["paint"])
        self.assertIn(expected, measured)
        rough = next(img for img in shown if img.info[phases.PHASE_TAG]["phase"] == "ラフ画")
        self.assertEqual(rough.tobytes(), expected)
        self.assertEqual(rough.info[phases.PHASE_TAG]["strokes"], strokes)
        self.assertTrue(next(row for row in result["phases"] if row["phase"] == "ラフ画")["numbers"]["rough"]["pencil"])
        self.assertTrue(any(img.info[phases.PHASE_TAG]["phase"] == "アタリ" for img in shown))
        draw_stages = [call for call in painter.trace if call[0] == "paint" or call[0] == "refine"]
        self.assertEqual([(stage[0], stage[1]) for stage in draw_stages], [("paint", PROMPT)])
        base_start = next(i for i, call in enumerate(painter.trace)
                          if call[0] == "say" and "「下塗り／描く」" in call[1])
        next_phase = next(i for i in range(base_start + 1, len(painter.trace))
                          if painter.trace[i][0] == "say" and painter.trace[i][1].startswith("工程 "))
        self.assertFalse(any(call[0] in ("paint", "refine") for call in painter.trace[base_start:next_phase]))
        tags = {im.info[phases.PHASE_TAG]["phase"]: im.info[phases.PHASE_TAG] for im in shown}
        for phase, tool in (("線画", "pen"), ("清書", "gpen")):
            self.assertTrue(tags[phase]["strokes"])
            self.assertEqual({line["tool"] for line in tags[phase]["strokes"]}, {tool})

    def test_ink_trace_keeps_a_continuous_line_at_a_junction(self):
        import numpy as np
        from atelier.ai.figure_ink import _chains

        mask = np.zeros((20, 20), dtype=bool)
        mask[2:18, 8] = True
        mask[9, 8:15] = True
        mask[1, 1] = True   # A speck is not a line.
        paths = list(_chains(mask))
        self.assertEqual(paths[0], [(y, 8) for y in range(2, 18)])
        self.assertEqual(len(paths), 2)
        self.assertEqual(set(paths[1]), {(9, x) for x in range(8, 15)})

    def test_figure_ink_uses_supported_color_edges_and_omits_construction_axes(self):
        from PIL import ImageDraw
        from atelier.ai import figure_ink

        raw = Image.new("RGB", (128, 128), (200, 70, 70))
        ImageDraw.Draw(raw).rectangle((35, 20, 91, 102), fill=(60, 141, 70))
        draft = Image.new("RGB", raw.size, "white")
        draw = ImageDraw.Draw(draft)
        draw.rectangle((35, 20, 91, 102), outline="gray", width=3)
        draw.line((63, 21, 63, 101), fill="gray", width=3)
        paths, major = figure_ink.paths(raw, draft)
        self.assertGreater(major, 0)
        self.assertTrue(any(min(x for x, _ in chain) < 37 for chain in paths))
        self.assertFalse(any(58 < x < 68 and 30 < y < 92 for chain in paths for x, y in chain))

    def test_flat_colors_do_not_merge_figure_parts_with_similar_colors(self):
        import numpy as np
        from PIL import ImageDraw
        from skimage import segmentation
        from atelier.ai import scene_strokes

        a, b = (148, 92, 73), (167, 103, 81)
        reference = Image.new("RGB", (80, 80), a)
        ImageDraw.Draw(reference).rectangle((40, 0, 79, 79), fill=b)
        labels = np.ones((80, 80), dtype=np.uint8)
        labels[:, 40:] = 2
        with mock.patch.object(segmentation, "felzenszwalb", return_value=np.zeros((80, 80), dtype=np.int32)):
            paint, count = scene_strokes.flat_color(reference, reference.size, stop=lambda: None, parts=labels)
        self.assertEqual(count, 2)
        self.assertEqual(paint.getpixel((25, 20)), a)
        self.assertEqual(paint.getpixel((60, 20)), b)

    def test_figure_base_paint_keeps_small_pupils(self):
        from PIL import ImageDraw
        from atelier.ai import scene_strokes

        reference = Image.new("RGB", (768, 1152), "#c2b4a5")
        draw = ImageDraw.Draw(reference)
        draw.ellipse((300, 100, 468, 315), fill=(233, 192, 161))
        pigment = (39, 26, 37)
        pupils = (350, 418)
        for x in pupils:
            draw.ellipse((x - 13, 170, x + 13, 190), fill=(250, 246, 237))
            draw.ellipse((x - 3, 177, x + 3, 183), fill=pigment)
        paint, _ = scene_strokes.flat_color(reference, reference.size, stop=lambda: None, figure=True)
        for x in pupils:
            self.assertLess(max(paint.getpixel((x, 180))), 90)

    def test_figure_detail_keeps_matching_marks_out_of_the_face(self):
        import numpy as np
        from PIL import ImageDraw
        from atelier.ai import figure_ink, scene_strokes
        from atelier.paint.stroke_render import render

        painting = Image.new("RGB", (160, 160), (70, 140, 50))
        reference = painting.copy()
        marks = ImageDraw.Draw(reference)
        for x in (42, 101):
            marks.line((x, 68, x + 15, 78), fill=(20, 144, 110), width=3)
        parts = np.full((160, 160), 4, np.uint8)
        parts[:, 85:] = 11
        allowed = figure_ink.detail_area(parts)
        strokes = scene_strokes.detail_strokes(reference, painting, allowed=allowed)
        self.assertEqual(len(strokes), 1)
        result = render(strokes, painting.size, paper=painting)
        self.assertNotEqual(result.getpixel((50, 74)), painting.getpixel((50, 74)))
        self.assertEqual(result.crop((85, 0, 160, 160)).tobytes(), painting.crop((85, 0, 160, 160)).tobytes())

    def test_pro_requested_medium_uses_rendered_tools_after_the_foundation(self):
        from atelier.bench.phase_bench import NoChecks

        for medium, tool in (("watercolor", "watercolor"), ("colored pencil", "color_pencil"),
                             ("g-pen", "gpen")):
            with self.subTest(medium=medium), TemporaryDirectory() as tmp:
                painter = RefinePainter()
                shown = []
                prompt = f"{PROMPT}, {medium}"
                phases.draw(painter, prompt, 5, (64, 96), Path(tmp), checks=NoChecks,
                            only_draw=True, prefer_quality=True, on_preview=shown.append)
                models = [call for call in painter.trace if call[0] in ("paint", "refine")]
                self.assertEqual([(call[0], call[1]) for call in models], [("paint", prompt)])
                by_phase = {image.info[phases.PHASE_TAG]["phase"]: image.info[phases.PHASE_TAG] for image in shown}
                for phase in ("ラフ画", "線画", "清書"):
                    self.assertEqual(by_phase[phase]["tool"], tool)
                    self.assertTrue(by_phase[phase]["strokes"])
                    self.assertEqual({line["tool"] for line in by_phase[phase]["strokes"]}, {tool})
                self.assertEqual(by_phase["アタリ"]["tool"], "color_pencil")

    def test_pro_keeps_the_same_foundation_on_redo_and_records_added_words(self):
        from atelier.bench.phase_bench import NoChecks

        painter = RefinePainter()
        seen, shown = [], []

        def confirm(i, phase, image, row):
            first = phase not in seen
            seen.append(phase)
            if first and phase == "ラフ画":
                return phases.REDO
            if first and phase == "清書":
                return phases.WORDS, "blue ribbon"
            return phases.GO

        with TemporaryDirectory() as tmp:
            result = phases.draw(painter, PROMPT, 5, (64, 96), Path(tmp), checks=NoChecks,
                                 only_draw=True, prefer_quality=True, confirm=confirm, on_preview=shown.append)
        calls = [call for call in painter.trace if call[0] in ("paint", "refine")]
        self.assertEqual([call[0] for call in calls], ["paint"])
        self.assertEqual(seen.count("ラフ画"), 2)
        self.assertEqual(seen.count("アタリ"), 1)
        self.assertIn("blue ribbon", result["request_words"])
        self.assertIn("追加指示の反映を確認できていない: blue ribbon", result["left"])
        self.assertFalse(result["complete"])

    def test_rough_phase_overdraws_once_with_pencil_after_the_base(self):
        painter = RefinePainter()
        got, _said, _shown = self.run_draw(painter, PROMPT)
        inside = self.rough_phase(painter.trace)
        self.assertEqual(inside[0][:2], ("paint", PROMPT))   # 土台は頼みの言葉そのまま（語を足さない・変えない）
        self.assertFalse(inside[0][4])
        pencil = f"{PROMPT}, {phases.ROUGH_WORDS}"
        overs = [c for c in inside if c[0] == "refine" and c[1] == pencil and c[3] == phases.REFINE]
        self.assertEqual(len(overs), 1, inside)   # 描き重ねは 1 回だけ（描き直しの輪にしない）
        self.assertEqual(len(inside), 2, inside)   # ラフ画で模型を呼ぶのは土台と鉛筆の 2 回だけ
        # アタリの下描きは、ラフ画の絵に描き重ねる（同じ絵に同じ描き重ねを 2 度しない）
        same = [c for c in painter.trace if c[0] == "refine" and c[1] == pencil and c[2] == overs[0][2] and c[3] == phases.REFINE]
        self.assertEqual(len({c[4] for c in same}), len(same), "同じ絵に同じ描き重ねをしている")
        row = next(r for r in got["history"] if r["phase"] == "ラフ画")
        self.assertIn(pencil, row["words"])
        self.assertTrue(row["numbers"]["rough"]["drawn"])
        self.assertTrue(row["numbers"]["rough"]["adopted"])
        self.assertEqual(row["numbers"]["brush"], "pencil")

    def test_rough_picture_goes_to_the_rough_layer_with_the_pencil(self):
        painter = RefinePainter()
        _got, _said, shown = self.run_draw(painter, PROMPT)
        first = next(im for im in shown if im.info.get(phases.PHASE_TAG, {}).get("phase") == "ラフ画")
        tag = first.info[phases.PHASE_TAG]
        self.assertEqual((tag["layer"], tag["tool"]), ("ラフ画", "pencil"))

    def test_medium_in_the_request_draws_the_rough_with_that_medium(self):
        painter = RefinePainter()
        prompt = "1girl, red scarf, watercolor"
        got, _said, shown = self.run_draw(painter, prompt)
        inside = self.rough_phase(painter.trace)
        self.assertEqual(inside[0][:2], ("paint", prompt))
        water = f"{prompt}, {phases.WATERCOLOR_WORDS}"
        self.assertEqual([c[1] for c in inside if c[0] == "refine"], [water])
        row = next(r for r in got["history"] if r["phase"] == "ラフ画")
        self.assertEqual(row["numbers"]["brush"], "watercolor")
        tag = next(im for im in shown if im.info.get(phases.PHASE_TAG, {}).get("phase") == "ラフ画").info[phases.PHASE_TAG]
        self.assertEqual((tag["layer"], tag["tool"]), ("ラフ画", "watercolor"))

    def test_grey_overdraw_is_not_taken_and_the_extracted_rough_is_kept(self):
        painter = RefinePainter()
        painter.wash = True
        bases = []
        orig = pt.rough_from

        def spy(image):
            out = orig(image)
            bases.append(out)
            return out

        with mock.patch.object(pt, "rough_from", spy):
            got, said, shown = self.run_draw(painter, PROMPT)
        row = next(r for r in got["history"] if r["phase"] == "ラフ画")
        self.assertTrue(row["numbers"]["rough"]["drawn"])
        self.assertFalse(row["numbers"]["rough"]["adopted"])
        first = next(im for im in shown if im.info.get(phases.PHASE_TAG, {}).get("phase") == "ラフ画")
        # 見せるラフ画は、鉛筆のストロークを白い紙に描いた絵（F97）。採らなかった灰色の描き重ねも、土台から抜いた線の絵も見せない。
        # 抜いたラフは内側の下描きとして残る（下の、同じ描き重ねを 2 度しない確かめが見る）
        from atelier.paint import stroke_render
        strokes = first.info[phases.PHASE_TAG].get("strokes")
        self.assertTrue(strokes, "ラフ画の印にストロークが無い")
        self.assertEqual(first.tobytes(), stroke_render.render(strokes, first.size).tobytes())
        self.assertNotEqual(first.convert("RGB").tobytes(), Image.new("RGB", first.size, (150, 150, 150)).tobytes())
        self.assertTrue(bases, "土台から抜いたラフを作っていない")
        self.assertTrue(any(t.startswith("ラフ画: ") for t in said), said)
        # アタリの下描きは、採らなかった描き重ね（同じ抜いたラフ・同じ言葉・同じ種・同じ強さ）をもう一度しない
        pencil = f"{PROMPT}, {phases.ROUGH_WORDS}"
        same = [c for c in painter.trace if c[0] == "refine" and c[1] == pencil and c[2] == 5 and c[3] == phases.REFINE]
        self.assertEqual(len(same), 1, [c[:4] for c in painter.trace if c[0] != "say"])


if __name__ == "__main__":
    unittest.main()
