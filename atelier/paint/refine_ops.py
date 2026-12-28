"""描いたレイヤーと手本を比べて、どこまで近いかを数え、描き足し・消しの操作を作る（完成するまで描く）。

- 線の工程: 手本の線（インク）を覆った割合（cover）と、手本に線の無い所へ描いた割合（extra）。手本に無い所へ描いた線は
  消しゴムのストロークでなぞって消し、そのあとで足りない所を細い道具で描き足す（消してから描く）
- 塗りの工程: 塗る所（手本が下の見え方と違う所）の色の差の平均と、差が小さい画素の割合（close）。塗らない所に付いた色は
  消しゴムで消し、色の違う所は細い筆で、その所の 1 色ずつ塗り直す
繰り返すたびに道具の太さの上限を下げる（細い道具・小さい筆に持ち替える）。止めるのは呼ぶ側で、進みが止まったとき
（progressed が False を続けて返したとき）だけ。回数と秒では切らない。
"""
from __future__ import annotations

import numpy as np

from atelier.paint import tool_motion
from atelier.paint.fill_ops import fill_ops
from atelier.paint.line_ops import line_ops
from atelier.paint.mend_order import beside
from atelier.paint.stroke_marks import channel_max, dilate, label
from atelier.paint.stroke_paths import cell_size, pieces, trace
from atelier.paint.tool_ops import ink_mask, rgb_on_white, stroke_to_op

DRAWN_ALPHA = 48     # 描いた線とみるレイヤーの濃さ（0〜255）。手本に無い所へ描いたか（extra）はこの薄さから数える
COVER_ALPHA = 200    # 手本の線を覆ったとみる濃さ。48 で数えると、1 画素の細いペンが 2 画素の線の真ん中に薄く引いただけで
                     # 「覆った」になり、見た目は灰色の細い線なのに近さが 100% と出た
COVER_SHARE = 0.8    # 手本の画素の濃さ（紙からの暗さの割合）の何割を描いた線が持てば覆ったとみるか（筆の点の並びの揺れを許す。私の推測）
LINE_TOL = 2         # 手本の線からこの画素までは「線の上」とみる（線の縁の揺れ）
COLOR_TOL = 24       # 色の差（各色の差の最大）がこれ以下なら合っている
REGION_MIN = 10      # 手本と下の見え方の差がこれより大きい所を「塗る所」とみる
SPECK = 3            # これより小さい外れ（画素の数）は直さない（紙の目・縁の 1 画素の揺れ）
PROGRESS_MIN = 0.002   # 誤りがこれだけ減らない回は「進まなかった」とみる
ERASE_MARGIN = 2.0     # 消しゴムを消す線より広くする幅（直径。左右 1 画素ずつ）
HOLE_MOST = 9          # 描いた線の中の抜けとみる塊の大きさの上限（画素。3 画素の線の 1 升ほど。私の推測）
JOIN_PX = 1            # 線の途切れを描き足すとき、手本の線に沿って両側の描いた線へ重ねる長さ（画素。2 ではラフ画の描き足しが線を引く回の 3.1 倍のコマになった。私の推測）

# 線の内側を押して埋める道具（硬い穂先のペン）。穂先が硬いので、線の内側に残った紙は薄まらずに白い筋として見える。
# 内側の塗り残しは、回ごとに細くなる描き足しの線ではなく、押して運ぶ線（line_ops の press）で埋める（B-463）
SOLID_PENS = ("gpen",)
TRACED_PENS = ("gpen", "pen")   # まだ引いていない線を、手本の線の太さのまま芯をなぞって引く道具（線画と清書のペン。B-479）


def target_ink(sample) -> np.ndarray:
    return ink_mask(rgb_on_white(sample))


CORE_DROP = 55       # 手本の線のうち、紙よりこれだけ暗い所は線の芯。芯は描いた線がその画素の上で濃くないと覆ったとみない
                     # （線の縁の薄い所は 1 画素の揺れを許す）


