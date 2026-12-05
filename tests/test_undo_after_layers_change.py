"""レイヤーの並びが裏で変わったあとも、元に戻すが記録したときのレイヤーに当たるか。
元に戻すの記録（("one", 番号, 絵)）はレイヤーの並びの番号で持つ。並びを変える処理が記録を積まずに番号をずらすと、
元に戻すで並びの外を読んで落ちるか（IndexError）、隣のレイヤーへ前の絵を書き戻していた。
並びが裏で変わる道は 2 つあった。絵を替える前に作業を残すとき（隠した赤ペンの直しのレイヤーを抜いていた）と、
工程の絵を一番下の隠したレイヤーに足すとき（検品を通っていない絵、止めたとき）。
線は人が描くのと同じ経路（Canvas.draw_stroke）で引き、窓の処理（show_history_image、_put_phases、place）を通す"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from tests import test_layerkeep as layerkeep  # noqa: E402


class UndoAfterLayersChangeTest(unittest.TestCase):
    # 窓と絵 2 枚の用意は LayerKeepTest から借りる。クラスをこのモジュールの名前に置くと、
    # unittest がその試験までここで流すので、関数だけを取る
    setUp = layerkeep.LayerKeepTest.setUp
    window = layerkeep.LayerKeepTest.window
    close = layerkeep.LayerKeepTest.close
    tearDown = layerkeep.LayerKeepTest.tearDown

    def stroke(self, c, i, color):
        """レイヤー i を選び、人が描くのと同じ経路で 1 本引く（元に戻すに ("one", i) が 1 つ積まれる）"""
        c.select(i)
        w, h = c.size_px()
        c.draw_stroke([(w * 0.2, h * 0.5), (w * 0.8, h * 0.5)], color=color, size=6)

    def fingers(self, c):
        return {l.name: layerkeep.pixels(l) for l in c.layers}

    def assert_records_line_up(self, c):
        # 記録と操作の履歴の欄の名前は 1 つずつ対になる（落ちると記録だけが消えて名前が残り、欄の並びがずれた）
        self.assertEqual(len(c.undo_stack), len(c.undo_names))
        self.assertEqual(len(c.redo_stack), len(c.redo_names))

    def picture(self, name, color):
        p = self.out / name
        w, h = self.w.canvas.size_px()
        Image.new("RGB", (w, h), color).save(p)
        return str(p)

    def test_undo_after_switching_away_from_a_hidden_fix(self):
        """隠した赤ペンの直しの上のレイヤーに描き、別の絵へ移って戻ってから元に戻すと、描いたレイヤーが元に戻る"""
        w = self.w
        w.show_history_image(str(self.a))
        c = w.canvas
        w.put_result(self.picture("fix.png", (200, 40, 40)), "AI の直し 1")
        c.layers[c.current].redpen = True   # 赤ペンの直しと同じ印（_put_fix の結果と同じ置き方）
        c.add_layer()
        c.add_layer()
        top2, top1 = c.layers[-1].name, c.layers[-2].name
        blank = self.fingers(c)
        self.stroke(c, len(c.layers) - 2, "#00a000")
        self.stroke(c, len(c.layers) - 1, "#0000ff")
        c.set_visible(next(i for i, l in enumerate(c.layers) if l.redpen), False)   # 見比べるために隠す
        drawn = self.fingers(c)
        self.assertNotEqual(drawn[top1], blank[top1])
        self.assertNotEqual(drawn[top2], blank[top2])
        w.show_history_image(str(self.b))
        w.show_history_image(str(self.a))
        c.tool = "pen"
        c.undo()
        c.undo()
        now = self.fingers(c)
        self.assertEqual(now[top2], blank[top2], "上の線が元に戻らない")
        self.assertEqual(now[top1], blank[top1], "下の線が元に戻らない")
        for name, finger in drawn.items():
            if name not in (top1, top2) and name in now:
                self.assertEqual(now[name], finger, f"元に戻すで「{name}」が書き換わった")
        self.assert_records_line_up(c)

    def phase_rows(self):
        return [{"phase": name, "image": self.picture(f"phase{i}.png", (i * 60, 90, 0)), "found": [], "fixed": False,
                 "after": [], "seconds": 1.0} for i, name in enumerate(["構図", "線画"], 1)]

    def test_undo_after_phase_layers_are_added_below(self):
        """描いた線のあとに工程の絵（検品を通っていない絵）を一番下に足しても、元に戻すは線を引いたレイヤーに当たり、
        隠した工程の絵を書き換えない"""
        w = self.w
        w.show_history_image(str(self.a))
        c = w.canvas
        ai = c.layers[c.current].name
        before = layerkeep.pixels(c.layers[c.current])
        self.stroke(c, c.current, "#ff00ff")
        w.job_kind = "draw"
        w.studio.last_phases = self.phase_rows()
        w._put_phases(also=(self.picture("unpassed.png", (10, 10, 10)), "検品を通っていない絵"))
        hidden = {l.name: layerkeep.pixels(l) for l in c.layers if not l.visible}
        self.assertEqual(len(hidden), 3, [l.name for l in c.layers])
        c.tool = "pen"
        for _ in range(2):   # 足した工程の絵を外す 1 手と、線を戻す 1 手
            c.undo()
            for l in c.layers:
                if l.name in hidden:
                    self.assertEqual(layerkeep.pixels(l), hidden[l.name], f"元に戻すで隠した「{l.name}」が書き換わった")
            self.assert_records_line_up(c)
        self.assertEqual(layerkeep.pixels(next(l for l in c.layers if l.name == ai)), before, "線を引いた AI の絵が元に戻らない")
        c.redo()
        c.redo()
        self.assertEqual(set(hidden), {l.name for l in c.layers if not l.visible}, "やり直すで工程の絵が戻らない")

    def test_one_undo_still_returns_to_the_previous_picture(self):
        """新しく描いた絵を置いてすぐ工程の絵を足した回は、元に戻す 1 回で前の絵に戻る（工程の絵の分の手を増やさない）"""
        w = self.w
        w.show_history_image(str(self.a))
        c = w.canvas
        names = [l.name for l in c.layers]
        w.mode.setCurrentIndex(0)
        w.job_kind = "draw"
        w.studio.last_phases = self.phase_rows()
        w.images.append("x")
        w.place(self.picture("final.png", "white"))
        w._put_phases()
        self.assertTrue(any(l.name.startswith("工程") for l in c.layers))
        c.tool = "pen"
        c.undo()
        self.assertEqual([l.name for l in c.layers], names)
        self.assert_records_line_up(c)


if __name__ == "__main__":
    unittest.main()
