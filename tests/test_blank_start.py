"""描き始めは白い紙から（利用者の決まり）: 土台の絵（色の付いた一発の絵）と、色分けのガイドを敷いたアタリの確かめの絵を、
描いている途中の画面に出さない。工程ごとに確かめる窓（ask_phase）も、進みのポップアップも同じ。
最初に見せる絵は構図ラフで、白い紙に道具（鉛筆）で 1 本ずつ描く（atelier/app/window/pro_tool_draw.py。完成した絵をなぞって見せる見せ方はしない）。

- 目的の絵は表示しない。構図ラフ・アタリ・線画から先はキャンバスに表示し、進捗や工程確認にサムネイルを出さない。
- 見せ方の順: phases.draw が窓へ渡す絵のうち、画面に出る最初の物は構図ラフの工程の絵で（次は描けたアタリの線）、道具はそれを手本にして
  白い紙から描き始め、序盤のコマは土台の絵に似ていない（描き始めに完成に近い絵がチラつかない）。色の付いた土台そのものは渡らない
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

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_phases import Painter, checks  # noqa: E402


def mad(a, b) -> float:
    x = np.asarray(a.convert("RGB").resize(b.size), np.float32)
    y = np.asarray(b.convert("RGB"), np.float32)
    return float(np.abs(x - y).mean())


class FakeBox:
    """QMessageBox の代わり。ask_phase が出す絵（アイコンの絵と、キャンバスへの重ねは窓側で見る）を記録する"""
    Question = 0
    AcceptRole = 0
    ActionRole = 1
    instances = []

    def __init__(self, *a, **kw):
        self.pixmap = None
        self.buttons = []
        FakeBox.instances.append(self)

    def setObjectName(self, _n):
        pass

    def setIconPixmap(self, pm):
        self.pixmap = pm

    def addButton(self, text, _role):
        class _Btn:
            def setToolTip(self, _t):
                pass
        b = _Btn()
        self.buttons.append((text, b))
        return b

    def setDefaultButton(self, _b):
        pass

    def exec(self):
        return 0

    def clickedButton(self):
        return self.buttons[0][1] if self.buttons else None


class AskPhaseHidesEarlyPhasesTest(unittest.TestCase):
    """工程ごとに確かめる窓: 目的の絵は出さない。構図ラフ・アタリ・線画から先はキャンバスで見る"""

    def _window(self, d):
        from tests.test_works import window
        w = window(d)
        # 工程の絵は Pro の既定の経路（道具で工程のレイヤーに 1 本ずつ描く）で受ける。試験はコマを自分で進める
        w.PRO_TOOL_THREADED = False
        return w

    @staticmethod
    def _draw(w):
        """順番待ちの工程を、道具で描き終えるまで進める"""
        from tests.test_pro_draw_with_tools import drain
        drain(w)

    @staticmethod
    def _stop(w):
        q = getattr(w, "_pro_tool_queue", None)
        if q is not None:
            q.finish()

    def _ask(self, w, i, name, img):
        FakeBox.instances = []
        row = {"after": [], "fixed": True, "decides": "試し"}
        with mock.patch("PySide6.QtWidgets.QMessageBox", FakeBox):
            ans = w.ask_phase(i, name, img, row)
        self.assertEqual(ans, "go")
        return FakeBox.instances[-1]

    def test_purpose_image_is_not_shown(self):
        with TemporaryDirectory() as d:
            w = self._window(d)
            try:
                img = Image.new("RGB", (64, 96), (200, 40, 40))
                box = self._ask(w, 0, "目的", img)
                overlay = getattr(w.canvas, "overlay", None)
                self.assertTrue(overlay is None or not overlay.isVisible(), "「目的」の絵がキャンバスに出た")
                self.assertTrue(box.pixmap is None or box.pixmap.isNull(), "「目的」の絵が確かめる窓に出た")
            finally:
                w.hide()
                w.deleteLater()

    def test_atari_is_shown_on_its_layer(self):
        """描けたアタリの線（色鉛筆）がアタリのレイヤーにある回。
        キャンバスには白い紙ごとの鉛筆の下描きを重ねず、構図ラフとアタリのレイヤーが見える"""
        from atelier.ai.phases import PHASE_TAG
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        from tests.test_uifix import spin
        with TemporaryDirectory() as d:
            w = self._window(d)
            try:
                rough = Image.new("RGB", (64, 96), "white")
                ImageDraw.Draw(rough).rectangle([10, 10, 54, 86], outline=(120, 120, 120), width=2)
                atari = Image.new("RGB", (64, 96), "white")
                ImageDraw.Draw(atari).line([32, 5, 32, 90], fill=(220, 30, 30), width=3)
                for k, (phase, im) in enumerate((("構図ラフ", rough), ("アタリ", atari)), 1):
                    im.info[PHASE_TAG] = {"phase": phase, "no": k, "need": 9, "total": k, "layer": phase}
                    w.show_phase_work(im, im.info[PHASE_TAG])
                    self._draw(w)
                    spin()
                layer = next(l for l in w.canvas.layers if l.name == "アタリ")
                a = np.asarray(qimage_to_pil_rgba(layer.image))
                self.assertGreater(int((a[..., 3] > 0).sum()), 50, "アタリのレイヤーに線が無い")
                draft = Image.new("RGB", (64, 96), "white")   # 確かめに渡る st["image"]（鉛筆の下描き。白い紙ごと）
                ImageDraw.Draw(draft).ellipse([15, 20, 49, 60], outline=(60, 60, 60), width=2)
                box = self._ask(w, 2, "アタリ", draft)
                self.assertIsNone(box.pixmap)
                shown = qimage_to_pil(w.canvas.flatten()).convert("RGB")
                px = np.asarray(shown.resize((64, 96)), np.int16)
                red = (px[..., 0] - px[..., 1] > 80)
                self.assertGreater(int(red.sum()), 30, "キャンバスにアタリの色鉛筆の線が無い")
                overlay = getattr(w.canvas, "overlay", None)
                self.assertTrue(overlay is None or not overlay.isVisible(), "白い紙ごとの絵をキャンバスに重ねた（下のレイヤーが隠れる）")
            finally:
                self._stop(w)
                w.hide()
                w.deleteLater()

    def test_atari_without_layer_keeps_the_canvas_below(self):
        """色鉛筆のアタリが無い回は、検品用の下描きでキャンバスを覆わない。"""
        from atelier.app.window.image_convert import qimage_to_pil
        from PySide6.QtGui import QColor
        with TemporaryDirectory() as d:
            w = self._window(d)
            try:
                w.canvas.layers[0].image.fill(QColor(30, 160, 60))   # 下にある絵（緑一色）
                w.canvas.rebuild()
                draft = Image.new("RGB", (64, 96), "white")
                ImageDraw.Draw(draft).line([5, 48, 59, 48], fill=(220, 30, 30), width=3)
                box = self._ask(w, 2, "アタリ", draft)
                self.assertIsNone(box.pixmap)
                self.assertFalse(hasattr(w.canvas, "overlay"))
                over = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB"), np.int16)
                corner = over[2, 2]
                self.assertLess(int(abs(corner - np.array([30, 160, 60])).max()), 20, f"白い紙で下の絵を隠した（隅の色 {corner}）")
            finally:
                w.hide()
                w.deleteLater()

    def test_rough_is_shown_as_pencil_lines(self):
        """構図ラフの確かめ: 渡る絵（模型が描き重ねた、色の残る白い紙ごとの絵）を、そのままキャンバスに重ねない。
        構図ラフのレイヤーがある回は、レイヤーの見え方（鉛筆の色の無い線）をそのまま窓に出し、キャンバスには重ねない。
        レイヤーが無い回は、線にする処理（line_layer の mono）を通した色の無い線を、今のキャンバスの上に重ねる（白い紙で下を隠さない）。
        前は色付きの絵を白い紙ごと重ね、鉛筆の構図ラフのレイヤーがその下に隠れた"""
        from atelier.ai.phases import PHASE_TAG
        from atelier.app.window.image_convert import qimage_to_pil
        from PySide6.QtGui import QColor
        from tests.test_uifix import spin

        def colored():
            im = Image.new("RGB", (64, 96), "white")
            d = ImageDraw.Draw(im)
            d.ellipse([12, 10, 52, 50], fill=(230, 60, 40))   # 色の付いた人物（偽の描き手の絵と同じ形）
            d.rectangle([20, 50, 44, 90], fill=(40, 90, 220))
            return im

        def saturated(img) -> int:
            hsv = np.asarray(img.convert("RGB").convert("HSV"), np.int16)
            return int((hsv[..., 1] >= 30).sum())
        with TemporaryDirectory() as d:
            w = self._window(d)
            try:
                # レイヤーが無い回: 渡った絵はキャンバスに重ねない（覗く窓は外した）。下の絵（緑一色）はそのまま見える
                w.canvas.layers[0].image.fill(QColor(30, 160, 60))
                w.canvas.rebuild()
                box = self._ask(w, 1, "構図ラフ", colored())
                self.assertIsNone(box.pixmap)
                self.assertFalse(hasattr(w.canvas, "overlay"), "「構図ラフ」の絵をキャンバスに重ねた")
                a = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB"), np.int16)
                self.assertLess(int(abs(a[2, 2] - np.array([30, 160, 60])).max()), 20, f"白い紙で下の絵を隠した（隅の色 {a[2, 2]}）")
                red = (a[..., 0] - a[..., 1] > 80) & (a[..., 0] > 150)
                self.assertEqual(int(red.sum()), 0, "構図ラフの確かめで、色の付いた絵をキャンバスに重ねた（鉛筆の線にしていない）")
                # ラフ画のレイヤーがある回: キャンバスに重ねず、窓にはレイヤーの見え方（色の無い線）を出す
                w.canvas.layers[0].image.fill(QColor("white"))
                w.canvas.rebuild()
                rough = colored()
                rough.info[PHASE_TAG] = {"phase": "構図ラフ", "no": 1, "need": 9, "total": 1, "layer": "構図ラフ"}
                w.show_phase_work(rough, rough.info[PHASE_TAG])
                self._draw(w)
                spin()
                self.assertIn("構図ラフ", [l.name for l in w.canvas.layers], "この試験の前提: 構図ラフのレイヤーが無い")
                box = self._ask(w, 1, "構図ラフ", colored())
                self.assertIsNone(box.pixmap)
                self.assertFalse(hasattr(w.canvas, "overlay"), "構図ラフのレイヤーがあるのに、渡った絵をキャンバスに重ねた")
                shown = qimage_to_pil(w.canvas.flatten()).convert("RGB")
                self.assertLess(saturated(shown), 10, "キャンバスの構図ラフに色が残っている（鉛筆のレイヤーの見え方でない）")
            finally:
                self._stop(w)
                w.hide()
                w.deleteLater()

    def test_line_phase_image_is_not_overlaid(self):
        with TemporaryDirectory() as d:
            w = self._window(d)
            try:
                img = Image.new("RGB", (64, 96), (40, 40, 200))
                for i, name in ((1, "構図ラフ"), (3, "線画")):   # ラフ画は最初に見せる工程の絵。確かめる窓でも出す
                    box = self._ask(w, i, name, img)
                    self.assertFalse(hasattr(w.canvas, "overlay"), f"「{name}」の絵をキャンバスに重ねた")
                    self.assertIsNone(box.pixmap)
            finally:
                w.hide()
                w.deleteLater()


    def test_clean_confirmation_uses_the_canvas_layers(self):
        with TemporaryDirectory() as d:
            w = self._window(d)
            try:
                w.canvas.new_canvas(64, 96)
                clean = Image.new("RGB", (64, 96), "white")
                ImageDraw.Draw(clean).line((8, 12, 54, 82), fill="black", width=3)
                w.show_phase_work(clean, {"phase": "清書"})
                self._draw(w)
                self._ask(w, 4, "清書", Image.new("RGB", (64, 96), "blue"))
                self.assertFalse(hasattr(w.canvas, "overlay"))
                self.assertEqual(w.canvas.flatten().pixelColor(2, 2).name(), "#ffffff")
            finally:
                self._stop(w)
                w.hide()
                w.deleteLater()

    def test_rough_keeps_drawing_during_confirmation_without_thumbnail(self):
        from PySide6.QtWidgets import QLabel
        from atelier.paint import stroke_render
        from tests.test_uifix import spin
        with TemporaryDirectory() as d:
            w = self._window(d)
            try:
                w.canvas.new_canvas(64, 96)
                strokes = [{"tool": "pencil", "color": (60, 60, 60), "width": 4.0, "what": "輪郭",
                            "points": [(10, 12, 0.9), (56, 12, 0.9)]}]
                rough = stroke_render.render(strokes, (64, 96))
                w.show_phase_work(rough, {"phase": "構図ラフ", "strokes": strokes})
                queue = w._pro_tool_queue
                self.assertTrue(queue.active())
                box = self._ask(w, 1, "構図ラフ", rough)
                self.assertIsNone(box.pixmap)
                self.assertIsNone(w.progress_popup.findChild(QLabel, "progressThumb"))
                # 確かめの窓を出している間も、途中の絵はキャンバスに重ねない。道具は止まらず、描き終わるとレイヤーに線が入る
                self.assertFalse(hasattr(w.canvas, "overlay"))
                self.assertTrue(queue.active())
                self._draw(w)
                self.assertLess(w.canvas.flatten().pixelColor(50, 12).red(), 220)
            finally:
                self._stop(w)
                w.hide()
                w.deleteLater()
                spin()


class PresentationStartsBlankTest(unittest.TestCase):
    """窓へ渡る絵と筆の運び: 最初に出るのは構図ラフで、運びは白い紙から始まり序盤は土台に似ない"""

    def test_first_shown_is_line_art_and_reveal_starts_from_paper(self):
        shown, bases = [], []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                        say=lambda m: None, checks=checks(False),
                        on_preview=lambda im: shown.append(im.copy()), on_base=lambda im: bases.append(im.copy()))
        self.assertTrue(bases, "土台が渡ってこない（測る相手が無い）")
        base = bases[0]
        tagged = [im for im in shown if phases.PHASE_TAG in getattr(im, "info", {})]
        self.assertTrue(tagged, "工程の絵が渡ってこない")
        first = tagged[0]
        self.assertEqual(first.info[phases.PHASE_TAG].get("phase"), "構図ラフ")
        # 渡るラフ画は、土台の骨組みと大きな形から作った鉛筆のストロークを白い紙に描いた絵（F97）で、色の付いた土台そのものでも、
        # 土台から抜いた線（なぞり書き）でもない。ラフ画の中で模型が生成するのは土台の 1 回だけで、描き重ねはしない。
        # 次に渡るのは描けたアタリ（新規レイヤーに描く）
        from atelier.paint import stroke_render
        strokes = first.info[phases.PHASE_TAG].get("strokes")
        self.assertTrue(strokes, "構図ラフの印にストロークが無い")
        self.assertEqual(first.tobytes(), stroke_render.render(strokes, first.size).tobytes())
        self.assertNotEqual(first.tobytes(), pt.rough_from(base).tobytes())
        order = [im.info[phases.PHASE_TAG].get("phase") for im in tagged]
        self.assertEqual(next(x for x in order if x != "構図ラフ"), "アタリ")
        self.assertNotIn("目的", order)
        for im in tagged:   # 色の付いた土台そのものは、どの印でも渡らない
            self.assertFalse(im.size == base.size and im.tobytes() == base.tobytes(), "土台の絵が窓へ渡った")
        # 道具の運び（窓が show_phase_work で使う ToolPlayer）: 白い紙から、ラフ画を手本に鉛筆で 1 本ずつ描く
        from atelier.paint.tool_ops import PENCIL_COLOR
        from atelier.paint.tool_player import ToolJob
        from tests.test_pro_draw_with_tools import ToolDriver, make_canvas, visible
        from atelier.paint import pro_layers as pro
        canvas = make_canvas(*first.size)
        # 窓（pro_tool_draw._tool_prepare）と同じ頼みにする。描く側のストローク（印の strokes）の順に引き、ラフ画は消しゴムを使わない。
        # 前は印のストロークを渡さずに手本の絵からなぞり直す道を見ていて、ラフ画の薄い線を芯の濃さでなぞるので、描き進むほど
        # ラフ画から離れた（序盤 8.81・最後 7.93）。窓はその道を通らない
        plan = pro.stroke_ops(first.info[phases.PHASE_TAG], first.size, canvas.size_px(), "pencil", color=PENCIL_COLOR)
        self.assertTrue(plan, "構図ラフのストロークから道具の運びを作れない")
        drv = ToolDriver(canvas, ToolJob(first, "line", "pencil", color=PENCIL_COLOR, erase=False, plan=plan))
        frames = [Image.fromarray(visible(canvas, drv.tip_items()).astype(np.uint8))]
        while drv.active():
            drv.step()
            frames.append(Image.fromarray(visible(canvas, drv.tip_items()).astype(np.uint8)))
        white = Image.new("RGB", first.size, "white")
        self.assertLess(mad(frames[0], white), 1.0, "最初のコマが白い紙でない")
        # 序盤のコマは土台の絵に似ていない（完成に近い絵がチラつかない）。白い紙と土台の差の 8 割より土台から離れていること
        early = frames[max(1, len(frames) // 10)]
        paper = mad(white, base)
        self.assertGreater(mad(early, base), 0.8 * paper, f"序盤のコマが土台に近すぎる（序盤 {mad(early, base):.1f} / 白い紙 {paper:.1f}）")
        # 描き進むほど、渡したラフ画（手本）へ近づく（鉛筆は芯の 1 色なので手本と同じにはならない）。64x96 の偽の描き手で、前は
        # 序盤 14.7・最後 11.7（0.80 倍）、ラフ画を薄い鉛筆のスケッチにしてからは序盤 9.50・最後 7.59（0.80 倍）。差の絶対の量は
        # ラフ画の濃さで変わるので、序盤の 0.85 倍より近づくことを見る
        to_early, to_late = mad(early, first), mad(frames[-1], first)
        self.assertLess(to_late, 0.85 * to_early, f"描き進んでも構図ラフに近づかない（序盤 {to_early:.2f} / 最後 {to_late:.2f}）")
        # 道具は少しずつ描き足す（途中のコマは白と最後の絵の間にある）
        mid = np.asarray(frames[len(frames) // 2].convert("L"), np.float32)
        drawn = float((mid < 250).mean())
        self.assertGreater(drawn, 0.0)
        self.assertLess(drawn, 1.0)
        # 窓の筆の見せ方（完成した絵をなぞってのぞかせる brush_reveal）は Pro の工程に使わない
        from atelier.app.window import pro_tool_draw
        self.assertIn("構図ラフ", pro_tool_draw.TOOL_KINDS)

if __name__ == "__main__":
    unittest.main()
