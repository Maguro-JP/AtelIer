"""Pro の線画・清書の直しの回（崩れた手の囲みを描き直した線画、線画の形へ戻した清書）を、直しのレイヤーに描く道具の頼み。

前に描いた線のレイヤーの画素には触らない（消しゴムで消さない）。消しゴムが消してよいのは、同じ工程がいま置いた誤りだけで、
前の回の描き込みを消すと出来ていた絵を壊す（tests/test_pro_eraser_keeps_work.py）。直しは色の工程の直しと同じく、すぐ上に立てた
直しのレイヤー（「線画（直し）」）に描く:
- 手本から消えた線（6 本目の指など）の所は、紙の色の線で上から覆う（下のレイヤーの画素はそのまま。直しのレイヤーを隠せば戻る）
- 直した所（前の手本と線が違う所）の中だけ、今の手本の線を引く。描く側のストロークがあれば、直した所を通る所だけを、
  その順・太さ・筆圧のまま引く（工程の絵を描くときと同じ線になる）。無ければ手本の絵からなぞる
囲みの外には何も置かない。消しゴムは使わない。覆い残した線は、進みが止まるまで覆い直す。清書の直しは、見えている線が
手本に足りない所を、進みが止まるまで描き足す（線画の直しは描き足さない。線画で清書しない決まり。draft_line_job）。
前は、手本の絵からなぞった初めの 1 回で終えていた。なぞる道は升（実寸で 4 画素）の重心をつなぐので、実寸の清書の太い線は
細く切れ切れになり、消えた線は片側の縁が覆われずに残った（832×1216 で、直した所の線の内側の 40% が紙のまま、消えた線が
78 画素見えた。B-473）。
"""
from __future__ import annotations

import numpy as np

from atelier.paint.tool_player import ToolJob

PAPER = (255, 255, 255)
COVER_TOOL = "pen"   # 覆う線は修正ペンのように不透明な細いペンで引く（鉛筆の白は薄く重なり、下の線が透けて残る）
COVER_MARGIN = 2.0   # 覆う線を消える線より太くする幅（直径。線の縁のにじみまで覆う。私の推測）
COVER_DONE = 235     # 直しのレイヤーの不透明さがこれ以上の画素は、下の線が見えない（覆えた）とみる（下の線が 1 割も透けない。私の推測）
PAPER_MIN = 250      # 直しのレイヤーで、3 つの色がどれもこれ以上の画素は紙の色の覆い（線ではない。窓の pro_tool_draw と同じ物差し）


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


def within(ops: list, mask) -> list:
    """操作のうち、mask（bool）の中を通る所だけを切り出す。点の順・太さ・筆圧は変えない（切り口でも入り抜きを付け直さない。
    切り口は下のレイヤーの同じ線につながる所で、細らせると継ぎ目が見える）。切り口は 1 点だけ外まで引く"""
    from atelier.paint.tool_ops import Op
    mask = np.asarray(mask, bool)
    h, w = mask.shape
    out = []
    for op in ops:
        x = np.clip(np.rint(op.points[:, 0]).astype(int), 0, w - 1)
        y = np.clip(np.rint(op.points[:, 1]).astype(int), 0, h - 1)
        inside = mask[y, x]
        if inside.all():
            out.append(op)
            continue
        idx = np.flatnonzero(inside)
        if not len(idx):
            continue
        cut = np.flatnonzero(np.diff(idx) > 1)
        for a, b in zip(np.concatenate([idx[:1], idx[cut + 1]]), np.concatenate([idx[cut], idx[-1:]])):
            a, b = max(0, int(a) - 1), min(len(inside) - 1, int(b) + 1)
            if b > a:
                out.append(Op(op.tool, op.color, op.size, op.points[a:b + 1], op.pressures[a:b + 1], op.kind))
    return out


