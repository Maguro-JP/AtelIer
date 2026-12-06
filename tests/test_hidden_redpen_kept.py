"""利用者が隠した赤ペンの直しのレイヤーと、元に戻した直しのやり直すが、別の絵へ移って戻っても、窓を閉じて開き直しても残るか。
隠すのは見比べるための利用者の操作で、消すのは利用者がレイヤーの欄で消したときだけ（隠した物も、表示に戻さずにそのまま消せる）。
前は作業を残すたびに、隠した直しのレイヤーとやり直すの記録を黙って捨てていた。
直しは本物と同じ経路（Window.send の直す形 → 裏の糸の Job → Studio.fix → on_one）で、小さな偽の模型で流す"""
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

from atelier.ai.engine import Studio  # noqa: E402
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

    def test_startup_sweep_leaves_fix_in_progress(self):
        """開いた直後の片付け（sweep_old_redpen）は前の版の直しの絵だけを動かし、今の回の直しの絵（置く前に出力の置き場に
        一度書く）はごみ箱へ移さない。前は片付けの探しと直しが重なると、置く前の直しの絵がごみ箱へ移り、
        直しのレイヤーが置かれなかった（Actions と手元で 4〜30 回に 1 回）。重なる順を決めて流す"""
        from atelier.files import redpen_clean
        written, scanned = threading.Event(), threading.Event()
        real_scan, real_fix = redpen_clean.old_redpen_files, Studio.fix

        def scan(roots):
            written.wait(30)   # 直しの絵が出力の置き場に書かれてから探す
            try:
                return real_scan(roots)
            finally:
                scanned.set()

        def fix(studio, *a, **k):
            out = real_fix(studio, *a, **k)
            written.set()
            scanned.wait(30)
            q = getattr(self.w, "_io_queue", None)
            end = time.time() + 30
            while q is not None and q.unfinished_tasks and time.time() < end:
                time.sleep(0.01)   # 片付けの答えが画面の糸に届いてから、直しの絵を渡す（落ちた回と同じ順）
            return out

        self.close(self.w)
        with mock.patch.object(redpen_clean, "old_redpen_files", scan), mock.patch.object(Studio, "fix", fix):
            self.w = w = self.window()
            w.show_history_image(str(self.a))
            self.redpen_fix(w)
            self.wait(w)
        self.assertTrue(scanned.is_set(), "片付けが動いていない（試験の前提が崩れた）")
        self.assertEqual(sum(l.redpen for l in w.canvas.layers), 1, [l.name for l in w.canvas.layers])
        self.assertEqual(w.trash.entries(), [], "今の回の直しの絵がごみ箱へ移った")


if __name__ == "__main__":
    unittest.main()
