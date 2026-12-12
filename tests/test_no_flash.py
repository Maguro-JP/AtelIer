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

    def test_show_final_leaves_no_overlay(self):
        """描き終わりの絵を置いても、キャンバスに重ね絵の部品は立たない（覗く窓は外した）"""
        w = self.make_window()
        w.batch, w.job_kind, w._placed = ["x.png"], "draw", "x.png"
        w.show_final()
        self.assertFalse(hasattr(w.canvas, "overlay"))


class RefineThumbTest(unittest.TestCase):
    """refine の完成した出力は、進みポップアップのサムネイルに即座に出さない。
    Pro の回の途中の絵（refine の出力も、印のない拡散の途中も）は、キャンバスにもなぞって見せない。
    工程は道具が 1 画ずつ描くので、途中の絵は記録にだけ残す"""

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
        # （描く仕事が裏で動いていて、描き手が工程に分けて描いている）
        w.job = w._worker = object()
        w.job_kind = "draw"
        w.studio.last_phase_keep = w.studio.out / "phases"
        self.addCleanup(lambda: (setattr(w, "job", None), setattr(w, "_worker", None)))
        im = solid((220, 40, 40))
        im.info[REFINE_TAG] = True
        w.show_preview(im)
        from PySide6.QtWidgets import QLabel
        self.assertIsNone(w.progress_popup.findChild(QLabel, "progressThumb"))
        self.assert_not_traced(w)

    def test_plain_preview_uses_only_canvas(self):
        w = self.make_window()
        # 途中の絵を見せるのは Pro モードで描いている回だけ（AI モードの回はキャンバスにもポップアップにも出さない）。
        # 印のない途中の絵も、なぞって見せず、ポップアップに縮小図を出さない
        w.job = w._worker = object()
        w.job_kind = "draw"
        w.studio.last_phase_keep = w.studio.out / "phases"
        self.addCleanup(lambda: (setattr(w, "job", None), setattr(w, "_worker", None)))
        w.show_preview(solid((40, 40, 220)))
        from PySide6.QtWidgets import QLabel
        self.assertIsNone(w.progress_popup.findChild(QLabel, "progressThumb"))
        self.assert_not_traced(w)

    def assert_not_traced(self, w):
        """Pro の回の途中の絵は、なぞって見せない（工程は道具が 1 画ずつ描く。pro_tool_draw.py）。
        筆の見せ方も道具の列も動かず、覗く窓（重ね絵）も立たない"""
        player = getattr(w, "_phase_player", None)
        self.assertFalse(player is not None and player.active(), "途中の絵をなぞって見せました")
        queue = getattr(w, "_pro_tool_queue", None)
        self.assertFalse(queue is not None and queue.active(), "途中の絵を道具で描き始めました")
        self.assertFalse(hasattr(w.canvas, "overlay"))


class LayerPanelIconTest(unittest.TestCase):
    def test_layer_rows_show_current_images(self):
        """レイヤーの欄の縮小図は、レイヤーの絵が変わった次の更新で今の絵になる（重ね絵が無いので待たない）"""
        from atelier.paint.canvas import Canvas, blank
        from atelier.panels.layer_panel import LayerPanel
        from tests.test_uifix import app

        app()
        canvas = Canvas()
        canvas.new_canvas(60, 60)
        panel = LayerPanel(canvas)
        self.addCleanup(canvas.close)
        self.addCleanup(panel.close)
        rows = [panel.list.item(i) for i in range(panel.list.count())]
        self.assertEqual([item.text() for item in rows], [layer.name for layer in reversed(canvas.layers)])
        self.assertTrue(all(not item.icon().isNull() for item in rows))
        from PySide6.QtGui import QColor
        icon = rows[0].icon().cacheKey()
        self.assertFalse(hasattr(canvas, "overlay"))
        canvas.layers[-1].image = blank(60, 60, QColor("red"))
        panel.refresh()
        self.assertNotEqual(panel.list.item(0).icon().cacheKey(), icon)


if __name__ == "__main__":
    unittest.main()
