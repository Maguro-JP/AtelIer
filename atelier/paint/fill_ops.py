"""色の手本（塗りの工程の絵）を、1 色ずつの塗りのストローク（tool_ops.Op）に分ける。

色の絵（線の絵でない手本）は shape_ops で塗る。筆の通り道は Plus の塗りと同じ決め方（fill_plan）で、色は広い順に 1 つずつ、
形に沿った帯で、届かない隙間はその形のうちに細い筆。下の決まり（帯・はみ出さない・ざらつきをならす）は、線の絵の手本
（split の lines の回）を塗る経路と、はみ出さない所の決め方として残る。

- 手本と下の見え方（below）の差の画素を、色の近い画素ごとに 1 色にまとめる（stroke_marks.split の面の跡。差 24 以内を 1 色）
- 色は広い面（画素の多い色）の下地から、細かい所（画素の少ない色）の順に塗る（人の塗り方。前は明るい色から暗い色の順で、
  小さな明るい所が広い下地より先に塗られた）。境目のはみ出しは、あとで塗る色が上から覆う（下の allowed）。
  1 色の所を全部塗り終えてから、道具を上げて次の色に替える（1 本のストロークが置く色は 1 つ）
- 1 色の中は、つながった塊ごとに、今の位置から近い順。広い塊は長い向きに往復する帯（stroke_paths.sweep）、
  筆の幅に収まる細い塊は真ん中をなぞる 1 本（stroke_paths.trace）、1 升の塊は点を置く 1 手
- 筆の太さは塊の太さに合わせ、実物の筆の幅（tool_motion.BRUSH_MM、2〜20 mm）の中に収める。size_cap で上限を下げられる
  （描き足しの回で、細い筆に持ち替える）
- はみ出さない: 1 色を塗るとき、その色の所と境目の数画素（BLEED）の外（紙の白や、離れたほかの色の所）には穂先を掛けない
  （tool_fit.fit_ops）。残った細い隙間は、比べたあと（refine_ops）に細い筆で塗る
- 手本の色の揺れのうち、筆で出せない細かいざらつき（1〜2 画素ごとの色の揺れ）は追わない。塗る手本は、まわりの中央値と
  少ししか違わない画素をならした物（smooth_colors）。追うと、1 画素ずつ別の色で点を打ち、面を塗る動きにならなかった
"""
from __future__ import annotations

import math

import numpy as np

from atelier.paint import stroke_pressure

from atelier.paint import tool_motion
from atelier.paint.stroke_marks import channel_max
from atelier.paint.stroke_marks import dilate, lum, split
from atelier.paint.tool_fit import distance_to, fit_ops
from atelier.paint.stroke_paths import cell_size, dot, pieces, trace
from atelier.paint.tool_ops import order_near, rgb_on_white, stroke_to_op


GRAIN_TOL = 90   # まわり（3×3）の中央値とこれ以内しか違わない画素は、ざらつきとみてならす（目や細い線のような
                 # はっきり違う小さな所は残す。全部をならすと、小さい絵で目や口が消えた）
SIMILAR = 40    # あとで塗る色の所でも、手本の色がこれ以内の差なら穂先を掛けてよい（なだらかな色の段。私の推測）
BLEED = 2       # 境目で、あとで塗る色の所へ掛けてよい幅（画素）


def smooth_colors(rgb: np.ndarray, passes: int = 2) -> np.ndarray:
    """1〜2 画素の色のざらつきをならす。3×3 の中央値との差が GRAIN_TOL 以内の画素だけを中央値に替える
    （色の境目と、まわりとはっきり違う小さな所は残る）。uint8 の RGB を返す"""
    a = np.asarray(rgb, np.uint8)
    for _ in range(passes):
        p = np.pad(a, ((1, 1), (1, 1), (0, 0)), mode="edge")
        h, w = a.shape[:2]
        stack = np.stack([p[y:y + h, x:x + w] for y in range(3) for x in range(3)], 0)
        med = np.median(stack, axis=0).astype(np.uint8)
        grain = channel_max(np.abs(a.astype(np.int16) - med.astype(np.int16))) <= GRAIN_TOL
        a = np.where(grain[..., None], med, a)
    return a


