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
        # Pro の試験は way() で出力を小さくするので、その選択後の寸法で確かめる。
        self.want = tuple(w.size_pick.currentData())
        C, _ = TP.checks(False)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k))) for k in ("request", "body", "points", "pose", "hands")]
        befores = []
        show = br.Player.show

        def spy(player, before, after, keep=False, max_seconds=None, **kw):
            # kw は工程の画材（tool）など。受け取らないと工程の絵の筆が TypeError で落ち、控えに残らなかった
            befores.append(before.copy() if before is not None else None)
            return show(player, before, after, keep, max_seconds, **kw)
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



class WorkKeyTest(Base):
    """白紙にする 1 手は、前の絵の作業の鍵（work_key）ごと積む。履歴から出した絵のように鍵を持つ絵の上で描き始め、
    前の絵へ戻ったとき（描けなかった・止めた・元に戻す）に鍵も戻ることを見る。
    前は鍵を外してから積んでいたので、戻った前の絵に描いた線が絵ごとの作業に残らず、出し直すと消えていた"""

    def setUp(self):
        super().setUp()
        self.w.work_opened(str(self.prev_path))

    def assert_key_back(self, what: str):
        from atelier.files import work_keep as workkeep
        w = self.w
        self.assertEqual(w.work_key, str(self.prev_path), f"{what}: 前の絵の作業の鍵が戻らない")
        w.canvas.draw_stroke([(10, 30), (70, 30)], color="#000000", size=6)
        w.work_save(wait=True)
        self.assertIsNotNone(workkeep.read(str(self.prev_path)), f"{what}: 前の絵に描いた線が絵ごとの作業に残らない")

    def test_failed_turn_gives_the_key_back(self):
        w = self.w
        self.start()
        self.painter.boom = True
        self.painter.gate.set()
        wait_idle(self.qapp, w, 120)
        wait_bg(self.qapp, w)
        self.assertTrue(self.failed)
        self.assert_previous("描けなかった回のあと")
        self.assert_key_back("描けなかった回のあと")

    def test_undo_twice_gives_the_key_back(self):
        w = self.w
        self.start()
        self.finish()
        self.assertEqual(self.failed, [])
        w.canvas.set_tool("pen")
        for _ in range(2):
            w.shared["undo"].trigger()
            self.qapp.processEvents()
        self.assert_previous("元に戻す 2 回")
        self.assert_key_back("元に戻す 2 回")

    def test_menu_new_blank_undo_gives_the_key_back(self):
        w = self.w
        w.new_blank(*self.want)
        self.assertIsNone(w.work_key)
        w.canvas.set_tool("pen")
        w.shared["undo"].trigger()
        self.qapp.processEvents()
        self.assert_previous("メニューの「新規」を元に戻したあと")
        self.assert_key_back("メニューの「新規」を元に戻したあと")


class SelectModeTest(Base):
    def draw_proposals(self):
        from atelier.app.settings import SELECT
        w = self.w
        w.work_opened(str(self.prev_path))
        self.way(SELECT)
        w.proposal_spin.setValue(2)
        self.start()
        self.finish()
        self.wait(lambda: getattr(w, "_pick_box", None) is not None and w._pick_box.ready() >= 1, "案が出ない")
        self.assert_blank_while_drawing("案を選んでいる間")

    def test_none_adopted_goes_back_with_the_key(self):
        from atelier.panels.proposal_dialog import NONE
        w = self.w
        self.draw_proposals()
        w._on_pick(NONE, None)
        self.qapp.processEvents()
        self.assert_previous("どの案も採用しなかったあと")
        self.assertEqual(w.work_key, str(self.prev_path), "どの案も採用しなかったあと、作業の鍵が外れた")

    def test_other_job_closing_the_pick_box_goes_back(self):
        """選ぶ窓を開いたまま加工などを始めると、窓はどれも採用しなかった扱いで片付く（_dismiss_pick）。
        そのときも白紙を前の絵へ戻す。戻さないと、加工が前の絵ではなく白紙に掛かった"""
        w = self.w
        self.draw_proposals()
        w._dismiss_pick()
        self.qapp.processEvents()
        self.assertIsNone(getattr(w, "_pick_box", None))
        self.assert_previous("ほかの作業で選ぶ窓が片付いたあと")
        self.assertIsNone(getattr(w, "_blank_turn", None), "白紙の控えが残っている")
        self.assertEqual(len(w.canvas.undo_stack), self.prev_undo, "白紙にした 1 手が元に戻すに残っている")


