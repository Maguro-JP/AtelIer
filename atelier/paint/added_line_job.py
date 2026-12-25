"""線の工程の締めに、引き終えた線の上へ新しい線だけを足す道具の頼み（線画の最後に引く影の斜線。印の added）。

先に引いた線は描き直さず、消さず、混ぜて並べ替えない。足す線は、描く側のストロークの順のまま 1 本ずつ引く。
前は手本の絵とレイヤーを比べて足りない所をなぞる道しか無く、斜線が短い切れ端になり、近い順に端から並んだ。
止めて続けた回で、もう引いてある線は引かない（同じ斜線を 2 重に重ねない）。
"""
from __future__ import annotations

import numpy as np

from atelier.paint.draft_line_job import DraftLineJob

DRAWN = 40        # レイヤーの不透明さがこれより濃い画素は、もう引いてある（0〜255。筆の縁のにじみより濃く。私の推測）
DRAWN_MOST = 0.9  # 道のこの割合より多くが引いてあれば、その線は引き終えている（私の推測）
DRAWN_LEAST = 0.1  # 道のこの割合より少なければ、ほかの線との交わりとみて、線を切らずに全部引く（私の推測）


def undone(ops: list, drawn) -> list:
    """操作のうち、まだ引いていない物。途中まで引いた線は、残りの所だけを引く"""
    from atelier.paint.line_mend_job import within
    drawn = np.asarray(drawn, bool)
    h, w = drawn.shape
    out = []
    for op in ops:
        at = np.linspace(0.0, op.length, max(2, int(op.length) + 1))
        x = np.clip(np.rint(np.interp(at, op.arc, op.points[:, 0])).astype(int), 0, w - 1)
        y = np.clip(np.rint(np.interp(at, op.arc, op.points[:, 1])).astype(int), 0, h - 1)
        share = float(drawn[y, x].mean())
        if share <= DRAWN_LEAST:
            out.append(op)
        elif share < DRAWN_MOST:
            fine = type(op)(op.tool, op.color, op.size, np.column_stack([np.interp(at, op.arc, op.points[:, k]) for k in (0, 1)]),
                            np.interp(at, op.arc, op.pressures), op.kind, lead=op.lead)
            # 太さより短い残りは、引き終えた線の薄い抜きの所なので引かない（点を打たない）
            out += [x for x in within([fine], ~drawn) if x.length > op.size]
    return out


class AddedLineJob(DraftLineJob):
    """plan（足す線）だけを引く。plain は足す線を引く前の手本、layer_rgba は同じ工程の見えている線（工程のレイヤーと直しのレイヤー）。
    線がまだ 1 画素も無いレイヤー（窓を開き直して続けた回、利用者が隠したので立て直した回）では、先に plain の線を引く"""

    def __init__(self, sample, tool: str, plain, plan, layer_rgba, color=None, pace_x=None):
        super().__init__(sample, "line", tool, color=color, erase=False, plan=plan, pace_x=pace_x)
        from atelier.paint.tool_ops import rgb_on_white
        self.plain = rgb_on_white(plain)
        self.drawn = np.asarray(layer_rgba)[..., 3] > DRAWN

    def first_ops(self, start=(0.0, 0.0)) -> list:
        lines = []
        if not self.drawn.any():
            from atelier.paint.line_ops import line_ops
            from atelier.paint.pro_layers import PLAN_WIDE
            lines = line_ops(self.plain, self.tool, color=self.color, start=start, wide=PLAN_WIDE)
        return lines + undone(self.plan or [], self.drawn)