def covered(layer_rgba: np.ndarray, sample) -> np.ndarray:
    """手本の線の画素のうち、描いた線が覆っている所（bool）。芯は同じ画素で COVER_ALPHA 以上、縁は 1 画素のまわりで"""
    A = rgb_on_white(sample).astype(np.float32)
    lm = A[..., 0] * 0.299 + A[..., 1] * 0.587 + A[..., 2] * 0.114
    t = target_ink(sample)
    paper = float(np.percentile(lm, 90))
    core = t & (lm < paper - CORE_DROP)
    # 覆ったとみる濃さは、手本のその画素の濃さまでにする。手本の線の縁は、筆の縁の半分ほどの濃さの画素（1.8 画素の線で明るさ 135）で、
    # 芯の物差し（紙より CORE_DROP 暗い）に入る。そこにも COVER_ALPHA を求めると、手本と同じ線を同じ所に引いても縁の 1 列が
    # 「足りない」になり、描き足しが線の縁に沿って短い切れ端を何十本も重ね、線がガタガタになった
    want = np.clip((paper - lm) / max(paper, 1.0) * 255.0 * COVER_SHARE, 0.0, COVER_ALPHA)
    # 芯でない縁（薄い所）も同じ物差しで、1 画素のまわりに手本のその画素の濃さまでの線があれば覆ったとみる。鉛筆と色鉛筆の線は
    # 濃さが COVER_ALPHA に届かないので、前は手本と同じ線を引いても線全体が「足りない」になり、描き足しが点を何千も打った
    alpha = layer_rgba[..., 3].astype(np.float32)
    near = alpha.copy()
    near[1:] = np.maximum(near[1:], alpha[:-1])
    near[:-1] = np.maximum(near[:-1], alpha[1:])
    row = near.copy()
    near[:, 1:] = np.maximum(near[:, 1:], row[:, :-1])
    near[:, :-1] = np.maximum(near[:, :-1], row[:, 1:])
    return (core & (alpha >= want)) | (t & ~core & (near >= want))


def drawn_ink(layer_rgba: np.ndarray) -> np.ndarray:
    return layer_rgba[..., 3] >= DRAWN_ALPHA


def composite(below_rgb: np.ndarray, layer_rgba: np.ndarray, opacity: float = 1.0) -> np.ndarray:
    """下の見え方の上にレイヤー（前乗算でない RGBA）を重ねた見え方"""
    a = layer_rgba[..., 3:4].astype(np.float32) / 255.0 * opacity
    return np.rint(below_rgb.astype(np.float32) * (1 - a) + layer_rgba[..., :3].astype(np.float32) * a).astype(np.uint8)


def score_lines(layer_rgba: np.ndarray, sample, only=None) -> dict:
    """線の工程の近さ。only（bool の配列）を渡すと、その画素の中の手本の線と描いた線だけで測る（線の直しの回が直した所の中だけを描くとき）"""
    t = target_ink(sample)
    done = covered(layer_rgba, sample)
    far = drawn_ink(layer_rgba) & ~dilate(t, LINE_TOL)
    if only is not None:
        m = np.asarray(only, bool)
        t, done, far = t & m, done & m, far & m
    n = max(1, int(t.sum()))
    cover = float(done.sum()) / n
    extra = float(far.sum()) / n
    return {"cover": round(cover, 4), "extra": round(extra, 4), "error": round((1 - cover) + extra, 4)}


def region_of(sample, below) -> np.ndarray:
    A, B = rgb_on_white(sample).astype(np.int16), rgb_on_white(below).astype(np.int16)
    return channel_max(np.abs(A - B)) > REGION_MIN


def score_colors(visible_rgb: np.ndarray, sample, region: np.ndarray) -> dict:
    A = rgb_on_white(sample).astype(np.int16)
    d = channel_max(np.abs(visible_rgb.astype(np.int16) - A))
    n = max(1, int(region.sum()))
    mean = float(d[region].mean()) if region.any() else 0.0
    close = float((d[region] <= COLOR_TOL).sum()) / n
    outside = float(((d > COLOR_TOL) & ~region).sum()) / n
    return {"mean_diff": round(mean, 2), "close": round(close, 4), "outside": round(outside, 4),
            "error": round((1 - close) + outside, 4)}


