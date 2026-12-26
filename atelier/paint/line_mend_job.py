"""Pro の線画・清書の直しの回（崩れた手の囲みを描き直した線画、線画の形へ戻した清書）を、直しのレイヤーに描く道具の頼み。

前に描いた線のレイヤーの画素には触らない（消しゴムで消さない）。消しゴムが消してよいのは、同じ工程がいま置いた誤りだけで、
前の回の描き込みを消すと出来ていた絵を壊す（tests/test_pro_eraser_keeps_work.py）。直しは色の工程の直しと同じく、すぐ上に立てた
直しのレイヤー（「線画（直し）」）に描く:
- 手本から消えた線（6 本目の指など）の所は、紙の色の線で上から覆う（下のレイヤーの画素はそのまま。直しのレイヤーを隠せば戻る）
- 直した所（前の手本と線が違う所）の中だけ、今の手本の線を引く。描く側のストロークがあれば、直した所を通る所だけを、
  その順・太さ・筆圧のまま引く（工程の絵を描くときと同じ線になる）。無ければ手本の絵からなぞる
どの 1 本も、画素を手本へ近づける分だけを塗る（line_aim.LineAim）。手本と合っている画素の上は、覆う線も引く線も通るだけで変わらない。
前は覆う線が隣の正しい線にも掛かり、描けていた顔・髪・手の線がまとめて消えてから引き直された（B-820）。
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
COVER_TOL = 20       # 消えた線の画素が、手本よりこれだけ暗いうちは覆い残しとみる（明るさ 0〜255。目で見分けにくい差。私の推測）
COVER_BLEED = 1.0    # 覆う線の縁のにじみが、線の太さの外へ届く幅（画素。私の推測）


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
    切り口は下のレイヤーの同じ線につながる所で、細らせると継ぎ目が見える）。切り口は 1 点だけ外まで引く。切り出した操作には、
    元の線の始めからの長さ（lead）を持たせる（持たせないと、穂先の入りで切り口が細く始まり、覆う線が削った所が戻らなかった）"""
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
                out.append(Op(op.tool, op.color, op.size, op.points[a:b + 1], op.pressures[a:b + 1], op.kind,
                              lead=op.lead + float(op.arc[a])))
    return out


def woven(covers: list, draws: list) -> list:
    """間違えた線を覆う線 covers と、今の手本の線 draws を、「1 本の所を覆ったら、すぐそこに今の線を引く」順に並べる。
    今の線は draws の順のまま引く。覆いは、穂先が掛かる今の線のうち一番先に引く線の直前に置く（引いた線をあとの覆いが削らない）。
    どの線にも掛からない覆い（離れて動いた線の前の位置、消えただけの線）は、一番近い今の線の直前に置く。初めにまとめて置くと、
    描く前に全部消したように見える（B-820）"""
    if not covers or not draws:
        return covers + draws
    from scipy.spatial import cKDTree

    def dots(op):
        at = np.linspace(0.0, op.length, max(2, int(op.length) + 1))
        return np.column_stack([np.interp(at, op.arc, op.points[:, k]) for k in (0, 1)])
    paths = [dots(op) for op in draws]
    owner = np.repeat(np.arange(len(draws)), [len(p) for p in paths])
    tree = cKDTree(np.concatenate(paths))
    half = np.array([float(op.size) / 2.0 for op in draws])
    before: dict = {}   # 今の線の番号 → その直前に置く覆い
    for op in covers:
        mine, r = dots(op), float(op.size) / 2.0 + COVER_BLEED
        close = tree.sparse_distance_matrix(cKDTree(mine), r + float(half.max()), output_type="coo_matrix")
        hit = owner[close.row][close.data <= r + half[owner[close.row]]]
        if len(hit):
            at = int(hit.min())
        else:
            far, k = tree.query(mine)
            at = int(owner[k[np.argmin(far)]])
        before.setdefault(at, []).append(op)
    out = []
    for i, op in enumerate(draws):
        out += before.get(i, []) + [op]
    return out


def swept(shape, ops) -> np.ndarray:
    """操作の穂先が通る所（bool。shape は高さと幅）。ops は [(操作, 穂先の半径)]"""
    from PIL import Image, ImageDraw
    got = Image.new("L", (shape[1], shape[0]), 0)
    draw = ImageDraw.Draw(got)
    for op, r in ops:
        pts = [(float(x), float(y)) for x, y in np.asarray(op.points)[:, :2]]
        if len(pts) > 1:
            draw.line(pts, fill=255, width=int(np.ceil(2 * r)), joint="curve")
        for x, y in (pts[0], pts[-1]):   # 線の端の丸み
            draw.ellipse((x - r, y - r, x + r, y + r), fill=255)
    return np.asarray(got) > 0


def mask_strokes(mask, tool: str, color, margin: float, fine: bool) -> list:
    """mask（bool）を、太さを margin だけ足した同じ太さの線でなぞる操作。fine は道を 1 画素の升でたどる"""
    from atelier.paint.stroke_paths import cell_size, centered, pieces, trace
    from atelier.paint.tool_ops import stroke_to_op
    h, w = mask.shape
    key = np.where(mask, 0, -1).astype(np.int32)
    ops = []
    for pc in pieces(key, ["line"], 1 if fine else cell_size((w, h))):
        for st in trace(pc, w, max(1.0, pc.thickness_px() / 2.0)):
            # 道を消える線の真ん中へ寄せる。升より太い線では道が片側の升の並びを通り、反対側の縁が覆われずに残った
            op = stroke_to_op(centered(st, w), tool, color, "line", w)
            op.size += margin
            # 入り抜きで端を細くすると、覆う線の端から下の線の端が覗く。覆う線は端まで同じ太さで引く（修正ペン）
            op.pressures = [1.0] * len(op.pressures)
            ops.append(op)
    return ops


