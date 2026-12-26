"""Plus の線画・清書の確かめと、線にする所の無い絵（#627・#401 の続き）。

- 線画か清書が確かめ（stage_check）に落ちたら、線のストロークから描き直して確かめ直す。それでも通らなければ、次の工程を始めずに
  未完了として止める。前は、ストロークの記録があれば白紙の絵でも次の工程へ進んだ
- 線にする所がどこにも無い絵（真っ白・1 色・霧のようになだらかな絵）は、線画と清書を飛ばして塗りから仕上げまで描く。
  前は「線の工程が出ませんでした」と、絵全体が途中で終わった"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import plus_pipeline as plus  # noqa: E402
from tests import test_plus_replay_failure as replay_tests  # noqa: E402
from tests.test_proposals import Flow  # noqa: E402

SIZE = (120, 160)
COLORS = ["塗り", "影", "明暗", "ハイライト", "仕上げ"]


def box():
    im = Image.new("RGB", SIZE, (243, 234, 220))
    ImageDraw.Draw(im).rectangle((27, 30, 94, 135), fill=(176, 109, 88), outline=(30, 22, 20), width=3)
    return im


def fog(size=SIZE):
    """上から下へなだらかに変わり、模型の絵のような細かいむらだけがある、線も面の境も無い絵"""
    t = np.linspace(0, 1, size[1])[:, None, None]
    grain = np.random.default_rng(1).normal(0, 1.5, (size[1], size[0], 3))
    return Image.fromarray(np.uint8(np.array((226, 229, 233)) * (1 - t) + np.array((205, 210, 215)) * t + grain))


def stroke(tool, what="輪郭"):
    return {"tool": tool, "color": (20, 20, 20), "width": 3.0, "what": what, "points": [(20, 30, .8), (60, 80, .9), (90, 130, .7)]}


class Painter:
    model = "fake"

    def __init__(self, image):
        self.image = image

    def paint(self, *_a, **_k):
        return self.image.copy()


def run(image, trace=None):
    rows, frames, said = [], {}, []

    def on_stage(im, row):
        rows.append(row["numbers"].get("display_layer") or row["phase"])
        frames[rows[-1]] = im
    with TemporaryDirectory() as folder:
        try:
            got = plus.run(Painter(image), "a picture", 7, image.size, Path(folder), trace=trace, say=said.append,
                           on_stage=on_stage, be_inspected=lambda *_a: plus.Inspection())
            return got, None, rows, frames, said
        except plus.PlusReplayIncomplete as error:
            return None, error, rows, frames, said


def lines(line, clean):
    """線画と清書を (絵, ストローク) で出す trace"""
    def trace(_im, _stop):
        yield *line, "線画", "pen"
        yield *clean, "清書", "gpen"
    return trace


class PlusLineGateTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        self.qapp = QApplication.instance() or QApplication([])
        self.blank = Image.new("RGB", SIZE, "white")
        from atelier.paint.stroke_render import render
        self.drawn = render([stroke("pen")], SIZE)

    def test_a_blank_line_stage_is_redrawn_from_its_strokes(self):
        """ストロークはあるのに絵が白紙の清書は、ストロークから描き直してから塗りへ進む"""
        got, error, rows, frames, _said = run(box(), lines((self.drawn, [stroke("pen")]), (self.blank, [stroke("gpen")])))
        self.assertIsNone(error)
        self.assertEqual(rows[-2 - len(COLORS):-2], COLORS)
        self.assertLess(np.asarray(frames["清書"].convert("L")).min(), 128, "白紙の清書のまま次の工程へ進んだ")
        self.assertFalse([d for d in got["review"]["defects"] if "清書" in d], got["review"]["defects"])

    def test_shade_strokes_are_taken_out_of_the_line_stage(self):
        """影の斜線が混ざった線画は、斜線だけを除いて描き直す"""
        got, error, rows, frames, _said = run(box(), lines(
            (self.drawn, [stroke("pen"), stroke("pen", "影の斜線")]), (self.drawn, [stroke("gpen")])))
        self.assertIsNone(error)
        self.assertEqual(frames["線画"].tobytes(), self.drawn.tobytes())
        self.assertFalse([d for d in got["review"]["defects"] if "線画" in d], got["review"]["defects"])

    def test_a_line_stage_that_cannot_be_mended_stops_before_the_next(self):
        """描き直しても線の出ない線画・清書では止まり、次の工程を始めない。前の工程の絵を途中として渡す"""
        nothing = dict(stroke("pen"), color=(255, 255, 255))   # 描いても見えない線
        for at, trace in (("線画", lines((self.blank, [nothing]), (self.drawn, [stroke("gpen")]))),
                          ("清書", lines((self.drawn, [stroke("pen")]), (self.blank, [nothing])))):
            with self.subTest(at):
                got, error, rows, _frames, said = run(box(), trace)
                self.assertIsNotNone(error, "確かめに落ちたまま最後まで進んだ")
                self.assertIsNone(got)
                self.assertIn(at, str(error))
                self.assertIn("線がありません", str(error))
                self.assertFalse([name for name in rows if name in COLORS + ([at, "清書"] if at == "線画" else [at])], rows)
                self.assertTrue([line for line in said if at in line and "進まず" in line], said)
                if at == "清書":
                    self.assertEqual(error.partial.tobytes(), self.drawn.tobytes())

    def test_a_picture_without_any_line_is_painted_to_the_end(self):
        """線にする所の無い絵は、線画と清書を飛ばして仕上げまで描き、飛ばしたことを残す"""
        for name, image in (("白", Image.new("RGB", SIZE, "white")), ("灰色", Image.new("RGB", SIZE, (128, 128, 128))), ("霧", fog())):
            with self.subTest(name):
                got, error, rows, _frames, _said = run(image)
                self.assertIsNone(error, str(error))
                self.assertEqual([r for r in rows if r in COLORS], COLORS)
                self.assertEqual(got["image"].tobytes(), image.tobytes())
                self.assertTrue([n for n in got["left"] if "線画と清書" in n], got["left"])
                # 1 色だけの絵は、何も描かれていない絵かもしれない。できあがりとして黙って渡さない
                self.assertEqual(bool([d for d in got["review"]["defects"] if "1 色" in d]), name != "霧")


class PlusLinelessWindowTest(Flow):
    configure = replay_tests.PlusReplayFailure.configure

    def test_lineless_pictures_are_finished_and_saved(self):
        """窓の経路（筆の再生・確定・保存）でも、線の無い絵を仕上げまで描いて保存する"""
        for name, image in (("白", Image.new("RGB", (160, 224), "white")), ("霧", fog((160, 224)))):
            with self.subTest(name):
                _guide, _calls, stages = self.configure()
                self.painter.paint = lambda *_a, **_k: image.copy()
                self.said.clear()
                self.draw("minimal subject")
                self.assertFalse([s for s in self.said if "未完了" in s], self.said)
                self.assertEqual(stages[-5:], COLORS)
                self.assertEqual(len(self.w.batch), 1, "描いた絵が保存されていない")
                with Image.open(self.w.batch[0]) as saved:
                    self.assertEqual(saved.convert("RGB").tobytes(), image.tobytes())


if __name__ == "__main__":
    unittest.main()
