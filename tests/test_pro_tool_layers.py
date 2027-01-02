"""Pro モードの工程ごとの画材とレイヤー（利用者の設計、2026-12-05）を、本物の窓（offscreen の Window）で確かめる。

設計: 頼みに画材の指定が無ければ、構図ラフは鉛筆、アタリは色鉛筆（線とパースを引く）、線画は細いペン、清書は G ペン、
そのあと色（筆）で描く。工程ごとに新しいレイヤーを立て、下のレイヤーの不透明度を下げる。線画の前にレイヤーを白で塗らない。

描く側（atelier/ai/phases.py）が付ける印 {"phase", "no", "need", "total", "layer", "tool"} の付いた絵を順に渡し、数で確かめる:
- レイヤーが下から 構図ラフ・アタリ・線画・清書・塗り の順に 1 枚ずつ立ち、同じ工程の描き直しではレイヤーが増えない
- 清書は線画とは別のレイヤーで、清書を置くと線画・アタリ・構図ラフが薄くなり、構図ラフとアタリはその 1 回だけ隠す（消さない）。
  線画は清書の下敷きとして薄いまま残す（設計の表 atelier/ai/pro_design.py。確かめる間に隠して出すことはしない）
- アタリのレイヤーは色を残す（色鉛筆）。色を捨てるのは構図ラフ（鉛筆）だけ
- 工程の絵は手本としてだけ使い、印の tool の道具（鉛筆・色鉛筆・細いペン・G ペン・筆。頼みの画材が watercolor なら水彩の筆）で 1 本ずつ描く
- tool や layer の無い前の版の印でも落ちず、工程の名前から種類と画材を決める
- 描き終わりの絵も手本として、最後の工程の道具で近づける（なぞって見せない）。元に戻すは工程 1 つぶんが 1 手
- 拡散の途中の絵はなぞって見せない
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.paint import pro_layers as pro  # noqa: E402

import importlib.util  # noqa: E402
HAVE_SCIPY = importlib.util.find_spec("scipy") is not None   # 筆の運び（brush_reveal.Plan）は scipy で作る

W, H = 128, 192


def figure(width: int, color, perspective=False) -> Image.Image:
    """白い紙の上の線の絵。perspective はアタリのパースの線（消失点へ向かう線）を足す"""
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], outline=color, width=width)
    g.rectangle([35, 100, 93, 180], outline=color, width=width)
    if perspective:
        for x in (0, W - 1):
            g.line([(x, H - 1), (W // 2, 40)], fill=(40, 90, 220), width=1)
        g.line([(W // 2, 15), (W // 2, 180)], fill=(220, 60, 60), width=1)   # 中心線
    return im


def painted() -> Image.Image:
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], fill=(240, 200, 170), outline=(20, 20, 20), width=3)
    g.rectangle([35, 100, 93, 180], fill=(80, 90, 200), outline=(20, 20, 20), width=3)
    return im


# (工程の名前, 絵, レイヤー, 画材, 筆の名前)
SEQ = [("構図ラフ", figure(2, (150, 150, 150)), "構図ラフ", "pencil", "鉛筆"),
       ("アタリ", figure(2, (200, 60, 60), perspective=True), "アタリ", "color_pencil", "色鉛筆"),
       ("線画", figure(1, (30, 30, 30)), "線画", "pen", "細いペン"),
       ("清書", figure(4, (0, 0, 0)), "清書", "gpen", "G ペン"),
       ("下塗り", painted(), "塗り", "brush", "筆")]


def mad(a: Image.Image, b: Image.Image) -> float:
    x = np.asarray(a.convert("RGB").resize(b.size), np.float32)
    return float(np.abs(x - np.asarray(b.convert("RGB"), np.float32)).mean())


class ProToolLayersTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.tour_first = lambda *a, **k: False
        # 工程は Pro の既定の経路（道具で工程のレイヤーに 1 本ずつ描く。atelier/app/window/pro_tool_draw.py）で受ける。
        # 試験はコマを自分で進める
        self.w.PRO_TOOL_THREADED = False
        self.w.resize(1100, 760)
        self.w.show()
        self.qapp.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        q = getattr(self.w, "_pro_tool_queue", None)
        if q is not None:
            q.finish()
        self.w.thread = None
        self.w.dirty = False
        self.w.close()

    def flat(self) -> Image.Image:
        from atelier.app.window.image_convert import qimage_to_pil
        return qimage_to_pil(self.w.canvas.flatten())

    def layer(self, name):
        return next((l for l in self.w.canvas.layers if l.name == name), None)

    def pro_state(self):
        return [(l.name, round(l.opacity, 2), l.visible) for l in self.w.canvas.layers if l.name in pro.KINDS]

    def begin_run(self):
        """描いている途中の Pro モードの回にする（描く仕事・工程に分けて描いている）"""
        class FakeJob:
            phased = True
        w = self.w
        w.mode.setCurrentIndex(0)
        w._pro_reset()
        w.job = w._worker = FakeJob()
        w.thread = object()
        w.job_kind = "draw"

    def drain(self):
        from tests.test_pro_draw_with_tools import drain
        drain(self.w)
        self.qapp.processEvents()

    def strokes(self, act):
        """act の間に道具が筆で描いた筆の名前の一覧（消しゴムは除く）。線の工程は道具の経路（Canvas.tool_stroke_begin）、
        色の工程は replay_job.ReplayJob の筆が筆の丸で置く画素（pro_guard.replay_paint）で数える。
        前は tool_stroke_begin だけを見ていたので、色の工程で筆が塗っても「道具が動いていない」と数えた"""
        from atelier.paint import pro_guard
        from atelier.paint.canvas import Canvas
        got, real, real_replay = [], Canvas.tool_stroke_begin, pro_guard.replay_paint

        def spy(canvas, x, y, brush, *a, **k):
            if brush != "消しゴム":
                got.append(brush.replace(" ", ""))   # ブラシの欄の名前（「Gペン」）と道具の名前（「G ペン」）の空白をそろえる
            return real(canvas, x, y, brush, *a, **k)

        def spy_replay(*a, **k):
            got.append("筆")   # 色の工程の画材は筆だけ（pro_design の medium_of）
            return real_replay(*a, **k)
        with mock.patch.object(Canvas, "tool_stroke_begin", spy), mock.patch.object(pro_guard, "replay_paint", spy_replay):
            act()
        return got

    def send(self, phase, img, k, tag_extra=None, drop=()):
        """印の付いた工程の絵を、描いている途中の窓に渡す（Job の preview と同じ入口）。
        道具が描き終えるまで進め、線を引いた筆の名前を返す"""
        img = img.copy()
        row = next((r for r in SEQ if r[0] == phase), None)
        tag = {"phase": phase, "no": k, "need": len(SEQ), "total": k}
        if row is not None:
            tag.update(layer=row[2], tool=row[3])
        tag.update(tag_extra or {})
        for key in drop:
            tag.pop(key, None)
        img.info[phases.PHASE_TAG] = tag
        if self.w.thread is None:
            self.w.thread = object()   # 描いている間だけ受け取る

        def act():
            self.w.show_preview(img)
            self.drain()
        return self.strokes(act)

    def test_next_stage_keeps_opacity_set_in_layer_panel(self):
        w = self.w
        self.send(*SEQ[0][:2], 1)
        self.send(*SEQ[1][:2], 2)
        w.canvas.select(next(i for i, layer in enumerate(w.canvas.layers) if layer.name == "構図ラフ"))
        w.layer_panel.opacity.setValue(27)
        self.send(*SEQ[2][:2], 3)
        self.assertEqual(self.pro_state(),
                         [("構図ラフ", 0.27, True), ("アタリ", 0.4, True), ("線画", 1.0, True)])

    def test_updated_stage_keeps_visibility_set_in_layer_panel(self):
        from PySide6.QtCore import Qt

        w = self.w
        self.send(*SEQ[0][:2], 1)
        layer = self.layer("構図ラフ")
        w.canvas.select(next(i for i, other in enumerate(w.canvas.layers) if other is layer))
        row = w.layer_panel.list.currentItem()
        row.setCheckState(Qt.Unchecked)
        self.assertFalse(layer.visible)
        self.send(*SEQ[0][:2], 2)
        self.assertFalse(layer.visible)

    def test_each_phase_gets_its_own_layer_and_tool(self):
        """構図ラフ・アタリ・線画・清書・塗りの順に届くと、工程ごとに新しいレイヤーが立ち、その工程の道具で 1 本ずつ描く"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        w = self.w
        base = [l.name for l in w.canvas.layers]
        undo0 = len(w.canvas.undo_stack)
        states, brushes = {}, {}
        for k, (phase, img, _layer, _tool, _name) in enumerate(SEQ, 1):
            brushes[phase] = self.send(phase, img, k)
            states[phase] = self.pro_state()
            self.assertEqual([l.name for l in w.canvas.layers], base + [r[2] for r in SEQ[:k]], phase)
        self.assertEqual(states["アタリ"], [("構図ラフ", 0.4, True), ("アタリ", 1.0, True)])
        self.assertEqual(states["線画"], [("構図ラフ", 0.15, True), ("アタリ", 0.4, True), ("線画", 1.0, True)])
        # 清書: 線画とは別のレイヤー。線画を薄くし、アタリとラフ画を隠す
        # 清書を置くときは線画 0.3・アタリ 0.2・ラフ画 0.1（docs/knowledge/decisions.md 2026-12-05）
        self.assertEqual(states["清書"], [("構図ラフ", 0.1, False), ("アタリ", 0.2, False), ("線画", 0.3, True), ("清書", 1.0, True)])
        # 塗り: 清書の線を残す。ラフ画とアタリは清書のときに隠したまま、線画は薄いまま（消さない）
        self.assertEqual(states["下塗り"], [("構図ラフ", 0.1, False), ("アタリ", 0.2, False), ("線画", 0.3, True),
                                          ("清書", 1.0, True), ("塗り", 1.0, True)])
        # 色の工程で見えている絵は工程の絵に近い（道具で描いたので画素は同じにならない。色の差の平均で見る）
        self.assertLess(mad(self.flat(), SEQ[-1][1]), 12.0)
        # 線のレイヤーは線だけ（白で塗らない）。清書と線画は別の中身
        for name in ("構図ラフ", "アタリ", "線画", "清書"):
            self.assertGreater(pro.transparent_share(qimage_to_pil_rgba(self.layer(name).image)), 0.8, name)
        line = np.asarray(qimage_to_pil_rgba(self.layer("線画").image))[..., 3] > 0
        clean = np.asarray(qimage_to_pil_rgba(self.layer("清書").image))[..., 3] > 0
        self.assertGreater(int(clean.sum()), int(line.sum()) * 2)   # 清書の G ペンの線は線画の細いペンより太い
        # アタリは色鉛筆の線（色が残る）。ラフ画は鉛筆（芯の 1 色）
        atari = np.asarray(qimage_to_pil_rgba(self.layer("アタリ").image)).astype(np.int16)
        inked = atari[..., 3] > 128
        spread = (atari[..., :3].max(axis=2) - atari[..., :3].min(axis=2))[inked]
        self.assertGreater(int((spread > 100).sum()), 200, "アタリのレイヤーの色が消えている")
        rough = np.asarray(qimage_to_pil_rgba(self.layer("構図ラフ").image)).astype(np.int16)
        spread = (rough[..., :3].max(axis=2) - rough[..., :3].min(axis=2))[rough[..., 3] > 0]
        self.assertLessEqual(int(spread.max()), 2, "構図ラフのレイヤーに色がある")
        # 道具: 工程ごとに、その工程の道具で線を引く
        for phase, _img, _layer, _tool, name in SEQ:
            self.assertTrue(brushes[phase], f"{phase} で道具が動いていない")
            self.assertEqual(set(brushes[phase]), {name.replace(" ", "")}, phase)
        # 元に戻すは工程 1 つぶんが 1 手（docs/knowledge/decisions.md 2026-12-06）。工程の数だけ戻すと描く前の並びに戻る
        self.assertEqual(len(w.canvas.undo_stack) - undo0, len(SEQ))
        for _ in SEQ:
            w.canvas.undo()
        self.assertEqual([l.name for l in w.canvas.layers], base)

    def test_redraw_of_same_phase_reuses_its_layer(self):
        """清書の描き直し（同じ工程の絵がもう一度届く）は、清書のレイヤーを道具で描き直し、レイヤーを増やさない"""
        for k, row in enumerate(SEQ[:4], 1):
            self.send(row[0], row[1], k)
        count = len(self.w.canvas.layers)
        self.send("清書", figure(6, (0, 0, 0)), 5)
        self.assertEqual(len(self.w.canvas.layers), count)
        self.assertEqual([n for n, _o, _v in self.pro_state()], ["構図ラフ", "アタリ", "線画", "清書"])

    def test_old_tags_without_tool_or_layer(self):
        """tool の無い印（前の版の絵、一時停止の記録からの続き）でも落ちず、layer か工程の名前から種類と道具を決める"""
        got = {}
        got["構図ラフ"] = self.send("構図ラフ", SEQ[0][1], 1, drop=("tool",))
        got["アタリ"] = self.send("アタリ", SEQ[1][1], 2, drop=("tool", "layer"))
        got["線画"] = self.send("線画", SEQ[2][1], 3, drop=("tool", "layer"))
        got["清書"] = self.send("清書", SEQ[3][1], 4, drop=("tool", "layer"))
        got["影"] = self.send("影", SEQ[4][1], 5)
        self.assertEqual([n for n, _o, _v in self.pro_state()], ["構図ラフ", "アタリ", "線画", "清書", "影"])   # 影も自分のレイヤー（設計の表）
        want = {"構図ラフ": "鉛筆", "アタリ": "色鉛筆", "線画": "細いペン", "清書": "Gペン", "影": "筆"}
        for phase, name in want.items():
            self.assertEqual(set(got[phase]), {name.replace(" ", "")}, phase)
        self.assertEqual(pro.tool_of({"phase": "影"}), "brush")
        self.assertEqual(pro.tool_of({}), "brush")
        self.assertEqual(pro.kind_of({"phase": "清書"}), "清書")

    def test_requested_medium_names_the_brush(self):
        """頼みに画材の指定がある回は、線の工程の tool がその画材の名前（watercolor など）で届き、その道具で描く"""
        self.assertEqual(set(self.send("線画", SEQ[2][1], 1, tag_extra={"tool": "watercolor"})), {"水彩の筆"})
        self.assertEqual(set(self.send("清書", SEQ[3][1], 2, tag_extra={"tool": "pencil"})), {"鉛筆"})

    def test_progress_picture_is_not_traced(self):
        """Pro モードの拡散の途中の絵（工程の印の無い絵）は、なぞって見せない。キャンバスにも重ねず、道具も動かさない
        （道具の手本は工程の絵と描き終わりの絵だけ）"""
        import atelier.paint.brush_reveal as br
        w = self.w
        self.begin_run()
        img = figure(1, (30, 30, 30))
        img.info[phases.TOOL_TAG] = "pen"
        before = np.asarray(self.flat()).copy()
        with mock.patch.object(br.Player, "show", side_effect=AssertionError("途中の絵をなぞって見せた")):
            w.show_preview(img)
        self.qapp.processEvents()
        self.assertFalse(hasattr(w.canvas, "overlay"))
        q = getattr(w, "_pro_tool_queue", None)
        self.assertFalse(q is not None and q.active())
        self.assertTrue(np.array_equal(before, np.asarray(self.flat())))

    def _place_final(self, final):
        w = self.w
        path = self.d / "final.png"
        final.save(path)
        w.job_kind = "draw"
        w.mode.setCurrentIndex(0)
        w.place(str(path))
        w.thread = None   # 模型は描き終えた。道具は順番待ちの工程を描き終える
        self.drain()

    def _run(self, rows):
        self.begin_run()
        for k, row in enumerate(rows, 1):
            self.send(row[0], row[1], k)

    def test_final_is_drawn_with_the_last_phase_tool(self):
        """描き終わりの絵は手本としてだけ使い、最後に届いた工程の道具で近づける（色の工程なら筆、線で終わる頼みなら G ペン）。
        なぞって見せる見せ方（brush_reveal）は通らない"""
        import atelier.paint.brush_reveal as br
        self._run(SEQ)
        # 描き終わりの絵は最後の工程と違う所を持たせる。同じ絵だと、塗りの工程の画素合わせで既に手本どおりになっていて、
        # 描き足す所が無い（前は塗りの縁の画素が残り、同じ絵でも描き足していた）
        final = painted()
        final.paste((250, 120, 120), (40, 40, 60, 60))
        with mock.patch.object(br.Player, "show", side_effect=AssertionError("描き終わりの絵をなぞって見せた")):
            got = self.strokes(lambda: self._place_final(final))
        self.assertTrue(got)
        self.assertEqual(set(got), {"筆"})

    def test_final_of_line_ending_uses_gpen(self):
        self._run(SEQ[:4])
        got = self.strokes(lambda: self._place_final(figure(6, (0, 0, 0))))   # 清書（太さ 4）と違う線で終わる
        self.assertTrue(got)
        self.assertEqual(set(got), {"Gペン"})

    def test_final_keeps_the_clean_lines(self):
        """描き終わりの絵を置いても、清書のレイヤーは残り（見える）、見えている絵は最後の絵に近い。選んでいるのは塗り"""
        self._run(SEQ)
        final = painted()
        final.paste((250, 120, 120), (40, 40, 60, 60))
        self._place_final(final)
        # 清書は塗りの下に置き（decisions.md 2026-12-05 の順。線は下絵で色で消えてよい）、描き終えたあとも隠さない（0.1.308）
        self.assertEqual(self.pro_state(), [("構図ラフ", 0.1, False), ("アタリ", 0.2, False), ("線画", 0.3, True),
                                            ("清書", 1.0, True), ("塗り", 1.0, True)])
        self.assertLess(mad(self.flat(), final), 12.0)
        self.assertEqual(self.w.canvas.layers[self.w.canvas.current].name, "塗り")

    def test_final_after_shades_goes_to_its_own_finish_layer(self):
        """影・ハイライトのあとの描き終わりの絵は、一番上の「仕上げ」のレイヤーに筆で描く（工程ごとに別のレイヤー。
        _put_pro_final の final_kind と同じ）。前は一番上の色の工程（ハイライト）のレイヤーに描き足していた。
        ほかの工程のレイヤーの画素と、利用者の選んだレイヤーは変えない。画素は筆の経路だけが置く"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        w = self.w
        shadow = painted()
        ImageDraw.Draw(shadow).rectangle([35, 100, 60, 180], fill=(40, 45, 120))
        light = shadow.copy()
        ImageDraw.Draw(light).ellipse([80, 40, 92, 52], fill=(255, 250, 240))
        self._run(SEQ)
        self.send("影", shadow, len(SEQ) + 1, {"layer": "影", "tool": "brush"})
        self.send("ハイライト", light, len(SEQ) + 2, {"layer": "ハイライト", "tool": "brush"})
        # 利用者が影のレイヤーを選んでいる（前の絵のレイヤーは描き終わりの置き換えで外れるので、工程のレイヤーを選ぶ）
        w.canvas.select(next(i for i, l in enumerate(w.canvas.layers) if l.name == "影"))
        chosen = w.canvas.layers[w.canvas.current]
        before = {l.name: np.asarray(qimage_to_pil_rgba(l.image)).copy() for l in w.canvas.layers if l.name in pro.KINDS}
        final = light.copy()
        ImageDraw.Draw(final).rectangle([45, 130, 85, 160], fill=(230, 60, 60))
        with mock.patch.object(type(w), "_set_layer_image", side_effect=AssertionError("筆を通さずに画素を置いた")):
            got = self.strokes(lambda: self._place_final(final))
        self.assertTrue(got)
        self.assertEqual(set(got), {"筆"})
        names = [l.name for l in w.canvas.layers]
        self.assertIn("仕上げ", names)
        self.assertEqual(names[-1], "仕上げ")   # 仕上げは最後の工程で、一番上
        # 工程を進めても順は入れ替わらない（下から 線画・清書・塗り・影・ハイライト・仕上げ。decisions.md 2026-12-05 の順。
        # 0.1.306〜0.1.315 は色の工程のたびに清書を色のレイヤーの上へ動かし、影を立てると影が清書の上に乗った）
        self.assertEqual([n for n in names if n in pro.KINDS], ["構図ラフ", "アタリ", "線画", "清書", "塗り", "影", "ハイライト", "仕上げ"])
        self.assertEqual(sorted(before), sorted(n for n in names if n in pro.KINDS and n != "仕上げ"))
        for l in w.canvas.layers:
            if l.name in before:
                self.assertTrue(np.array_equal(np.asarray(qimage_to_pil_rgba(l.image)), before[l.name]), l.name)
        alpha = np.asarray(qimage_to_pil_rgba(self.layer("仕上げ").image))[..., 3]
        self.assertGreater(int((alpha > 0).sum()), 0)
        self.assertIs(w.canvas.layers[w.canvas.current], chosen)

    def test_undo_returns_to_the_picture_before_the_run(self):
        """元に戻すは工程 1 つぶんが 1 手。描き終わりまで全部戻すと描く前の絵に戻り、やり直すで描いた絵に戻る"""
        w = self.w
        base, before = [l.name for l in w.canvas.layers], self.flat()
        undo0 = len(w.canvas.undo_stack)
        self._run(SEQ)
        self._place_final(painted())
        steps = len(w.canvas.undo_stack) - undo0
        self.assertGreaterEqual(steps, len(SEQ))
        after = self.flat()
        for _ in range(steps):
            w.canvas.undo()
        self.assertEqual([l.name for l in w.canvas.layers], base)
        self.assertLess(mad(self.flat(), before), 1.0)
        for _ in range(steps):
            w.canvas.redo()   # やり直すで描いた絵に戻る
        self.assertEqual([n for n, _o, _v in self.pro_state()], ["構図ラフ", "アタリ", "線画", "清書", "塗り"])
        self.assertLess(mad(self.flat(), after), 1.0)

    def test_line_ending_puts_last_lines_on_clean_layer(self):
        """線で終わる頼みで清書まで描いた回: 最後の線は清書のレイヤーに道具で描き、アタリ・構図ラフは隠し、線画は薄いまま残す。塗りは作らない"""
        self._run(SEQ[:4])
        final = figure(5, (0, 0, 0))
        self._place_final(final)
        self.assertEqual(self.pro_state(), [("構図ラフ", 0.1, False), ("アタリ", 0.2, False), ("線画", 0.3, True),
                                            ("清書", 1.0, True)])
        self.assertLess(mad(self.flat(), final), 12.0)


    def _lit(self):
        """影とハイライトの工程の絵（下塗りの絵に、暗い面と明るい点を足した物）"""
        shadow = painted()
        ImageDraw.Draw(shadow).rectangle([35, 100, 60, 180], fill=(40, 45, 120))
        light = shadow.copy()
        ImageDraw.Draw(light).ellipse([80, 40, 92, 52], fill=(255, 250, 240))
        return shadow, light

    def _hide(self, name):
        layer = self.layer(name)
        layer.visible = False
        self.w.canvas.rebuild()
        return layer

    def test_mend_layer_name_does_not_collide_after_one_was_deleted(self):
        """直しのレイヤーを 1 枚消したあとの直しは、残っている直しのレイヤーと同じ名前にならず、残りの物も追跡に残る。
        前は枚数で番号を決めたので、「直し」を消すと次の直しが今ある「直し2」と同じ名前で立ち、覚えが上書きされた（B-570）"""
        w = self.w
        self._run(SEQ)
        first = w._tool_mend_layer("塗り", w._run_layers())
        second = w._tool_mend_layer("塗り", w._run_layers())
        for gone, kept in ((first, [second]), (self.layer("塗り"), [second])):
            w.canvas.layers[:] = [x for x in w.canvas.layers if x is not gone]   # 利用者がレイヤーの欄で消した
            made = w._tool_mend_layer("塗り", w._run_layers())
            live = w._run_layers()
            for x in kept + [made]:
                self.assertTrue(any(x is v for v in live.values()), f"{x.name} が追跡から外れた")
            names = [x.name for x in w.canvas.layers]
            self.assertEqual(len(names), len(set(names)), names)
            self.assertGreater(names.index(made.name), names.index(second.name))   # 新しい直しは前の直しの上

    def test_hidden_phase_layer_stays_tracked_under_its_own_name(self):
        """利用者が隠した工程のレイヤーに同じ工程の絵がもう一度届いたら、隠したレイヤーは隠したまま、新しいレイヤーに描く。
        2 枚は別の名前で、どちらも追跡に残り、描き終わりの置き換えで隠したレイヤーを捨てない（B-571）"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        w = self.w
        self._run(SEQ)
        old = self._hide("塗り")
        before = np.asarray(qimage_to_pil_rgba(old.image)).copy()
        again = painted()
        again.paste((250, 120, 120), (40, 110, 80, 160))
        self.send("下塗り", again, 6)
        names = [x.name for x in w.canvas.layers]
        self.assertEqual(len(names), len(set(names)), names)
        self.assertTrue(any(old is v for v in w._run_layers().values()), "隠したレイヤーが追跡から外れた")
        self.assertIsNot(self.layer("塗り"), old)
        w._tool_replace()
        self.assertTrue(any(old is x for x in w.canvas.layers), "隠したレイヤーが描き終わりの置き換えで消えた")
        self.assertFalse(old.visible)
        self.assertTrue(np.array_equal(np.asarray(qimage_to_pil_rgba(old.image)), before))

    def test_final_equal_to_the_canvas_leaves_no_empty_finish_layer(self):
        """仕上げの工程が届かない回で、描き終わりの絵がキャンバスの見え方と同じなら、何も描いていない「仕上げ」を残さない（B-572）"""
        shadow, light = self._lit()
        self._run(SEQ)
        self.send("影", shadow, 6, {"layer": "影", "tool": "brush"})
        self.send("ハイライト", light, 7, {"layer": "ハイライト", "tool": "brush"})
        self._place_final(self.flat().convert("RGB"))
        self.assertNotIn("仕上げ", [x.name for x in self.w.canvas.layers])

    def test_mend_that_paints_nothing_leaves_no_empty_layer(self):
        """直しの絵が前の絵と見て分かるほど違わず、筆が何も置かなかった回は、空の直しのレイヤーを残さない（B-573）"""
        self._run(SEQ)
        self.send("下塗り", painted(), 6)
        empty = [x.name for x in self.w.canvas.layers if "（直し" in x.name and not self.w._painted(x)]
        self.assertEqual(empty, [])

    def test_mends_of_the_check_and_of_a_resent_picture_are_all_tracked(self):
        """確かめが塗り直したあとに同じ工程の絵がもう一度届いても、直しのレイヤーは全部が別の名前で追跡に残る（B-570）"""
        w = self.w
        from atelier.paint import canvas_confirm
        shadow, light = self._lit()
        self._run(SEQ)
        self.send("影", shadow, 6, {"layer": "影", "tool": "brush"})
        real, short = canvas_confirm.inspect, [np.s_[60:76, 40:56]]

        def inspect(kind, canvas, aimed, stage, *a):
            """1 回目の筆は受け持ちを描き切るので、確かめが塗り直す所を、手本（筆の目指した見え方と工程の絵）の 1 か所を
            明るくして作る"""
            if kind == "ハイライト":
                spot = [np.asarray(x.convert("RGB")).copy() for x in (aimed, stage)]
                for x in spot:
                    x[short[0]] = (255, 250, 240)
                aimed, stage = (Image.fromarray(x) for x in spot)
            return real(kind, canvas, aimed, stage, *a)

        with mock.patch.object(canvas_confirm, "inspect", inspect):
            self.send("ハイライト", light, 7, {"layer": "ハイライト", "tool": "brush"})
            self.assertIsNotNone(self.layer("ハイライト（直し）"), "確かめが塗り直していない（この試験の前提）")
            again = light.copy()
            ImageDraw.Draw(again).ellipse([40, 40, 60, 60], fill=(255, 250, 240))
            short[0] = np.s_[120:136, 66:82]
            self.send("ハイライト", again, 8, {"layer": "ハイライト", "tool": "brush"})
        names = [x.name for x in w.canvas.layers]
        self.assertIn("ハイライト（直し2）", names)
        self.assertEqual(len(names), len(set(names)), names)
        live = list(w._run_layers().values())
        for x in w.canvas.layers:
            if "（直し" in x.name:
                self.assertTrue(any(x is v for v in live), f"{x.name} が追跡から外れた")

    def test_stop_during_the_check_leaves_no_empty_mend_layer(self):
        """確かめが立てた直しのレイヤーに筆が何も置かないうちに止めた回も、空のレイヤーを残さない（B-573）"""
        w = self.w
        self._run(SEQ[:4])
        img = painted()
        img.info[phases.PHASE_TAG] = {"phase": "下塗り", "no": 5, "need": 5, "total": 5, "layer": "塗り", "tool": "brush"}
        w.show_preview(img)
        q = w._pro_tool_queue
        q.rate = 50.0
        for _ in range(200000):
            if q.current == "塗りの確かめ" or not q.active():
                break
            q.step(1 / 30)
        self.assertEqual(q.current, "塗りの確かめ")
        q.finish()
        self.assertEqual([x.name for x in w.canvas.layers if "（直し" in x.name and not w._painted(x)], [])

    def test_unknown_phase_is_told_not_silently_put_on_the_base_layer(self):
        """レイヤーの種類の引けない印の絵は、捨てずに「塗り」に置くが、黙って置かずに知らせる（B-574）"""
        w = self.w
        said = []
        with mock.patch.object(w, "say", side_effect=lambda text, *a, **k: said.append(text)):
            self.send("下塗り", painted(), 1)
            self.assertEqual(said, [])
            self.send("知らない工程", painted(), 2)
            self.send("知らない工程", painted(), 3)
        self.assertEqual(len([t for t in said if "知らない工程" in t]), 1, said)

    def test_hidden_phase_layer_is_kept_after_pause_and_resume(self):
        """止めている間に隠した工程のレイヤーも、再開したあとの初めての絵で追跡から外れず、描き終わりの置き換えで捨てない（B-696）"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        w = self.w
        self._run(SEQ)
        w._pro_keep_paused("鍵")
        old = self._hide("塗り")
        before = np.asarray(qimage_to_pil_rgba(old.image)).copy()
        w._pro_reset()
        w._pro_resume("鍵")
        again = painted()
        again.paste((250, 120, 120), (40, 110, 80, 160))
        self.send("下塗り", again, 6)
        self.assertTrue(any(old is v for v in w._run_layers().values()), "隠したレイヤーが追跡から外れた")
        w._tool_replace()
        self.assertTrue(any(old is x for x in w.canvas.layers), "隠したレイヤーが描き終わりの置き換えで消えた")
        self.assertFalse(old.visible)
        self.assertTrue(np.array_equal(np.asarray(qimage_to_pil_rgba(old.image)), before))

    def finish_with_the_tools(self):
        """描き終わりの絵を渡し、「前の絵を外す」まで待ち行列に描かせる（描く作業の見張りも、本物と同じに働く）。
        返りは、前の絵を外す直前の工程のレイヤーと見え方"""
        w, seen = self.w, []
        real = w._tool_replace

        def replace():
            seen.append((self.pro_state(), self.flat().tobytes()))
            return real()
        path = self.d / "描き終わり.png"
        painted().save(path)
        with mock.patch.object(w, "_tool_replace", replace):
            w.tool_draw_final(str(path), replace=True)
            self.drain()
        self.assertEqual(len(seen), 1, "前の絵を外す所まで進んでいない")
        self.assertEqual(list(w._pro_tool_queue.failures), [])
        return seen[0]

    def test_the_final_replacement_leaves_only_what_the_user_drew(self):
        """前の絵のレイヤーを動かす・反転する・色を替えるだけでは、前の絵を残さない。描いたあとに動かした線は、動いた所に線だけが残る。
        描く前の線を元に戻してから描き足した線も残る"""
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QPainter
        from atelier.paint.canvas import Layer, blank
        w, c = self.w, self.w.canvas
        c.new_canvas(W, H)
        old, red = QColor(20, 90, 200), "#c80a1e"
        names = ["動かす", "反転", "色替え", "描いて動かす", "結合の下", "結合の上"]
        for name in names:
            image = blank(W, H)
            q = QPainter(image)
            q.fillRect(50, 50, 40, 40, old)
            q.end()
            c.layers.append(Layer(name, image))
        c.rebuild()

        def pick(name):
            c.select(next(i for i, x in enumerate(c.layers) if x.name == name))

        def line(name, y):
            pick(name)
            c.draw_stroke([(10, y), (110, y)], color=red, size=6)

        def move(name, dx, dy):
            pick(name)
            tool, c.tool = c.tool, "move"
            c.end_drag(QPointF(0, 0), QPointF(dx, dy))
            c.tool = tool
        line("レイヤー 1", 20)
        self.begin_run()
        w._pro_watch()
        c.undo()
        line("レイヤー 1", 160)
        self.send(SEQ[0][0], SEQ[0][1], 1)
        line("背景", 70)
        move("動かす", 15, 9)
        pick("反転")
        c.flip_layer()
        pick("色替え")
        self.assertGreater(c.recolor_layer(old, QColor(10, 200, 30)), 0)
        line("描いて動かす", 70)
        move("描いて動かす", 0, 30)
        line("結合の上", 70)
        c.merge_down()
        for k, row in enumerate(SEQ[1:], 2):
            self.send(row[0], row[1], k)
        self.finish_with_the_tools()
        kept = [x.name for x in c.layers if x.name in ("背景", "レイヤー 1", *names)]
        self.assertEqual(kept, ["背景", "レイヤー 1", "描いて動かす", "結合の下"])
        for name, y in (("背景", 70), ("レイヤー 1", 160), ("描いて動かす", 100), ("結合の下", 70)):
            with self.subTest(name):
                px = np.asarray(self.layer(name).image.constBits(), np.uint8).reshape(H, W, 4).astype(int)
                a = px[..., 3]
                self.assertTrue((a[y - 1:y + 1, 15:105] == 255).all(), "描いた線が残っていない")
                self.assertEqual(int((a[:y - 5] > 0).sum() + (a[y + 5:] > 0).sum()), 0, "描いていない所が残った")
                self.assertLessEqual(np.abs(px[..., :3] - np.rint(np.array([30, 10, 200]) * a[..., None] / 255)).max(), 3,
                                     "線の縁に前の絵の色が残った")

    def test_the_final_replacement_keeps_what_the_user_drew(self):
        """描き終わりに前の絵を外すとき、描いている間に足したレイヤーと、描く前からあるレイヤーに描き足した分を残す。
        工程のレイヤーと見え方は、描き終わる前と同じ"""
        from PySide6.QtGui import QColor, QPainter
        from atelier.paint.canvas import Layer, blank
        w, c = self.w, self.w.canvas

        def paint(i):
            c.select(i)
            c.snapshot()
            q = QPainter(c.layers[i].image)
            q.fillRect(2, 2, 10, 10, QColor(200, 10, 30))
            q.end()
            c.rebuild()
        for before in ("白紙", "前の絵"):
            with self.subTest(before):
                c.new_canvas(W, H)
                if before == "前の絵":
                    q = QPainter(c.layers[0].image)
                    q.fillRect(50, 50, 40, 40, QColor(20, 90, 200))
                    q.end()
                self.begin_run()
                w._pro_watch()
                for k, row in enumerate(SEQ[:3], 1):
                    self.send(row[0], row[1], k)
                paint(1)
                c.snapshot_all()
                c.layers.append(Layer("USER", blank(W, H)))
                c.rebuild()
                paint(len(c.layers) - 1)
                w._pro_keep_paused("鍵")   # 止めて再開しても、止める前に描いた物を覚えている
                w._pro_reset()
                w._pro_resume("鍵")
                for k, row in enumerate(SEQ[3:], 4):
                    self.send(row[0], row[1], k)
                stages, look = self.finish_with_the_tools()
                names = [x.name for x in c.layers]
                self.assertEqual((names.count("USER"), names.count("レイヤー 1"), names.count("背景")), (1, 1, 0), names)
                for name in ("USER", "レイヤー 1"):
                    alpha = np.asarray(self.layer(name).image.constBits(), np.uint8).reshape(H, W, 4)[..., 3]
                    self.assertEqual(int((alpha > 0).sum()), 100, name)
                self.assertEqual([x for x in self.pro_state() if x[0] != pro.PAPER], [x for x in stages if x[0] != pro.PAPER])
                self.assertEqual(self.flat().tobytes(), look, "描き終わりの置き換えで見え方が変わった")
                c.undo()
                self.assertIn("背景", [x.name for x in c.layers])

    def test_each_picture_of_a_batch_is_drawn_on_its_own_sheet(self):
        """3 枚続けて描く回で、次の枚を前の絵の上に描かない。どの枚も工程のレイヤーごと残り、履歴から出せる（B-880）"""
        w = self.w
        self.begin_run()
        w.batch = []
        turns = (None, Image.Transpose.FLIP_TOP_BOTTOM, Image.Transpose.ROTATE_180)
        looks = []
        for at, turn in enumerate(turns):
            w._worker.at = at
            seq = [(r[0], r[1] if turn is None else r[1].transpose(turn)) for r in SEQ]
            for k, (name, img) in enumerate(seq, 1):
                self.send(name, img, k)
                if k == 1:
                    self.assertIsNone(self.layer("塗り"), "前の枚の塗りの上に描いている")
            path = str(self.d / f"sheet{at}.png")
            seq[-1][1].save(path)
            w.images.append(path)
            w.batch.append(path)
            if at == 0:
                w.place(path)
            looks.append((path, seq[-1][1], mad(self.flat(), seq[-1][1])))
        self.assertLess(max(x[2] for x in looks), looks[0][2] + 0.5, "後の枚に前の絵が混ざった")
        w.show_final()
        self.assertEqual(w.work_key, looks[0][0])
        for path, goal, near in looks:
            w.show_history_image(path)
            self.assertIsNotNone(self.layer("清書"), "工程のレイヤーが残っていない")
            self.assertLess(mad(self.flat(), goal), near + 0.5)

    def test_hidden_layer_of_the_first_picture_is_not_kept_for_the_second(self):
        """2 枚描く回の 2 枚目では、1 枚目の隠した工程のレイヤーは前の絵の物なので、2 枚目の追跡に入れない（再開をはさんでも同じ）"""
        w = self.w
        for resumed in (False, True):
            with self.subTest(resumed=resumed):
                self.begin_run()
                self._run(SEQ)
                self._place_final(SEQ[-1][1])
                old = w._run_layers()["塗り"]
                old.visible = False
                if resumed:
                    w._pro_keep_paused("鍵")
                    w._pro_reset()
                    w._pro_resume("鍵")
                self.send("下塗り", painted(), 6)
                self.assertFalse(any(old is v for v in w._run_layers().values()))

    def test_layers_brought_back_past_a_newer_one_stay_tracked(self):
        """消した直しのレイヤーと同じ種類の直しが新しく立ったあと、元に戻すを 2 回して消した物が戻っても、追跡に戻り、
        次の直しが同じ名前で立たない（B-695）"""
        w = self.w
        self._run(SEQ)
        c = w.canvas
        for kind, make in (("塗り（直し）", lambda: w._tool_mend_layer("塗り", w._run_layers())),
                           ("塗り", lambda: w._tool_layer("塗り", w._run_layers()))):
            with self.subTest(kind=kind):
                old = w._run_layers().get(kind) or make()
                c.rebuild()
                c.snapshot_all()
                c.layers[:] = [x for x in c.layers if x is not old]   # 利用者が消した
                c.rebuild()
                w._run_layers()
                c.snapshot_all()
                newer = make()
                c.rebuild()
                w._run_layers()
                c.undo()
                self.assertFalse(any(newer is x for x in c.layers))
                w._run_layers()
                c.undo()
                self.assertTrue(any(old is x for x in c.layers))
                self.assertIs(w._run_layers().get(kind), old, "戻ったレイヤーが追跡から外れた")
                w._tool_mend_layer("塗り", w._run_layers())
                c.rebuild()
                names = [x.name for x in c.layers]
                self.assertEqual(len(names), len(set(names)), names)

    def _other(self, color):
        im = painted()
        im.paste(color, (40, 110, 80, 160))
        return im

    def _delete(self, name):
        """利用者がレイヤーの欄で選んで消す（元に戻すに 1 手積む）"""
        c = self.w.canvas
        gone = self.layer(name)
        c.select(next(i for i, x in enumerate(c.layers) if x is gone))
        c.delete_layer()
        return gone

    def test_layer_brought_back_by_undo_twice_takes_the_next_phase_picture(self):
        """「塗り」を消し、新しい「塗り」が描かれ、元に戻すを続けて 2 回して前の「塗り」が戻る。戻った物が工程のレイヤーで、
        次の絵は直しとして重ね、描き終わりの置き換えでも捨てない。間に覚えを読む処理は挟まない（B-695）"""
        w = self.w
        self._run(SEQ)
        old = self._delete("塗り")
        self.send("下塗り", self._other((250, 120, 120)), 6)
        self.assertIsNot(self.layer("塗り"), old)
        w.canvas.undo()
        w.canvas.undo()
        self.assertIs(self.layer("塗り"), old)
        self.send("下塗り", self._other((20, 220, 20)), 7)
        names = [x.name for x in w.canvas.layers]
        self.assertEqual(len(names), len(set(names)), names)
        self.assertIs(w._run_layers().get("塗り"), old)
        w._tool_replace()
        self.assertTrue(any(old is x for x in w.canvas.layers), "戻ったレイヤーが描き終わりの置き換えで消えた")

    def test_layer_deleted_before_a_pause_is_tracked_after_resume_and_undo(self):
        """消したあとで止めて再開しても、元に戻すで戻ったレイヤーは工程のレイヤーのまま（B-695）。止めている間に同じ種類の
        新しいレイヤーが立った回も同じ"""
        w = self.w
        for newer in (False, True):
            with self.subTest(newer=newer):
                w.canvas.new_canvas(W, H)   # 前の回のレイヤーを残さない（同じ名前の「塗り」を消さない）
                self._run(SEQ)
                if newer:   # 止めたあとに、残りの筆が新しい「塗り」を立てる
                    w._pro_keep_paused("鍵")
                old = self._delete("塗り")
                w._run_layers()
                if newer:
                    self.send("下塗り", self._other((250, 120, 120)), 6)
                else:
                    w._pro_keep_paused("鍵")
                w._pro_paused_more("鍵")
                w._pro_reset()
                w._pro_resume("鍵")
                for _ in range(1 + newer):
                    w.canvas.undo()
                self.assertIs(self.layer("塗り"), old)
                w._pro_live()
                self.assertIs(w._run_layers().get("塗り"), old, "戻ったレイヤーが追跡から外れた")
                w._brush_failed = lambda why: self.fail(why)
                self.send("下塗り", self._other((20, 220, 20)), 7)
                self.assertEqual(w._pro_tool_queue.failures, [])
                names = [x.name for x in w.canvas.layers]
                self.assertEqual(len(names), len(set(names)), names)

    def test_mend_is_drawn_beside_a_layer_the_user_numbered_with_a_circled_digit(self):
        """利用者が直しのレイヤーの名前を「塗り（直し①）」に変えていても、次の直しの絵が描かれる（B-695）"""
        w = self.w
        self._run(SEQ)
        self.send("下塗り", self._other((250, 120, 120)), 6)
        c = w.canvas
        i = next(i for i, x in enumerate(c.layers) if x.name == "塗り（直し）")
        for k, name in enumerate(("塗り（直し①）", "塗り（直し²）")):
            with self.subTest(name=name):
                c.rename_layer(i, name)
                color = ((20, 220, 20), (20, 20, 220))[k]
                self.send("下塗り", self._other(color), 7 + k)
                self.assertEqual(w._pro_tool_queue.failures, [])
                got = self.flat().getpixel((60, 135))
                self.assertLess(max(abs(a - b) for a, b in zip(got, color)), 30, got)

    def test_bench_keeps_the_paused_window_with_the_memory_of_the_run(self):
        """実寸の台（hires_bench）が、止めた窓の覚え（描いた工程も）を書き出して読み戻せる（B-696 で覚えの数を増やした）"""
        from atelier.bench import hires_bench
        w = self.w
        self._run(SEQ)
        w._pro_keep_paused("鍵")
        hires_bench.keep_window(w, "鍵", self.d / "kept")
        hires_bench.same_window(w, "鍵", self.d / "kept")
        w._pro_reset()
        w._pro_resume("鍵")
        self.assertIs(w._run_layers().get("塗り"), self.layer("塗り"))
        self.assertIn("塗り", w._pro_drawn)

    def test_mend_name_avoids_an_untracked_layer_on_the_canvas(self):
        """覚えに無い「（直し）」がキャンバスにあるときも、同じ名前の直しのレイヤーを立てない（B-695、Issue #704 の 20）"""
        w = self.w
        self._run(SEQ)
        w._tool_mend_layer("塗り", w._run_layers())
        w._pro_layers = {k: v for k, v in w._pro_layers.items() if "（直し" not in k}
        w._tool_mend_layer("塗り", w._run_layers())
        names = [x.name for x in w.canvas.layers]
        self.assertEqual(len(names), len(set(names)), names)

    def test_final_that_replaces_the_picture_drops_the_pending_polygon(self):
        """道具で描かない経路の描き終わりが絵を置き換える回も、前の絵に置きかけた多角形の図形を残さない（B-698、#628）"""
        from PySide6.QtCore import QPointF
        w = self.w
        w.PRO_TOOL_DRAW = False
        self.begin_run()
        w.show_phase_work(painted(), {"phase": "下塗り"})
        w.canvas.shape_points = [QPointF(*p) for p in ((10, 10), (90, 10), (50, 90))]
        path = self.d / "final.png"
        painted().save(path)
        self.assertTrue(w._put_pro_final(str(path), replace=True, reveal=False))
        self.assertEqual(w.canvas.shape_points, [])

    def test_unknown_phase_is_told_on_the_way_without_tools(self):
        """道具で描かない経路（Plus など）でも、種類の引けない工程の絵を黙って「塗り」に置かない（B-697、Issue #704 の 21）"""
        w = self.w
        said = []
        w.PRO_TOOL_DRAW = False
        with mock.patch.object(w, "say", side_effect=lambda text, *a, **k: said.append(text)):
            for phase in ("下塗り", "知らない工程", "知らない工程"):
                img = painted()
                w.show_phase_work(img, {"phase": phase})
        self.assertEqual(len([t for t in said if "知らない工程" in t]), 1, said)