def _brushes() -> dict:
    from atelier.paint.brush import PRESETS
    return {b.name: b for b in PRESETS}


def fill_ops(sample, below, tool: str = "brush", start=(0.0, 0.0), size_cap: float | None = None, only=None,
             plan_out: dict | None = None) -> list:
    """sample（手本）と below（いま見えている絵）から、塗りの操作の列。only を渡すと、その画素だけを塗る。
    plan_out（辞書）を渡すと、色の絵の塗り（shape_ops）の画素ごとの色の順（"gmap"）を入れて返す。色ごとの操作は group に
    その順を持つ（tool_player が、1 色を塗り終えたところで、その色の所だけを比べて描き足すのに使う）"""
    A = rgb_on_white(sample).copy()
    B = rgb_on_white(below)
    h, w = A.shape[:2]
    from atelier.paint.stroke_marks import line_like
    lines = line_like(A)   # 手本そのもので決める（only で下の見え方に替えたあとの絵は、下の線の絵に見えることがある）
    if only is not None:
        m = ~np.asarray(only, bool)
        A[m] = B[m]
    px_mm = tool_motion.px_per_mm((w, h))
    if not lines:
        return shape_ops(A, B, tool, px_mm, size_cap, plan_out)
    marks = split(A, B, px_mm)
    if marks.mode == "none":
        return []
    cell = cell_size((w, h))
    lo, hi = (0.5 * v * px_mm for v in tool_motion.BRUSH_MM)
    if size_cap is not None:
        hi = max(0.5, min(hi, size_cap / 2.0))
        lo = min(lo, hi)
    by_color: dict = {}
    for pc in pieces(marks.key, marks.kinds, cell):
        kind = marks.kinds[pc.key]
        c = marks.colors[pc.key]
        by_color.setdefault((kind, c), []).append(pc)
    # 消す所が先（消してから描く）、次に広い面の色から細かい所の色へ（画素の数が同じなら明るい色から）
    area = {kc: sum(len(pc.pix) for pc in by_color[kc]) for kc in by_color}
    order = sorted(by_color, key=lambda kc: (kc[0] != "erase", -area[kc], -float(lum(np.array(kc[1], np.float32)))))
    # 画素ごとに、塗る順の何番目の色か（-1 は塗らない所）。その色を塗るときに穂先を掛けてよいのは、その色の所と境目だけ
    # （下の allowed）。あとで塗る暗い色の所まで広く掛けてよいことにすると、背景の色の太い往復で人物の脚や服まで塗りつぶし、あとから上を
    # 塗り直す動きになった
    rank = np.full(len(marks.kinds), -1, np.int32)
    for g, kc in enumerate(order):
        for pc in by_color[kc]:
            rank[pc.key] = g
    gmap = np.where(marks.key >= 0, rank[np.maximum(marks.key, 0)], -1)
    brushes = _brushes()
    # 境目で掛けてよいのは、手本が下の絵とはっきり違う所（比べる側 refine_ops.region_of と同じ線）だけ。薄い縁まで掛けると、
    # 比べたあとに「はみ出し」とみて消しゴムで消し、描いてから消す動きが戻った
    from atelier.paint.refine_ops import REGION_MIN
    inside = (channel_max(np.abs(A.astype(np.int16) - B.astype(np.int16))) > REGION_MIN) & (gmap >= 0)
    from atelier.paint.tool_fit import solid_share
    from atelier.paint.tool_ops import BRUSH_OF
    b = brushes.get(BRUSH_OF.get(tool, "筆"))
    # 帯の半分（0.85r）が、一番太い筆のほぼ塗りつぶせる半径に収まる帯にする（収まらないと帯の境に白い筋が残った）
    lane_r = hi * (solid_share(b) if b is not None else 1.0) / 0.85 * 0.95
    ops = []
    cur = np.asarray(start, np.float64)
    for g, (kind, c) in enumerate(order):
        use = "eraser" if kind == "erase" else tool
        mine = []
        for pc in order_near(by_color[(kind, c)], cur):
            thick = pc.thickness_px()
            if len(pc.cells) == 1:
                sts, cap = dot(pc), max(1.0, min(2 * hi, thick + cell))
            elif thick <= 2 * lo + cell:
                sts, cap = trace(pc, w, thick / 2.0, flip=True), 2 * hi
            else:
                r = float(min(lane_r, max(min(lo, lane_r), thick / 2.0)))
                # 帯の幅は 1.7r。点の縁の薄い所が帯の境に来ると白い筋が残ったので、点のほぼ塗りつぶせる半径が帯の半分を
                # 越える太さまで許す（隣の帯と重ねて運ぶ。はみ出しは fit_ops が止める）
                # 往復の帯（sweep）はプリンターの印字の動きに見えたので使わない。人と同じく、形の縁から内へ、形に沿って
                # 一周ずつ塗る（line_ops.bands。縁からの距離で帯に分け、帯ごとに形に沿って運ぶ）
                from atelier.paint.line_ops import bands
                sts, cap = bands([pc], (h, w), 1.7 * r, cur, edge=1.0, flip=True), 2 * r * 1.4
            for st in sts:
                op = stroke_to_op(st, use, c, "erase" if kind == "erase" else "fill", w, size_cap=cap, px_mm=px_mm)
                if kind != "erase" and len(st.path) > 1:
                    # 塗りは押し付けて運ぶ。入りと抜きは軽くし（深く細くすると帯の端に塗り残しが出た）、途中に浅い強弱を付ける
                    op.pressures = stroke_pressure.fill(op.points, op.size)
                if getattr(st, "ring", None) == 0 and len(st.path) > 1:
                    # 一番外の輪は縁の画素の真ん中を通る。輪の幅（1 画素）の太さで運ぶと穂先の縁の薄い所しか縁に掛からず、
                    # 縁が薄く残った。帯と同じ太さで運び、はみ出しは fit_ops が止める
                    op.size = max(op.size, 2.0 * r)
                mine.append(op)
                cur = op.points[-1]
        if not mine:
            continue
        if kind != "erase":
            mine = _join_near(mine)
        own = gmap == g
        # 境目は、あとで塗る（暗い）色の所へ BLEED 画素まで掛けてよい。自分の色の所だけにすると、どちらの色の穂先も
        # 境目の画素に届かず、色と色の間に紙の白い筋が残った。掛けた所はあとの色が上から塗る（人の塗り重ねと同じ）。
        # 広く掛けてよいことにすると背景の色が人物を塗りつぶしたので、境目の幅だけにする。先に塗った（明るい）色の所へも
        # 1 画素だけは掛けてよい（暗い色の縁が届かず、下の明るい色がレース状の筋で見えた）
        allowed = own | (dilate(own, 1) & inside) | (dilate(own, BLEED) & (gmap > g) & inside)
        if kind != "erase":
            # あとで塗る色の所でも、手本の色がこの色と近い所（なだらかな背景の、となりの色の段）は、穂先を掛けてよい。
            # 掛けた所はあとの色が上から塗る。段の境で穂先を細くしたり切ったりすると、段と段の間にレース状の筋と
            # 塗り残しが残り、背景がしみのように見えた。遠い色（人物の脚・服）の所へは今までどおり掛けない
            pts = np.vstack([op.points for op in mine])
            pad = int(np.ceil(max(op.size for op in mine) / 2.0 + 3))
            x0, y0 = max(0, int(pts[:, 0].min()) - pad), max(0, int(pts[:, 1].min()) - pad)
            x1, y1 = min(w, int(pts[:, 0].max()) + pad + 2), min(h, int(pts[:, 1].max()) + pad + 2)
            near = channel_max(np.abs(A[y0:y1, x0:x1].astype(np.int16) - np.asarray(c, np.int16))) <= SIMILAR
            allowed[y0:y1, x0:x1] |= (gmap[y0:y1, x0:x1] > g) & near & inside[y0:y1, x0:x1]
        mine = fit_ops(mine, _room(allowed, mine, hi), brushes)
        ops += mine
        if mine:
            cur = mine[-1].points[-1]
    return ops


