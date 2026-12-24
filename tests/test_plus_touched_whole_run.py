"""Plus の全部の工程を通す間に、利用者がキャンバスやレイヤーの欄に触っても、最後まで描いて保存する（B-600）。

tests/test_plus_layer_change.py は塗りの 1 工程だけを見る。範囲を選ぶ・薄くした下描きを隠す、の 2 つは、そこを通っても
「筆の表示が中断されました」で絵全体が終わっていた。どちらも、薄くした下描きや選択の知らせが出そろう全工程でだけ起きる"""
import time
from itertools import groupby
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from atelier.ai.plus_pipeline import Inspection
from tests import test_plus_replay_failure as replay_tests
from tests.test_proposals import Flow

STAGES = ["構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "塗り", "影", "明暗", "ハイライト", "仕上げ"]


class PlusTouchedWholeRunTest(Flow):
    configure = replay_tests.PlusReplayFailure.configure

    def touch_while_drawing(self, act, at):
        """at の工程の筆が動いている間に act を 1 回ずつ行い、描き終わりまで流す。返りは手本の絵と、始めた工程の並び"""
        guide, _calls, stages = self.configure()
        w, done = self.w, []
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("fixture",))):
            self.start("minimal subject")
            end = time.time() + 240
            while w.thread is not None and time.time() < end:
                QTest.qWait(5)
                player = getattr(w, "_phase_player", None)
                if (player is not None and player.active() and stages and stages[-1] in at and stages[-1] not in done
                        and getattr(w.canvas, "ai_brush_layer", None) is not None):
                    done.append(stages[-1])
                    act()
            self.settle()
        self.assertEqual(done, list(at), "触れなかった工程がある（試せていない）")
        self.assertFalse([s for s in self.said if "未完了" in s])
        self.assertEqual([name for name, _same in groupby(stages)], STAGES)   # 描き直す工程は、同じ名前が続く
        self.assertEqual(len(w.batch), 1, "描いた絵が保存されていない")
        return guide, stages

    def test_choosing_layers_and_ranges_keeps_the_same_brush(self):
        def act():
            rows = self.w.layer_list
            rows.setCurrentRow(rows.count() - 1)
            QTest.qWait(20)
            rows.setCurrentRow(0)
            self.w.canvas.select_all()
            QTest.qWait(20)
            self.w.canvas.change_selection(None)
        guide, stages = self.touch_while_drawing(act, ("描き込みラフ", "清書", "塗り", "影"))
        self.assertEqual(stages, STAGES, "絵が変わらないのに、工程を描き直した")
        with Image.open(self.w.batch[0]) as saved:
            self.assertEqual(saved.convert("RGB").tobytes(), guide.tobytes())

    def test_hiding_a_dimmed_sketch_keeps_it_hidden(self):
        def act():
            canvas = self.w.canvas
            canvas.set_visible(next(i for i, item in enumerate(canvas.layers) if item.name == "構図ラフ"), False, record=True)
            canvas.changed.emit()
        self.touch_while_drawing(act, ("アタリ",))
        self.assertFalse(next(item for item in self.w.canvas.layers if item.name == "構図ラフ").visible, "隠したレイヤーがまた出た")

    def test_drawing_by_hand_does_not_end_the_picture(self):
        def act():
            canvas, view = self.w.canvas, self.w.canvas.viewport()
            canvas.set_tool("pen")
            middle = QPoint(view.width() // 2, view.height() // 2)
            QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, middle)
            QTest.mouseMove(view, middle + QPoint(9, 9))
            QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, middle + QPoint(9, 9))
        self.touch_while_drawing(act, ("描き込みラフ", "塗り"))
