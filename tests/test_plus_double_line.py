"""Plus の工程を筆で描く間と描き終わりに、同じ線が少しずれて 2 本に見えないこと。

前は清書の筆の間、下の線画が元の濃さのまま残り、少しずれた清書の線と並んで 2 本に見えた。
筆の途中の絵を置く仮のレイヤーは工程の名前を使うので、同じ名前のレイヤーが 2 枚にならないことも見る。
"""
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageChops, ImageDraw

from atelier.ai.engine import STOP
from atelier.ai.plus_pipeline import Inspection
from atelier.app.settings import PLUS
from atelier.app.window.image_convert import qimage_to_pil
from tests.test_proposals import Flow, choose

SIZE = (160, 224)
INK_Y = 112      # 清書と下敷きの線の高さ
SKETCH_Y = 104   # 線画の線の高さ（清書と少しずれる。人の下描きと同じ）
WIDTH = 5


def doubled(image, *, dark=128, gap=8):
    """濃い線の帯が、細い隙間（gap 画素以下）を挟んでもう 1 本並ぶ所の数（縦と横の並び）。"""
    ink = np.asarray(image.convert("L")) < dark
    count = 0
    for lines in (ink.T, ink):
        for line in lines:
            runs = np.flatnonzero(np.diff(np.concatenate(([0], line.astype(np.int8), [0]))))
            starts, ends = runs[0::2], runs[1::2]
            count += int(np.sum((starts[1:] - ends[:-1]) <= gap))
    return count


def line(y, color=(0, 0, 0)):
    frame = Image.new("RGB", SIZE, "white")
    ImageDraw.Draw(frame).line((20, y, 140, y), fill=color, width=WIDTH)
    return frame


def ops(y, tool):
    return [{"what": "線", "tool": tool, "color": (0, 0, 0), "width": WIDTH,
             "points": [(20, y, 1.0), (80, y, 1.0), (140, y, 1.0)]}]


def trace(_reference, stop=lambda: None, **_kw):
    stop()
    yield line(SKETCH_Y, (4, 4, 4)), ops(SKETCH_Y, "pen"), "線画", "pen"
    yield line(INK_Y), ops(INK_Y, "gpen"), "清書", "gpen"


class PlusDoubleLine(Flow):
    def run_plus(self):
        self.addCleanup(STOP.clear)
        w = self.w
        choose(w, PLUS)
        w.feature_tour = lambda *_: None
        w._ok_batch = lambda: True
        guide = Image.new("RGB", SIZE, "white")
        draw = ImageDraw.Draw(guide)
        draw.rectangle((20, INK_Y + 4, 140, 190), fill="#7fa0c8")
        draw.line((20, INK_Y, 140, INK_Y), fill=(0, 0, 0), width=WIDTH)
        self.painter.paint = lambda *_a, **_k: guide.copy()
        w.size_pick.addItem("160x224", guide.size)
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        canvas = w.canvas
        player = w._player()
        player.timer.setInterval(0)
        stages, frames, names, ends = [], [], [], []
        run = w.show_phase_work

        def stage(img, tag):
            stages.append(tag["layer"])
            return run(img, tag)

        def frame():
            frames.append((stages[-1], qimage_to_pil(canvas.flatten()).convert("RGB")))
            names.append((stages[-1], [layer.name for layer in canvas.layers]))

        w.show_phase_work = stage
        canvas.replay_frame_changed.connect(frame)
        canvas.replay_finished.connect(
            lambda: ends.append((stages[-1], qimage_to_pil(canvas.flatten()).convert("RGB"))))
        with patch("atelier.ai.plus_pipeline.trace_progress", trace), \
                patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("fixture",))):
            self.draw("minimal subject")
        player.finish()
        return guide, stages, frames, names, ends

    def test_no_shifted_second_line_while_brushing_or_at_the_end(self):
        guide, stages, frames, names, ends = self.run_plus()
        # 0.1.236 から Plus も塗りのあとに影・明暗・ハイライトをそれぞれのレイヤーに筆で描く
        self.assertEqual(stages, ["構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "塗り", "影", "明暗", "ハイライト", "仕上げ"])
        self.assertEqual(doubled(line(INK_Y)), 0)
        self.assertGreater(doubled(ImageChops.darker(line(SKETCH_Y), line(INK_Y))), 0,
                           "数え方が 2 本の線を見つけられない")
        self.assertEqual([s for s, _ in ends], stages)
        self.assertTrue(any(s == "清書" for s, _ in frames), "清書を筆で描いていない")
        # ラフ画とアタリは鉛筆の探りの線を重ねる下描きで、線画を置くと薄くなり清書で隠れる。2 本に見えてはいけないのは線画から後
        bad = [(s, doubled(im)) for s, im in frames + ends if s not in ("構図ラフ", "アタリ") and doubled(im)]
        self.assertEqual(bad, [], "線が少しずれて 2 本に見える")
        final = qimage_to_pil(self.w.canvas.flatten()).convert("RGB")
        self.assertEqual(doubled(final), 0)
        self.assertEqual(final.tobytes(), guide.tobytes())
        for stage, layer_names in names:
            self.assertEqual(len(layer_names), len(set(layer_names)), (stage, layer_names))
        layer_names = [layer.name for layer in self.w.canvas.layers]
        self.assertEqual(len(layer_names), len(set(layer_names)), layer_names)