def shape_ops(A: np.ndarray, B: np.ndarray, tool: str, px_mm: float, size_cap: float | None = None,
              plan_out: dict | None = None) -> list:
    """色の絵を、Plus の塗りと同じ決め方（fill_plan.plan）の筆の通り道で塗る操作の列。
    色は広い順に 1 つずつ、色の中は形ごとに近い順、形の中は縁から内へ形に沿った帯、届かない隙間はその形を離れる前に細い筆。
    塗るのは手本が下の見え方とはっきり違う所（refine_ops.REGION_MIN）だけ。穂先を掛けてよい所は、前の帯の塗り方と同じ
    （その色の所と、境目の 1〜BLEED 画素）で、fit_ops が縁で穂先を細くする"""
    from atelier.paint.fill_plan import plan
    from atelier.paint.refine_ops import REGION_MIN
    from atelier.paint.tool_fit import solid_share
    from atelier.paint.tool_ops import BRUSH_OF, Op
    h, w = A.shape[:2]
    inside = channel_max(np.abs(A.astype(np.int16) - B.astype(np.int16))) > REGION_MIN
    goal = np.where(inside[..., None], A, B).astype(np.uint8)
    if not inside.any():
        return []
    hi = 0.5 * tool_motion.BRUSH_MM[1] * px_mm
    if size_cap is not None:
        hi = max(0.5, min(hi, size_cap / 2.0))
    radius = max(1, int(round(min(hi, max(2.0, min(w, h) / 15.0)))))
    strokes, key, seeds, order = plan(B, goal, radius)
    if not strokes:
        return []
    brushes = _brushes()
    b = brushes.get(BRUSH_OF.get(tool, "筆"))
    share = solid_share(b) if b is not None else 1.0
    rank = np.full(len(seeds), -1, np.int32)
    for g, k in enumerate(order):
        rank[k] = g
    gmap = np.where(key >= 0, rank[np.maximum(key, 0)], -1)
    gmap[~inside] = -1
    if plan_out is not None:
        plan_out["gmap"] = gmap
    groups: dict = {}
    for k in order:
        groups.setdefault(tuple(int(v) for v in seeds[k]), []).append(int(rank[k]))
    ops, run, run_color = [], [], None

    def close_run():
        if not run:
            return
        gs = groups.get(run_color, [])
        own = np.isin(gmap, gs)
        g = min(gs) if gs else 0
        allowed = own | (dilate(own, 1) & inside) | (dilate(own, BLEED) & (gmap > g) & inside)
        # 仕上がりの色（goal）がこの色と COLOR_TOL より近い所は、穂先がどれだけ掛かっても、比べる物差しでは合ったまま。
        # 掛けてよいことにして、縁まで太い筆で届かせる。掛けないと、影の縁や背景の縁を細い筆で何度もこすった
        from atelier.paint.refine_ops import COLOR_TOL
        near = channel_max(np.abs(goal.astype(np.int16) - np.asarray(run_color, np.int16))) <= COLOR_TOL
        allowed |= dilate(own, FRINGE_PX) & near
        for op in fit_ops(_join_near(run), _room(allowed, run, hi), brushes):
            op.group = g
            ops.append(op)
        run.clear()
    for color, tips in strokes:
        if color != run_color:
            close_run()
            run_color = color
        # Plus の筆は丸の中の画素をそのまま置く。本物の筆は縁が薄いので、ほぼ塗りつぶせる半径（solid_share）が
        # Plus の半径と縁の 1 画素に届く太さにする（はみ出す所は fit_ops が細くする）。Plus の 1 本の中で半径が
        # 大きく替わる所（形の幅が替わる所）は、太さの段ごとに分ける（一番太い所の太さで通すと、細い所で fit_ops が
        # 1 本全部を細い筆にした）
        for seg in _radius_runs(tips):
            pts = np.array([t[:2] for t in seg], np.float64)
            r = max(max(t[2] for t in seg), 0.5)
            size = min(2.0 * (r + 1.0) / share, 2.0 * hi / share)
            run.append(Op(tool, color, size, pts, stroke_pressure.fill(pts, size), "fill"))
    close_run()
    return ops


