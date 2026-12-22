"""線の手本（ラフ画・アタリ・線画・清書の工程の絵）を、1 本ずつのストローク（tool_ops.Op）に分ける。

- 手本の暗い所（インク）を、インクの色の系統ごとに分ける（stroke_marks.split。白い紙からの差として読む）
- 系統ごとに、つながった線を、いちばん長い道 → 枝の順に 1 本ずつのストロークにする（stroke_paths.trace）。
  1 本は始めから終わりまで続けて引き、線と線の間は道具を上げて移る
- 太さは線の太さ（道が受け持つ画素までの距離）から、筆圧は点ごとの太さの割合と入り抜きから決める
- 道具より太い線と、線より太い所（塗った瞳など）は、縁から内へ道具の幅ずつの帯に分け、帯ごとに線に沿って 1 本ずつ引く
  （bands。細い鉛筆で太い線を描くときに何本か並べて引くのと同じ）。同じ道具・同じ色のままで、道具を太らせない。
  前は線を横切って往復で塗り、太い線が数千本の短い往復と点に分かれた
- 短いかけら（点や 3 画素より短い線）が、ほかの線の跡の中に収まるなら引かない（drop_covered）
- 太さは道具の実物の太さの範囲に収める（tool_motion.size_range_px）。手本の線の方が太い所は、比べたあとに並べて描き足す
- はみ出さない: 手本の線（とその 1 画素のまわり）の外には穂先を掛けない（tool_fit.fit_ops）
- 色: 指定（color）があれば全部その 1 色（1 本の色鉛筆・1 本のペン）。無ければ系統ごとの手本のインクの色で、
  系統が替わるときが持ち替え。系統は多い順に描き終えてから次へ移る
- 順: ラフ画の鉛筆は大きな形（画素の多いつながり）から描く。ほかの道具は今の位置から近い順
使うのは numpy と Pillow だけ（配る版に scipy は入っていない）。
"""
from __future__ import annotations

import numpy as np

from atelier.paint import tool_motion
from atelier.paint.stroke_marks import dilate, line_half, split
from atelier.paint.stroke_paths import cell_size, centered, dot, pieces, trace
from atelier.paint.tool_fit import distance_to, fit_ops, solid_share
from atelier.paint.tool_ops import ink_mask, order_by_place, order_near, rgb_on_white, stroke_to_op


BIG_FIRST = ("pencil",)   # 大きな形から描く道具（ラフ画の鉛筆）
BAND_FROM = 1.6   # 線の太さが道具の太さのこれだけ倍より太い所は、線に沿った帯に分けて引く（私の推測）
# 線の内側を押して埋める線（press）の穂先の丸を、手本の線の縁の画素の手前で控える幅（画素）。縁の画素は隣に墨があれば
# 描けたとみる（refine_ops.covered）。縁の画素まで濃く掛けると、線が手本より両側に 1 画素ずつ太った（実寸 832×1216 の清書で、
# 暗い画素が手本の 1.32 倍。0.5 画素控えると 1.21 倍。私の推測の値）
RIM_KEEP = 0.5