class LineMendJob(ToolJob):
    """直した所（changed）の中だけを描く線の頼み。gone は手本から消えた線の画素（紙の色で覆う所）。
    plan は描く側のストロークから作った操作（pro_layers.stroke_ops）、parts は道具ごとの受け持ち（pro_layers.tool_parts）、
    under は直しのレイヤーの下に見えている同じ工程の線の濃さ（工程のレイヤーと前の直しのレイヤーの不透明さ。uint8）。
    topup を外すと、線の描き足しをしない（あとに清書が来る線画の直し）"""

    def __init__(self, sample, tool: str, changed, gone, color=None, pace_x=None, plan=None, parts=None, under=None,
                 topup: bool = True):
        super().__init__(sample, "line", tool, color=color, erase=False, parts=parts, plan=plan, pace_x=pace_x)
        self.changed = np.asarray(changed, bool)
        self.gone = np.asarray(gone, bool)
        self.under = None if under is None else np.asarray(under, np.uint8)
        self.topup = topup

    def _cover_ops(self, start, left=None):
        """消えた線を紙の色で覆う線。left（bool）を渡すと、その画素（覆い残し）だけを覆う"""
        from atelier.paint.stroke_paths import cell_size, centered, pieces, trace
        from atelier.paint.tool_ops import stroke_to_op
        mask = to_cover(self.gone if left is None else left)
        if not mask.any():
            return []
        h, w = mask.shape
        key = np.where(mask, 0, -1).astype(np.int32)
        ops = []
        for pc in pieces(key, ["line"], cell_size((w, h))):
            for st in trace(pc, w, max(1.0, pc.thickness_px() / 2.0)):
                # 道を消える線の真ん中へ寄せる。升より太い線では道が片側の升の並びを通り、反対側の縁が覆われずに残った
                op = stroke_to_op(centered(st, w), COVER_TOOL, PAPER, "line", w)
                # 覆い残しを覆い直す線は太くしない。覆い残しは線の縁のにじみそのもので、太くすると、隣に引いた今の手本の線の縁を
                # 白く削る（あとに清書が来る線画の直しは描き足さないので、削った所が残る）
                op.size += COVER_MARGIN if left is None else 0.0
                # 入り抜きで端を細くすると、覆う線の端から下の線の端が覗く。覆う線は端まで同じ太さで引く（修正ペン）
                op.pressures = [1.0] * len(op.pressures)
                ops.append(op)
        return ops

    def first_ops(self, start=(0.0, 0.0)) -> list:
        from atelier.paint.line_ops import line_ops
        self._prepare()
        ops = self._cover_ops(start)
        if self.plan:
            return ops + within(self.plan, self.changed)
        if ops:
            start = tuple(ops[-1].points[-1][:2])
        return ops + line_ops(self.sample, self.tool, color=self.color, start=start, only=self.changed)

    def _uncovered(self, layer_rgba) -> np.ndarray:
        """消えた線のうち、直しのレイヤーがまだ隠していない画素（紙の色でも今の手本の線でも、不透明なら下の線は見えない）"""
        return self.gone & (np.asarray(layer_rgba)[..., 3] < COVER_DONE)

    def _seen(self, layer_rgba) -> np.ndarray:
        """直した所で見えている線（直しのレイヤーの線と、その下に見えている線）を、線のレイヤーの形（RGBA）にした物。
        紙の色の覆いは線ではない（覆いの上を今の手本の線が通る所で、覆いの白を「描けた線」と数えると、白いまま残る）。
        下に見えている線も数える（数えないと、直していない線の、直した所に掛かる縁を、直しのレイヤーに描き足して太らせる）"""
        layer = np.asarray(layer_rgba)
        out = np.array(layer, copy=True)
        alpha = out[..., 3]
        alpha[(layer[..., :3].min(axis=2) >= PAPER_MIN) & (layer[..., 3] > 0)] = 0
        if self.under is not None:
            np.maximum(alpha, np.where(layer[..., 3] >= COVER_DONE, 0, self.under), out=alpha)
        return out

    def score(self, layer_rgba) -> dict:
        """近さは直した所の中だけで測る（直しのレイヤーは直した所の中しか描かない。絵全体の線で割ると、1 回の描き足しの進みが
        小さく見えて、描き足りないうちに進みが止まったとみる）。消えた線の覆い残しも誤りに数える"""
        from atelier.paint.refine_ops import score_lines, target_ink
        self._prepare()
        sc = score_lines(self._seen(layer_rgba), self.sample, only=self.changed)
        n = max(1, int((target_ink(self.sample) & self.changed).sum()))
        sc["uncovered"] = int(self._uncovered(layer_rgba).sum())
        sc["error"] = round(sc["error"] + sc["uncovered"] / n, 4)
        return sc

    def refine(self, layer_rgba, round_no: int, start=(0.0, 0.0)) -> list:
        """覆い残した消えた線を覆い直し、清書の直しは、見えている線が手本に足りない所を描き足す。消しゴムは使わない
        （直しのレイヤーに置くのは覆う線と今の手本の線だけで、下のレイヤーの画素には触らない）"""
        from atelier.paint.refine_ops import refine_lines
        self._prepare()
        ops = self._cover_ops(start, self._uncovered(layer_rgba))
        if not self.topup:
            return ops
        seen = self._seen(layer_rgba)
        for tool, mine in self.parts or [(self.tool, None)]:
            if ops:
                start = tuple(float(v) for v in ops[-1].points[-1][:2])
            only = self.changed if mine is None else self.changed & mine
            ops += refine_lines(seen, self.sample, tool, self.color, round_no, start, only=only, erase=False)
        return ops
