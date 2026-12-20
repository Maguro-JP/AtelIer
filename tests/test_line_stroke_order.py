"""Pro の線の工程（ラフ画・アタリ・線画・清書）を窓で描くとき、描く側が作ったストロークの順と形のまま引くかを確かめる。

前は窓が工程の絵の画素を升（格子のつながりの塊）に分けてなぞり直し、ラフ画は 946 本（長さの中央値 2.8 画素、8 画素未満が
682 本）の点のような切れ端になり、清書は 1 本の線を 13 画素ほどの切れに分けて上から下へ続けて引いた（順と y の相関 0.65）。
升ごとに印字するように見えた。今は印のストロークから操作を作り（pro_layers.stroke_ops）、その順（大きな形から細部へ）で引く。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from atelier.paint import pro_layers as pro  # noqa: E402
from atelier.paint.tool_player import ToolJob  # noqa: E402


def stroke(points, tool="pencil", width=2.0):
    return {"tool": tool, "color": (40, 40, 40), "width": width, "points": [(x, y, 0.8) for x, y in points], "what": "形"}


# 大きな形（外形の長い線）を先に、細部（短い線）をあとに並べた印。上から下の順ではない
STROKES = [stroke([(20, 180), (50, 20), (80, 180)]),     # 外形（長い）
           stroke([(30, 150), (70, 150)]),               # 下の方の横の線
           stroke([(45, 40), (55, 40)]),                 # 上の細部
           stroke([(48, 60), (52, 62)], tool="pen")]     # 細いペンの細部


class LineStrokeOrder(unittest.TestCase):
    def test_ops_follow_the_stroke_order_and_shape(self):
        tag = {"layer": pro.LINE_KINDS[0], "strokes": STROKES}
        ops = pro.stroke_ops(tag, (100, 200), (400, 400), "pencil")
        self.assertEqual(len(ops), len(STROKES))                       # 1 本を升ごとの切れに分けない
        self.assertEqual([op.tool for op in ops], ["pencil", "pencil", "pencil", "pen"])
        # 縦横比を保って真ん中に置く（fit と同じ）: 倍率 2、横のずらし 100。操作の点は画素の番号なので、道具が足す画素の真ん中
        # （tool_player.PIXEL_CENTER）を引いた所（足さないと窓の線が手本より半画素右下へずれた。B-400）
        self.assertEqual(tuple(ops[0].points[1]), (199.5, 39.5))
        self.assertEqual([round(op.points[0][1]) for op in ops], [360, 300, 80, 120])   # 印の順のまま（上から下へ並べ替えない）

    def test_tool_job_draws_the_given_strokes_first(self):
        tag = {"layer": pro.LINE_KINDS[2], "strokes": STROKES}
        plan = pro.stroke_ops(tag, (100, 200), (400, 400), "pencil")
        job = ToolJob(Image.new("RGB", (400, 400), "white"), "line", "pencil", plan=plan)
        self.assertEqual([id(op) for op in job.first_ops()], [id(op) for op in plan])

    def test_no_strokes_falls_back_to_tracing(self):
        self.assertIsNone(pro.stroke_ops({"layer": pro.LINE_KINDS[0]}, (100, 200), (400, 400), "pencil"))
        self.assertIsNone(pro.stroke_ops({"layer": pro.KINDS[-1], "strokes": STROKES}, (100, 200), (400, 400), "brush"))


if __name__ == "__main__":
    unittest.main()