def bands(pcs: list, shape, lane: float, start, edge: float | None = None, flip: bool = False) -> list:
    """道具より太い線（と塗った所）を、縁から内へ道具の幅 lane ずつの帯に分け、帯ごとに線に沿って 1 本ずつ引くストロークにする。
    人が細い鉛筆で太い線を描くときは、線に沿って何本か並べて引く。前は線を横切って往復で塗り（sweep）、太い線が数千本の
    短い往復と点に分かれた。帯は縁からの距離（tool_fit.distance_to）で分け、外の帯から内の帯へ描く。
    flip（塗り）では、帯の枝を今の筆の位置に近い端から運ぶ（stroke_paths.chain_near）。線の帯では向きを変えない
    （細い線を何本かの帯で引くとき、帯ごとに向きを逆にすると、線の上を行って戻る往復になった）。返すのは [Stroke]"""
    h, w = shape
    m = np.zeros((h, w), bool)
    for pc in pcs:
        m.flat[pc.pix] = True
    ys, xs = np.nonzero(m)
    y0, y1, x0, x1 = max(0, ys.min() - 2), min(h, ys.max() + 3), max(0, xs.min() - 2), min(w, xs.max() + 3)
    sub = m[y0:y1, x0:x1]
    step = max(1.0, float(lane))
    deep = distance_to(~sub, 64.0)   # 縁の画素が 1
    if edge is None:
        band = np.floor((deep - 1.0) / step).astype(np.int32)
    else:
        # 一番外の輪だけを細く（edge 画素）取り、縁まで穂先を届かせる。太い輪の真ん中を通すと、縁の 1〜2 画素が塗り残った
        e = max(1.0, float(edge))
        band = np.where(deep <= e, 0, np.floor((deep - e - 1.0) / step).astype(np.int32) + 1).astype(np.int32)
    key = np.where(sub, band, -1)
    nb = int(key.max()) + 1
    bw = sub.shape[1]
    out = []
    cur = np.asarray(start, np.float64)
    for k in range(nb):   # 外の帯から
        one = np.where(key == k, 0, -1)
        found = pieces(one, ["line"], 1)
        for pc in order_near(found, cur - (x0, y0)):
            sts = dot(pc) if len(pc.cells) == 1 else trace(pc, bw, step / 2.0, flip=flip)
            for st in sts:
                py, px = np.divmod(st.pix, bw)
                st.pix = (py + y0) * w + (px + x0)
                st.path = st.path + (x0, y0)
                st.ring = k
                out.append(st)
                cur = st.path[-1]
    return out


def big_then_near(found: list, start) -> list:
    """大きな形から描く道具の塊の順。面積の段（2 の冪ごと）の大きい段から描き、同じ段の中は今の筆の位置から近い順にする。
    前は面積だけで並べ替え、面積の同じ小さな塊（描き足しの回の点や短いかけら）は pieces の順、つまり絵の左上から右下へ
    行の順のままになり、描き足しのラフ画が 1 行ずつ点で現れた（プリンターのような描き方）"""
    tiers: dict = {}
    for pc in found:
        tiers.setdefault(int(np.log2(max(1, pc.area))), []).append(pc)
    out = []
    cur = np.asarray(start, np.float64)
    for t in sorted(tiers, reverse=True):
        part = order_near(tiers[t], cur)
        out += part
        cur = np.asarray(part[-1].center, np.float64)
    return out