class LineMendJob(ToolJob):
    """直した所（changed）の中だけを描く線の頼み。gone は手本から消えた線の画素（紙の色で覆う所）。
    plan は描く側のストロークから作った操作（pro_layers.stroke_ops）、parts は道具ごとの受け持ち（pro_layers.tool_parts）、
    under は直しのレイヤーの下に見えている同じ工程の線の明るさ（工程のレイヤーと前の直しのレイヤーを白い紙に重ねた物。0〜255）。
    topup を外すと、線の描き足しをしない（あとに清書が来る線画の直し）"""

    def __init__(self, sample, tool: str, changed, gone, color=None, pace_x=None, plan=None, parts=None, under=None,
                 topup: bool = True):
        from atelier.paint.line_aim import LineAim
        super().__init__(sample, "line", tool, color=color, erase=False, parts=parts, plan=plan, pace_x=pace_x)
        self.changed = np.asarray(changed, bool)
        self.gone = np.asarray(gone, bool)
        self.under = None if under is None else np.asarray(under, np.float32)
        self.topup = topup
        self.aim_line = LineAim(self.sample, self.under, both=True)
        self._apart = None    # 今の手本の線から 2 画素より離れた所（_left_over）

    def _cover_ops(self, start, left=None):
        """消えた線を紙の色で覆う線。left（bool）を渡すと、その画素（覆い残し）だけを覆う。隣の正しい線は aim_line が守るので、
        線の縁のにじみまで届く太さで引いてよい"""
        mask = to_cover(self.gone) if left is None else self._left_over(left)
        if not mask.any():
            return []
        ops = self._cover_strokes(mask, fine=left is not None)
        rest = self._left_over(mask & ~self._swept(ops, 0.0))
        return ops + self._cover_strokes(rest, fine=True) if rest.any() else ops

    def _left_over(self, left) -> np.ndarray:
        """覆い残し left（bool）のうち、覆い直す所。今の手本の線のそばでは、筆の縁の 1〜2 画素の外れを除く（to_cover）。
        今の手本の線から離れた所は、1 画素の点でも覆う（覆う線の継ぎ目に残った消えた線の点で、線の縁の揺れではない）"""
        from atelier.paint.refine_ops import target_ink
        from atelier.paint.stroke_marks import dilate
        left = np.asarray(left, bool)
        if self._apart is None:
            self._apart = ~dilate(target_ink(self.sample), 2)
        return to_cover(left) | (left & self._apart)

    def _cover_strokes(self, mask, fine: bool) -> list:
        """mask（bool）を紙の色で覆う線。fine は道を 1 画素の升でたどる"""
        return mask_strokes(mask, COVER_TOOL, PAPER, COVER_MARGIN, fine)

    def _traced_ops(self, start, only) -> list:
        """ストロークの無い直しの絵（裏が模型や消しゴムで直した線の絵）の線を、手本の絵からなぞった線。太さは手本の線の太さのまま
        （描く側のストロークで描いた同じ工程の線と同じく、道具の実物の幅の PLAN_WIDE 倍まで）、道は線の真ん中を通す。
        前は道具の実物の幅（細いペンは 832×1216 で 1.4 画素）で升の重心をなぞり、3 画素の線画の線が細く片側に寄った（B-474）"""
        from atelier.paint.line_ops import line_ops
        from atelier.paint.pro_layers import PLAN_WIDE
        return line_ops(self.sample, self.tool, color=self.color, start=start, only=only, wide=PLAN_WIDE)

    def first_ops(self, start=(0.0, 0.0)) -> list:
        self._prepare()
        ops = self._cover_ops(start)
        draws = within(self.plan, self.changed) if self.plan else self._traced_ops(start, self.changed)
        return woven(ops, draws)

    def _swept(self, ops: list, bleed: float) -> np.ndarray:
        """操作の穂先が通る所（bool）。bleed は穂先の縁のにじみとして、線の太さの外へ足す幅（画素）"""
        return swept(self.changed.shape, [(op, op.size / 2.0 + bleed) for op in ops])

    def _uncovered(self, layer_rgba) -> np.ndarray:
        """消えた線のうち、見えている絵がまだ手本より暗い画素"""
        from atelier.paint.line_aim import seen
        return self.gone & (self.aim_line.goal - seen(layer_rgba, self.under) > COVER_TOL)

    def _seen(self, layer_rgba) -> np.ndarray:
        """直した所で見えている線（直しのレイヤーの線と、その下に見えている線）を、線のレイヤーの形（RGBA）にした物。
        紙の色の覆いは線ではない（覆いの上を今の手本の線が通る所で、覆いの白を「描けた線」と数えると、白いまま残る）。
        下に見えている線も数える（数えないと、直していない線の、直した所に掛かる縁を、直しのレイヤーに描き足して太らせる）"""
        from atelier.paint.line_aim import seen
        dark = 255.0 - seen(layer_rgba, self.under)
        out = np.zeros(dark.shape + (4,), np.uint8)
        out[..., 3] = np.clip(np.rint(dark), 0, 255)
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
