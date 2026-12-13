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

from atelier.paint.fill_ops import fill_ops
from atelier.paint.line_ops import line_ops
from atelier.paint.stroke_marks import channel_max, dilate, label
from atelier.paint.stroke_paths import cell_size, pieces, trace
from atelier.paint.tool_ops import ink_mask, rgb_on_white, stroke_to_op

DRAWN_ALPHA = 48     # 描いた線とみるレイヤーの濃さ（0〜255）。手本に無い所へ描いたか（extra）はこの薄さから数える
COVER_ALPHA = 200    # 手本の線を覆ったとみる濃さ。48 で数えると、1 画素の細いペンが 2 画素の線の真ん中に薄く引いただけで
                     # 「覆った」になり、見た目は灰色の細い線なのに近さが 100% と出た
LINE_TOL = 2         # 手本の線からこの画素までは「線の上」とみる（線の縁の揺れ）
COLOR_TOL = 24       # 色の差（各色の差の最大）がこれ以下なら合っている
REGION_MIN = 10      # 手本と下の見え方の差がこれより大きい所を「塗る所」とみる
SPECK = 3            # これより小さい外れ（画素の数）は直さない（紙の目・縁の 1 画素の揺れ）
PROGRESS_MIN = 0.002   # 誤りがこれだけ減らない回は「進まなかった」とみる
ERASE_MARGIN = 2.0     # 消しゴムを消す線より広くする幅（直径。左右 1 画素ずつ）


def target_ink(sample) -> np.ndarray:
    return ink_mask(rgb_on_white(sample))


CORE_DROP = 55       # 手本の線のうち、紙よりこれだけ暗い所は線の芯。芯は描いた線がその画素の上で濃くないと覆ったとみない
                     # （線の縁の薄い所は 1 画素の揺れを許す）


def covered(layer_rgba: np.ndarray, sample) -> np.ndarray:
    """手本の線の画素のうち、描いた線が覆っている所（bool）。芯は同じ画素で COVER_ALPHA 以上、縁は 1 画素のまわりで"""
    A = rgb_on_white(sample).astype(np.float32)
    lm = A[..., 0] * 0.299 + A[..., 1] * 0.587 + A[..., 2] * 0.114
    t = target_ink(sample)
    core = t & (lm < float(np.percentile(lm, 90)) - CORE_DROP)
    strong = layer_rgba[..., 3] >= COVER_ALPHA
    return (core & strong) | (t & ~core & dilate(strong, 1))


def drawn_ink(layer_rgba: np.ndarray) -> np.ndarray:
    return layer_rgba[..., 3] >= DRAWN_ALPHA


def composite(below_rgb: np.ndarray, layer_rgba: np.ndarray, opacity: float = 1.0) -> np.ndarray:
    """下の見え方の上にレイヤー（前乗算でない RGBA）を重ねた見え方"""
    a = layer_rgba[..., 3:4].astype(np.float32) / 255.0 * opacity
    return np.rint(below_rgb.astype(np.float32) * (1 - a) + layer_rgba[..., :3].astype(np.float32) * a).astype(np.uint8)


def score_lines(layer_rgba: np.ndarray, sample) -> dict:
    t = target_ink(sample)
    d = drawn_ink(layer_rgba)
    n = max(1, int(t.sum()))
    cover = float(covered(layer_rgba, sample).sum()) / n
    extra = float((d & ~dilate(t, LINE_TOL)).sum()) / n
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
    missing = t & ~covered(layer_rgba, sample)
    if only is not None:
        missing &= np.asarray(only, bool)
    if missing.sum() >= SPECK:
        ops += line_ops(sample, tool, color=color, start=start, size_cap=cap, only=missing)
    return ops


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
    直す画素は、つながった同じ色の塊（色の刻みと色の順が同じ）に分け、大きな塊は PIECE_PX ほどのかけらに切る。
    塊は大きい順（面積の 2 倍ごとの段）に、段の中は今の筆の位置から近い順に塗る。かけらの中は、かけらの長い向きの列
    （横長なら横の列、縦長なら縦の列）を 1 本ずつ、端から順に折り返して塗る（列の上を FINISH_DABS 回ぶん行き来する。1 画素の列は
    小さな輪）。前は横の列だけを、近い順に上から下へ並べて塗り、プリンターの印字のように行を順に走査して、横の帯が積み重なった
    跡（積層）が見えた。動きは横か縦だけにする（斜めに動くと点が画素の角に寄り、隣の画素に掛かった）。groups（画素ごとの塗る色の順、-1 は無し）を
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
    ops = []
    cur = np.asarray(start, np.float64)
    for piece in _pieces(ys, xs, code, g, gkey, (h, w), cur):
        for path, lane in _piece_paths(piece, cur):
            ix = np.asarray(lane)
            col = tuple(int(c) for c in np.rint(A[ix[:, 0], ix[:, 1]].reshape(-1, 3).mean(axis=0)))
            op = Op(tool, col, FINISH_SIZE, path, np.ones(len(path)), "fill")
            if groups is not None and piece["g"] >= 0:
                op.touch = piece["g"]
            ops.append(op)
            cur = path[-1]
    return sc, ops


