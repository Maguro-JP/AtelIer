"""描き始めは白い紙から（利用者の決まり）: 土台の絵（色の付いた一発の絵）と、色分けのガイドを敷いたアタリの確かめの絵を、
描いている途中の画面に出さない。工程ごとに確かめる窓（ask_phase）も、進みのポップアップも同じ。
最初に見せる絵はラフ画（土台から抜いた鉛筆の線）で、白い紙から筆で描き込む（2026-12-05 に「線画から見せる」を置き換えた）。

- ask_phase: 目的（描かない工程。渡るのは土台）は絵を出さず、文だけで選ぶ。ラフ画・アタリ・線画から先は絵を出す
  （v0.1.0〜v0.1.82 はアタリも出していた）。アタリは Pro のレイヤーの形（薄いラフ画の上に色鉛筆の線）で見せ、
  鉛筆の下描きを白い紙ごと重ねて下のレイヤーを隠さない
- show_phase_work: 工程の絵を進みのポップアップに、筆がその工程を描き終えるまで出さない（前はそのまま出していて、
  キャンバスで筆が描いている途中に、隅の小さい絵で出来上がった工程の絵が先に見えた）。描き終えたら出す
  （v0.1.23〜v0.1.82 は工程の絵を出していた）。Pro モードの回でない移りの絵は出さない
- 見せ方の順: phases.draw が窓へ渡す絵のうち、画面に出る最初の物はラフ画の工程の絵で（次は描けたアタリの線）、その筆の運びは白い紙から始まり、
  序盤のフレームは土台の絵に似ていない（描き始めに完成に近い絵がチラつかない）。色の付いた土台そのものは渡らない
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
    """工程ごとに確かめる窓: 目的の絵は出さない。ラフ画・アタリ・線画から先は出す（アタリはレイヤーの形で）"""

    def _window(self, d):
        from tests.test_works import window
        return window(d)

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
                w.canvas.show_overlay(None)
                box = self._ask(w, 0, "目的", img)
                overlay = getattr(w.canvas, "overlay", None)
                self.assertTrue(overlay is None or not overlay.isVisible(), "「目的」の絵がキャンバスに出た")
                self.assertTrue(box.pixmap is None or box.pixmap.isNull(), "「目的」の絵が確かめる窓に出た")
            finally:
                w.hide()
                w.deleteLater()

    def test_atari_is_shown_on_its_layer(self):
        """描けたアタリの線（色鉛筆）がアタリのレイヤーにある回: 確かめる窓に、レイヤーの形の絵（薄いラフ画の上に色の線）を出す。
        キャンバスには白い紙ごとの鉛筆の下描きを重ねない（ラフ画とアタリのレイヤーがそのまま見える）"""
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
                for k, (phase, im) in enumerate((("ラフ画", rough), ("アタリ", atari)), 1):
                    im.info[PHASE_TAG] = {"phase": phase, "no": k, "need": 9, "total": k, "layer": phase}
                    w.show_phase_work(im, im.info[PHASE_TAG])
                    w._phase_player.finish()
                    spin()
                layer = next(l for l in w.canvas.layers if l.name == "アタリ")
                a = np.asarray(qimage_to_pil_rgba(layer.image))
                self.assertGreater(int((a[..., 3] > 0).sum()), 50, "アタリのレイヤーに線が無い")
                draft = Image.new("RGB", (64, 96), "white")   # 確かめに渡る st["image"]（鉛筆の下描き。白い紙ごと）
                ImageDraw.Draw(draft).ellipse([15, 20, 49, 60], outline=(60, 60, 60), width=2)
                w.canvas.show_overlay(None)
                box = self._ask(w, 2, "アタリ", draft)
                self.assertFalse(box.pixmap is None or box.pixmap.isNull(), "「アタリ」の絵が確かめる窓に出ない")
                shown = qimage_to_pil(box.pixmap.toImage()).convert("RGB")
                px = np.asarray(shown.resize((64, 96)), np.int16)
                red = (px[..., 0] - px[..., 1] > 80)
                self.assertGreater(int(red.sum()), 30, "確かめる窓の絵に、アタリの色鉛筆の線が無い")
                overlay = getattr(w.canvas, "overlay", None)
                self.assertTrue(overlay is None or not overlay.isVisible(), "白い紙ごとの絵をキャンバスに重ねた（下のレイヤーが隠れる）")
            finally:
                pl = getattr(w, "_phase_player", None)
                if pl is not None:
                    pl.finish()
                w.hide()
                w.deleteLater()

    def test_atari_without_layer_keeps_the_canvas_below(self):
        """アタリのレイヤーが無い回（前の版の途中保存から続けた回など）: 渡った絵を線だけにして今のキャンバスの上に重ねる。
        白い紙で下の絵を隠さない"""
        from atelier.app.window.image_convert import qimage_to_pil
        from PySide6.QtGui import QColor
        with TemporaryDirectory() as d:
            w = self._window(d)
            try:
                w.canvas.layers[0].image.fill(QColor(30, 160, 60))   # 下にある絵（緑一色）
                w.canvas.rebuild()
                draft = Image.new("RGB", (64, 96), "white")
                ImageDraw.Draw(draft).line([5, 48, 59, 48], fill=(220, 30, 30), width=3)
                w.canvas.show_overlay(None)
                box = self._ask(w, 2, "アタリ", draft)
                self.assertFalse(box.pixmap is None or box.pixmap.isNull(), "「アタリ」の絵が確かめる窓に出ない")
                overlay = w.canvas.overlay
                self.assertTrue(overlay.isVisible(), "「アタリ」の絵がキャンバスに出ない")
                over = np.asarray(qimage_to_pil(overlay.pixmap().toImage()).convert("RGB"), np.int16)
                corner = over[2, 2]
                self.assertLess(int(abs(corner - np.array([30, 160, 60])).max()), 20, f"白い紙で下の絵を隠した（隅の色 {corner}）")
            finally:
                w.canvas.show_overlay(None)
                w.hide()
                w.deleteLater()

    def test_rough_is_shown_as_pencil_lines(self):
        """ラフ画の確かめ: 渡る絵（模型が描き重ねた、色の残る白い紙ごとの絵）を、そのままキャンバスに重ねない。
        ラフ画のレイヤーがある回は、レイヤーの見え方（鉛筆の色の無い線）をそのまま窓に出し、キャンバスには重ねない。
        レイヤーが無い回は、線にする処理（line_layer の mono）を通した色の無い線を、今のキャンバスの上に重ねる（白い紙で下を隠さない）。
        前は色付きの絵を白い紙ごと重ね、鉛筆のラフ画のレイヤーがその下に隠れた"""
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
                # レイヤーが無い回: 色を抜いた線だけを、下の絵（緑一色）の上に重ねる
                w.canvas.layers[0].image.fill(QColor(30, 160, 60))
                w.canvas.rebuild()
                w.canvas.show_overlay(None)
                box = self._ask(w, 1, "ラフ画", colored())
                self.assertFalse(box.pixmap is None or box.pixmap.isNull(), "「ラフ画」の絵が確かめる窓に出ない")
                overlay = w.canvas.overlay
                self.assertTrue(overlay.isVisible(), "「ラフ画」の絵がキャンバスに出ない")
                over = qimage_to_pil(overlay.pixmap().toImage()).convert("RGB")
                a = np.asarray(over, np.int16)
                self.assertLess(int(abs(a[2, 2] - np.array([30, 160, 60])).max()), 20, f"白い紙で下の絵を隠した（隅の色 {a[2, 2]}）")
                red = (a[..., 0] - a[..., 1] > 80) & (a[..., 0] > 150)
                self.assertEqual(int(red.sum()), 0, "ラフ画の確かめで、色の付いた絵をキャンバスに重ねた（鉛筆の線にしていない）")
                w.canvas.show_overlay(None)
                # ラフ画のレイヤーがある回: キャンバスに重ねず、窓にはレイヤーの見え方（色の無い線）を出す
                w.canvas.layers[0].image.fill(QColor("white"))
                w.canvas.rebuild()
                rough = colored()
                rough.info[PHASE_TAG] = {"phase": "ラフ画", "no": 1, "need": 9, "total": 1, "layer": "ラフ画"}
                w.show_phase_work(rough, rough.info[PHASE_TAG])
                w._phase_player.finish()
                spin()
                self.assertIn("ラフ画", [l.name for l in w.canvas.layers], "この試験の前提: ラフ画のレイヤーが無い")
                w.canvas.show_overlay(None)
                box = self._ask(w, 1, "ラフ画", colored())
                overlay = getattr(w.canvas, "overlay", None)
                self.assertTrue(overlay is None or not overlay.isVisible(), "ラフ画のレイヤーがあるのに、渡った絵をキャンバスに重ねた")
                shown = qimage_to_pil(box.pixmap.toImage()).convert("RGB")
                self.assertLess(saturated(shown), 10, "確かめる窓のラフ画に色が残っている（鉛筆のレイヤーの見え方でない）")
            finally:
                pl = getattr(w, "_phase_player", None)
                if pl is not None:
                    pl.finish()
                w.canvas.show_overlay(None)
                w.hide()
                w.deleteLater()

    def test_line_phase_image_is_shown(self):
        with TemporaryDirectory() as d:
            w = self._window(d)
            try:
                img = Image.new("RGB", (64, 96), (40, 40, 200))
                for i, name in ((1, "ラフ画"), (3, "線画")):   # ラフ画は最初に見せる工程の絵。確かめる窓でも出す
                    w.canvas.show_overlay(None)
                    box = self._ask(w, i, name, img)
                    overlay = getattr(w.canvas, "overlay", None)
                    self.assertTrue(overlay is not None and overlay.isVisible(), f"「{name}」の絵がキャンバスに出ない")
                    self.assertFalse(box.pixmap is None or box.pixmap.isNull(), f"「{name}」の絵が確かめる窓に出ない")
            finally:
                w.canvas.show_overlay(None)
                w.hide()
                w.deleteLater()


class PhaseWorkPopupTest(unittest.TestCase):
    """工程の絵が届いたとき、進みのポップアップには筆がその工程を描き終えてから出す（描いている途中に出来上がりを先に見せない）"""

    def _send(self, w, color, phase="線画"):
        from atelier.ai.phases import PHASE_TAG
        img = Image.new("RGB", (64, 96), "white")
        ImageDraw.Draw(img).rectangle([8, 8, 56, 88], outline=color, width=4)
        tag = {"phase": phase, "no": 4, "need": 30, "total": 1, "layer": phase}
        img.info[PHASE_TAG] = tag
        w.show_phase_work(img, tag)

    def _thumb(self, w):
        pm = w.progress_popup.thumb.pixmap()
        return None if pm is None or pm.isNull() else pm

    def test_stage_image_in_popup_only_after_the_brush(self):
        from atelier.app.window.image_convert import qimage_to_pil
        from tests.test_uifix import spin
        from tests.test_works import window
        with TemporaryDirectory() as d:
            w = window(d)
            try:
                self._send(w, (30, 120, 60))
                spin()
                player = w._phase_player
                if player.active():   # 筆が描いている間は、出来上がった工程の絵を隅に出さない
                    self.assertIsNone(self._thumb(w), "筆が描き終える前に工程の絵が進みのポップアップに出た")
                player.finish()
                spin()
                pm = self._thumb(w)
                self.assertIsNotNone(pm, "筆が描き終えたのに、工程の絵が進みのポップアップに出ない")
                got = np.asarray(qimage_to_pil(pm.toImage()).convert("RGB"), np.int16)
                green = (got[..., 1] - got[..., 0] > 40)
                self.assertTrue(green.any(), "進みのポップアップの絵が、描いた工程の絵（緑の線）ではない")
            finally:
                pl = getattr(w, "_phase_player", None)
                if pl is not None:
                    pl.finish()
                w.hide()
                w.deleteLater()
                spin()

    def test_old_run_brush_does_not_fill_a_new_run_popup(self):
        """前の Pro の回の筆を、次の回（AI モードなど）が見せ終えさせても、前の回の工程の絵を新しい回のポップアップに出さない"""
        from tests.test_uifix import spin
        from tests.test_works import window
        with TemporaryDirectory() as d:
            w = window(d)
            try:
                self._send(w, (30, 120, 60))
                w._pro_reset()   # 次の回を始めた（_draw_now・_start_job・resume_paused が呼ぶ）
                w.progress_popup._new_run()
                w._reveal_end()   # AI モードの途中の絵を出す前に、前の回の筆を見せ終える
                spin()
                self.assertIsNone(self._thumb(w), "前の回の工程の絵が新しい回の進みのポップアップに出た")
            finally:
                pl = getattr(w, "_phase_player", None)
                if pl is not None:
                    pl.finish()
                w.hide()
                w.deleteLater()
                spin()


class PresentationStartsBlankTest(unittest.TestCase):
    """窓へ渡る絵と筆の運び: 最初に出るのはラフ画で、運びは白い紙から始まり序盤は土台に似ない"""

    def test_first_shown_is_line_art_and_reveal_starts_from_paper(self):
        shown, bases, roughs = [], [], []

        class RoughPainter(Painter):
            """ラフの画材の描き重ね（ラフ画の 1 回目）に渡った下敷きと、描いた絵を覚える"""
            def paint(self, prompt, seed, on_step=None, **kw):
                out = super().paint(prompt, seed, on_step=on_step, **kw)
                if kw.get("base") is not None and prompt.endswith(phases.ROUGH_WORDS) and not roughs:
                    roughs.append((kw["base"].copy(), out.copy()))
                return out
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(RoughPainter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                        say=lambda m: None, checks=checks(False),
                        on_preview=lambda im: shown.append(im.copy()), on_base=lambda im: bases.append(im.copy()))
        self.assertTrue(bases, "土台が渡ってこない（測る相手が無い）")
        base = bases[0]
        tagged = [im for im in shown if phases.PHASE_TAG in getattr(im, "info", {})]
        self.assertTrue(tagged, "工程の絵が渡ってこない")
        first = tagged[0]
        self.assertEqual(first.info[phases.PHASE_TAG].get("phase"), "ラフ画")
        # 内側の下描き（後の工程の土台）: 土台から抜いた線の絵を下敷きに、模型がラフの画材で 1 回描き重ねる（B-144）。
        self.assertTrue(roughs, "ラフ画をラフの画材で描き重ねていない")
        under, drawn_rough = roughs[0]
        self.assertEqual(under.tobytes(), pt.rough_from(base).tobytes())   # 下敷きは土台から抜いた線の絵
        # 渡るラフ画は、土台の骨組みと大きな形から作った鉛筆のストロークを白い紙に描いた絵（F97）で、色の付いた土台そのものでも、
        # 土台から抜いた線（なぞり書き）でも、模型が描き重ねた内側の下描きでもない。次に渡るのは描けたアタリ（新規レイヤーに描く）
        from atelier.paint import stroke_render
        strokes = first.info[phases.PHASE_TAG].get("strokes")
        self.assertTrue(strokes, "ラフ画の印にストロークが無い")
        self.assertEqual(first.tobytes(), stroke_render.render(strokes, first.size).tobytes())
        self.assertNotEqual(first.tobytes(), pt.rough_from(base).tobytes())
        self.assertNotEqual(first.tobytes(), drawn_rough.tobytes(), "模型が描き重ねた下描きがラフ画として渡った")
        order = [im.info[phases.PHASE_TAG].get("phase") for im in tagged]
        self.assertEqual(next(x for x in order if x != "ラフ画"), "アタリ")
        self.assertNotIn("目的", order)
        for im in tagged:   # 色の付いた土台そのものは、どの印でも渡らない
            self.assertFalse(im.size == base.size and im.tobytes() == base.tobytes(), "土台の絵が窓へ渡った")
        # 筆の運び（窓が show_phase_work で使う Player の Plan）: 白い紙から始める
        from atelier.paint.brush_reveal import Plan
        plan = Plan(None, first)
        f0 = plan.frame(0.0)
        white = Image.new("RGB", first.size, "white")
        self.assertLess(mad(f0, white), 1.0, "最初のコマが白い紙でない")
        # 序盤のコマは土台の絵に似ていない（完成に近い絵がチラつかない）。描き進むほど土台へ近づくのは構わない。
        # ラフ画は白い紙の上のまばらな鉛筆の線で、最後のコマも土台から遠い（F97）。なので最後のコマとの差ではなく、
        # 白い紙と土台の差の 8 割より土台から離れていること（土台の色や形が序盤に出ていないこと）で見る
        # 濃い鉛筆の線は土台の明るい所に乗ると土台から遠ざかるので、最後のコマが序盤より土台から遠いことはある（比べない）
        early = mad(plan.frame(0.1), base)
        paper = mad(white, base)
        self.assertGreater(early, 0.8 * paper, f"序盤のコマが土台に近すぎる（序盤 {early:.1f} / 白い紙 {paper:.1f}）")
        # 描き進むほど、渡したラフ画（鉛筆のストロークの絵）へ近づく（差は前の版と同じ 5 以上。人形で測ると 17.8）。前の「最後のコマほど土台に近い」の確かめを、
        # 筆が描き込む相手（渡した絵）に向けて残す
        to_early, to_late = mad(plan.frame(0.1), first), mad(plan.frame(1.0), first)
        self.assertGreater(to_early, to_late + 5.0, f"描き進んでもラフ画に近づかない（序盤 {to_early:.2f} / 最後 {to_late:.2f}）")
        # 筆は少しずつ描き足す（途中のコマは白と最後の絵の間にある）
        mid = np.asarray(plan.frame(0.5).convert("L"), np.float32)
        drawn = float((mid < 250).mean())
        self.assertGreater(drawn, 0.0)
        self.assertLess(drawn, 1.0)


if __name__ == "__main__":
    unittest.main()
