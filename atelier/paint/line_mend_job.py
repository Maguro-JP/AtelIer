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
COVER_BLEED = 1.0    # 覆う線の縁のにじみが、線の太さの外へ届く幅（画素。私の推測）
PAIR_SHARE = 0.05    # 前の線を覆ったあと、すぐ引く今の線を探す幅（絵の短い辺の割合。832 で 42 画素。私の推測）
KEEP_NEAR = 0        # 下に描いてある線からこの画素までの今の手本の線は、描いてある線の縁の揺れとみる（これから引く線ではない。私の推測）
KEEP_REACH = 16      # これから引く線のまわりで、一緒になぞり直す幅（直した所の線のいちばん太い幅）の上限（画素。私の推測）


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


def woven(covers: list, draws: list, reach: float = 0.0) -> list:
    """間違えた線を覆う線 covers と、今の手本の線 draws を、「1 本の所を覆ったら、すぐそこに今の線を引く」順に並べる。
    今の線は draws の順のまま引く。覆いは、穂先が掛かる今の線のうち一番先に引く線の直前に置く（引いた線をあとの覆いが削らない）。
    どの線にも掛からない覆い（離れて動いた線の前の位置）は、reach 画素の内で一番近い今の線の直前に置き、近くに引く線が無ければ
    （消えただけの線）初めに置く。前は覆う線を全部置いてから引いたので、直す所の線がまとめて消えて見えた（B-820）"""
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
    before: dict = {}   # 今の線の番号（-1 は初め） → その直前に置く覆い
    for op in covers:
        mine, r = dots(op), float(op.size) / 2.0 + COVER_BLEED
        close = tree.sparse_distance_matrix(cKDTree(mine), r + float(half.max()), output_type="coo_matrix")
        hit = owner[close.row][close.data <= r + half[owner[close.row]]]
        if len(hit):
            at = int(hit.min())
        else:
            far, k = tree.query(mine)
            at = int(owner[k[np.argmin(far)]]) if float(far.min()) <= reach else -1
        before.setdefault(at, []).append(op)
    out = before.get(-1, [])
    for i, op in enumerate(draws):
        out += before.get(i, []) + [op]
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
        self._keep = None     # 覆ったあとに引き直さない、変わっていない線（_kept。初めの線を作るときに 1 回だけ決める）
        self._shield = None   # 覆う線の穂先を掛けない、下に描けている今の手本の線（_kept が一緒に決める）
        self._apart = None    # 今の手本の線から 2 画素より離れた所（_left_over）

    def _cover_ops(self, start, left=None):
        """消えた線を紙の色で覆う線。left（bool）を渡すと、その画素（覆い残し）だけを覆う"""
        mask = to_cover(self.gone) if left is None else self._left_over(left)
        if not mask.any():
            return []
        # 今の手本の線を引いたあとに覆い残しを覆い直す線は太くしない。覆い残しは線の縁のにじみそのもので、太くすると、
        # 隣に引いた今の手本の線の縁を白く削る（あとに清書が来る線画の直しは描き足さないので、削った所が残る）。覆い残しは
        # 升（実寸で 4 画素）より小さい残りにも道が通るよう、1 画素の升でたどる（升でたどると、3 画素の残りを太さ 2 の点 1 つで
        # 覆い、両端が覆われずに、まわりへはみ出した）
        ops = self._cover_strokes(mask, wide=left is None, fine=left is not None)
        self._kept()
        if left is None and self._shield.any():
            # 守る線のそばで細くした覆う線は、守る線の反対側の縁にも、守る線の脇の数画素にも届かなくなる（消えた線の縁が
            # 細い線や点になって残る）。届かなかった所は、今の手本の線を引く前に、もう一度覆う（消してから描く）
            rest = self._left_over(mask & ~self._swept(ops, 0.0))
            if rest.any():
                ops = ops + self._cover_strokes(rest, wide=True, fine=True)
        return ops

    def _left_over(self, left) -> np.ndarray:
        """覆い残し left（bool）のうち、覆い直す所。今の手本の線のそばでは、筆の縁の 1〜2 画素の外れを除く（to_cover）。
        今の手本の線から離れた所は、1 画素の点でも覆う（覆う線の継ぎ目に残った消えた線の点で、線の縁の揺れではない）"""
        from atelier.paint.refine_ops import target_ink
        from atelier.paint.stroke_marks import dilate
        left = np.asarray(left, bool)
        if self._apart is None:
            self._apart = ~dilate(target_ink(self.sample), 2)
        return to_cover(left) | (left & self._apart)

    def _cover_strokes(self, mask, wide: bool, fine: bool) -> list:
        """mask（bool）を紙の色で覆う線。wide は線の縁のにじみまで覆うよう太くする。fine は道を 1 画素の升でたどる。
        穂先は、下に描けている今の手本の線（_shield）に掛けない"""
        from atelier.paint.stroke_paths import cell_size, centered, pieces, trace
        from atelier.paint.tool_ops import stroke_to_op
        h, w = mask.shape
        key = np.where(mask, 0, -1).astype(np.int32)
        ops = []
        for pc in pieces(key, ["line"], 1 if fine else cell_size((w, h))):
            for st in trace(pc, w, max(1.0, pc.thickness_px() / 2.0)):
                # 道を消える線の真ん中へ寄せる。升より太い線では道が片側の升の並びを通り、反対側の縁が覆われずに残った
                op = stroke_to_op(centered(st, w), COVER_TOOL, PAPER, "line", w)
                op.size += COVER_MARGIN if wide else 0.0
                # 入り抜きで端を細くすると、覆う線の端から下の線の端が覗く。覆う線は端まで同じ太さで引く（修正ペン）
                op.pressures = [1.0] * len(op.pressures)
                ops.append(op)
        self._kept()
        if ops and self._shield.any():
            # 覆う線の穂先を、下に描けている今の手本の線（消えた線と交わる、変わっていない線など）に掛けない。消えた線の端は
            # 今の手本の線の 1 画素手前まであり、太くした覆う線の丸い端が、交わる線の縁を 2 画素ほど白く削った。穂先が届く所だけ
            # 細い太さで運ぶ
            from atelier.paint.brush import PRESETS
            from atelier.paint.tool_fit import distance_to, fit_ops
            reach = max(float(op.size) for op in ops) / 2.0 + 3.0
            ops = fit_ops(ops, distance_to(self._shield, reach), {b.name: b for b in PRESETS})
        return ops

    def _kept(self) -> np.ndarray:
        """覆ったあとに引き直さない、下のレイヤーに描けている今の手本の線（bool）。覆う線の穂先を掛けず、なぞり直しもしない所。
        消えた線と交わる変わっていない線は、交わる所の縁だけが直した所に入る。そこへ覆う線の丸い端が掛かると、線の縁が白く
        欠けた（416×608 の清書で、9 画素の線が 5 画素の消えた線 2 本と交わる所で 24 画素。ストロークの無い直しの絵では、
        7 画素の線で 27 画素）。描く側のストロークがあれば、直した所の外を通るストロークの線（直した所を通るストロークは
        覆ったあとに引き直すので守らない）。無ければ、これから引く線（下に描いていない今の手本の線）から、直した所の線の
        いちばん太い幅より離れた所（これから引く線のまわりは、動いた線が前の位置と重なる所ごと 1 本でなぞり直す）"""
        if self._keep is not None:
            return self._keep
        from atelier.paint.refine_ops import covered, target_ink
        from atelier.paint.stroke_marks import dilate
        from atelier.paint.tool_fit import distance_to
        ink = target_ink(self.sample)
        if self.under is None:
            self._keep = self._shield = np.zeros_like(ink)
            return self._keep
        below = np.zeros(ink.shape + (4,), np.uint8)
        below[..., 3] = self.under
        done = ink & covered(below, self.sample)
        if self.plan:
            # 直した所の外を通るストロークの穂先が通る所から、引き直すストロークの穂先が通る所を除く。引き直す線の縁の
            # にじみの画素（穂先の丸のすぐ外）まで守ると、覆う線が引き直す線の脇で細り、消えた線が覆われずに残った
            stay = self._swept(within(self.plan, ~self.changed), COVER_BLEED)
            self._keep = self._shield = done & stay & ~self._swept(within(self.plan, self.changed), 0.0)
            return self._keep
        # なぞり直す線の下には、覆う線を先に掛ける。前は下に描けている線の全部を守ったので、なぞり直した線の縁（半分だけ濃い画素）に
        # 前の線が透けて、線が太り、縁がざらついた（832×1216 の清書で、手本に無い暗い画素 251。守る線だけにして 109）
        new = to_cover(ink & self.changed & ~dilate(done, KEEP_NEAR))
        # 消えた線が、描けている線に触れている所も同じ。覆う線は守る線の隣の画素に届かず、前の線の縁が残る
        new = new | (self.gone & dilate(done, 1))
        if new.any():
            deep = distance_to(~ink, KEEP_REACH)   # 線の縁の画素が 1
            width = int(min(KEEP_REACH, 2 * np.ceil(float(deep[ink & self.changed].max()))))
            done = done & ~dilate(new, width)
        self._keep = self._shield = done
        return self._keep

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
        reach = PAIR_SHARE * min(self.changed.shape)
        if self.plan:
            return woven(ops, within(self.plan, self.changed), reach)
        return woven(ops, self._traced_ops(start, self.changed & ~self._kept()), reach)

    def _swept(self, ops: list, bleed: float) -> np.ndarray:
        """操作の穂先が通る所（bool）。bleed は穂先の縁のにじみとして、線の太さの外へ足す幅（画素）"""
        from PIL import Image, ImageDraw
        h, w = self.changed.shape
        swept = Image.new("L", (w, h), 0)
        draw = ImageDraw.Draw(swept)
        for op in ops:
            pts = [(float(x), float(y)) for x, y in np.asarray(op.points)[:, :2]]
            r = op.size / 2.0 + bleed
            if len(pts) > 1:
                draw.line(pts, fill=255, width=int(np.ceil(2 * r)), joint="curve")
            for x, y in (pts[0], pts[-1]):   # 線の端の丸み
                draw.ellipse((x - r, y - r, x + r, y + r), fill=255)
        return np.asarray(swept) > 0

    def _cut_by(self, covers: list) -> np.ndarray:
        """覆う線 covers が通って削る、今の手本の線の画素（bool。直した所の中）"""
        from atelier.paint.refine_ops import target_ink
        return self._swept(covers, COVER_BLEED) & target_ink(self.sample) & self.changed

    def _redraw_ops(self, covers: list, start) -> list:
        """覆い直す線 covers が削った今の手本の線を、覆い直したあとに引き直す線（消してから描く）。覆い直す線は、隣に引いた
        今の手本の線の縁や角を通ることがあり、引いたあとに削ったままにすると、線の中に白い筋が残った（清書の角で 13 画素。
        線画の直しは描き足さないので、削った所がそのまま残る）。描く側のストロークがあれば、削られる所を通る所だけを同じ線で引く"""
        from atelier.paint.stroke_marks import dilate
        if not covers:
            return []
        cut = self._cut_by(covers)
        if not cut.any():
            return []
        if not self.plan:
            start = tuple(float(v) for v in covers[-1].points[-1][:2])
            return self._traced_ops(start, self.changed & dilate(cut, 2) & ~self._kept())
        out, near = [], {}
        for op in self.plan:
            r = int(np.ceil(op.size / 2.0))   # ストロークの穂先が届く幅
            if r not in near:
                near[r] = self.changed & dilate(cut, r)
            out += within([op], near[r])
        return out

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
        ops = woven(ops, self._redraw_ops(ops, start))
        if not self.topup:
            return ops
        seen = self._seen(layer_rgba)
        for tool, mine in self.parts or [(self.tool, None)]:
            if ops:
                start = tuple(float(v) for v in ops[-1].points[-1][:2])
            only = self.changed if mine is None else self.changed & mine
            ops += refine_lines(seen, self.sample, tool, self.color, round_no, start, only=only, erase=False)
        return ops