PIECE_PX = 32   # 大きな塊を切るかけらの辺（画素。私の推測。12・16・24・32 で比べ、行の走査の割合と操作の数が一番少ない 32）。輪の形の塊（塗りの縁）も、かけらごとに縁に沿った向きの列になる


def _pieces(ys, xs, code, g, gkey, shape, start) -> list:
    """直す画素（ys, xs と、画素ごとの色の刻み code・色の順 g）を、塗る順のかけらの列にする。
    色の順（gkey）ごとに、つながった同じ色の塊（8 近傍）に分け、塊を大きい順（面積の 2 倍ごとの段）、段の中は近い順に並べ、
    塊の中は PIECE_PX の升で切ったかけらを、今の位置から近い順にたどる。返すのは {"ys", "xs", "g"} の辞書の列"""
    # 塊分けは numpy だけの stroke_marks.label（配る版に scipy は入っていない。scipy.ndimage.label では配った版の塗りが止まった）
    from atelier.paint.stroke_marks import label
    h, w = shape
    out = []
    cur = np.asarray(start, np.float64)
    for gk in np.unique(gkey).tolist():
        sel = np.nonzero(gkey == gk)[0]
        blobs = []
        for cv in np.unique(code[sel]).tolist():
            idx = sel[code[sel] == cv]
            y0, x0 = int(ys[idx].min()), int(xs[idx].min())
            m = np.zeros((int(ys[idx].max()) - y0 + 1, int(xs[idx].max()) - x0 + 1), bool)
            m[ys[idx] - y0, xs[idx] - x0] = True
            lab, n = label(m)
            ids = lab[ys[idx] - y0, xs[idx] - x0]
            for k in range(1, n + 1):
                blobs.append(idx[ids == k])
        # 近さは塊・かけらの真ん中で測る（画素ごとに測ると、実寸の絵で塊の数の 2 乗の計算になった）
        cen = np.array([(xs[b].mean(), ys[b].mean()) for b in blobs], np.float64).reshape(-1, 2)
        rank = np.array([int(np.floor(np.log2(len(b)))) for b in blobs])
        left = np.ones(len(blobs), bool)
        while left.any():
            top = rank[left].max()
            d = np.where(left & (rank == top), np.abs(cen - cur).sum(axis=1), np.inf)
            i = int(d.argmin())
            left[i] = False
            idx = blobs[i]
            tile = (ys[idx] // PIECE_PX) * (w // PIECE_PX + 1) + xs[idx] // PIECE_PX
            parts = [idx[tile == t] for t in np.unique(tile)]
            pc = np.array([(xs[q].mean(), ys[q].mean()) for q in parts], np.float64).reshape(-1, 2)
            todo = np.ones(len(parts), bool)
            while todo.any():
                j = int(np.where(todo, np.abs(pc - cur).sum(axis=1), np.inf).argmin())
                todo[j] = False
                part = parts[j]
                out.append({"ys": ys[part], "xs": xs[part], "g": int(g[part[0]])})
                cur = pc[j]
    return out


def _piece_paths(piece: dict, start) -> list:
    """かけらの画素を、かけらの長い向きの列ごとの通り道にする。列は端の列から順に並べ、1 本ごとに今の位置に近い端から入る
    （行ったり来たりの折り返し）。返すのは [(通り道 (N, 2) の x, y, 列の画素の [(y, x)])]"""
    ys, xs = piece["ys"], piece["xs"]
    vertical = np.ptp(ys) > np.ptp(xs)   # 縦長のかけらは縦の列で塗る（形に沿った向き）
    lane, along = (xs, ys) if vertical else (ys, xs)
    order = np.lexsort((along, lane))
    lane, along = lane[order], along[order]
    brk = np.ones(len(lane), bool)
    brk[1:] = (lane[1:] != lane[:-1]) | (along[1:] != along[:-1] + 1)
    st = np.nonzero(brk)[0]
    en = np.concatenate([st[1:], [len(lane)]])
    runs = [(int(lane[a]), int(along[a]), int(along[b - 1])) for a, b in zip(st, en)]
    cur = np.asarray(start, np.float64)
    # 端の列から始める: 今の位置に近い方の端の列から、反対の端の列へ進む
    if runs:
        first, last = runs[0][0], runs[-1][0]
        c = cur[0] if vertical else cur[1]
        if abs(c - last) < abs(c - first):
            runs.reverse()
    out = []
    for ln, a0, a1 in runs:
        path = _tap_path(a0, a1, ln)
        if vertical:
            path = path[:, ::-1]
        if np.abs(path[-1] - cur).sum() < np.abs(path[0] - cur).sum():
            path = path[::-1]
        pix = [(a, ln) for a in range(a0, a1 + 1)] if vertical else [(ln, a) for a in range(a0, a1 + 1)]
        out.append((path, pix))
        cur = path[-1]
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
