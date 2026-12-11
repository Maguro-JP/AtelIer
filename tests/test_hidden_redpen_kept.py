"""利用者が隠した赤ペンの直しのレイヤーと、元に戻した直しのやり直すが、別の絵へ移って戻っても、窓を閉じて開き直しても残るか。
隠すのは見比べるための利用者の操作で、消すのは利用者がレイヤーの欄で消したときだけ（隠した物も、表示に戻さずにそのまま消せる）。
前は作業を残すたびに、隠した直しのレイヤーとやり直すの記録を黙って捨てていた。
直しは本物と同じ経路（Window.send の直す形 → 裏の糸の Job → Studio.fix → on_one）で、小さな偽の模型で流す"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from tests import test_layerkeep as layerkeep  # noqa: E402
from tests.test_draw import assume_parts  # noqa: E402


class HiddenRedpenKeptTest(unittest.TestCase):
    # 窓・絵 2 枚・赤ペンの直しの手順は LayerKeepTest から借りる。クラスをこのモジュールの名前に置くと、
    # unittest がその試験までここで流すので、関数だけを取る
    window = layerkeep.LayerKeepTest.window
    close = layerkeep.LayerKeepTest.close
    wait = layerkeep.LayerKeepTest.wait
    redpen_fix = layerkeep.LayerKeepTest.redpen_fix
    tearDown = layerkeep.LayerKeepTest.tearDown

    def setUp(self):
        assume_parts(self)   # 偽の描き手で直す道を、描く部品の無い機械でも通す
        layerkeep.LayerKeepTest.setUp(self)

    def fixed_and_hidden(self):
        """A の絵を赤ペンで直し、直しのレイヤーを利用者として隠す。隠したレイヤーの名前と画素の指紋を返す"""
        w = self.w
        w.show_history_image(str(self.a))
        self.redpen_fix(w)
        c = w.canvas
        fixed = [i for i, l in enumerate(c.layers) if l.redpen]
        self.assertEqual(len(fixed), 1, [l.name for l in c.layers])
        c.set_visible(fixed[0], False)   # 見比べるために隠す（レイヤーの欄の目の印と同じ）
        layer = c.layers[fixed[0]]
        return layer.name, layerkeep.pixels(layer)

    def redpen_layers(self, c):
        return [(l.name, l.visible, layerkeep.pixels(l)) for l in c.layers if l.redpen]

    def test_hidden_fix_survives_switching_pictures(self):
        name, finger = self.fixed_and_hidden()
        c = self.w.canvas
        n = len(c.layers)
        self.w.show_history_image(str(self.b))
        self.w.show_history_image(str(self.a))
        self.assertEqual(len(c.layers), n, [l.name for l in c.layers])
        self.assertEqual(self.redpen_layers(c), [(name, False, finger)], "隠した直しのレイヤーが、隠したまま元の画素で残っていない")

    def test_hidden_fix_survives_reopening(self):
        name, finger = self.fixed_and_hidden()
        self.close(self.w)
        self.w = w = self.window()
        w.show_history_image(str(self.a))
        self.assertEqual(self.redpen_layers(w.canvas), [(name, False, finger)], "閉じて開き直すと隠した直しのレイヤーが残っていない")

    def test_hidden_fix_can_be_deleted_without_showing(self):
        """隠したまま利用者が消したら、移って戻っても何も残らない"""
        self.fixed_and_hidden()
        c = self.w.canvas
        c.current = next(i for i, l in enumerate(c.layers) if l.redpen)
        c.delete_layer()
        self.assertFalse(any(l.redpen for l in c.layers))
        self.w.show_history_image(str(self.b))
        self.w.show_history_image(str(self.a))
        self.assertFalse(any(l.redpen for l in c.layers), [l.name for l in c.layers])

    def test_undone_fix_can_be_redone_after_switching(self):
        w = self.w
        w.show_history_image(str(self.a))
        self.redpen_fix(w)
        c = w.canvas
        made = self.redpen_layers(c)
        self.assertEqual(len(made), 1)
        c.tool = "pen"
        c.undo()   # 直しを元に戻す
        self.assertFalse(any(l.redpen for l in c.layers))
        w.show_history_image(str(self.b))
        w.show_history_image(str(self.a))
        self.assertTrue(c.redo_stack, "元に戻した直しのやり直すの記録が消えた")
        c.redo()
        self.assertEqual(self.redpen_layers(c), made, "やり直すで直しのレイヤーが戻らない")

    def test_startup_does_not_sweep_and_active_fix_is_kept(self):
        """An old PNG label never triggers startup cleanup or races the real correction worker."""
        from atelier.files import redpen_clean
        self.close(self.w)
        with mock.patch.object(redpen_clean, "old_redpen_files", wraps=redpen_clean.old_redpen_files) as scan:
            self.w = w = self.window()
            w.show_history_image(str(self.a))
            self.redpen_fix(w)
            self.wait(w)
            scan.assert_not_called()
        self.assertEqual(sum(l.redpen for l in w.canvas.layers), 1, [l.name for l in w.canvas.layers])
        self.assertEqual(w.trash.entries(), [], "今の回の直しの絵がごみ箱へ移った")


if __name__ == "__main__":
    unittest.main()
