"""Pro の線画・清書の直しの回（崩れた手の囲みを描き直した線画、線画の形へ戻した清書）を、直しのレイヤーに描く道具の頼み。

前に描いた線のレイヤーの画素には触らない（消しゴムで消さない）。消しゴムが消してよいのは、同じ工程がいま置いた誤りだけで、
前の回の描き込みを消すと出来ていた絵を壊す（tests/test_pro_eraser_keeps_work.py）。直しは色の工程の直しと同じく、すぐ上に立てた
直しのレイヤー（「線画（直し）」）に描く:
- 手本から消えた線（6 本目の指など）の所は、紙の色の線で上から覆う（下のレイヤーの画素はそのまま。直しのレイヤーを隠せば戻る）
- 直した所（前の手本と線が違う所）の中だけ、今の手本の線を引く
囲みの外には何も置かない。描き足しの回は出さない（1 回で終える）。
"""
from __future__ import annotations

import numpy as np

from atelier.paint.tool_player import ToolJob

PAPER = (255, 255, 255)
COVER_TOOL = "pen"   # 覆う線は修正ペンのように不透明な細いペンで引く（鉛筆の白は薄く重なり、下の線が透けて残る）
COVER_MARGIN = 2.0   # 覆う線を消える線より太くする幅（直径。線の縁のにじみまで覆う。私の推測）


def to_cover(gone) -> np.ndarray:
    """覆う所（bool）。手本から消えた線の画素から、筆の縁の 1〜2 画素の外れ（SPECK 未満の塊）を除いた所。
    空なら覆う線は無く、直しは描き足すだけ（窓は直しのレイヤーを立てず、工程のレイヤーを使い回す）"""
    from atelier.paint.refine_ops import SPECK
    from atelier.paint.stroke_marks import label
    mask = np.asarray(gone, bool).copy()
    lab, n = label(mask)
    if n:
        sizes = np.bincount(lab.ravel(), minlength=n + 1)
        big = sizes >= SPECK
        big[0] = False
        mask = big[lab]
    return mask


class LineMendJob(ToolJob):
    """直した所（changed）の中だけを描く線の頼み。gone は手本から消えた線の画素（紙の色で覆う所）"""

    def __init__(self, sample, tool: str, changed, gone, color=None, pace_x=None):
        super().__init__(sample, "line", tool, color=color, erase=False, pace_x=pace_x)
        self.changed = np.asarray(changed, bool)
        self.gone = np.asarray(gone, bool)

    def _cover_ops(self, start):
        from atelier.paint.stroke_paths import cell_size, pieces, trace
        from atelier.paint.tool_ops import stroke_to_op
        mask = to_cover(self.gone)
        if not mask.any():
            return []
        h, w = mask.shape
        key = np.where(mask, 0, -1).astype(np.int32)
        ops = []
        for pc in pieces(key, ["line"], cell_size((w, h))):
            for st in trace(pc, w, max(1.0, pc.thickness_px() / 2.0)):
                op = stroke_to_op(st, COVER_TOOL, PAPER, "line", w)
                op.size += COVER_MARGIN
                # 入り抜きで端を細くすると、覆う線の端から下の線の端が覗く。覆う線は端まで同じ太さで引く（修正ペン）
                op.pressures = [1.0] * len(op.pressures)
                ops.append(op)
        return ops

    def first_ops(self, start=(0.0, 0.0)) -> list:
        from atelier.paint.line_ops import line_ops
        self._prepare()
        ops = self._cover_ops(start)
        if ops:
            start = tuple(ops[-1].points[-1][:2])
        return ops + line_ops(self.sample, self.tool, color=self.color, start=start, only=self.changed)

    def refine(self, layer_rgba, round_no: int, start=(0.0, 0.0)) -> list:
        return []