FRINGE_PX = 3      # 近い色の所へ穂先の縁を掛けてよい幅（画素。私の推測）
RADIUS_STEP = 1.6   # Plus の 1 本の中で、半径がこれだけ倍替わったら別の太さの操作に分ける（私の推測）


def _radius_runs(tips: list) -> list:
    """Plus の筆先の並び [(x, y, 半径)] を、半径の近い続き（続きの始めの半径から RADIUS_STEP 倍の中）ごとに分ける。
    分けた所は前の点を次の始めにも入れ、間を空けない。筆の幅より短い続きは分けずに前の続きに入れる（半径が 1 点だけ
    揺れた所で切ると、短い点のような筆になった）"""
    out = []
    for t in tips:
        r = max(t[2], 0.5)
        if out:
            r0, seg = out[-1]
            ln = sum(math.dist(a[:2], b[:2]) for a, b in zip(seg, seg[1:]))
            if max(r, r0) / min(r, r0) < RADIUS_STEP or ln < 2.0 * max(r, r0):
                seg.append(t)
                out[-1][0] = max(r0, r) if ln < 2.0 * max(r, r0) else r0
                continue
            out.append([r, [seg[-1], t]])
            continue
        out.append([r, [t]])
    return [seg for _, seg in out]


def _join_near(ops: list) -> list:
    """同じ色の続くストロークで、前の終わりと次の始めが筆の幅より近いものは、筆を上げずに 1 本につなぐ。
    つながずに 1 本ずつ上げると、小さな塊や帯のかけらごとに短い点のような筆になり、下塗りを点で打っているように見えた。
    つないだ所の太さは太い方にそろえ、はみ出す所はあとの fit_ops が細くする"""
    out = []
    for op in ops:
        prev = out[-1] if out else None
        if (prev is not None and prev.kind == op.kind and prev.tool == op.tool and prev.color == op.color
                and float(np.hypot(*(prev.points[-1] - op.points[0]))) <= max(prev.size, op.size)):
            prev.points = np.vstack([prev.points, op.points])
            prev.pressures = np.concatenate([prev.pressures, op.pressures])
            prev.size = max(prev.size, op.size)
            prev.__post_init__()
            continue
        out.append(op)
    return out


