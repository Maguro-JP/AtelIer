"""「新規」で全く違う絵を頼んだら、前の絵に重ねずに白紙から描くことを、窓の経路で確かめる。

決まり: 全く違う絵は白紙から描く。描く仕事を始めるときに、キャンバスを描く大きさの白紙にし、前の絵（保存先ごと）は
元に戻すの 1 手に積む。AI モードは描いている間も白紙のままで、仕上がった絵を 1 回で置く。Pro モードの筆は白紙を出発点にする。
絵を 1 枚も置かずに終わった回（失敗した・止めた）は、利用者が白紙に何も描いていなければ前の絵へ自動で戻す。
「ラフから」「直す」はキャンバスの絵を元にする描き方なので、白紙にしない。

前は、キャンバスに前の絵を残したまま新しい絵を描いていき、途中の絵が前の絵の上に重なって上書きのように見えた。
絵の模型と言葉の模型は偽物にし、画面の無い窓（offscreen）で、押した所から置かれる所までを通す。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from tests import test_layout_entrances as LE  # noqa: E402
from tests import test_layout_while_drawing as LW  # noqa: E402
from tests import test_phases as TP  # noqa: E402
from tests import test_reveal_pro_only as RP  # noqa: E402
from tests.test_draw import wait_bg, wait_idle  # noqa: E402

PREV = (20, 160, 40)   # 前の絵の色（白紙に残っていないかを色で見る）


def previous_picture(size=(80, 60)) -> Image.Image:
    im = Image.new("RGB", size, PREV)
    ImageDraw.Draw(im).ellipse((10, 10, size[0] - 10, size[1] - 10), fill=(30, 30, 200))
    return im


def is_white(im: Image.Image) -> bool:
    a = np.asarray(im.convert("RGB"))
    return bool(a.min() >= 250)


def has_prev(im: Image.Image) -> bool:
    """前の絵の色の画素が 1 つでも残っているか"""
    a = np.asarray(im.convert("RGB")).astype(int)
    return bool((np.abs(a - np.array(PREV)).sum(axis=2) < 12).any())


class FailPainter(LW.GatePainter):
    """門で待ったあと、boom が立っていれば描けずに落ちる偽の模型"""
    boom = False

    def paint(self, prompt, seed, on_step=None, **kw):
        got = super().paint(prompt, seed, on_step=on_step, **kw)
        if self.boom:
            raise RuntimeError("偽の模型が描けませんでした")
        return got


class Base(RP.Base):
    painter_class = FailPainter

    def setUp(self):
        super().setUp()
        w = self.w
        self.prev_path = self.open_picture(previous_picture(), "prev.png")
        w.project_path, w.source_path = str(self.d / "prev.atelier"), str(self.prev_path)
        self.prev_size = w.canvas.size_px()
        self.prev_layers = len(w.canvas.layers)
        self.prev_undo = len(w.canvas.undo_stack)
        self.want = tuple(w.size_pick.currentData())

    def assert_previous(self, what: str):
        """キャンバスが前の絵（大きさ・画素・保存先）に戻っている"""
        w = self.w
        self.assertEqual(w.canvas.size_px(), self.prev_size, what)
        self.assertTrue(has_prev(RP.flat(w)), f"{what}: 前の絵の画素が無い")
        self.assertEqual(w._files_now(), (str(self.d / "prev.atelier"), str(self.prev_path)), f"{what}: 保存先が前の絵の物でない")

    def assert_blank_while_drawing(self, what: str):
        w = self.w
        self.assertEqual(w.canvas.size_px(), self.want, f"{what}: 描く大きさの白紙になっていない")
        self.assertTrue(is_white(RP.flat(w)), f"{what}: キャンバスが白紙でない（前の絵が残っている）")
        self.assertFalse(has_prev(RP.on_screen(w)), f"{what}: 画面に前の絵の画素が見えている")
        self.assertEqual(w._files_now(), (None, None), f"{what}: 前の絵の保存先が残っている")


class AiModeTest(Base):
    def test_draws_from_blank_and_undo_goes_back(self):
        w = self.w
        frames = len(w.recorder.frames)
        self.start()
        self.assert_blank_while_drawing("AI モードで描いている途中")
        # 途中の絵が窓に届いた（タイムラプスに残った）のを見てから確かめる。届く前に見ると、出していないように見えるだけになる
        self.wait(lambda: len(w.recorder.frames) > frames, "途中の絵が窓に届いていない")
        self.assertFalse(RP.overlay_on(w), "AI モードの途中の絵を重ね絵で出している（仕上がった絵を 1 回で置く）")
        self.assertTrue(is_white(RP.on_screen(w)), "AI モードで描いている間の画面が白紙でない")
        undo_while = len(w.canvas.undo_stack)
        self.finish()
        self.assertEqual(self.failed, [])
        self.assertEqual(RP.center(RP.flat(w)), RP.DONE)
        self.assertEqual(len(w.canvas.undo_stack), undo_while + 1, "仕上がった絵を 1 回で置いていない")
        self.assertFalse(has_prev(RP.flat(w)), "描き終えた絵に前の絵が残っている")
        self.assertNotIn("絵", [layer.name for layer in w.canvas.layers], "前の絵のレイヤーが残っている")
        self.assertIsNone(w.project_path, "前の絵の作業ファイルの道が残っている（保存すると新しい絵で上書きする）")
        w.canvas.set_tool("pen")
        w.shared["undo"].trigger()
        self.qapp.processEvents()
        self.assertTrue(is_white(RP.flat(w)), "元に戻すの 1 回目で白紙に戻らない")
        self.assertIsNone(w.project_path)
        w.shared["undo"].trigger()
        self.qapp.processEvents()
        self.assert_previous("元に戻すの 2 回目")

    def test_failed_turn_goes_back_to_the_previous_picture(self):
        w = self.w
        self.start()
        self.assert_blank_while_drawing("落ちる回の途中")
        self.painter.boom = True
        self.painter.gate.set()
        wait_idle(self.qapp, w, 120)
        wait_bg(self.qapp, w)
        self.assertTrue(self.failed, "偽の模型が落ちていない")
        self.assert_previous("描けなかった回のあと")
        self.assertEqual(len(w.canvas.undo_stack), self.prev_undo, "白紙にした 1 手が元に戻すに残っている")

    def test_failed_turn_keeps_lines_drawn_on_the_blank(self):
        w = self.w
        self.start()
        cx, cy = self.want[0] // 2, self.want[1] // 2
        w.canvas.draw_stroke([(cx - 40, cy), (cx + 40, cy)], color="#000000", size=8)
        self.painter.boom = True
        self.painter.gate.set()
        wait_idle(self.qapp, w, 120)
        wait_bg(self.qapp, w)
        self.assertTrue(self.failed)
        self.assertEqual(w.canvas.size_px(), self.want, "白紙に描いた線ごと前の絵へ戻した")
        self.assertFalse(is_white(RP.flat(w)), "白紙に描いた線が消えた")
        w.canvas.set_tool("pen")
        for _ in range(2):
            w.shared["undo"].trigger()
            self.qapp.processEvents()
        self.assert_previous("線を描いた白紙から元に戻す 2 回")

    def test_stopped_turn_goes_back_to_the_previous_picture(self):
        w = self.w
        self.start()
        self.assert_blank_while_drawing("止める回の途中")
        w.stop()
        self.qapp.processEvents()
        self.assert_previous("止めたあと")
        self.assertFalse(RP.overlay_on(w))
        self.assertEqual(len(w.canvas.undo_stack), self.prev_undo)

    def test_rough_and_fix_keep_the_canvas(self):
        w = self.w
        w.mode.setCurrentIndex(1)   # ラフから
        w.entry.setText("1girl, red scarf")
        self.start(text="")
        self.assertEqual(w.canvas.size_px(), self.prev_size, "ラフから描く回でキャンバスを替えた")
        self.assertTrue(has_prev(RP.flat(w)), "ラフから描く回で前の絵を消した")
        self.finish()
        self.assertEqual(self.failed, [])
        self.open_picture(previous_picture(), "prev2.png")
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        path = QPainterPath()
        path.addRect(QRectF(10, 10, 30, 20))
        n = w.canvas.redpen.add_shape(path)
        w.canvas.redpen.set_text(n, "笑顔に")
        self.start(text="")
        self.assertEqual(w.job_kind, "fix")
        self.assertTrue(has_prev(RP.flat(w)), "直す回で前の絵を消した")
        self.finish()
        self.assertEqual(self.failed, [])


class ProModeTest(Base):
    painter_class = LE.GatePhasePainter

    def test_pro_brush_starts_from_blank(self):
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        from atelier.app.settings import PRECISE
        from atelier.paint import brush_reveal as br
        w = self.w
        self.way(PRECISE)
        C, _ = TP.checks(False)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k))) for k in ("request", "body", "points", "pose", "hands")]
        befores = []
        show = br.Player.show

        def spy(player, before, after, keep=False, max_seconds=None):
            befores.append(before.copy() if before is not None else None)
            return show(player, before, after, keep, max_seconds)
        patches.append(mock.patch.object(br.Player, "show", spy))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.start()
        self.assert_blank_while_drawing("Pro モードで描いている途中")
        self.painter.gate.set()
        end = time.time() + 600
        while w.thread is not None and time.time() < end:
            self.pump(50)
        self.assertIsNone(w.thread, "Pro モードの回が終わらない")
        wait_bg(self.qapp, w)
        self.assertEqual(self.failed, [])
        self.assertTrue(befores, "筆で見せていない")
        self.assertIsNotNone(befores[0])
        self.assertTrue(is_white(befores[0]), "Pro モードの筆の出発点が白紙でない（前の絵から描き込んでいる）")
        self.assertFalse(any(b is not None and has_prev(b) for b in befores), "筆の出発点に前の絵が入っている")
        player = w._phase_player
        player.timer.setInterval(1)
        self.wait(lambda: not player.active(), "筆の見せ方が終わらない", 300)
        self.assertFalse(has_prev(RP.flat(w)), "描き終えた絵に前の絵が残っている")
        self.assertIsNone(w.project_path)


if __name__ == "__main__":
    unittest.main()
