"""AI の道具（Pro の工程・Plus）が工程のレイヤーに描いている間は、利用者が選んだレイヤーと欄のスクロール位置を動かさない。

AI は選択に関係なく自分のレイヤーを指して描く。前は AI が描くたびに選択が工程のレイヤーへ移り、
欄も勝手にスクロールした（0.1.205、062360a で AI が決めた。元の発言は残っていない）。
赤ペンの直し・加工の結果は別で、一番上の新しいレイヤーに置いて選ぶ（CLAUDE.md の「ユーザーの決めたこと」）。
0.1.205 は結果も選ばない形にしていたが、決まりに反するので戻した（WindowResultTest）。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

PICKED = 2      # 利用者が選ぶレイヤーの番号（下から）
EXTRA = 10      # 欄がスクロールするだけの数のレイヤーを足す


def _line_picture(size, color, width):
    im = Image.new("RGB", size, "white")
    g = ImageDraw.Draw(im)
    w, h = size
    g.ellipse([w // 6, h // 12, w * 5 // 6, h // 2], outline=color, width=width)
    g.rectangle([w // 4, h // 2, w * 3 // 4, h * 11 // 12], outline=color, width=width)
    return im


class _Picked:
    """利用者がレイヤーを選び、欄をスクロールした窓を作り、選択とスクロールが変わっていないかを見る手順"""

    def pick(self, w):
        c = w.canvas
        for _ in range(EXTRA):
            c.add_layer()   # 利用者が足したレイヤー（足すと足したレイヤーが選ばれる。これは利用者の操作）
        panel = w.layer_panel
        w.panels["layers"][0].show()   # 欄を見せる（見えていないと、選んだ行へのスクロールが起きず、確かめにならない）
        panel.list.setFixedHeight(90)   # 行が欄に収まらずスクロールする高さ
        panel.refresh()
        self.qapp.processEvents()
        self.assertTrue(panel.list.isVisible())
        # 利用者が欄の行を押して選ぶ（欄の行の番号は上が一番上のレイヤー）
        panel.list.setCurrentRow(panel.row_of(PICKED))
        self.qapp.processEvents()
        self.assertEqual(c.current, PICKED)
        bar = panel.list.verticalScrollBar()
        self.assertGreater(bar.maximum(), 2, "欄がスクロールしない（試験の前提が崩れている）")
        bar.setValue(bar.maximum() // 2 + 1)
        self.qapp.processEvents()
        self.picked_layer = c.layers[PICKED]
        self.picked_pixels = c.layers[PICKED].image.copy()
        self.scroll = bar.value()
        return c.layers[PICKED]

    def assertKept(self, w, where, drawn=None):
        """選んだレイヤー・選択の番号・欄の選んだ行・欄のスクロール位置が、選んだときのままか。
        欄のスクロールは、AI が描くレイヤー（drawn）が替わったときだけ、その行が見える所まで流れてよい（F157: 描いているレイヤーを
        強調し、欄はその行まで流れる）。流れたあとは、作り直しても動かない"""
        c = w.canvas
        panel = w.layer_panel
        panel.refresh()   # 欄を作り直しても動かない（AI がレイヤーを足すたびに作り直される）
        self.qapp.processEvents()
        names = [l.name for l in c.layers]
        self.assertIs(c.layers[c.current], self.picked_layer, f"{where}: 選んだレイヤーが替わった {names}")
        self.assertEqual(c.current, PICKED, f"{where}: 選択の番号が変わった {names}")
        from atelier.panels.layer_panel import ROLE_INDEX
        self.assertEqual(panel.list.currentItem().data(ROLE_INDEX), PICKED, f"{where}: 欄の選んだ行が動いた")
        bar = panel.list.verticalScrollBar()
        if bar.value() != self.scroll:
            self.assertIsNotNone(drawn, f"{where}: 欄のスクロール位置が動いた（AI の描くレイヤーが替わっていない）")
            item = panel.list.item(panel.row_of(c.layers.index(drawn)))
            self.assertTrue(panel.list.viewport().rect().intersects(panel.list.visualItemRect(item)),
                            f"{where}: 欄のスクロール位置が、AI の描くレイヤーの行を見せる所以外へ動いた")
            moved = bar.value()
            panel.refresh()
            self.qapp.processEvents()
            self.assertEqual(bar.value(), moved, f"{where}: 描くレイヤーの行へ流れたあと、作り直しで欄のスクロール位置が動いた")
            self.scroll = moved
        self.assertEqual(c.layers[PICKED].image, self.picked_pixels, f"{where}: 選んだレイヤーに AI が描いた")


class CanvasToolWorkTest(_Picked, unittest.TestCase):
    """AI の道具は、選択を動かさずに、指したレイヤーへ描く"""

    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app, figure
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.resize(1100, 760)
        self.w.show()
        src = self.d / "a.png"
        figure().save(src)
        self.w.canvas.replace_with_image(str(src))
        self.qapp.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        self.w.dirty = False
        self.w.closing_checked = True
        self.w.close()

    def test_tool_strokes_go_to_their_layer_without_moving_selection(self):
        c = self.w.canvas
        self.pick(self.w)
        target = len(c.layers) - 1
        before = c.layers[target].image.copy()
        c.tool_work_begin(target)
        self.assertEqual(c.current, PICKED)
        c.tool_stroke_begin(10, 10, "ペン", (200, 20, 20), 4)
        c.tool_stroke_to(60, 60)
        self.assertEqual(c.current, PICKED)
        c.tool_stroke_end()
        self.assertTrue(c.tool_work_end())
        self.assertNotEqual(c.layers[target].image, before, "道具の線が作業のレイヤーに入っていない")
        self.assertKept(self.w, "道具で描いたあと", drawn=c.layers[target])
        c.undo()   # 元に戻すは道具の 1 手を戻す
        self.assertEqual(c.layers[target].image, before)

    def test_layer_list_keeps_scroll_when_rebuilt(self):
        """欄はキャンバスが変わるたびに作り直す。作り直しても、利用者がスクロールした位置と選んだ行はそのまま"""
        self.pick(self.w)
        self.w.canvas.changed.emit()
        self.w.canvas.layers[-1].name = "AI のレイヤー"   # AI がレイヤーを替えた
        self.w.canvas.changed.emit()
        self.assertKept(self.w, "欄の作り直し")

    def test_user_selects_other_layer_while_tool_draws(self):
        """道具が描いている途中に利用者が別のレイヤーを選んでも、道具は自分のレイヤーに描き、選択は利用者の選んだまま"""
        c = self.w.canvas
        self.pick(self.w)
        target = len(c.layers) - 1
        c.tool_work_begin(target)
        c.tool_stroke_begin(10, 10, "ペン", (200, 20, 20), 4)
        c.select(1)   # 利用者が選び直した
        c.tool_stroke_to(60, 60)
        c.tool_stroke_end()
        c.tool_work_end()
        self.assertEqual(c.current, 1)
        self.assertEqual(c.layers[PICKED].image, self.picked_pixels)
        self.assertNotEqual(c.layers[target].image.pixelColor(35, 35).alpha(), 0)

    def test_user_stroke_after_ai_stroke_goes_to_selected_layer(self):
        """AI が描いたあとに利用者が描く線は、利用者の選んだレイヤーに入る（AI のレイヤーに入らない）"""
        from PySide6.QtCore import QPointF
        c = self.w.canvas
        self.pick(self.w)
        target = len(c.layers) - 1
        c.tool_work_begin(target)
        c.tool_stroke_begin(10, 10, "ペン", (200, 20, 20), 4)
        c.tool_stroke_to(30, 30)
        c.tool_stroke_end()
        c.tool_work_end()
        ai = c.layers[target].image.copy()
        c.stroke(QPointF(50, 80), QPointF(90, 80))
        self.assertEqual(c.layers[target].image, ai)
        self.assertNotEqual(c.layers[PICKED].image, self.picked_pixels)


class WindowResultTest(_Picked, unittest.TestCase):
    """赤ペンの直し・加工の結果は、一番上の新しいレイヤーに置いて選ぶ。利用者の選んでいたレイヤーの絵には描かない"""

    def assertResultSelected(self, w, where):
        c = w.canvas
        names = [l.name for l in c.layers]
        self.assertEqual(c.current, len(c.layers) - 1, f"{where}: 置いた結果が選ばれていない {names}")
        self.assertEqual(c.layers[PICKED].image, self.picked_pixels, f"{where}: 選んでいたレイヤーに AI が描いた")

    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app, figure
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        old = self.w.settings.store.value("result_place")
        self.addCleanup(lambda: self.w.settings.store.remove("result_place") if old is None
                        else self.w.settings.set("result_place", old))
        self.w.settings.set("result_place", "上のレイヤー")
        self.w.settings.set("output_dir", str(self.d / "out"))
        self.w.resize(1100, 760)
        self.w.show()
        src = self.d / "a.png"
        figure().save(src)
        self.w.edit_image(str(src))
        self.qapp.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        self.w.dirty = False
        self.w.closing_checked = True
        self.w.close()

    def png(self, name):
        p = self.d / name
        w, h = self.w.canvas.size_px()
        Image.new("RGB", (w, h), (10, 200, 30)).save(p)
        return str(p)

    def test_redpen_fix_result(self):
        self.pick(self.w)
        n = len(self.w.canvas.layers)
        self.w._apply_fix(self.png("fix.png"))
        c = self.w.canvas
        self.assertEqual(len(c.layers), n + 1)
        self.assertTrue(getattr(c.layers[-1], "redpen", False), "直しのレイヤーに印が付いていない")
        self.assertTrue(c.layers[-1].name.startswith("赤ペンの直し"))
        self.assertResultSelected(self.w, "赤ペンの直し")

    def test_effect_and_edit_results(self):
        self.pick(self.w)
        c = self.w.canvas
        self.w.put_result(self.png("effect.png"), "エフェクト: 試験")   # 加工・エフェクト（modes_and_logos と同じ口）
        self.assertEqual(c.layers[-1].name, "エフェクト: 試験")
        self.assertResultSelected(self.w, "加工")
        c.add_image_layer(self.png("texture.png"), "質感：試験")   # 質感（texture_tool と同じ口）
        self.assertEqual(c.layers[-1].name, "質感：試験")
        self.assertResultSelected(self.w, "質感")


class ProPhaseLayersTest(_Picked, unittest.TestCase):
    """Pro の工程（道具で工程のレイヤーに描く）を流しても、選択と欄のスクロールは動かない"""

    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app, figure
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.tour_first = lambda *a, **k: False
        self.w.PRO_TOOL_THREADED = False   # コマを試験が進める
        self.w.resize(1100, 760)
        self.w.show()
        src = self.d / "a.png"
        figure().save(src)
        self.w.canvas.replace_with_image(str(src))
        self.qapp.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        q = getattr(self.w, "_pro_tool_queue", None)
        if q is not None:
            q.finish()
        self.w.thread = None
        self.w.dirty = False
        self.w.closing_checked = True
        self.w.close()

    def send(self, phase, layer, tool, img, k, total):
        from atelier.ai import phases
        from tests.test_pro_draw_with_tools import drain
        img = img.copy()
        img.info[phases.PHASE_TAG] = {"phase": phase, "no": k, "need": total, "total": k, "layer": layer, "tool": tool}
        self.w.show_preview(img)
        drain(self.w)
        self.qapp.processEvents()

    def test_phases_do_not_move_selection(self):
        class FakeJob:
            phased = True
        w = self.w
        w.mode.setCurrentIndex(0)
        w._pro_reset()
        self.pick(w)
        w.job = w._worker = FakeJob()
        w.thread = object()
        w.job_kind = "draw"
        size = w.canvas.size_px()
        seq = [("構図ラフ", "構図ラフ", "pencil", _line_picture(size, (150, 150, 150), 2)),
               ("アタリ", "アタリ", "color_pencil", _line_picture(size, (200, 60, 60), 2)),
               ("線画", "線画", "pen", _line_picture(size, (30, 30, 30), 1))]
        drawn = []
        from atelier.paint.canvas import Canvas
        real = Canvas.tool_stroke_begin

        def spy(canvas, *a, **k):
            drawn.append(canvas.tool_work_layer())
            self.assertEqual(canvas.current, PICKED, "道具が描くときに選択を動かした")
            return real(canvas, *a, **k)
        with mock.patch.object(Canvas, "tool_stroke_begin", spy):
            for k, (phase, layer, tool, img) in enumerate(seq, 1):
                self.send(phase, layer, tool, img, k, len(seq))
                self.assertIn(layer, [l.name for l in w.canvas.layers])
                self.assertKept(w, f"Pro の工程「{phase}」", drawn=next(l for l in w.canvas.layers if l.name == layer))
        self.assertTrue(drawn, "道具が描いていない")
        self.assertNotIn(PICKED, drawn, "道具が利用者の選んだレイヤーに描いた")


class PlusPhaseLayersTest(unittest.TestCase):
    """Plus で描いている間（工程のレイヤーを足して筆で見せる間）も、利用者が選んだレイヤーと欄のスクロールは動かない。
    描き始めに白紙にする（前の絵は元に戻すで戻る）ので、白紙にしたあとで利用者が選んだレイヤーを見る"""

    def setUp(self):
        from tests.test_proposals import Flow
        self.flow = Flow("run")
        self.flow.setUp()
        self.addCleanup(self.flow.tearDown)
        self.qapp, self.w = self.flow.qapp, self.flow.w

    def test_plus_phases_do_not_move_selection(self):
        from atelier.ai.plus_pipeline import Inspection
        from atelier.app.settings import PLUS
        from atelier.panels.layer_panel import ROLE_INDEX
        from tests.test_proposals import choose
        guide = Image.new("RGB", (240, 320), "ivory")
        d = ImageDraw.Draw(guide)
        d.rounded_rectangle((30, 70, 145, 222), 16, fill=(38, 125, 127), outline=(22, 59, 63), width=4)
        d.ellipse((158, 170, 218, 235), fill=(181, 63, 45), outline=(97, 39, 43), width=4)
        w = self.w
        self.flow.painter.paint = lambda *a, **kw: guide.copy()
        w.feature_tour = lambda *a: None
        w.size_pick.addItem("240x320 test", guide.size)
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        choose(w, PLUS)
        panel = w.layer_panel
        w.panels["layers"][0].show()
        panel.list.setFixedHeight(40)   # 工程のレイヤーが足されると欄がスクロールする高さ
        show = w.show_phase_work
        state = {}
        seen = []

        def kept(where):
            c = w.canvas
            panel.refresh()
            self.qapp.processEvents()
            names = [l.name for l in c.layers]
            self.assertIs(c.layers[c.current], state["layer"], f"{where}: 選んだレイヤーが替わった {names}")
            self.assertEqual(panel.list.currentItem().data(ROLE_INDEX), c.current, f"{where}: 欄の選んだ行が動いた")
            self.assertEqual(panel.list.verticalScrollBar().value(), state["scroll"], f"{where}: 欄のスクロール位置が動いた")

        def watch(image, tag):
            c = w.canvas
            if not state:
                # 利用者が一番下のレイヤーを欄で選ぶ（白紙の「背景」）
                panel.list.setCurrentRow(panel.row_of(0))
                self.qapp.processEvents()
                state["layer"] = c.layers[c.current]
                self.assertEqual(state["layer"].name, "背景")
                state["scroll"] = panel.list.verticalScrollBar().value()
                self.assertTrue(panel.list.isVisible())
            show(image, tag)
            if not any(l is state["layer"] for l in c.layers):
                return   # 描き終わりの置き換えのあと（前のレイヤーはもう無い）
            player = w._player()
            while player.active():
                player._tick()
                self.assertIs(c.layers[c.current], state["layer"], "筆の途中で選択が動いた")
            seen.append(tag.get("layer"))
            kept(f"Plus の工程「{tag.get('layer')}」")

        w.show_phase_work = watch
        with mock.patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("test",))):
            self.flow.draw("still life")
        self.assertTrue(seen, f"Plus の工程が届いていない {self.flow.said}")
        self.assertGreater(panel.list.verticalScrollBar().maximum(), 0, "欄がスクロールしない（試験の前提が崩れている）")


if __name__ == "__main__":
    unittest.main()