def _room(allowed: np.ndarray, ops: list, hi: float) -> np.ndarray:
    """allowed（穂先を掛けてよい所）の外までの距離。ops の通る所のまわりだけを測る（大きな絵で全面を測らない）"""
    h, w = allowed.shape
    pts = np.vstack([op.points for op in ops])
    pad = int(np.ceil(max(op.size for op in ops) / 2.0 + 3))
    x0, y0 = max(0, int(np.floor(pts[:, 0].min())) - pad), max(0, int(np.floor(pts[:, 1].min())) - pad)
    x1, y1 = min(w, int(np.ceil(pts[:, 0].max())) + pad + 1), min(h, int(np.ceil(pts[:, 1].max())) + pad + 1)
    full = np.zeros((h, w), np.float32)
    sub = ~allowed[y0:y1, x0:x1]
    # 切り出しの外は測っていないので、絵の中に続く縁は描いてはいけない所とみる（届かない距離で測る）。絵の外は紙が無いので
    # 描いてよい（縁まで塗る）
    big = np.pad(sub, 1, constant_values=False)
    big[0, :] |= y0 > 0
    big[-1, :] |= y1 < h
    big[:, 0] |= x0 > 0
    big[:, -1] |= x1 < w
    d = distance_to(big, pad + 1)[1:-1, 1:-1]
    full[y0:y1, x0:x1] = d
    return full
