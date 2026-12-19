"""Pro の線画（あとに清書が来る回）を、描く側のストロークを 1 回引くだけで終える道具の頼み。

線画は清書の下描きで、線は細いままでよい。仕上げ（線の強弱・つなぎ・ゴミ消し・手本に合わせる描き足し）は清書の工程が受け持つ。
前は線画でも、描いたレイヤーを手本と比べて消しゴムで消しては細いペンで描き足す回（ToolJob.refine）を進みが止まるまで繰り返し、
清書の前に線画を清書していた（利用者の指摘「線画の段階で清書しようとしなくていい」）。
ここでは初めの描き込み（first_ops。描く側のストロークか、手本からのなぞり）だけを描き、描き足しの回は出さない。
回数や秒で切るのではなく、線画の工程に描き足しの仕事そのものを持たせない。清書の頼み（ToolJob）は前のまま描き足しまで行う。
"""
from __future__ import annotations

from atelier.paint.tool_player import ToolJob


class DraftLineJob(ToolJob):
    """初めの描き込みだけをする線の頼み。描き足し（refine）の回は空を返し、ToolPlayer はそこで工程を終える"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._first = False

    def first_ops(self, start=(0.0, 0.0)) -> list:
        # 同じ工程の描き直し（レイヤーに先に描いてある物がある回）は、初めの描き込みが比べて違う所を描く（ToolJob.first_ops の refine）
        self._first = True
        try:
            return super().first_ops(start)
        finally:
            self._first = False

    def refine(self, layer_rgba, round_no: int, start=(0.0, 0.0)) -> list:
        return super().refine(layer_rgba, round_no, start) if self._first else []
