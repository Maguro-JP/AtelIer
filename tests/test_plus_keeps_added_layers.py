"""Plus で描いている間に足したレイヤーが、描き終わりに消えないこと（B-710）。

描き終わりは、前の絵のレイヤーを外して紙と工程のレイヤーだけに並べ替える。描いている間に置いた加工の結果と、利用者が足した
レイヤーまで外し、元に戻すの途中の手もまとめて捨てていたので、どこからも戻せなかった。窓で描き終わりまで流して見る"""
import time
from unittest.mock import patch

from PIL import Image
from PySide6.QtGui import QColor, QPainter
from PySide6.QtTest import QTest

from atelier.ai.plus_pipeline import Inspection
from atelier.app.window.image_convert import qimage_to_pil
from tests import test_plus_replay_failure as replay_tests
from tests.test_proposals import Flow

COLORS = ["清書", "塗り", "影", "明暗", "ハイライト", "仕上げ"]


class PlusKeepsAddedLayersTest(Flow):
    configure = replay_tests.PlusReplayFailure.configure

    def draw_and(self, act, at="影", count=1, sheet=1):
        """sheet 枚目の at の工程の筆が動いている間に act を 1 回だけ行い、描き終わりまで流す。返りは手本の絵"""
        guide, _calls, stages = self.configure(count)
        w, done = self.w, False
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("fixture",))):
            self.start("minimal subject")
            end = time.time() + 240
            while w.thread is not None and time.time() < end:
                QTest.qWait(5)
                player = getattr(w, "_phase_player", None)
                if (not done and player is not None and player.active() and stages.count(at) == sheet and stages[-1] == at
                        and getattr(w.canvas, "ai_brush_layer", None) is not None):
                    done = True
                    act()
            self.settle()
        self.assertTrue(done, "筆の途中で触れなかった")
        self.assertFalse([s for s in self.said if "未完了" in s], self.said)
        self.assertEqual(len(w.batch), count, "描いた絵が保存されていない")
        return guide

    def names(self):
        return [layer.name for layer in self.w.canvas.layers]

    def layer(self, name):
        return next(layer for layer in self.w.canvas.layers if layer.name.split("（")[0] == name)   # 仕上げの名前には、確かめの結果の言葉が付く

    def seen(self):
        return qimage_to_pil(self.w.canvas.flatten()).convert("RGB")

    def add_user_layer(self):
        from atelier.paint.canvas import Layer, blank
        canvas = self.w.canvas
        canvas.snapshot_all()
        image = blank(*canvas.size_px())
        q = QPainter(image)
        q.fillRect(4, 4, 20, 20, QColor(10, 200, 30))
        q.end()
        canvas.layers.append(Layer("USER", image))
        canvas.current = len(canvas.layers) - 1
        canvas.rebuild()

    def test_a_removed_background_stays_and_the_stages_show_again(self):
        for at in ("線画", "影"):
            with self.subTest(at):
                guide = self.draw_and(self.w.remove_background, at)
                self.assertEqual(self.names().count("背景を消した絵"), 1, self.names())
                hidden = [name for name in COLORS if not self.layer(name).visible]
                self.assertEqual(hidden, [], "加工が隠した工程のレイヤーが、隠れたまま仕上がった")
                for name in ("構図ラフ", "アタリ", "描き込みラフ", "線画"):   # 工程の決まりで隠す物は、出し直さない
                    self.assertFalse(self.layer(name).visible, name)
                self.assertEqual(self.seen().tobytes(), guide.tobytes(), "見える絵が、保存した絵と違う")
                self.w.canvas.undo()   # 元に戻す 1 回で描く前に戻り、やり直すで加工の結果も戻る
                self.assertNotIn("仕上げ", self.names())
                self.w.canvas.redo()
                self.assertIn("背景を消した絵", self.names())

    def test_a_layer_the_user_hid_stays_hidden(self):
        def act():
            canvas = self.w.canvas
            canvas.set_visible(next(i for i, x in enumerate(canvas.layers) if x.name == "清書"), False, record=True)
            self.w.remove_background()
        self.draw_and(act)
        self.assertFalse(self.layer("清書").visible, "利用者が隠したレイヤーが、また出た")
        self.assertTrue(self.layer("塗り").visible)

    def test_a_layer_the_user_added_stays_with_its_paint(self):
        guide = self.draw_and(self.add_user_layer)
        mine = self.layer("USER")
        self.assertEqual(mine.image.pixelColor(10, 10), QColor(10, 200, 30))
        self.assertEqual(self.seen().tobytes(), guide.tobytes())

    def test_the_paper_before_the_drawing_is_still_replaced(self):
        """描く前の白紙のレイヤーは今まで通り外す。描いている間に元に戻す・やり直すをしても、足した物と取り違えない"""
        def act():
            self.add_user_layer()
            self.w.canvas.undo()
            self.w.canvas.redo()
        self.draw_and(act)
        self.assertIn("USER", self.names())
        self.assertFalse({"背景", "レイヤー 1"} & set(self.names()), self.names())

    def test_an_added_layer_follows_the_picture_when_the_canvas_grew(self):
        """止めている間に余白を足して再開した回などで、キャンバスが描き終わりの絵の大きさへ戻るときは、
        足したレイヤーも、絵の同じ所に重なるように合わせる"""
        guide, _calls, _stages = self.configure()
        w, path = self.w, self.d / "描き終わり.png"
        guide.save(path)
        w.canvas.new_canvas(*guide.size)
        w._pro_reset()
        w._pro_put(guide, "塗り")
        self.add_user_layer()
        w.canvas.add_margin(20, 0, 20, 0)
        self.assertTrue(w._put_pro_final(str(path), replace=True, reveal=False, exact_color=True))
        self.assertEqual(w.canvas.size_px(), guide.size)
        mine = self.layer("USER").image
        self.assertEqual((mine.width(), mine.height()), guide.size)
        self.assertEqual(mine.pixelColor(12, 12), QColor(10, 200, 30))
        self.assertEqual(mine.pixelColor(40, 40).alpha(), 0)
        w.canvas.set_visible(w.canvas.layers.index(self.layer("USER")), False)
        self.assertEqual(self.seen().tobytes(), guide.convert("RGB").tobytes(), "上に足したレイヤーの分だけ、下の絵の色がずれた")

    def test_two_pictures_finish_with_a_result_placed_on_either(self):
        for sheet in (1, 2):
            with self.subTest(sheet):
                guide = self.draw_and(self.w.remove_background, count=2, sheet=sheet)
                for path in self.w.batch:
                    with Image.open(path) as saved:
                        self.assertEqual(saved.convert("RGB").tobytes(), guide.tobytes())


if __name__ == "__main__":
    import unittest
    unittest.main()