def line_ops(sample, tool: str = "pen", color=None, start=(0.0, 0.0), size_cap: float | None = None,
             only=None, press: bool = False, wide: float = 1.0) -> list:
    """sample（PIL の絵か RGB の配列）から、線の道具 tool の操作の列。only を渡すと、その画素（bool の配列）だけを描く。
    press を渡すと、線の内側を押して埋める線にする（硬いペンの描き足しで、線の内側に残った紙を埋める。B-463）。
    道は画素ごとに取って受け持つ画素の真ん中へ寄せ、太さは size_cap まで使い、筆圧は塗りと同じ形にし、手本の線の外へは穂先を出さない。
    wide（1 より大きい数）を渡すと、手本の線の太さのまま引く（太さを道具の実物の幅の wide 倍まで受け、道を線の真ん中へ寄せる）。
    描く側のストロークで描いた工程の線（pro_layers.stroke_ops。実物の幅の PLAN_WIDE 倍まで受ける）と同じ太さの線を、
    ストロークの無い直しの絵からなぞるときに使う（line_mend_job。B-474）"""
    from atelier.paint.brush import PRESETS
    from atelier.paint.tool_ops import BRUSH_OF
    A = rgb_on_white(sample).copy()
    h, w = A.shape[:2]
    allowed = dilate(ink_mask(A), 1)   # 穂先を掛けてよい所（手本の線と、その 1 画素のまわり。描き足しの回でも手本の線全部）
    if press:
        allowed = ink_mask(A)   # 線の内側を埋める線は、手本の線のまわりの 1 画素へも穂先を出さない（太い穂先を押して運ぶので線が太る）
    if only is not None:
        A[~np.asarray(only, bool)] = 255
    # 線とみるのは十分に暗い所だけ（描き足しの比べ refine_ops と同じ物差し）。紙のトーンや線の縁のごく薄い灰色まで線の道具で
    # 描くと、線が手本の何倍もの太さになり、紙のトーンを色鉛筆の色で塗った
    A[~ink_mask(A)] = 255
    B = np.full_like(A, 255)
    px_mm = tool_motion.px_per_mm((w, h))
    marks = split(A, B, px_mm)
    if marks.mode == "none":
        return []
    # 線の道具が描くのはインクの所だけ。中間の灰色の多い線の絵（ぼけた太い鉛筆の線）は split が色の絵とみて、線に囲まれた
    # 紙の白を「白く塗った物」（white_paint）の面にした。そのまま運ぶと、囲まれた紙を鉛筆で塗りつぶし、何十万画素の面を
    # 1 画素ずつの帯に分けて計算が何分も終わらなかった
    marks.key[(A == 255).all(axis=2)] = -1
    ink = marks.key >= 0
    half = float(line_half(ink)) if ink.any() else 1.0
    # 線の内側を埋める線は画素ごとに道を取る。升（実寸で 4 画素）ごとでは、升より小さい塗り残しの道が升の重心を結ぶ折れ線になり、
    # 塗り残しの帯に沿わずに手本の線の外を通った（外を通る所は穂先を上げるので、帯は白いまま残った）
    # 手本の線の太さのまま引くときも画素ごとに道を取る。升の重心を結ぶ折れ線は線の真ん中から 1 画素ほど外れ、太い穂先の線が
    # 手本の線の片側にはみ出して反対側が欠けた（実寸 832×1216 の線画の直しで、見えない暗い画素が 1,083、画素ごとの道では 249）
    cell = 1 if press or wide > 1.0 else cell_size((w, h))
    groups: dict = {}
    for pc in pieces(marks.key, marks.kinds, cell):
        groups.setdefault(pc.key, []).append(pc)
    # 色ごとにまとめる（同じ色の線と太い所は続けて描き、持ち替えない）
    by_color: dict = {}
    for k, pcs in groups.items():
        c = tuple(color) if color is not None else marks.colors[k]
        by_color.setdefault(c, []).extend(pcs)
    order = sorted(by_color, key=lambda c: -sum(p.area for p in by_color[c]))
    ops = []
    cur = np.asarray(start, np.float64)
    _lo, hi = tool_motion.size_range_px(tool, px_mm)
    hi *= max(1.0, float(wide))
    brush = next((b for b in PRESETS if b.name == BRUSH_OF.get(tool, "")), None)
    lane = hi * (solid_share(brush) if brush is not None else 1.0)
    for c in order:
        first = len(ops)
        thick = []
        banded = []
        found = by_color[c]
        # ラフ画（鉛筆）は人と同じく大きな形から描き、細かい所はあとにする。ほかの線の道具は近い順（行き来を減らす）
        seq = big_then_near(found, cur) if tool in BIG_FIRST else order_near(found, cur)
        for pc in seq:
            if len(pc.cells) == 1:
                sts = dot(pc)
            elif pc.thickness_px() > max(BAND_FROM * hi, 2.0 * cell):
                if tool in BIG_FIRST:   # 大きな形から描く道具は、太い形もその順のまま帯に分けて引く（あとに回すと小さな印が先になる）
                    if any(pc is x for x in banded):
                        continue
                    # 1 本の太い線は升の区切りで幾つもの塊に分かれる。塊ごとに帯へ分けると、線を横切る短い切れ端と点の山に
                    # なった（0.1.198）。この色の太い塊は、いちばん大きな塊の番で全部まとめて帯に分け、線に沿った長いストロークで引く
                    group = [x for x in seq if len(x.cells) > 1 and x.thickness_px() > max(BAND_FROM * hi, 2.0 * cell)]
                    banded.extend(group)
                    for st in bands(group, (h, w), lane, cur):
                        op = stroke_to_op(st, tool, c, "line", w, size_cap=size_cap, px_mm=px_mm, press=press, wide=wide)
                        ops.append(op)
                        cur = op.points[-1]
                    continue
                thick.append(pc)   # 道具より太い所は、あとで線に沿った帯に分けて 1 本ずつ引く
                continue
            else:
                sts = trace(pc, w, half)
                if press or wide > 1.0:
                    # 道を、受け持つ塗り残しの真ん中へ寄せる。寄せないと道が帯の縁（描いてある線の上）を通り、同じ所をなぞった。
                    # 手本の線の太さのまま引くときも寄せる（升より太い線の道は片側の升の並びを通り、太い穂先が線の片側へはみ出す）
                    sts = [centered(st, w) for st in sts]
            cap = max(1.0, 2.0 * half) if pc.kind != "fill" else None   # 線の太さを、この絵の線の太さより太くしない
            if wide > 1.0:
                cap = None   # 線ごとの太さ（道が受け持つ画素までの距離）のまま引く。絵の中の太い線を、ほかの線の太さで細らせない
            if size_cap is not None:
                # 線の内側を埋める線は、塗り残しの帯の太さ（half）で細くしない。帯より太い穂先は、手本の線の外に出ない太さへ
                # fit_ops が合わせる
                cap = size_cap if cap is None or press else min(cap, size_cap)
            for st in sts:
                op = stroke_to_op(st, tool, c, "line", w, size_cap=cap, px_mm=px_mm, press=press, wide=wide)
                ops.append(op)
                cur = op.points[-1]
        if thick:
            for st in bands(thick, (h, w), lane, cur):
                op = stroke_to_op(st, tool, c, "line", w, size_cap=size_cap, px_mm=px_mm, press=press, wide=wide)
                ops.append(op)
                cur = op.points[-1]
        if tool not in BIG_FIRST and len(ops) - first > 1:
            # 線の密集した所（顔・手・髪の束）は、その場所の線を全部描き終えてから、近い次の場所へ移る。太い線の帯も、
            # 色の最後にまとめず、その場所の線と一緒に描く（あとで同じ場所へ戻らない）
            mine = ops[first:]
            seq = order_by_place([o.points[0] for o in mine], [o.points[-1] for o in mine],
                                 [o.points[len(o.points) // 2] for o in mine], (w, h),
                                 start=ops[first - 1].points[-1] if first else start)
            ops[first:] = [mine[i] for i in seq]
            cur = ops[-1].points[-1]
    if ops:
        room = distance_to(~allowed, hi / 2.0 + 3)
        if press:
            room = np.maximum(0.0, room - RIM_KEEP)
        ops = fit_ops(ops, room, {b.name: b for b in PRESETS})
        ops = drop_covered(ops, (h, w))
    return ops


NEAR_PX = 1.0    # 長い線の穂先の丸の縁から、これだけの所までの点は、その線の跡の中とみる（線の縁の薄い画素。私の推測）
SHORT_PX = 3.0   # これより短いストローク（点や、線のかけら）は、ほかの線の跡に収まっていれば引かない


def drop_covered(ops: list, shape) -> list:
    """短いストローク（点・かけら）のうち、ほかの長いストロークの跡（穂先の丸が通る所）の中に収まる物を外す。
    太い線を帯に分けたときの帯の端や、線の縁の色の違う画素のかけらは、隣の線を引けば同じ所に色が付くので、
    そこに点を打ち直さない（人は 1 本の線を引いたあと、その線の中に点を打たない）。跡の外にはみ出す短い線（手本の短い印）は残す"""
    from PIL import Image, ImageDraw
    h, w = shape
    long_ = [o for o in ops if o.length >= SHORT_PX]
    if len(long_) == len(ops) or not long_:
        return ops
    im = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(im)
    for o in long_:
        r = o.size / 2.0 + NEAR_PX
        pts = [tuple(p) for p in o.points]
        d.line(pts, fill=255, width=max(1, int(round(2 * r))))
        for x, y in pts[:: max(1, len(pts) - 1)]:
            d.ellipse((x - r, y - r, x + r, y + r), fill=255)
    cov = np.asarray(im) > 0
    keep = []
    for o in ops:
        if o.length >= SHORT_PX:
            keep.append(o)
            continue
        xi = np.clip(np.rint(o.points[:, 0]).astype(int), 0, w - 1)
        yi = np.clip(np.rint(o.points[:, 1]).astype(int), 0, h - 1)
        if not cov[yi, xi].all():
            keep.append(o)
    return keep