def _erase_ops(mask: np.ndarray, width: int, cap: float, start, keep=None) -> list:
    """消す所（bool）を、消しゴムでなぞるストロークにする。小さい外れ（SPECK 画素未満）はなぞらない。
    keep（残す画素）を渡すと、消しゴムの先をそこに掛けない（tool_fit.fit_ops。届く所では細い先に替え、それでも届けば上げる）。
    掛けると、はみ出しを消すときに隣の正しい色まで削り、また描き直すことになった"""
    if mask.sum() < SPECK:
        return []
    lab, n = label(mask)
    if n:
        sizes = np.bincount(lab.ravel(), minlength=n + 1)
        big = sizes >= SPECK
        big[0] = False
        mask = big[lab]
    if not mask.any():
        return []
    key = np.where(mask, 0, -1).astype(np.int32)
    ops = []
    h, w = mask.shape
    for pc in pieces(key, ["erase"], cell_size((w, h))):
        for st in trace(pc, width, max(1.0, pc.thickness_px() / 2.0)):
            op = stroke_to_op(st, "eraser", (255, 255, 255), "erase", width, size_cap=cap)
            # 消しゴムの縁は柔らかい（硬さ 0.85）ので、消す線より 1 画素ずつ広くなぞる。同じ太さでなぞると線の縁が薄く残り、
            # 次の回でも細い残りをなぞるだけで減らなくなった
            op.size += ERASE_MARGIN
            ops.append(op)
    if ops and keep is not None and keep.any():
        from atelier.paint.brush import PRESETS
        from atelier.paint.tool_fit import distance_to, fit_ops
        room = distance_to(keep, max(op.size for op in ops) / 2.0 + 3)
        ops = fit_ops(ops, room, {b.name: b for b in PRESETS})
    return ops


def _own(mask: np.ndarray, protect) -> np.ndarray:
    """消してよい所。protect（この工程が描き始める前からレイヤーにあった画素）は消さない。
    消しゴムが消してよいのは、同じ工程がいま置いた誤りだけ（書いてから消さず、消してから描く）。前は直しの工程や描き終わりの絵を
    前の工程のレイヤーに描くとき、手本と違う前の線や色を「はみ出し」とみて消しゴムで消し、出来ていた絵を壊した"""
    return mask if protect is None else mask & ~protect


def refine_lines(layer_rgba: np.ndarray, sample, tool: str, color, round_no: int, start=(0.0, 0.0), protect=None,
                 only=None, erase: bool = True) -> list:
    """線の工程の描き足しと消し。round_no が進むほど道具の太さの上限を下げる。
    only（bool の配列）を渡すと、描き足すのはその画素の中だけ（1 つの工程で道具を使い分けるとき、道具ごとの受け持ち）。
    erase を外すと消しゴムの操作を作らない（受け持ちを分けた 2 本目から後の道具の回）"""
    t = target_ink(sample)
    d = drawn_ink(layer_rgba)
    h, w = t.shape
    cap = max(1.0, 6.0 / (1 + round_no))
    ops = []
    if erase:
        extra = _own(d & ~dilate(t, LINE_TOL), protect)
        keep = (layer_rgba[..., 3] > 0) & ~extra
        ops = _erase_ops(extra, w, max(2.0, cap * 2), start, keep)
    lacking = t & ~covered(layer_rgba, sample)
    missing = lacking if only is None else lacking & np.asarray(only, bool)
    if missing.sum() >= SPECK:
        reach = _gaps(missing, t)
        inner = _inner_gaps(missing, t, t & ~lacking) if tool in SOLID_PENS else None
        if only is not None:
            reach &= np.asarray(only, bool)
            if inner is not None:
                inner &= np.asarray(only, bool)
        if inner is not None and inner.sum() >= SPECK:
            # 内側の塗り残しと、その隣の縁の画素は、細い描き足しの線では描かない。縁の画素は隣に墨があれば描けたとみる
            # （covered）ので、内側を埋めれば足りる。縁だけのかけらを細い線で拾うと、升の隣どうしのかけらが 1 本につながり、
            # 離れた線の間の紙を細い線が渡った
            reach &= ~dilate(inner, 1)
        else:
            inner = None
        if tool in TRACED_PENS:
            # まだ引いていない線は、手本の線の太さのまま線の芯をなぞる。細い描き足しの線で引くと、手本より細く引いてから
            # 残りを埋めることになり、継ぎ足した縁の分だけ手本より太くなった（B-479）
            fresh = _undrawn(missing, t & ~lacking) & reach
            if fresh.sum() >= SPECK:
                from atelier.paint.pro_layers import PLAN_WIDE
                got = line_ops(sample, tool, color=color, start=start, only=fresh, wide=PLAN_WIDE)
                if got:
                    ops += got
                    start = tuple(float(v) for v in got[-1].points[-1][:2])
                    reach &= ~fresh
        if reach.sum() >= SPECK:
            ops += line_ops(sample, tool, color=color, start=start, size_cap=cap, only=reach)
        if inner is not None:
            # 太さの上限は回が進んでも下げない（道具の一番太い太さまで）。回ごとに細くすると、太い線の内側の帯を細い線が
            # 1 回に 1 画素ほどしか埋められず、進みが止まったとみて白い筋を残したまま終えた
            wide = tool_motion.size_range_px(tool, tool_motion.px_per_mm((w, h)))[1]
            at = tuple(float(v) for v in ops[-1].points[-1][:2]) if ops else start
            ops += line_ops(sample, tool, color=color, start=at, size_cap=wide, only=inner, press=True)
    # はみ出しは先に全部消さず、近くの線を描き足す直前に 1 本ずつ消す
    return beside([op for op in ops if op.kind == "erase"], [op for op in ops if op.kind != "erase"])