def _run_base():
    from tests import test_reveal_pro_only as RP
    return RP.Base


class ProRunReachesLayersTest(_run_base()):
    """描く側（phases.draw）が付けた印が窓まで届き、1 回の Pro モードで線画・清書・塗りの
    3 つのレイヤーが立つかを、偽の模型で窓の経路を通して確かめる（上の試験は印を自分で付けた絵を渡している）"""

    def setUp(self):
        from tests import test_layout_entrances as LE
        self.painter_class = LE.GatePhasePainter
        super().setUp()

    def test_tags_from_the_drawer_make_native_ink_clean_and_paint_layers(self):
        from atelier.ai import phase_tools as pt
        from atelier.app.settings import PRECISE
        from atelier.app.window.results_and_progress import ResultsAndProgressMixin as ResultsAndProgress
        from tests import test_phases as TP
        from tests.test_draw import wait_bg
        w = self.w
        self.way(PRECISE)
        C, _ = TP.checks(False)
        tags = []
        mandatory = set()
        real = ResultsAndProgress.show_phase_work

        def spy(win, img, tag, **kwargs):
            tags.append(dict(tag))
            if kwargs.get("require_install"):
                mandatory.add(tag.get("layer"))
            return real(win, img, tag, **kwargs)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}),
                   mock.patch.object(ResultsAndProgress, "show_phase_work", spy)]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k)))
                    for k in ("request", "body", "points", "pose", "hands")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.start()
        self.painter.gate.set()
        end = time.time() + 900
        while w.thread is not None and time.time() < end:
            self.pump(50)
        self.assertIsNone(w.thread, "Pro モードの回が終わらない")
        wait_bg(self.qapp, w)
        # 順番待ちに工程が残っていれば、速めて描き終えさせてからレイヤーを見る（操作は捨てない）
        from tests.test_pro_draw_with_tools import drain
        drain(w, rate=200.0)
        self.qapp.processEvents()
        player = getattr(w, "_phase_player", None)
        if player is not None:
            player.finish()
        self.assertEqual(self.failed, [])
        self.assertTrue({"線画", "清書"} <= mandatory, mandatory)
        # 描く側の印には layer と tool があり、約束の組（レイヤー → 画材）で届く
        self.assertTrue(tags, "工程の絵が窓に届いていない")
        # 清書と塗りの間に貼る漫画のトーンは、工程の表でなく自分のレイヤーに貼る。1 枚の絵に 1 回だけ届く
        from atelier.app.window import pro_line_tone
        toned = [tag for tag in tags if pro_line_tone.wanted(tag)]
        self.assertEqual(len(toned), 1, toned)
        tags = [tag for tag in tags if not pro_line_tone.wanted(tag)]
        for tag in tags:
            self.assertIn(tag.get("layer"), pro.KINDS, tag)
            self.assertIn("tool", tag, tag)
        from atelier.ai import pro_design
        got = {}
        for tag in tags:
            got.setdefault(tag["layer"], set()).add(tag["tool"])
        # 線画・清書・塗りは必ず届き、どの工程も設計の表の工程のレイヤーと画材の組で届く（影なども自分のレイヤー）
        self.assertTrue({"線画", "清書", "塗り"} <= set(got), f"届いた印のレイヤー: {got}")
        for kind, tools in got.items():
            self.assertEqual(tools, {pro_design.medium_of(kind)}, kind)
        want = [k for k in pro.KINDS if k in got]
        self.assertIn("清書", [t["phase"] for t in tags])   # 清書は 1 つの工程として届く
        # 窓には届いた工程のレイヤーが、設計の表の順に下から 1 枚ずつ立っている（清書も表の順で、色のレイヤーの下。
        # decisions.md 2026-12-05。線を強調する画風の線は、一番上の線の重ねが受け持つ）
        # 崩れが残って終わった回は、見えている一番上のレイヤーの名前に「（検品を通っていない）」が付くので、印の前の種類で数える
        # 確かめが塗り直した回の「（直し）」は工程のレイヤーと別に数える（前は「（」で切り、「明暗（直し）」を 2 枚目の「明暗」と数えた）。
        # 直しのレイヤーは、名前が重ならず、空でなく、直した工程のレイヤーより上で、次の工程のレイヤーより下にある
        under = w._run_layers()[pro_line_tone.LAYER]   # 漫画のトーンは清書のすぐ下に 1 枚
        names = [l.name for l in w.canvas.layers]
        self.assertEqual(w.canvas.layers[next(i for i, l in enumerate(w.canvas.layers) if l is under) + 1].name, "清書", names)
        phase_layers = [l for l in w.canvas.layers if l.name.split("（")[0] in pro.KINDS and l is not under]
        names = [l.name.split("（")[0] for l in phase_layers if "（直し" not in l.name]
        self.assertEqual(names, list(want))
        every = [l.name for l in phase_layers]
        self.assertEqual(len(every), len(set(every)), every)
        order = [pro.KINDS.index(l.name.split("（")[0]) for l in phase_layers]
        self.assertEqual(order, sorted(order), every)
        for i, l in enumerate(phase_layers):
            if "（直し" in l.name:
                self.assertTrue(i > 0 and order[i - 1] == order[i], every)
                self.assertTrue(w._painted(l), f"{l.name} が空のまま残った")
        if self.studio.last_passed is False:
            results = [layer for layer in w.canvas.layers if layer.name.split("（")[0] in pro.KINDS]
            self.assertIn("検品を通っていない", results[-1].name)


