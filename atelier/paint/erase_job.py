"""捨てた工程のレイヤーの画素を、消しゴムでなぞって消す頼み（ToolPlayer が 1 筆ずつ描く）。

見張りが工程の出力を捨てたとき（B-455）、前はその工程のレイヤーを 1 コマで外し、塗った面が一度に消えた
（試験 test_pro_only_brush_adds で、1 コマに 0.217 の画素が紙に戻った）。人は描いた物を一度に剥がさず、消しゴムでなぞって消す。
ここでは、レイヤーに残っている画素を消しゴムのストロークにし（refine_ops._erase_ops）、筆の速さでなぞる。
消しても残る所は、細い先で消し直す。進みが止まったら終える（回数では切らない）。消し終えて空になったレイヤーは窓が外す。
"""
from __future__ import annotations

import numpy as np

from atelier.paint import tool_motion
from atelier.paint.refine_ops import _erase_ops


class EraseJob:
    """レイヤーに残る画素を全部、消しゴムでなぞって消す。kind が line でも fill でもないので、ToolPlayer は
    画素合わせ（finish）も色ごとの整え（gmap）も行わず、first_ops → 比べ（score）→ 消し直し（refine）を進みが止まるまで回す"""

    kind = "erase"
    tool = "eraser"
    gmap = None
    # 消しゴムを動かす速さ（人の手の何倍か）。色の筆の tool_motion.PRO_SPEED のままだと、消しゴムの幅の帯が 1 コマに長く伸び、
    # 1 コマに 0.27% の画素が紙に戻った（192×288、試験の rate 2.5。1 コマの上限は 0.2%）。2.0 倍では 0.165〜0.184% で上限に近く、
    # 揺れで超えうるので、人が消しゴムでこする速さに近い 1.5 倍にする（私の推測）
    pace_x = 1.5
    line_x = None

    @staticmethod
    def _left(layer_rgba: np.ndarray) -> np.ndarray:
        return np.asarray(layer_rgba)[..., 3] > 0

    def first_ops(self, start=(0.0, 0.0)) -> list:
        # 描き始めるときの画素は、作業のレイヤーを ToolPlayer が渡さないので、比べの回（refine）から消し始める
        return []

    def score(self, layer_rgba: np.ndarray) -> dict:
        return {"error": int(self._left(layer_rgba).sum())}

    def refine(self, layer_rgba: np.ndarray, round_no: int, start=(0.0, 0.0)) -> list:
        left = self._left(layer_rgba)
        h, w = left.shape
        # 消しゴムの太さは実物の消しゴムの先（tool_motion.ERASER_MM の上限）まで。回を重ねるほど細い先で消し残りをなぞる
        # （refine_lines の消しと同じ考え）。画素で決めると、大きな絵では細すぎて消し終わらず、小さな絵では 1 コマに消える所が広すぎた
        _lo, hi = tool_motion.size_range_px("eraser", tool_motion.px_per_mm((w, h)))
        return _erase_ops(left, w, max(2.0, hi / (1 + round_no)), start)
