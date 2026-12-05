"""Pro モードで描いている間に、筆（atelier/paint/brush_reveal.py の Player）が途中の絵を追い続けるかを確かめる。

本物の模型の回は、偽の模型の試験と違い、1 回の描きに何分もかかり、途中の絵が何十枚も続けて届く。
筆の 1 回の運び（ノイズの多い途中の絵では何秒〜何十秒）より速く途中の絵が届くので、
前は筆が動いている間に届いた途中の絵を窓が全部捨て、線画の途中の様子が 1 枚しか画面に出なかった。
また、途中の絵を見せている所に描き上がった工程の絵が届くと、筆の途中で絵が途中の絵の最後の形に一度に入れ替わった。

窓・描き手（Studio）・工程（phases）は本物で、絵の模型と検品だけを偽物にする。偽の模型は、線画を描く 1 回で
途中のノイズの絵を続けて渡し、筆がその最新の 1 枚を描き始めるまで返さない（本物の何分もかかる 1 回の代わり）。
"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402

from tests import test_phases as TP  # noqa: E402
from tests import test_reveal_pro_only as RP  # noqa: E402
from tests.test_draw import wait_bg  # noqa: E402

PREVIEWS = 10     # 線画の 1 回で渡す途中の絵の数
WAIT_LAST = 90.0  # 最新の途中の絵を筆が描き始めるまで、偽の模型が返さずに待つ秒の上限


def noise(size, seed):
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 256, (size[1], size[0], 3), dtype=np.uint8), "RGB")


class SlowLinePainter(TP.Painter):
    """途中の絵を渡せる描き（線画）では、ノイズの途中の絵を PREVIEWS 枚、0.05 秒おきに渡し、
    筆が最後の 1 枚を描き始めるまで（started が立つまで）返さない。ほかの描きはすぐ返す"""

    def __init__(self):
        super().__init__()
        self.entered = threading.Event()
        self.gate = threading.Event()
        self.gate.set()
        self.sent = []            # 渡した途中の絵（id）
        self.started = threading.Event()
        self.waited = None        # 最後の途中の絵を筆が描き始めるまで待った秒（待ちきれなければ None）

    def paint(self, prompt, seed, on_step=None, **kw):
        pv = kw.get("on_preview")
        if pv is None or self.sent:
            return super().paint(prompt, seed, on_step=on_step, **{k: v for k, v in kw.items() if k != "on_preview"})
        size = kw.get("size") or (64, 96)
        for i in range(PREVIEWS):
            im = noise(size, seed * 100 + i)
            self.sent.append(id(im))
            self.last = im
            pv(im)
            time.sleep(0.05)
        t0 = time.time()
        if self.started.wait(WAIT_LAST):
            self.waited = time.time() - t0
        return super().paint(prompt, seed, on_step=on_step, **{k: v for k, v in kw.items() if k != "on_preview"})

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        return self.paint(prompt, seed, on_step=on_step, base=image, strength=strength, size=image.size, on_preview=on_preview)


class LinePreviewsReachBrushTest(RP.Base):
    """線画の途中の絵が筆の運びより速く届いても、筆は捨てずに最新の途中の絵まで描き進める"""
    painter_class = SlowLinePainter

    def test_latest_preview_is_drawn_after_the_current_stroke(self):
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        from atelier.app.settings import PRECISE
        from atelier.paint import brush_reveal as br
        w = self.w
        self.way(PRECISE)
        C, _ = TP.checks(False)
        ps = [mock.patch.object(w, "_keep_original", lambda x: x),
              mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        ps += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k))) for k in ("request", "body", "points", "pose")]
        ps += [mock.patch.object(phases.Checks, "hands", staticmethod(RP.hands_on_figure()))]
        starts = []
        start = br.Player._start
        painter = self.painter

        def spy_start(player, before, after, keep):
            starts.append((id(after), bool(keep)))
            if keep and getattr(painter, "last", None) is after:
                painter.started.set()
            return start(player, before, after, keep)
        ps.append(mock.patch.object(br.Player, "_start", spy_start))
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        w.mode.setCurrentIndex(0)
        w.entry.setText("1girl, red scarf")
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        QTest.mouseClick(w.button, Qt.LeftButton)
        end = time.time() + 900
        while w.thread is not None and time.time() < end:
            self.pump(50)
        self.assertIsNone(w.thread, "Pro モードの回が終わらない")
        wait_bg(self.qapp, w)
        self.assertEqual(self.failed, [])
        self.assertEqual(len(painter.sent), PREVIEWS, "線画で途中の絵を渡していない（試験の組み立ての誤り）")
        kept = [a for a, keep in starts if keep and a in painter.sent]
        self.assertTrue(painter.started.is_set(),
                        f"筆が動いている間に届いた途中の絵を捨て、最新の途中の絵を描かなかった（描き始めた途中の絵 {len(kept)} 枚）")
        self.assertGreaterEqual(len(kept), 2, "線画の途中の絵を 1 枚しか筆で描いていない")
        self.assertLess(len(kept), PREVIEWS, "途中の絵を 1 枚ずつ全部並べた（待つのは最新の 1 枚だけのはず）")
        # 回のあとは、置いた絵がそのまま見える（重ね絵が残らない）
        player = w._phase_player
        player.timer.setInterval(1)
        self.wait(lambda: not player.active(), "筆の見せ方が終わらない", 300)
        self.pump(30)
        self.assertFalse(RP.overlay_on(w))
        self.assert_canvas_is(Image.open(w.images[-1]), "Pro モードの回の結果")


class PlayerQueueTest(RP.Base):
    """Player の待ち行列: 途中の絵は最新の 1 枚だけ待たせ、描き上がった絵が届いたら古い途中の絵を捨てる。
    途中の絵の運びを打ち切るときは、画面に見えている所から描き上がった絵へ移る"""
    painter_class = SlowLinePainter

    def player(self):
        from atelier.paint.brush_reveal import Player
        p = Player(self.w.canvas)
        self.addCleanup(p.finish)
        return p

    def wait_drawing(self, p, why):
        self.wait(lambda: p.plan is not None and 0.05 < p.t < 0.9, why, 60)

    def test_only_latest_preview_waits(self):
        size = self.w.canvas.size_px()
        white = Image.new("RGB", size, "white")
        p = self.player()
        a, b, c = noise(size, 1), noise(size, 2), noise(size, 3)
        p.show(white, a, keep=True)
        self.assertTrue(p.active())
        p.show(None, b, keep=True)
        p.show(None, c, keep=True)
        self.assertEqual([(id(x), k) for x, k in p._pending], [(id(c), True)], "途中の絵を全部並べた（最新の 1 枚だけを待たせる）")
        done = ImageChops.invert(white)
        p.show(None, done, keep=False)
        # 描き上がった絵が届いたら、待っていた途中の絵は捨て、今の途中の絵の運びを打ち切って描き上がった絵へ移る
        self.assertEqual(list(p._pending), [])
        self.assertIs(p.final, done)
        self.assertFalse(p.keep)

    def test_cut_starts_from_what_is_on_screen(self):
        from atelier.paint import brush_reveal as br
        size = self.w.canvas.size_px()
        white = Image.new("RGB", size, "white")
        befores = []
        real = br.Plan

        def spy_plan(before, after, *a, **k):
            befores.append(before)
            return real(before, after, *a, **k)
        with mock.patch.object(br, "Plan", spy_plan):
            p = self.player()
            a = noise(size, 7)
            p.show(white, a, keep=True)
            self.wait_drawing(p, "途中の絵の運びが始まらない")
            self.pump(50)
            done = ImageChops.invert(white)
            p.show(None, done, keep=False)
            self.wait(lambda: len(befores) >= 2, "描き上がった絵の運びが始まらない", 30)
        start = np.asarray(befores[-1].convert("RGB"))
        self.assertFalse(np.array_equal(start, np.asarray(a)),
                         "途中の絵の最後の形から描き上がった絵へ移った（筆の途中で絵が一度に入れ替わる）")
        self.assertFalse(np.array_equal(start, np.asarray(white)), "筆が描き込んだ所を捨てて、白から描き直した")


class StepCountTest(unittest.TestCase):
    """直しを飛ばして要る工程が減っても、今の工程の番号が要る工程の数を超えない"""

    def test_number_never_exceeds_need(self):
        from tests.test_editing import app
        app()
        from atelier.panels.activity_panel import ActivityPanel
        panel = ActivityPanel()
        panel.begin("1girl", "新規")
        panel.status("工程 50/51「仕上げ／確かめる 遠近の収束」（直し 1 回）: 見る物: 縮めて見る")
        panel.status("工程 52/52「仕上げ／直す 手」（直し 1 回）: 手 1: 指が 6 本")
        panel.status("要る工程 52→51")
        i, n, _name = panel.phase
        self.assertLessEqual(i, n, f"工程 {i}/{n} と、今の工程が要る工程の数を超えた")
        self.assertIn("工程 51/51", panel.state.text())


if __name__ == "__main__":
    unittest.main()