INNER_BESIDE = 0.25   # 内側の足りない塊の画素のうち、描いた線の脇（INNER_NEAR 画素まで）にある割合が、これより小さい塊は
INNER_NEAR = 2        # まだ引いていない線とみる（描いた線の内側に残った紙ではない。どちらも私の推測）


def _undrawn(missing: np.ndarray, done: np.ndarray) -> np.ndarray:
    """足りない画素のうち、まだ引いていない線の画素。描いた線が脇にほとんど無い塊（_inner_gaps と同じ物差し）を、
    塊のまわり JOIN_PX 画素（描いた線との継ぎ目）まで広げて返す"""
    lab, n = label(missing)
    size = np.bincount(lab.ravel(), minlength=n + 1)
    beside = np.bincount(lab[missing & dilate(done, INNER_NEAR)], minlength=n + 1)
    mine = (beside < INNER_BESIDE * size) & (size >= HOLE_MOST)
    mine[0] = False
    return dilate(mine[lab], JOIN_PX)


def _inner_gaps(missing: np.ndarray, t: np.ndarray, done=None) -> np.ndarray:
    """足りない画素のうち、手本の線の内側（縁の 1 画素を除いた所）にある所（B-463）。押して運ぶ線で埋める所。
    描いた線との継ぎ目に紙を残さないよう、手本の線の中で JOIN_PX 画素だけ広げる（手本の線の外へは広げない）。
    done（手本の線のうち描けている画素）を渡すと、まだ引いていない線（描いた線が脇に無い塊）は入れない。押して運ぶ線は
    描いた線の内側に残った紙を埋める線で、筆圧をほとんど抜かない。描いてあるレイヤーへ足した線を丸ごとこの線で引くと、
    入りと抜きが無くなり（端の筆圧 0.05 → 0.85）、縁を引く線も省くので線が細った。丸ごと足りない線は、
    入りと抜きのある線で先に引き（_gaps → line_ops）、その内側に残った紙を次の回にここで埋める"""
    keep = missing & ~dilate(~t, 1)
    if not keep.any():
        return keep
    if done is not None:
        lab, n = label(keep)
        size = np.bincount(lab.ravel(), minlength=n + 1)
        beside = np.bincount(lab[keep & dilate(done, INNER_NEAR)], minlength=n + 1)
        mine = beside >= INNER_BESIDE * size
        mine[0] = False
        keep = mine[lab]
        if not keep.any():
            return keep
    return dilate(keep, JOIN_PX) & t


