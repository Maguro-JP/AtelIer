"""Plus の塗りで、筆を上げずに遠くへ跳ばない（ミミズのように細い筆が点々と走らない）ことを、本物の窓の経路で数える試験。

利用者の報告は「Plus の塗りでミミズが走る。筆を離しているか、入力が残っていないか」。Pro の塗り（ReplayJob）では再現しなかった
（tests/test_pro_paint_lifts_between_strokes.py）。Plus の塗り（plus_reveal.ColorReplay）は、筆を付けたまま見せずに運んでよい
距離を、いつも太い筆の半径（self.radius）の 2 倍で決めていた。細い所で形に合わせて細めた筆と、隙間を埋める細い筆（半径 0〜1 画素）も
同じなので、1 画素ほどの筆が見えている筆先から 30 画素近く離れた所へ見せずに移って置くことを繰り返した。細い筆の点が、筆を上げずに
点々と走って見えた。Plus の塗りは Canvas の tool_stroke_* を通らず、押したままの入力が残る経路は無い。

数えるもの（塗り・影・明暗の工程。窓の BrushPlayer が受け取った筆先と、その間に筆が置いた区切り（ColorReplay._dab）で数える）:
- 筆を上げていない間に跳んだ move: 画素を置いた区切りの始めが、筆の今の位置（見えている筆先か、同じコマで前に置いた区切りの終わり）
  から、その区切りの筆の幅（2 × 半径。1.5 画素より細い筆は 3 画素）より離れていた数。筆を上げたコマのあとは数えない
- ストロークの間に塗られた画素: 筆を上げたコマで見え方が変わった画素と、跳んだ区切りが置いた画素
どちらも 0 であることを確かめる。
"""
import math
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 描く様子は高速モード（16 倍）で流す。見るのは筆の動き・レイヤー・出来た絵で、速さではない

import numpy as np  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402

from tests.test_plus_fill_gaps import figure  # noqa: E402
from tests.test_proposals import Flow, choose  # noqa: E402

COLOR = ("塗り", "影", "明暗")


def grainy():
    """模型の絵に近づけるため、ぼかしと粒（±5）を入れた人物（色の境目にぼけた細い筋ができる）"""
    a = np.asarray(figure().filter(ImageFilter.GaussianBlur(1.0))).astype(np.int16)
    a = a + np.random.default_rng(7).integers(-5, 6, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


class PlusPaintLiftsBetweenStrokesTest(Flow):
    def test_brush_never_jumps_from_the_visible_tip_and_paints_nothing_between_strokes(self):
        from atelier.ai.plus_pipeline import Inspection
        from atelier.app.settings import PLUS
        from atelier.app.window.image_convert import qimage_to_pil

        guide = grainy()
        self.painter.paint = lambda *a, **kw: guide.copy()
        self.w.feature_tour = lambda *a: None
        self.w.size_pick.addItem("240x320 test", guide.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count() - 1)
        choose(self.w, PLUS)
        player = self.w._player()
        from atelier.paint.plus_reveal import ColorReplay
        tips, dabs = [], []
        shown_tip = player._tip
        put = ColorReplay._dab
        walk = ColorReplay.step

        def record_tip(pos, *a, **kw):
            tips.append(pos)
            return shown_tip(pos, *a, **kw)

        def record_dab(replay, start, end, radius, *a):
            before = int(replay._left.sum())
            placed = put(replay, start, end, radius, *a)
            if placed:
                dabs.append(("dab", start, end, radius, before - int(replay._left.sum())))
            return placed

        def record_step(replay):
            # 窓は 1 コマに筆の道のりの分だけ区切りを進める（brush_reveal.Player._paced_step）。筆の今の位置は、見せたコマの
            # 筆先だけでなく、コマの中で筆が通った区切りの筆先も含める
            tip = walk(replay)
            dabs.append(("tip", tip))
            return tip
        player._tip = record_tip
        for name, fake in (("_dab", record_dab), ("step", record_step)):
            patcher = patch.object(ColorReplay, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        # 区切りをコマごとに数えるので、_dab が画面の糸で同じコマに呼ばれる _paint で塗る（裏の糸で先に塗る _ahead は
        # _paint と同じコマを出す。tests/test_replay_frame_by_box.py）
        ahead = patch.object(ColorReplay, "AHEAD", False)
        ahead.start()
        self.addCleanup(ahead.stop)
        show = self.w.show_phase_work
        counts = {}

        def rgb():
            return np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB"))

        def watch(image, tag):
            got = show(image, tag)
            if tag["layer"] not in COLOR:
                while player.active():
                    player._tick()
                return got
            prev, pen = rgb(), None
            jumps = between = frames = 0
            while player.active():
                tips.clear()
                dabs.clear()
                player._tick()
                now = rgb()
                changed = int((now != prev).any(axis=2).sum())
                tip = tips[-1] if tips else None
                frames += 1
                for event in dabs:
                    if event[0] == "tip":
                        pen = None if event[1] is None else event[1][:2]
                        continue
                    _, start, end, radius, count = event
                    if pen is not None and math.dist(pen, start) > 2 * max(1.5, radius) + .5:
                        jumps += 1
                        between += count   # 上げずに跳んだ先で置いた画素
                    pen = end
                if tip is None:
                    between += changed   # 筆を上げている間に変わった画素
                    pen = None
                else:
                    pen = tip[:2]
                prev = now
            counts[tag["layer"]] = (jumps, between, frames)
            return got

        self.w.show_phase_work = watch
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("test",))):
            self.draw("still life")
        self.assertEqual(sorted(counts), sorted(COLOR), counts)
        for layer, (jumps, between, _frames) in counts.items():
            self.assertEqual((jumps, between), (0, 0), counts)
        # 筆を上げ直しても、描き終わりは採用した絵と 1 画素も違わない
        self.w._player().finish()
        with Image.open(self.w.batch[0]) as saved:
            self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes(),
                             saved.convert("RGB").tobytes())


if __name__ == "__main__":
    unittest.main()
