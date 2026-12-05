"""描き始めは白い紙から（利用者の決まり）: 土台の絵（色の付いた一発の絵）と、色分けのガイドを敷いたアタリの確かめの絵を、
描いている途中の画面に出さない。工程ごとに確かめる窓（ask_phase）も、進みのポップアップも同じ。
最初に見せる絵はラフ画（土台から抜いた鉛筆の線）で、白い紙から筆で描き込む（2026-12-05 に「線画から見せる」を置き換えた）。

- ask_phase: 目的・アタリ（ガイドを敷いた確かめの絵）は絵を出さず、文だけで選ぶ。ラフ画と、線画から先は絵を出す
- show_phase_work: 工程の絵を進みのポップアップにそのまま出さない（キャンバスで筆が描いている途中に、
  隅の小さい絵で出来上がった工程の絵が先に見えた）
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
from PIL import Image  # noqa: E402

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
    """工程ごとに確かめる窓でも、目的・アタリの絵は出さない（ラフ画と、線画から先は出す）"""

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

    def test_thumbnail_and_atari_images_are_not_shown(self):
        with TemporaryDirectory() as d:
            w = self._window(d)
            try:
                img = Image.new("RGB", (64, 96), (200, 40, 40))
                for i, name in ((0, "目的"), (2, "アタリ")):
                    w.canvas.show_overlay(None)
                    box = self._ask(w, i, name, img)
                    overlay = getattr(w.canvas, "overlay", None)
                    self.assertTrue(overlay is None or not overlay.isVisible(),
                                    f"「{name}」の絵がキャンバスに出た")
                    self.assertTrue(box.pixmap is None or box.pixmap.isNull(),
                                    f"「{name}」の絵が確かめる窓に出た")
            finally:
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
    """工程の絵が届いたとき、進みのポップアップに出来上がった絵をそのまま出さない"""

    def test_stage_image_not_in_progress_popup(self):
        from atelier.ai.phases import PHASE_TAG
        from tests.test_uifix import spin
        from tests.test_works import window
        with TemporaryDirectory() as d:
            w = window(d)
            try:
                img = Image.new("RGB", (64, 96), (30, 120, 60))
                tag = {"phase": "線画", "no": 4, "need": 30, "total": 1}
                img.info[PHASE_TAG] = tag
                w.show_phase_work(img, tag)
                spin()
                pm = w.progress_popup.thumb.pixmap()
                self.assertTrue(pm is None or pm.isNull(), "工程の絵が進みのポップアップに出た")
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
        self.assertEqual(first.info[phases.PHASE_TAG].get("phase"), "ラフ画")
        # 渡るラフ画は、土台の骨組みと大きな形から作った鉛筆のストロークを白い紙に描いた絵（F97）で、色の付いた土台そのものでも、
        # 土台から抜いた線（なぞり書き）でもない。次に渡るのは描けたアタリ（新規レイヤーに描く）
        from atelier.paint import stroke_render
        strokes = first.info[phases.PHASE_TAG].get("strokes")
        self.assertTrue(strokes, "ラフ画の印にストロークが無い")
        self.assertEqual(first.tobytes(), stroke_render.render(strokes, first.size).tobytes())
        self.assertNotEqual(first.tobytes(), pt.rough_from(base).tobytes())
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