def _gaps(missing: np.ndarray, t: np.ndarray) -> np.ndarray:
    """線の描き足しで引く所（#420）。足りない画素だけを渡すと、線の途中の小さな抜けが 1 升の塊になり、離れた所へ点を続けて
    打った（3 画素の線に 2×2 の抜けを 25 か所空けた試しで、描き足し 24 手のうち 22 手が 3 画素より短い点）。
    - 描いた線の中の小さな抜け（手本の大きな線の中にある、HOLE_MOST 画素より小さい塊）は点で打たない（線の跡の中の紙の目）
    - 線の途切れは、手本の線に沿って両側の描いた線まで JOIN_PX 伸ばした所を引き、元の線とつながる 1 本で埋める
    - 手本そのものが小さい印の所（模様の点）は、点のまま打つ"""
    lab, n = label(missing)
    if not n:
        return missing
    sizes = np.bincount(lab.ravel(), minlength=n + 1)
    tl, tn = label(t)
    tsize = np.bincount(tl.ravel(), minlength=tn + 1)
    # 塊ごとの手本の塊の大きさ（同じ手本の塊の中の一番大きい物）
    host = np.zeros(n + 1, np.int64)
    np.maximum.at(host, lab[missing], tsize[tl[missing]])
    small = sizes < HOLE_MOST
    hole = small & (host > HOLE_MOST * 4)
    hole[0] = True
    keep = ~hole[lab] & missing
    if not keep.any():
        return keep
    return dilate(keep, JOIN_PX) & t


def refine_fill(layer_rgba: np.ndarray, below_rgb: np.ndarray, sample, tool: str, round_no: int, start=(0.0, 0.0),
                protect=None, only=None) -> list:
    """塗りの工程の描き足しと消し。塗らない所に付いた色を消してから、色の違う所を細い筆で塗り直す。
    only（bool の配列）を渡すと、その画素の中だけを直す。protect の画素は消さない"""
    region = region_of(sample, below_rgb)
    vis = composite(below_rgb, layer_rgba)
    A = rgb_on_white(sample)
    h, w = region.shape
    bad = channel_max(np.abs(vis.astype(np.int16) - A.astype(np.int16))) > COLOR_TOL
    cap = max(2.0, 40.0 / (1 + round_no))
    if only is not None:
        bad = bad & np.asarray(only, bool)
    spill = _own(bad & ~region & (layer_rgba[..., 3] > 0), protect)
    if only is not None:
        # 1 色を整える回は塗り足すだけにし、はみ出しは全部の色を塗ったあとの比べでまとめて消す
        spill = np.zeros_like(spill)
    keep = (layer_rgba[..., 3] > 0) & ~spill & (~bad if protect is None else ~bad | protect)
    ops = _erase_ops(spill, w, cap, start, keep)
    fix = bad & region
    if fix.sum() >= SPECK:
        # 消す所を消したあとの見え方から塗り直す（消した所は下の見え方に戻る）
        vis2 = vis.copy()
        vis2[spill] = below_rgb[spill]
        # 塗りの消しゴムは塗りのレイヤーの画素しか消せない。下のレイヤーの線を「消す所」とみた操作（fill_ops の erase）は
        # 何も消さずに消しゴムだけが出て、このレイヤーに前からある色を削った。塗りの工程では使わない
        ops += [op for op in fill_ops(A, vis2, tool, start=start, size_cap=cap, only=fix) if op.kind != "erase"]
    return ops


FINISH_TOL = 8        # 仕上げの画素合わせで直す、手本との色の差（各色の差の最大）。これより違う画素を 1 つも残さない（8 は目で見分けにくい差。私の推測）
FINISH_MARGIN = 2     # 画素合わせが直す差は FINISH_TOL よりこれだけ小さくする。キャンバスの重ね方（Qt の前乗算と丸め）と
                      # composite の差が 1〜2 あり、FINISH_TOL ちょうどで止めると、見えている絵で 9 の差の画素が 6 残った
FINISH_SIZE = 1.0     # 画素合わせの筆先の太さ。画素の真ん中に置いた点は、その画素だけに付き、上下左右の画素には掛からない。
                      # 1.25 の細いペンでは隣へ 5 分掛かり、線の隣の白い画素を汚しては消す往復が止まらなかった
FINISH_DABS = 16      # 画素合わせで 1 つの画素に重ねる点の数。筆（流量 0.5）の 1.0 画素の点は 1 つで画素の 25% ほどしか覆わず
                      # （濃さ 65/255）、16 回で 99% を越える。点は筆を画素の上で小さく回して重ねる（道のり 0.5 画素ごとに 1 点）
FINISH_STEP = 4       # 画素合わせで 1 色にまとめる色の刻み（各色）。まとめた色の平均と各画素の差は刻みの半分ほどで、FINISH_TOL に収まる
TAP_RADIUS = 0.04     # 1 画素を叩く筆の小さな輪の半径（画素）。点が画素の真ん中から動かず、隣に掛からない


