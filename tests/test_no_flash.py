"""完成絵が一瞬でも画面に出る穴の試験。

ユーザーの決まり: 見せ方は白い紙から筆が線を 1 本ずつ描いていく様子で、最初から完成絵は
出さない。実は完成していても、今描いているように見せる。内側の一発絵（土台）は表に出さない。

監査で見つけた穴:
1. refine（描き重ね）の完成した出力が印なしで preview に流れ、進みポップアップの
   サムネイルに完成した現状の絵が即座に出ていた（工程の絵では出さない決まりになっている）。
   → refine の出力に印を付け、窓はその印の絵をポップアップに出さない。
2. レイヤーの欄の縮小図が、見せ方の最中でも置いたばかりの完成絵をそのまま出していた。
   → 重ね絵が出ている間は、一番上のレイヤーの縮小図を前のままに保つ。

なお、描き終えたときの show_final が重ね絵を外すのは、出荷済みの契約
（tests/test_uifix.py の FinalImageTest: 遅れた途中の絵が仕上がった絵を隠さない）
として決まっている形で、監査の初版で変えようとして契約側の試験が落ちたため、
そのままにしている。描き終わりは見せ方の「途中」ではない、という判断である。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402


def solid(rgb, size=(64, 64)):
    return Image.new("RGB", size, rgb)


class ShowFinalTest(unittest.TestCase):
    """show_final: 残った途中の絵の重ね絵は従来どおり外す（仕上がった絵が見えなくなるため。
    出荷済みの契約 tests/test_uifix.py の FinalImageTest と同じ形）"""

    def make_window(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakeWords
        from tests.test_editing import app
        from tests.test_phases import Painter
        app()
        d = Path(self.enterContext(TemporaryDirectory()))
        w = Window(Studio(FakeWords(), Painter(), d))
        self.addCleanup(lambda: (setattr(w, "dirty", False), w.close()))
        return w

    def test_show_final_strips_stale_overlay_when_idle(self):
        from atelier.app.window.image_convert import qimage_from_pil
        w = self.make_window()
        w.canvas.show_overlay(qimage_from_pil(solid((200, 200, 200))))   # 残った途中の絵の重ね絵
        self.assertTrue(w.canvas.overlay.isVisible())
        w.batch, w.job_kind, w._placed = ["x.png"], "draw", "x.png"
        w.show_final()
        self.assertFalse(w.canvas.overlay.isVisible())            # 従来どおり外れる


class RefineThumbTest(unittest.TestCase):
    """refine の完成した出力は、進みポップアップのサムネイルに即座に出さない。
    Pro モードで描いている回でも、印のない途中の絵（拡散の途中の絵・refine の出力）は筆にもポップアップにも出さず、
    タイムラプスにだけ残す（2026-12-05。Pro モードで筆で見せるのは工程ごとのレイヤーに描く工程の絵だけ。
    ノイズの絵の筆が何分も続き、終わったあともキャンバスがノイズで覆われたため）"""

    def make_window(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakeWords
        from tests.test_editing import app
        from tests.test_phases import Painter
        app()
        d = Path(self.enterContext(TemporaryDirectory()))
        w = Window(Studio(FakeWords(), Painter(), d))
        self.addCleanup(lambda: (setattr(w, "dirty", False), w.close()))
        w.thread = object()   # show_preview は描いている間だけ受ける
        self.addCleanup(lambda: setattr(w, "thread", None))
        return w

    def test_refine_output_not_in_popup_thumb(self):
        from atelier.ai.engine import REFINE_TAG
        w = self.make_window()
        # refine の完成した出力は、Pro モードの線画の工程から届く。窓を Pro モードで描いている最中の形にする
        # （描く仕事が裏で動いていて、描き手が工程に分けて描いている）。筆で見せるのは Pro モードで描いている回だけ
        w.job = w._worker = object()
        w.job_kind = "draw"
        w.studio.last_phase_keep = w.studio.out / "phases"
        self.addCleanup(lambda: (setattr(w, "job", None), setattr(w, "_worker", None)))
        im = solid((220, 40, 40))
        im.info[REFINE_TAG] = True
        self.assertTrue(w._pro_drawing(), "この試験の場面（Pro モードで描いている回）になっていない")
        w.show_preview(im)
        thumb = w.progress_popup.thumb
        self.assertTrue(thumb.isHidden() or thumb.pixmap() is None or thumb.pixmap().isNull())
        player = getattr(w, "_phase_player", None)
        self.assertFalse(player is not None and player.active(), "refine の出力（印の無い絵）を筆で描き始めた")

    def test_plain_preview_not_in_popup_thumb(self):
        w = self.make_window()
        w.job = w._worker = object()
        w.job_kind = "draw"
        w.studio.last_phase_keep = w.studio.out / "phases"
        self.addCleanup(lambda: (setattr(w, "job", None), setattr(w, "_worker", None)))
        self.assertTrue(w._pro_drawing(), "この試験の場面（Pro モードで描いている回）になっていない")
        frames = len(w.recorder.frames)
        w.show_preview(solid((40, 40, 220)))
        thumb = w.progress_popup.thumb
        self.assertTrue(thumb.isHidden() or thumb.pixmap() is None or thumb.pixmap().isNull(), "途中の絵をポップアップに出した")
        player = getattr(w, "_phase_player", None)
        self.assertFalse(player is not None and player.active(), "途中の絵を筆で描き始めた")
        self.assertEqual(len(w.recorder.frames), frames + 1, "タイムラプスには残す")


class LayerPanelIconTest(unittest.TestCase):
    """レイヤーの欄: 重ね絵で見せ方をしている間は、一番上のレイヤーの縮小図を
    置いた完成絵に差し替えない（キャンバスで描いている最中の絵が欄で先に見えないように）"""

    def make_panel(self):
        from atelier.panels.layer_panel import ROLE_INDEX, LayerPanel
        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app
        app()
        canvas = Canvas()
        canvas.new_canvas(60, 60)
        panel = LayerPanel(canvas)
        self.addCleanup(panel.close)
        self.addCleanup(canvas.close)
        return canvas, panel, ROLE_INDEX

    @staticmethod
    def top_icon(panel, ROLE_INDEX, layers):
        for i in range(panel.list.count()):
            item = panel.list.item(i)
            if item.data(ROLE_INDEX) == len(layers) - 1:
                pm = item.icon().pixmap(40, 40).toImage()
                c = pm.pixelColor(20, 20)
                return c.red(), c.green(), c.blue()
        raise AssertionError("一番上のレイヤーの行が無い")

    def test_icon_waits_for_presentation(self):
        from PySide6.QtGui import QColor, QImage
        canvas, panel, ROLE_INDEX = self.make_panel()
        top = canvas.layers[-1]
        red = QImage(60, 60, QImage.Format_ARGB32_Premultiplied)
        red.fill(QColor(220, 40, 40))
        top.image = red
        panel.refresh()
        r, g, b = self.top_icon(panel, ROLE_INDEX, canvas.layers)
        self.assertGreater(r, 150)
        self.assertLess(g, 110)
        # 見せ方の最中（重ね絵が出ている）に中身が完成絵へ差し替わっても、欄は前のまま
        cover = QImage(60, 60, QImage.Format_ARGB32_Premultiplied)
        cover.fill(QColor(255, 255, 255))
        canvas.show_overlay(cover)
        green = QImage(60, 60, QImage.Format_ARGB32_Premultiplied)
        green.fill(QColor(40, 200, 40))
        top.image = green
        panel.refresh()
        r, g, b = self.top_icon(panel, ROLE_INDEX, canvas.layers)
        self.assertGreater(r, 150)                                # まだ前の絵のまま
        self.assertLess(g, 110)
        # 見せ方が終われば（重ね絵が外れれば）欄も今の絵に追い付く
        canvas.show_overlay(None)
        panel.refresh()
        r, g, b = self.top_icon(panel, ROLE_INDEX, canvas.layers)
        self.assertGreater(g, 150)
        self.assertLess(r, 110)


if __name__ == "__main__":
    unittest.main()
