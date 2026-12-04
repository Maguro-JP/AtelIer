"""描き始めは白い紙から（利用者の決まり）: 土台の絵と、土台から出たサムネイル・アタリの絵を、
描いている途中の画面に出さない。工程ごとに確かめる窓（ask_phase）も、進みのポップアップも同じ。

- ask_phase: 目的・サムネイル・アタリ（NO_PREVIEW の工程）は絵を出さず、文だけで選ぶ。線画から先は今までどおり絵を出す
- show_phase_work: 工程の絵を進みのポップアップにそのまま出さない（キャンバスで筆が描いている途中に、
  隅の小さい絵で出来上がった工程の絵が先に見えた）
- 見せ方の順: phases.draw が窓へ渡す絵のうち、画面に出る最初の物は線画の工程の絵で、その筆の運びは白い紙から始まり、
  序盤のフレームは土台の絵に似ていない（描き始めに完成に近い絵がチラつかない）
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
    """工程ごとに確かめる窓でも、サムネイル・アタリの絵は出さない"""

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
                for i, name in ((0, "目的"), (1, "サムネイル"), (2, "アタリ")):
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
                box = self._ask(w, 3, "線画", img)
                overlay = getattr(w.canvas, "overlay", None)
                self.assertTrue(overlay is not None and overlay.isVisible())
                self.assertFalse(box.pixmap is None or box.pixmap.isNull())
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


class PenPainter(Painter):
    """ペンでなぞる描き（線画の言葉と下の絵を渡された描き）では、下の絵の線を濃いペンの線にして返す。
    本物の模型と同じく、なぞった線画はアタリと違う絵になる（アタリのまま返すと、なぞれなかった回として窓に出さない）"""

    def paint(self, prompt, seed, on_step=None, **kw):
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        if prompt.endswith(", " + phases.PEN_WORDS) and kw.get("base") is not None:
            return kw["base"].convert("RGB").point(lambda v: v if v > 200 else v // 3)
        return im


class PresentationStartsBlankTest(unittest.TestCase):
    """窓へ渡る絵と筆の運び: 最初に出るのは線画からで、運びは白い紙から始まり序盤は土台に似ない"""

    def test_first_shown_is_line_art_and_reveal_starts_from_paper(self):
        shown, bases = [], []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(PenPainter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                        say=lambda m: None, checks=checks(False),
                        on_preview=lambda im: shown.append(im.copy()), on_base=lambda im: bases.append(im.copy()))
        self.assertTrue(bases, "土台が渡ってこない（測る相手が無い）")
        base = bases[0]
        tagged = [im for im in shown if phases.PHASE_TAG in getattr(im, "info", {})]
        self.assertTrue(tagged, "工程の絵が渡ってこない")
        first = tagged[0]
        self.assertEqual(first.info[phases.PHASE_TAG].get("phase"), "線画")
        # 筆の運び（窓が show_phase_work で使う Player の Plan）: 白い紙から始める
        from atelier.paint.brush_reveal import Plan
        plan = Plan(None, first)
        f0 = plan.frame(0.0)
        white = Image.new("RGB", first.size, "white")
        self.assertLess(mad(f0, white), 1.0, "最初のコマが白い紙でない")
        # 序盤のコマは土台の絵に似ていない（完成に近い絵がチラつかない）。描き進むほど土台へ近づくのは構わない
        early = mad(plan.frame(0.1), base)
        late = mad(plan.frame(1.0), base)
        self.assertGreater(early, late + 5.0, f"序盤のコマが土台に近すぎる（序盤 {early:.1f} / 最後 {late:.1f}）")
        # 筆は少しずつ描き足す（途中のコマは白と最後の絵の間にある）
        mid = np.asarray(plan.frame(0.5).convert("L"), np.float32)
        drawn = float((mid < 250).mean())
        self.assertGreater(drawn, 0.0)
        self.assertLess(drawn, 1.0)


if __name__ == "__main__":
    unittest.main()