def finish_pixels(layer_rgba: np.ndarray, below_rgb: np.ndarray, target, tool: str = "brush", start=(0.0, 0.0),
                  groups=None, only=None, tol: int = FINISH_TOL - FINISH_MARGIN) -> tuple:
    """仕上げの画素合わせ。描いたレイヤーを下の見え方に重ねた絵と手本を画素ごとに比べ、差が tol を超える画素を全部拾い、
    その工程の道具（tool）の細い先で、その画素だけを手本の色で塗る（手本が下の見え方のままの所は、下の見え方の色で塗り戻す。
    塗りの工程では消しゴムを出さない）。比べの物差し（COLOR_TOL 24）と小さい外れを直さない決まり（SPECK）の下に、塗りの縁の
    1 画素の薄い所、紙のまま残った角、帯の色の段が残った（実寸の Pro で、描き終わりと手本の差が 24 を超える画素が 249、
    8 を超える画素が 7,926）。
    通り道は横に並んだ同じ色の画素の列ごとに 1 本で、列の上を FINISH_DABS 回ぶん行き来する（1 画素の列は小さな輪）。
    横にだけ動かすのは、斜めに動くと点が画素の角に寄り、隣の画素に掛かったため。groups（画素ごとの塗る色の順、-1 は無し）を
    渡すと、その順の色の所ごとにまとめ、操作の touch にその順を入れる（色の所を行き来しない）。only（bool）を渡すと、その中だけを見る
    （1 色を塗り終えたところで、その色の所だけを合わせる）。
    返すのは ({"pixels": 残った画素の数, "error": その割合}, 操作の列)"""
    from atelier.paint.tool_ops import Op
    A = rgb_on_white(target)
    vis = composite(below_rgb, layer_rgba)
    bad = channel_max(np.abs(vis.astype(np.int16) - A.astype(np.int16))) > tol
    if only is not None:
        bad &= np.asarray(only, bool)
    n = int(bad.sum())
    sc = {"pixels": n, "error": round(n / max(1, bad.size), 6)}
    if not n:
        return sc, []
    h, w = bad.shape
    ys, xs = np.nonzero(bad)
    q = (A[ys, xs] // FINISH_STEP).astype(np.int64)
    code = (q[:, 0] * 64 + q[:, 1]) * 64 + q[:, 2]
    g = np.asarray(groups)[ys, xs].astype(np.int64) if groups is not None else np.zeros(len(ys), np.int64)
    gkey = np.where(g < 0, np.iinfo(np.int32).max, g)
    # 横の列: 同じ行で、x が続き、色の刻みと色の順が同じ画素
    order = np.lexsort((xs, code, ys, gkey))
    ys, xs, code, g, gkey = ys[order], xs[order], code[order], g[order], gkey[order]
    brk = np.ones(len(ys), bool)
    brk[1:] = (ys[1:] != ys[:-1]) | (xs[1:] != xs[:-1] + 1) | (code[1:] != code[:-1]) | (gkey[1:] != gkey[:-1])
    starts = np.nonzero(brk)[0]
    ends = np.concatenate([starts[1:], [len(ys)]])
    runs = []
    one = ends - starts == 1
    for a, b in zip(starts[~one], ends[~one]):
        runs.append((int(gkey[a]), int(ys[a]), int(xs[a]), int(g[a]), False, int(xs[a]), int(xs[b - 1])))
    # 横に 1 画素だけの画素（縦の縁）は、縦に続く同じ色の画素と縦の列にまとめる（1 画素ずつ叩くと操作が何倍にも増えた）
    s1 = starts[one]
    o2 = np.lexsort((ys[s1], xs[s1], code[s1], gkey[s1]))
    v = s1[o2]
    vb = np.ones(len(v), bool)
    vb[1:] = (xs[v][1:] != xs[v][:-1]) | (ys[v][1:] != ys[v][:-1] + 1) | (code[v][1:] != code[v][:-1]) | (gkey[v][1:] != gkey[v][:-1])
    vs = np.nonzero(vb)[0]
    for a, b in zip(vs, np.concatenate([vs[1:], [len(v)]])):
        i, j = v[a], v[b - 1]
        runs.append((int(gkey[i]), int(ys[i]), int(xs[i]), int(g[i]), True, int(ys[i]), int(ys[j])))
    # 色の順ごとに、今の筆の位置から近い列へ順に移る（近い端から入る）。行の順に並べると、形の左の縁と右の縁を行ごとに往復した
    ops = []
    cur = np.asarray(start, np.float64)
    by: dict = {}
    for r in runs:
        by.setdefault(r[0], []).append(r)
    for gk in sorted(by):
        items = by[gk]
        paths, cols = [], []
        for _, y, x, gv, vertical, a0, a1 in items:
            if vertical:
                cols.append(tuple(int(c) for c in np.rint(A[a0:a1 + 1, x].reshape(-1, 3).mean(axis=0))))
                paths.append(_tap_path(a0, a1, x)[:, ::-1])
            else:
                cols.append(tuple(int(c) for c in np.rint(A[y, a0:a1 + 1].reshape(-1, 3).mean(axis=0))))
                paths.append(_tap_path(a0, a1, y))
        for i, rev in _near_chain([p[0] for p in paths], [p[-1] for p in paths], cur):
            path = paths[i][::-1] if rev else paths[i]
            from atelier.paint.stroke_pressure import fill as fill_pressure
            op = Op(tool, cols[i], FINISH_SIZE, path, fill_pressure(path, FINISH_SIZE), "fill")
            if groups is not None and items[i][3] >= 0:
                op.touch = items[i][3]
            ops.append(op)
            cur = path[-1]
    return sc, ops


def _near_chain(heads: list, tails: list, start) -> list:
    """通り道の並べ方。今の位置から一番近い端を持つ道へ順に移る。返すのは [(道の番号, 逆向きに通るか)]"""
    h = np.asarray(heads, np.float64).reshape(-1, 2)
    t = np.asarray(tails, np.float64).reshape(-1, 2)
    left = np.ones(len(h), bool)
    cur = np.asarray(start, np.float64)
    out = []
    for _ in range(len(h)):
        dh = np.where(left, np.abs(h - cur).sum(axis=1), np.inf)
        dt = np.where(left, np.abs(t - cur).sum(axis=1), np.inf)
        i, j = int(dh.argmin()), int(dt.argmin())
        if dt[j] < dh[i]:
            out.append((j, True))
            cur = h[j]
            left[j] = False
        else:
            out.append((i, False))
            cur = t[i]
            left[i] = False
    return out


def _tap_path(x0: int, x1: int, y: int) -> np.ndarray:
    """画素の列 x0〜x1（行 y）を FINISH_DABS 回ぶん塗る通り道。点は道のり 0.5 画素ごとに 1 つ置かれる（brush.stamp）。
    列が 1 画素なら、その画素の真ん中で小さな輪を回す。2 画素より長い列は、列の端から端までを行き来する"""
    if x1 == x0:
        turns = FINISH_DABS * 0.5 / (2 * np.pi * TAP_RADIUS)
        t = np.linspace(0.0, 2 * np.pi * turns, int(np.ceil(turns * 12)) + 1)
        return np.stack([x0 + TAP_RADIUS * np.sin(t), y - TAP_RADIUS * np.cos(t)], 1)
    # 1 往復で、列の中ほどの画素には 4 点（行きと帰りに 2 点ずつ）、端の画素には 3 点ほどが付く
    trips = int(np.ceil(FINISH_DABS / 3.0))
    xs = [float(x0), float(x1)] * trips + [float(x0)]
    return np.array([[x, float(y)] for x in xs])


def pixels_stalled(left: list) -> bool:
    """画素合わせの回ごとの残りの数から、止めるか。残りが 0 か、2 回続けてそれまでの一番少ない数を下回らなかったら止める
    （回数と秒では切らない。点の縁で数が 1〜2 画素行き来することがあり、「前の回より減らない」では止まらなかった）"""
    if not left:
        return False
    return left[-1] == 0 or (len(left) >= 3 and min(left[-2:]) >= min(left[:-2]))


def progressed(errors: list) -> bool:
    """誤りの数字の並びから、まだ進んでいるか。最後の 2 回が続けて PROGRESS_MIN より減らなければ止まったとみる"""
    if len(errors) < 3:
        return not errors or errors[-1] > 0
    if errors[-1] <= 0:
        return False
    return (errors[-3] - errors[-2]) > PROGRESS_MIN or (errors[-2] - errors[-1]) > PROGRESS_MIN