class ToolStyleTest(unittest.TestCase):
    """画材ごとの筆の見せ方の数: 細いペン（丸ペン）も G ペンも入り抜きがある（2026-12-20 から、筆圧は全部の道具で効かせる。
    前は細いペンを一定の太さにしていた）、鉛筆は細かく往復する。画材の無い移りは今までの筆"""

    def test_pressure_shapes(self):
        from atelier.paint.brush_reveal import TOOL_STYLES, Player
        pen, gpen = TOOL_STYLES["pen"], TOOL_STYLES["gpen"]
        self.assertLess(pen.pressure(0.0), pen.pressure(0.5))   # 細いペンにも入りと抜きがある
        self.assertLess(pen.pressure(1.0), pen.pressure(0.5))
        self.assertEqual(pen.pressure(0.5), 1.0)
        self.assertLessEqual(gpen.pressure(0.0), 0.15)
        self.assertEqual(gpen.pressure(0.5), 1.0)
        self.assertGreater(TOOL_STYLES["pencil"].wobble, 0)
        self.assertEqual(TOOL_STYLES["pen"].wobble, 0)
        # 画材の無い移り（途中の絵、描き終わりの絵）は今までの名前と筆圧のまま
        p = Player.__new__(Player)
        p.canvas, p._tool_brushes = None, {}   # 窓の筆の一覧が無いときは PRESETS の筆を使う

        def names(*kinds):   # 移りで実際に描く筆（_brush の Brush）の名前
            return tuple(p._brush(k).name for k in kinds)
        p.tool = None
        self.assertEqual(names("line", "fill", "erase"), ("ペン", "筆", "消しゴム"))
        self.assertEqual(p._press(0.0), Player.pressure(0.0))
        p.tool = "gpen"
        self.assertEqual(names("line", "erase"), ("G ペン", "消しゴム"))
        p.tool = "知らない画材"
        self.assertEqual(names("line"), ("ペン",))   # 知らない画材は落ちずに今までの筆


if __name__ == "__main__":
    unittest.main()