class HoldPhasePainter(TP.Painter):
    """Pro モードの偽の模型。paint の hold_at 回目から門で待つ（それより前の工程は描ける）。mem_at 回目は落ちる"""
    hold_at = 1
    mem_at = 0

    def __init__(self):
        super().__init__()
        self.entered = threading.Event()
        self.gate = threading.Event()
        self.stop = False
        self.n = 0

    def paint(self, prompt, seed, on_step=None, **kw):
        from atelier.ai.engine import STOP, Stopped
        self.n += 1
        if self.n == self.mem_at:
            raise RuntimeError("偽の模型が途中で落ちました")
        if self.n >= self.hold_at:
            self.entered.set()
            while not self.gate.wait(0.02):
                if self.stop is True or STOP.is_set():
                    raise Stopped("止めました")
        return super().paint(prompt, seed, on_step=on_step, **kw)


class ProStopAndResumeTest(Base):
    painter_class = HoldPhasePainter

    def setUp(self):
        super().setUp()
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        from atelier.app.settings import PRECISE
        from atelier.paint import brush_reveal as br
        w = self.w
        self.way(PRECISE)
        # Pro の試験は way() で出力を小さくするので、その選択後の寸法で確かめる。
        self.want = tuple(w.size_pick.currentData())
        C, _ = TP.checks(False)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k))) for k in ("request", "body", "points", "pose", "hands")]
        self.befores = []
        show = br.Player.show
        befores = self.befores

        def spy(player, before, after, keep=False, max_seconds=None, **kw):
            # kw は工程の画材（tool）など。受け取らないと工程の絵の筆が TypeError で落ち、控えに残らなかった
            befores.append(before.copy() if before is not None else None)
            return show(player, before, after, keep, max_seconds, **kw)
        patches.append(mock.patch.object(br.Player, "show", spy))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_stop_before_anything_is_shown_goes_back(self):
        """キャンバスに何も置く前（土台を描いたあと、ラフ画の描き重ねの模型を待っている間）に止めたら、前の絵へ戻し、
        止めた所までの絵（土台から抜いたラフ。前の版でこの場面に置いていた絵と同じ物）は隠したレイヤーに置く。
        前は白紙のまま残し、知らせには「キャンバスは元のままです」と出ていた。隠したレイヤーは元に戻すの 1 手として積み、
        その 1 回で前の絵のまま隠したレイヤーだけが外れる（前の版と同じ）。ラフ画を模型が描き重ねるようになって（B-144）
        この場面で工程の絵がまだ無くなり、隠したレイヤーが置かれなくなっていた"""
        w = self.w
        notes = []
        orig = w.notify
        w.notify = lambda *a, **k: (notes.append(a), orig(*a, **k))[1]
        self.painter.hold_at = 2   # 土台（1 回目）を描いたあと、次に模型を呼ぶ所で待つ。2 回目（ラフ画の描き重ね）はまだ何もキャンバスに置く前
        self.start()
        # 模型の 2 回目で待っていることを見てから止める（時間で待つと、混んだ機械では土台を描く前に止めることがある）
        self.wait(lambda: self.painter.entered.is_set(), "この試験の前提: 2 回目の模型を呼ぶ所まで進んでいない")
        self.pump(400)
        self.assertIsNone(getattr(w, "_work_layer", None), "この試験の前提: まだ工程の絵がキャンバスに出ていない")
        self.assertEqual(w._pro_live(), {}, "この試験の前提: まだ Pro のレイヤーがキャンバスに無い")
        w.stop()
        self.qapp.processEvents()
        wait_idle(self.qapp, w, 60)
        wait_bg(self.qapp, w)
        self.assert_previous("絵が出る前に止めたあと")
        names = [layer.name for layer in w.canvas.layers]
        self.assertTrue(any(n.startswith("止めた所までの絵") for n in names), f"止めた所までの絵が隠したレイヤーに無い: {names}")
        self.assertIn("キャンバスは元のまま", str(notes[-1]))
        self.assertIn("隠したレイヤー", str(notes[-1]))
        self.assertLessEqual(len(w.canvas.undo_stack), self.prev_undo + 1, "何も置く前に止めた回で、元に戻すの手が 2 つ以上増えた")
        w.canvas.set_tool("pen")
        w.shared["undo"].trigger()
        self.qapp.processEvents()
        names = [layer.name for layer in w.canvas.layers]
        self.assert_previous("止めたあと元に戻す 1 回")
        self.assertFalse(any(n.startswith("止めた所までの絵") for n in names), "元に戻すの 1 回で隠したレイヤーが外れない")

    def test_stop_after_rough_keeps_the_look_and_goes_back_in_two_undos(self):
        """ラフ画をキャンバスに描いたあと、線画の前（アタリを描く模型を待っている間）に止めた回。
        白紙が変わっているので前の絵へは自動で戻さず、描けたラフ画をレイヤーに残し、止めた所までの絵は隠したレイヤーに置く。
        止めた瞬間の見え方（レイヤーの表示と不透明度）は変えない。前は線で終わる頼みの処理が通り、ラフ画を隠して「線画」のレイヤーを足した。
        元に戻すの手は、止めずに描き終えた回と同じ 2 つ（白紙にした手と、この回が描いた物の手）。描いた物の手を 1 回戻すと、
        この回が置いた物（Pro のレイヤーと隠したレイヤー）が全部消えて白紙に、もう 1 回で前の絵（大きさ・画素・保存先）に戻る。
        前は止めたときに手を 1 つ足していたので 3 手になり、1 回目では隠したレイヤーだけが消えてラフ画が残った"""
        w = self.w
        notes = []
        orig = w.notify
        w.notify = lambda *a, **k: (notes.append(a), orig(*a, **k))[1]
        # 土台（1 回目）とラフ画の描き重ね（2 回目。B-144）を描いたあと、次に模型を呼ぶ所（アタリ）で待つ。3 回目はまだ線画が出る前
        self.painter.hold_at = 3
        self.start()
        self.wait(lambda: "ラフ画" in w._pro_live(), "この試験の前提: ラフ画が工程のレイヤーに描かれていない")
        # アタリの模型を待つ所まで進んでから止める。ラフ画が窓に届いてすぐに止めると、描く側が工程の記録（progress.json）を
        # 書く前に止めることがあり、混んだ機械で「止めた所までの絵」が置かれずに落ちた（試験の待ち方の揺れ）
        self.wait(lambda: self.painter.entered.is_set(), "この試験の前提: アタリの模型を呼ぶ所まで進んでいない")
        self.assertNotIn("線画", w._pro_live(), "この試験の前提: まだ線画がキャンバスに出ていない")
        w._phase_player.finish()
        look = [(layer.name, layer.visible, round(layer.opacity, 3)) for layer in w.canvas.layers]
        w.stop()
        self.qapp.processEvents()
        wait_idle(self.qapp, w, 60)
        wait_bg(self.qapp, w)
        names = [layer.name for layer in w.canvas.layers]
        self.assertIn("ラフ画", names, "描けたラフ画のレイヤーが残っていない")
        self.assertFalse(has_prev(RP.flat(w)), "止めたあとに前の絵と描けたラフ画が混ざっている")
        self.assertTrue(any(n.startswith("止めた所までの絵") for n in names), f"止めた所までの絵が隠したレイヤーに無い: {names}")
        after = [(layer.name, layer.visible, round(layer.opacity, 3)) for layer in w.canvas.layers
                 if not layer.name.startswith(("止めた所までの絵", "工程 "))]
        self.assertEqual(after, look, "止めたときに、見えていたレイヤーの表示か不透明度が変わった（レイヤーが増えた・隠れた）")
        self.assertIn("ラフ画", str(notes[-1]))
        self.assertNotIn("キャンバスは元のまま", str(notes[-1]))
        w.canvas.set_tool("pen")
        steps = []
        while len(w.canvas.undo_stack) > self.prev_undo and len(steps) < 10:
            w.shared["undo"].trigger()
            self.qapp.processEvents()
            steps.append([layer.name for layer in w.canvas.layers])
            if len(steps) == 1:
                self.assertTrue(is_white(RP.flat(w)), "元に戻すの 1 手目で、この回の描いた物が残っている（白紙に戻らない）")
        self.assertEqual(len(steps), 2, f"止めたあと前の絵に戻るまでの元に戻すの手の数が 2 でない: {steps}")
        self.assertFalse(any(n.startswith("止めた所までの絵") for n in steps[0]), f"元に戻すの 1 手目で隠したレイヤーが外れない: {steps[0]}")
        self.assertNotIn("ラフ画", steps[0], f"元に戻すの 1 手目でラフ画のレイヤーが外れない: {steps[0]}")
        self.assert_previous("止めたあと元に戻す 2 手")

    def _pause_at(self, n: int):
        """n 回目の paint で落として一時停止させ、残った件を返す"""
        from atelier.files import pause_keep as pausekeep
        w = self.w
        old = pausekeep.ROOT
        pausekeep.ROOT = self.d / "pause"
        self.addCleanup(setattr, pausekeep, "ROOT", old)
        self.painter.mem_at = n
        self.start()
        self.painter.gate.set()
        wait_idle(self.qapp, w, 600)
        wait_bg(self.qapp, w)
        self.assertTrue(self.failed and "一時停止" in self.failed[-1], f"一時停止になっていない: {self.failed}")
        got = pausekeep.listing()
        self.assertTrue(got, "一時停止した回が残っていない")
        return got[0]["key"]

    def _finish_resumed(self):
        w = self.w
        end = time.time() + 600
        while w.thread is not None and time.time() < end:
            self.pump(50)
        self.assertIsNone(w.thread, "再開した回が終わらない")
        wait_bg(self.qapp, w)
        self.assertEqual(self.failed, [])
        self.assertTrue(self.befores, "筆で見せていない")
        self.assertFalse(any(b is not None and has_prev(b) for b in self.befores), "筆の出発点に前の絵が入っている")
        player = w._phase_player
        player.timer.setInterval(1)
        self.wait(lambda: not player.active(), "筆の見せ方が終わらない", 300)
        self.assertFalse(has_prev(RP.flat(w)), "描き終えた絵に前の絵が残っている")

    def test_resume_starts_the_brush_from_blank(self):
        """一時停止した回を再開するときも白紙から描く。一時停止で落ちた回は前の絵へ戻すので、白紙にしないまま再開すると、
        Pro モードの筆の出発点が前の絵になっていた。
        2 回目の模型（ラフ画の描き重ね。B-144）で落ちる回は、ラフ画をまだレイヤーに描いていないので、白紙のまま前の絵に戻る"""
        w = self.w
        key = self._pause_at(2)
        self.assertNotIn("ラフ画", [layer.name for layer in w.canvas.layers], "この試験の前提: ラフ画を描く前に落ちていない")
        self.assert_previous("ラフ画を描く前に一時停止したあと")
        self.failed.clear()
        self.befores.clear()
        # 再開時は、変更したサイズ欄ではなく一時停止した仕事の寸法を使う。
        w.size_pick.setCurrentIndex(0)
        self.assertNotEqual(tuple(w.size_pick.currentData()), self.want)
        self.assertTrue(w.resume_paused(key))
        self.assert_blank_while_drawing("再開して描いている途中")
        self._finish_resumed()
        self.assertTrue(is_white(self.befores[0]), "再開した回の筆の出発点が白紙でない（前の絵から描き込んでいる）")

    def test_resume_after_rough_continues_on_its_layers(self):
        """ラフ画をレイヤーに描いたあと（3 回目の模型、アタリで）落ちて一時停止した回は、白紙が変わっているので前の絵に戻らない。
        再開すると、白紙にせず、止める前のラフ画のレイヤーに続きを描く（B-142）。白紙にするとラフ画のレイヤーがキャンバスから外れ、
        止める前の工程の絵を捨てていた。前の絵（別の絵）は、再開した回の筆の出発点にも描き終えた絵にも入らない"""
        w = self.w
        key = self._pause_at(3)
        names = [layer.name for layer in w.canvas.layers]
        self.assertIn("ラフ画", names, "一時停止の前に描けたラフ画のレイヤーが無い")
        self.assertFalse(has_prev(RP.flat(w)), "一時停止したあとに前の絵と描けたラフ画が混ざっている")
        rough = next(layer for layer in w.canvas.layers if layer.name == "ラフ画")
        self.failed.clear()
        self.befores.clear()
        self.assertTrue(w.resume_paused(key))
        self.assertTrue(any(layer is rough for layer in w.canvas.layers), "再開でラフ画のレイヤーが外れた")
        self.assertFalse(has_prev(RP.on_screen(w)), "再開して描いている途中: 画面に前の絵の画素が見えている")
        self._finish_resumed()
        self.assertFalse(is_white(self.befores[0]), "再開した回の筆の出発点が、止める前のラフ画でなく白紙になった")
        self.assertEqual([layer.name for layer in w.canvas.layers].count("ラフ画"), 1, "ラフ画のレイヤーが 2 重になった")

    def test_resumed_run_goes_back_with_one_undo(self):
        """一時停止から再開して描き終えた回も、元に戻す 1 回で Pro のレイヤー（ラフ画・アタリ・線画・清書・塗り）が全部外れる。
        前は再開の _pro_reset で初めの 1 手の覚えが消え、描き終わりの置き換えが別の 1 手になったので、元に戻す 1 回では
        見えている絵が 1 画素も変わらず、Pro のレイヤーがそのまま残った（再開しない回は 1 回で外れる。_merge_pro_undo）"""
        from atelier.paint import pro_layers as pro
        w = self.w
        key = self._pause_at(3)
        self.assertIn("ラフ画", [layer.name for layer in w.canvas.layers], "この試験の前提: 一時停止の前にラフ画のレイヤーが無い")
        self.failed.clear()
        self.befores.clear()
        self.assertTrue(w.resume_paused(key))
        self._finish_resumed()
        kinds = set(pro.KINDS)
        self.assertTrue(kinds & {layer.name for layer in w.canvas.layers}, "この試験の前提: 描き終えた回に Pro のレイヤーが無い")
        w.canvas.set_tool("pen")
        w.shared["undo"].trigger()
        self.qapp.processEvents()
        left = [layer.name for layer in w.canvas.layers if layer.name in kinds]
        self.assertEqual(left, [], f"再開した回で、元に戻す 1 回のあとも Pro のレイヤーが残った: {[l.name for l in w.canvas.layers]}")


if __name__ == "__main__":
    unittest.main()
