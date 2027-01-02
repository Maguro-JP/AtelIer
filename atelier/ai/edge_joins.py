"""直した所と、囲みの外の続きをつなぐ（赤ペンの直しと、Pro の直し）。

囲みは直す所の目印で、直しの終わりではない。囲みの中だけを差し替えると、中の線が正しい所へ動いた分だけ、外の線と縁で切れた。
縁を元の絵へ戻す形（seam_fix.harmonize）は、動いた線をもう一度切る。ここでは逆に、外の続きを中に合わせる。

1. 直した絵と元の絵が同じに見える所（何も無い地、同じ所を通る線）を選んで切り替える。それで全部つながれば、外の線は動かさない（cut）
2. つながらなければ、縁の全部で、元の絵の線が直した絵のどこへ動いたかを読む（_slide）
3. 直した絵の全部が同じだけずれていれば、その分だけ戻す（_drift）。残ったずれは、元の絵で外の線が中まで途切れずに続いていた所では中を外へ、
   中で消えていた所では外の続きを中へ、縁から離れるほど弱めて、なだらかに合わせる（_shares、_fields）。外のまっすぐな 1 本の線は、
   終わりまで動かす（_straight）
4. 縁の内と外が同じ面なのに色が違う所は、中の色を縁から奥へなだらかに合わせる（_even）
5. つないだあとに mend_joins で測り、残った切れの数を返す。呼ぶ側は、残っていれば絵に入れない
6. 曲げてつなぐのは小さい食い違いだけ。大きく曲げると、まっすぐな柱や服の線が波打つ。大きい食い違いは、線の続きを囲みの外へたどり、
   その線のまわりを模型に描き足させる（settle、onward）

外で変わるのは、つながる線のまわりだけ。ほかの画素は元の画素のまま返す。切り出して貼り戻すことはしない。
"""
from __future__ import annotations

import itertools
import math

# 数字は、手で作った絵と直しの見本で決めた（私の推測を含む）
RING = 18         # 模型に、囲みの外側へこの幅まで一緒に描かせる（画素）
AT = 3            # 縁からこの離れで、線と境目を拾う
LEAST = 14.0      # 線・境目とみる、両脇 1.5 画素の色の差の下限
REACH = 22        # 縁の上で読む、線の動きの上限
TURN = 3.0        # 縁に沿って動きを 1 画素変えるときの、色の差に直した重さ
LEAN = 0.3        # 動き 1 画素ごとの重さ。平行な線が並ぶ所で、隣の線まで動かさない
BEND = 0.4        # 1 画素進むごとに、線を横へこれより大きく動かしたら、つながっても折れて見えるので、残った崩れに数える
BEND_OUT = 0.25   # 同じく、囲みの外。外の線は直しで動かした線のほかは正しいので、車の屋根のように縁のそばを通る線に出来るふくらみも数える（私の推測）
WORSE = 2         # 描き足しても切れが減らない回が、これだけ続いたら、その回をやめて、囲みを広げて描き直す
MOST = 4.5        # 縁の線を、曲げてつなぐ量の上限（画素）。これより大きい食い違いは、線の続きを描き足す
ROUGH = 60.0      # 切れ 1 か所を、縁の小さい食い違いいくつ分とみるか
PASSES = 3        # 外を動かしたあと、残ったずれをもう一度読む回数
FADE = 6.0        # 外の続きを動かす長さ。動きの何倍か（短いと、縁の外で線が折れ曲がる）
CALM = 200.0      # 縁に沿った動きの曲がりを嫌う重さ
SAME = 1.2        # これより小さい食い違いは、つながっているとみる
WIDER = 14        # つながらなかった回のあと、囲みを広げる幅
ONWARD = 8        # 1 回の描き直しのあと、外の線の続きを先へたどって描き足す回数（私の推測）
SPREAD = 3        # 囲みの外へ描き足してよい広さ。囲みの何倍か（絵の全体へ広げない）
WIDEST = 0.15     # 同じく、絵の広さのこの割合までは描き足してよい（小さく囲んだ所の線が長く続くとき）
SLIT = 12         # 描き足す帯と直した所のあいだの、これの 2 倍より細いすき間は一緒に描く
SPOT = 26         # 残った切れを描き足す丸の半径
CORE = 4          # 線を動かすとき、線からこの幅までは同じだけ動かす
STRAIGHT = 2.5    # まっすぐな線とみる、両端を結ぶ線からの外れの上限
FAR = 900         # 線をたどる長さの上限
SURFACE = 26.0    # 縁の内と外が同じ面とみる、色の差の上限
AROUND = 150      # 計算する範囲の、直した所からの余白。まっすぐな線が、この外まで続くときだけ広げる


def grown(mask, width: int = RING):
    """模型に渡す囲み。外の線の続きを、模型が囲みの外側まで描けるように広げる"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    m = np.asarray(mask.convert("L")) > 127
    if not m.any() or m.all():
        return mask.convert("L").point(lambda v: 255 if v > 127 else 0)
    return Image.fromarray(((ndimage.distance_transform_edt(~m) <= width) * 255).astype(np.uint8), "L")


def ring(mask):
    """模型に渡す囲み。線を追えない小さい絵では、囲みのまま渡す"""
    from atelier.ai import mend_joins
    return grown(mask) if min(mask.size) >= mend_joins.SIDE_LEAST else mask


def raw(drawn):
    """模型の描いた絵そのもの。直しの絵は囲みの縁を細くぼかして元の絵に重ねてあり、縁に直す前の形が残るので、つなぐときは重ねる前の絵を使う"""
    return getattr(drawn, "unpasted", None) or drawn


def settle(before, mask, draw, recolor: bool = False, turns: int = 1, say=None, still: bool = False, room=None, fit=None,
           worse: int = WORSE) -> dict:
    """描いてつなぎ、つながらなければ手を替えて描き直す。返すのは connect と同じ形で、一番残りの少ない物。
    draw(絵, 囲み, 回) は、その囲みの中を描いた絵を返す。回が替われば、種を替えて描く。
    1 回ごとに、(1) 囲みを描いてつなぐ (2) 残った切れから、囲みの外の線の続きを少しずつ先へたどり、その線のまわりだけを描き足す（onward）。
    食い違いが囲みの外まで続いているとき、同じ縁で何回つないでも、つながる相手の線のほうがずれている。続きの正しい所まで描き足せば止まる。
    room は、模型に描かせてよい所（mask より広い）。fit(描いた絵, 描かせた所) は、(描けた形に合わせた直す所, 地を戻した絵) を返す（mend_target.fit）。
    渡したときは、囲みそのものは広げず、描かせる所だけを広げる（対象でない所を直す所に入れない）。
    worse は、描き足しても切れが減らない回が何回続いたらその回をやめるか。
    それでも残れば、次の回は囲みを広げて描き直す。left が 0 にならなかった物は、呼ぶ側が絵に入れない"""
    from PIL import Image, ImageChops
    best, flat = None, mask.convert("L").point(lambda v: 255 if v > 127 else 0)
    size = before.size[0] * before.size[1]
    most = max(flat.histogram()[255] * SPREAD, size * WIDEST)
    for turn in range(turns):
        where = mask if not turn or still else grown(mask, WIDER * turn)
        if fit is None:
            drawn = raw(draw(before, where if still else ring(where), 2 * turn))
        else:
            may = room if not turn else grown(room, WIDER * turn)
            drawn = raw(draw(before, ring(may), 2 * turn))
            full = drawn if drawn.size == before.size else drawn.resize(before.size)
            where, drawn = fit(drawn, may)
            drawn_fit = drawn
        # 対象の形で直すときは、対象でない物（後ろの柱、隣の服）を動かさずにつなぐ。描けた側を外の線へ寄せるだけで足りなければ、外の続きも動かす
        got = connect(before, drawn, where, recolor, still=still or fit is not None, model=full if fit is not None else None)
        seams = [(got["seam"], full if fit is not None else drawn)]
        least, since = None, 0
        for step in range(ONWARD + 1):
            if best is None or (got["left"] or 0) < best["left"]:
                best = got
            since = 0 if least is None or (got["left"] or 0) < least else since + 1
            least = min(got["left"] or 0, got["left"] or 0 if least is None else least)
            if not got["left"]:
                return got
            if step == ONWARD or since >= worse:
                break
            spots = onward(got["image"], got["seam"], got["spots"], step)
            if still:
                spots = ImageChops.multiply(spots, flat)
            # 絵の全体へは広げない
            if not spots.getbbox() or ImageChops.subtract(ImageChops.lighter(got["seam"], spots), flat).histogram()[255] > most:
                break
            if say:
                say(f"外の線とつながらない所が {got['left']} か所あるので、線の続きをたどって描き足しています")
            drawn = raw(draw(got["image"], spots if still else ring(spots), 2 * turn + 1))
            two = connect(got["image"], drawn, spots, still=still)
            seams.append((two["seam"], drawn))
            seam = ImageChops.lighter(got["seam"], two["seam"])
            area = ImageChops.lighter(got["area"], two["area"])
            # 描き足した所の縁に触れていない前の切れは、まだ残っている
            left = _still_there(got["spots"], spots) + two["spots"]
            # 描き足しは、前につないだ縁の上の正しい線も描き替える。つなぐたびの測りは直前の絵と比べるので、前の回に入った折れを
            # 「前からある形」とみて見逃す。これまでの縁の全部を、できあがった絵で、直す前の絵と比べて測り直す
            for line, by in seams:
                left += [p for p in _torn(before, two["image"], line, by) if all(math.hypot(p[0] - q[0], p[1] - q[1]) > 8 for q in left)]
            got = {**two, "area": area, "seam": seam, "left": len(left), "spots": left, "moved": max(got["moved"], two["moved"]),
                   "outside": ImageChops.subtract(area, flat).histogram()[255]}
        if fit is not None and not still:      # 地を元のままにするとどうしてもつながらない。描けた地も使って、外の続きと寄せ合う
            # 描けた地を使うのは、切れの残った所のまわりだけから始める（後ろの物を、要らない所まで動かさない）
            for wide in (SPOT, 2 * SPOT, None):
                near = may if wide is None else ImageChops.multiply(_around(best["spots"], wide, before.size), may)
                got = connect(before, Image.composite(full, drawn_fit, near), ImageChops.lighter(where, near), recolor, model=full)
                if (got["left"] or 0) < best["left"]:
                    best = got
                if not got["left"]:
                    return got
    return best


def _around(spots, wide, size):
    """切れの所を中心にした、半径 wide の丸"""
    from PIL import Image, ImageDraw
    out = Image.new("L", size, 0)
    for x, y in spots:
        ImageDraw.Draw(out).ellipse([x - wide, y - wide, x + wide, y + wide], fill=255)
    return out


def _still_there(spots, mended):
    """描き足した囲みに入らなかった切れ"""
    w, h = mended.size
    return [p for p in spots if not mended.getpixel((min(max(int(p[0]), 0), w - 1), min(max(int(p[1]), 0), h - 1)))]


def _torn(before, image, seam, drawn):
    """できあがった絵だけを見て、直した所の縁 seam の全部に残った切れと段 [(x, y)]。直す前の絵と模型の絵 drawn に同じ形であった物は除く"""
    from atelier.ai import mend_joins
    r = mend_joins.measure(before, image, seam, drawn=drawn if drawn.size == before.size else None)
    return [((x0 + x1) // 2, (y0 + y1) // 2) for x0, y0, x1, y1 in r["cuts"] + r["steps"]]


def onward(image, seam, spots, step: int = 0):
    """残った切れ spots のそれぞれから、外の線の続きを先へたどった、描き足す囲み（L）。回を重ねるほど先まで、幅も広くたどる"""
    import numpy as np
    from PIL import Image, ImageDraw
    from atelier.ai import mend_joins
    out = Image.new("L", image.size, 0)
    if not spots:
        return out
    pen, far, wide = ImageDraw.Draw(out), 36 + 18 * step, SPOT - 6 + 4 * step
    inside = np.asarray(seam) > 127
    box = (int(max(0, min(p[0] for p in spots) - far - 30)), int(max(0, min(p[1] for p in spots) - far - 30)),
           int(min(image.size[0], max(p[0] for p in spots) + far + 30)), int(min(image.size[1], max(p[1] for p in spots) + far + 30)))
    look = mend_joins._Look(np.asarray(image.crop(box).convert("RGB"), np.float32))
    depth = _depth(inside[box[1]:box[3], box[0]:box[2]])
    h, w = depth.shape
    for x, y in spots:
        pen.ellipse([x - SPOT, y - SPOT, x + SPOT, y + SPOT], fill=255)
        x, y = x - box[0], y - box[1]
        # 切れのまわりで、縁のすぐ外にある一番強い線を外へたどる
        x0, y0 = int(max(1, x - 14)), int(max(1, y - 14))
        near = np.s_[y0:int(min(h - 1, y + 15)), x0:int(min(w - 1, x + 15))]
        slope = np.where((depth[near] < -2) & (depth[near] > -9), look.slope[near], 0)
        if not slope.size or slope.max() < mend_joins.EDGE:
            continue
        j, i = np.unravel_index(int(slope.argmax()), slope.shape)
        u, v = i + x0, j + y0
        dx, dy = look.way[v, u]
        ahead = [depth[min(max(int(v + dy * k), 0), h - 1), min(max(int(u + dx * k), 0), w - 1)] for k in (6, -6)]
        if ahead[0] > ahead[1]:
            dx, dy = -dx, -dy
        path, _end = look.follow(float(u), float(v), float(dx), float(dy), far)
        for a, b in path[::4] + path[-1:]:
            a, b = a + box[0], b + box[1]
            pen.ellipse([a - wide, b - wide, a + wide, b + wide], fill=255)
    # たどった帯と直した所のあいだの細いすき間も描く。残すと、直す前の線の切れ端が両側から挟まれて、縁が増えるだけになる
    new = np.asarray(out) > 127
    ys, xs = np.nonzero(new)
    y0, x0, y1, x1 = max(0, ys.min() - SLIT), max(0, xs.min() - SLIT), ys.max() + SLIT + 1, xs.max() + SLIT + 1
    part, done = new[y0:y1, x0:x1], inside[y0:y1, x0:x1]
    from scipy import ndimage
    near = np.pad(ndimage.distance_transform_edt(~(part | done)) <= SLIT, 1)
    closed = ndimage.distance_transform_edt(near)[1:-1, 1:-1] > SLIT
    new[y0:y1, x0:x1] |= closed & ~done
    return Image.fromarray((new * 255).astype(np.uint8), "L")


def cut(before, drawn, mask, width: int = RING):
    """直した絵と元の絵の切り替えを、2 枚が同じに見える所（何も無い地、同じ所を通る線）を通るように引き直した囲み（真偽の配列）。
    囲みの縁でそのまま切り替えると、2 枚で数画素ずれた線がどれも縁で切れた。囲みの中は必ず直した絵を採り、外は width 画素より先へ広げない。
    2 枚の差を流れの幅にした最小の切り口（maximum_flow）で選ぶ"""
    import numpy as np
    from scipy import ndimage
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import breadth_first_order, maximum_flow
    m = np.asarray(mask.convert("L")) > 127 if not isinstance(mask, np.ndarray) else mask
    if not m.any() or m.all():
        return m
    ys, xs = np.nonzero(m)
    y0, x0 = max(0, int(ys.min()) - width - 1), max(0, int(xs.min()) - width - 1)
    y1, x1 = min(m.shape[0], int(ys.max()) + width + 2), min(m.shape[1], int(xs.max()) + width + 2)
    a, b = (np.asarray(im.crop((x0, y0, x1, y1)).convert("RGB"), np.float32) for im in (before, drawn))
    part = m[y0:y1, x0:x1]
    far = ndimage.distance_transform_edt(~part)
    free = (far > 0) & (far <= width)
    if not free.any():
        return m
    # 差は、まわり 1 画素の一番大きい物で見る（切り口は画素の間を通る）。長い切り口より、差の無い切り口を選ぶ
    price = (ndimage.maximum_filter(np.abs(a - b).max(axis=2), 3) * 4 + 2).astype(np.int32)
    ids = np.zeros(part.shape, np.int32)   # 0 は囲みの中、1 は外
    ids[far > width] = 1
    ids[free] = np.arange(2, 2 + int(free.sum()))
    u, v, w = [], [], []
    for p, q in ((np.s_[:, :-1], np.s_[:, 1:]), (np.s_[:-1], np.s_[1:])):
        i, j, c = ids[p].ravel(), ids[q].ravel(), (price[p] + price[q]).ravel()
        keep = i != j
        u += [i[keep], j[keep]]
        v += [j[keep], i[keep]]
        w += [c[keep], c[keep]]
    n = int(free.sum()) + 2
    graph = csr_matrix((np.concatenate(w), (np.concatenate(u), np.concatenate(v))), shape=(n, n), dtype=np.int32)
    if not (ids == 1).any():
        return m
    left = graph - maximum_flow(graph, 0, 1).flow
    left.data = np.maximum(left.data, 0)
    left.eliminate_zeros()
    side = np.zeros(n, bool)
    side[breadth_first_order(left, 0, directed=True, return_predecessors=False)] = True
    out = m.copy()
    out[y0:y1, x0:x1] |= side[ids] & (ids != 1)
    return ndimage.binary_fill_holes(out)


def _depth(m):
    import numpy as np
    from scipy import ndimage
    return np.where(m, ndimage.distance_transform_edt(m) - 0.5, 0.5 - ndimage.distance_transform_edt(~m)).astype(np.float32)


def _crossings(look, depth, inside: bool):
    """縁をまたぐ線と境目 [(縁の上の x, y, 内向きの向き x, y, 右から左への色の差)]"""
    import numpy as np
    from scipy import ndimage
    soft = ndimage.gaussian_filter(depth, 2.0)
    gy, gx = np.gradient(soft)
    size = np.hypot(gx, gy) + 1e-6
    ring = (depth > AT - 1) & (depth <= AT) if inside else (depth >= -AT) & (depth < 1 - AT)
    h, w = depth.shape
    ring[:3], ring[-3:], ring[:, :3], ring[:, -3:] = False, False, False, False
    ys, xs = np.nonzero(ring & (look.slope > 2.0))
    if not len(ys):
        return []
    way = look.way[ys, xs]
    across = (way[:, 0] * gx[ys, xs] + way[:, 1] * gy[ys, xs]) / size[ys, xs]
    way = way * np.where(across < 0, -1, 1)[:, None]
    across = np.abs(across)

    def read(k):
        at = [ys + way[:, 0] * k, xs - way[:, 1] * k]
        return np.stack([ndimage.map_coordinates(look.soft[..., c], at, order=1, mode="nearest") for c in range(3)], axis=1)
    step = read(1.5) - read(-1.5)
    size = np.linalg.norm(step, axis=1)
    out = []
    for k in np.argsort(-size):
        if size[k] < LEAST:
            break
        if across[k] < 0.35:
            continue
        x, y = float(xs[k]), float(ys[k])
        # 1 本の線には、向きの逆な 2 つの縁がある。同じ向きの近い物だけを 1 つにまとめる
        if any(math.hypot(x - o[5], y - o[6]) < 5 and float(step[k] @ o[4]) > 0 for o in out):
            continue
        # 画素より細かい位置にする。1 画素の丸めが、つないだ線に段を残した
        u, v = float(way[k, 0]), float(way[k, 1])
        near = [float(np.linalg.norm(_read(look.soft, x - v * (j + 1.5), y + u * (j + 1.5)) - _read(look.soft, x - v * (j - 1.5), y + u * (j - 1.5))))
                for j in (-1, 0, 1)]
        bow = near[0] - 2 * near[1] + near[2]
        j = max(-1.0, min(1.0, 0.5 * (near[0] - near[2]) / bow)) if bow < -1e-3 else 0.0
        x, y = x - v * j, y + u * j
        t = -depth[ys[k], xs[k]] / across[k]
        out.append((x + way[k, 0] * t, y + way[k, 1] * t, float(way[k, 0]), float(way[k, 1]), step[k], x, y))
    return out


def _read(a, x, y):
    """小数の位置の色"""
    h, w = a.shape[:2]
    x, y = min(max(x, 0.0), w - 1.001), min(max(y, 0.0), h - 1.001)
    i, j = int(x), int(y)
    u, v = x - i, y - j
    return (a[j, i] * (1 - u) + a[j, i + 1] * u) * (1 - v) + (a[j + 1, i] * (1 - u) + a[j + 1, i + 1] * u) * v


def _path(look, x, y, dx, dy, depth=None, most=FAR):
    """線を (x, y) からたどった点の列。depth を渡すと、直した所の外へ出た所で止める"""
    h, w = look.slope.shape
    x, y = x + dx * AT, y + dy * AT
    if not (1 <= x < w - 1 and 1 <= y < h - 1):
        return [(x, y)]
    pts, _end = look.follow(x, y, dx, dy, most)
    if depth is not None:
        for k, (u, v) in enumerate(pts):
            if k > 2 * AT and depth[min(max(int(round(v)), 0), h - 1), min(max(int(round(u)), 0), w - 1)] < 0:
                return pts[:k + 1]
    return pts


def _bend(path) -> float:
    (ax, ay), (bx, by) = path[0], path[-1]
    n = math.hypot(bx - ax, by - ay)
    if n < 1:
        return 0.0
    return max(abs((x - ax) * (by - ay) - (y - ay) * (bx - ax)) / n for x, y in path)


def _shift(shape, moves):
    """動かす量の場 (dx, dy)。moves は [(通る点, 動かす量 x, y, 弱める長さか None)]"""
    import numpy as np
    from scipy import ndimage
    top = np.zeros((*shape, 2), np.float32)
    total = np.zeros(shape, np.float32)
    for path, dx, dy, fade in moves:
        size = math.hypot(dx, dy)
        wide = CORE + max(10.0, 2.0 * size)

        def ease(k):
            if not fade:
                return np.ones_like(k, np.float32)
            v = np.clip(1 - k / fade, 0, 1)
            return v * v * (3 - 2 * v)
        # 量は、動いた先の線からの離れで決める（元の線からの離れで決めると、動いた先では足りなくなり、線が細くなって届かなかった）
        pts = np.asarray(path, np.float32) + ease(np.arange(len(path), dtype=np.float32))[:, None] * np.array([dx, dy], np.float32)
        x0, y0 = (int(max(0, pts[:, k].min() - wide - 1)) for k in (0, 1))
        x1, y1 = int(min(shape[1], pts[:, 0].max() + wide + 2)), int(min(shape[0], pts[:, 1].max() + wide + 2))
        if x1 <= x0 or y1 <= y0:
            continue
        there, order = np.ones((y1 - y0, x1 - x0), bool), np.zeros((y1 - y0, x1 - x0), np.int32)
        for k, (x, y) in enumerate(pts):
            j, i = int(round(y)) - y0, int(round(x)) - x0
            if 0 <= j < there.shape[0] and 0 <= i < there.shape[1] and there[j, i]:
                there[j, i], order[j, i] = False, k
        if there.all():
            continue
        far, (jy, jx) = ndimage.distance_transform_edt(there, return_indices=True)
        w = (np.clip(1 - (far - CORE) / (wide - CORE), 0, 1) * ease(order[jy, jx].astype(np.float32))).astype(np.float32)
        top[y0:y1, x0:x1] += (w * w)[..., None] * np.array([dx, dy], np.float32)
        total[y0:y1, x0:x1] += w
    return top / np.maximum(total, 1e-6)[..., None]


def _even(out, before, solid, depth, recolor):
    """縁の内と外が同じ面の所で、中の色を外へ合わせる（直した所の中だけを変える）。模型の描き直しは絵の全体の色が少し動くので、
    奥まで同じ差を足す（縁の近くだけを合わせると、真ん中に色の染みが残った）。色を変える指示（recolor）のときは、縁の近くだけを続ける"""
    import numpy as np
    from scipy import ndimage
    if float((before.max(axis=2) - before.min(axis=2)).mean()) < 1.0 and float((np.abs(before - np.median(before)).max(axis=2) < 6).mean()) > 0.6:
        return out   # 紙と線だけの絵には、合わせる面の色が無い。合わせると、紙に灰色の染みが付いた
    soft = ndimage.gaussian_filter(depth, 2.0)
    gy, gx = np.gradient(soft)
    size = np.hypot(gx, gy) + 1e-6
    ys, xs = np.nonzero(solid & (depth <= 1.0))
    if not len(ys):
        return out
    nx, ny = gx[ys, xs] / size[ys, xs], gy[ys, xs] / size[ys, xs]
    t = np.arange(-6, 8)
    at = [ys[:, None] + ny[:, None] * t, xs[:, None] + nx[:, None] * t]

    def read(img):
        return np.stack([ndimage.map_coordinates(ndimage.gaussian_filter(img[..., c], 0.8), at, order=1, mode="nearest") for c in range(3)], axis=2)

    def gap(v):
        return v[:, t <= -2].mean(axis=1) - v[:, t >= 3].mean(axis=1)

    def calm(v, keep):
        return np.abs(np.diff(v[:, keep], axis=1)).max(axis=(1, 2)) < 5
    now, was = read(out), read(before)
    off, old = gap(now), gap(was)
    plain = calm(was, slice(None)) & (np.abs(old).max(axis=1) < SURFACE / 2)
    off = np.where(plain[:, None], off - old, off)   # 元の絵のなだらかな移り変わりは、段ではない
    good = calm(now, t <= -1) & calm(now, t >= 2) & (np.abs(off).max(axis=1) < SURFACE)
    if good.sum() < 4:
        return out
    seen, value = np.zeros(solid.shape, np.float32), np.zeros((*solid.shape, 3), np.float32)
    seen[ys[good], xs[good]] = 1
    value[ys[good], xs[good]] = off[good]
    deep = float(depth.max())
    reach = max(12.0, deep / 2)
    fade = np.clip(1 - depth / reach, 0, 1) * solid if recolor else solid.astype(np.float32)
    fade = fade * fade * (3 - 2 * fade)
    # 近くの縁ほど強く見る。縁のすぐ内ではその所の差、奥ではまわりの縁の差の平均になる
    add, weight = np.zeros_like(value), np.zeros_like(seen)
    for s, k in ((3.0, 1.0), (9.0, 0.05), (reach, 0.002)):
        weight += k * ndimage.gaussian_filter(seen, s)
        for c in range(3):
            add[..., c] += k * ndimage.gaussian_filter(value[..., c], s)
    add = np.where(weight[..., None] > 1e-7, add / np.maximum(weight, 1e-7)[..., None], 0)
    # 差を測れた縁から離れた縁（物の境目のある所）には掛けない
    near = ndimage.distance_transform_edt(seen == 0) if (seen == 0).any() else np.zeros_like(seen)
    fade = fade * np.clip(1 - (near - depth.clip(0)) / 12, 0, 1)
    return out + add * fade[..., None]


def _rim(solid, level):
    """囲みの縁（level だけ外へ出した所）に沿った点の列 [(y, x, 内向きの向き y, x, 輪か)] と、その縁の中"""
    import numpy as np
    from scipy import ndimage
    from skimage.measure import find_contours
    depth = _depth(solid)
    smooth = ndimage.gaussian_filter(depth, 3.0)
    gy, gx = np.gradient(ndimage.gaussian_filter(depth, 2.0))
    out = []
    for line in find_contours(smooth, level):
        far = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
        if far[-1] < 40:
            continue
        s = np.arange(0, far[-1])
        y, x = np.interp(s, far, line[:, 0]), np.interp(s, far, line[:, 1])
        ring = bool(np.allclose(line[0], line[-1]))
        ny, nx = (ndimage.gaussian_filter1d(ndimage.map_coordinates(g, [y, x], order=1), 3, mode="wrap" if ring else "nearest") for g in (gy, gx))
        size = np.hypot(ny, nx) + 1e-6
        out.append((y, x, ny / size, nx / size, ring))
    return out, (smooth > level) | solid


def _slide(a, d, rim, at):
    """縁の上で、元の絵 a の物が、直した絵 d のどこへ動いたか（縁に沿った画素。点ごと）と、重ねても残る色の差。
    1 本ずつ近い線と組にすると、平行な線の隣と取り違え、線が波打った。縁の全部を、順番を保ったまま一度に重ねる（動的計画法）"""
    import numpy as np
    from scipy import ndimage
    y, x, ny, nx, ring = rim
    t, n = np.array(at, np.float32)[:, None], len(y)
    was, now = (np.stack([ndimage.map_coordinates(v[..., c], [y + ny * t, x + nx * t], order=1, mode="nearest") for c in range(3)], axis=2) for v in (a, d))
    ks, k0 = np.arange(-REACH, REACH + 1), np.arange(n)
    cost = np.zeros((n, len(ks)), np.float32)
    for j, k in enumerate(ks):
        cost[:, j] = np.minimum(np.abs(was - now[:, (k0 + k) % n if ring else np.clip(k0 + k, 0, n - 1)]).max(axis=2), 100).mean(axis=0)
    cost = np.maximum(cost - 3, 0) + LEAN * np.abs(ks)   # 線の無い地では、隣の線の動きに付いて行く
    laps = 2 if ring else 1   # 輪は 2 周して、始まりと終わりの効かない真ん中を採る
    back, best = np.zeros((n * laps, len(ks)), np.int8), cost[0].copy()
    for s in range(1, n * laps):
        step = np.stack([best, np.append(best[1:], 1e9) + TURN, np.append(1e9, best[:-1]) + TURN])
        back[s] = step.argmin(axis=0)
        best = cost[s % n] + np.take_along_axis(step, back[s][None].astype(np.int64), 0)[0]
    j, path = int(best.argmin()), np.zeros(n * laps, np.float32)
    for s in range(n * laps - 1, -1, -1):
        path[s] = ks[j]
        j += (0, 1, -1)[int(back[s, j])]
    if ring:
        path = np.concatenate([path[n:n + n // 2], path[n // 2:n]])
    path = ndimage.gaussian_filter1d(path, 2.0, mode="wrap" if ring else "nearest")
    edge = np.abs(was - np.roll(was, 1, axis=1)).max(axis=2).max(axis=0)
    path = _calm(path, ndimage.maximum_filter1d(edge, 5, mode="wrap" if ring else "nearest"), ring)
    i = (k0 + np.rint(path).astype(int)) % n if ring else np.clip(k0 + np.rint(path).astype(int), 0, n - 1)
    return path, np.minimum(np.abs(was - now[:, i]).max(axis=2), 100).mean(axis=0)


def _spread(shape, where, points, moves):
    """縁の点ごとの読み取り先のずれを、離れるほど弱めて広げた場 (x, y)。広げる幅は where の中に収める。
    一番近い縁の点の量をそのまま使うと、隣り合う点の受け持ちの境で量が飛び、つないだ線の縁がざらつき、折れて波打った。
    どの場所でも縁の全部の点を、近いほど強く混ぜる（離れの 3 乗に反比例）ので、量はなめらかに変わる"""
    import numpy as np
    from scipy import ndimage
    field = np.zeros((*shape, 2), np.float32)
    if not points:
        return field
    wide = np.concatenate([ndimage.gaussian_filter1d(ndimage.maximum_filter1d(np.hypot(*v.T), 31, mode="wrap"), 6, mode="wrap") for v in moves])
    points, moves = np.concatenate(points), np.concatenate(moves).astype(np.float32)
    if wide.max() < 0.3:
        return field
    # 4 画素おきに計算して、あいだはなめらかに埋める
    gy, gx = (np.arange(0, n + 4, 4, np.float32) for n in shape)
    spots = np.stack(np.meshgrid(gy, gx, indexing="ij"), axis=2).reshape(-1, 2)
    values = np.concatenate([moves, np.maximum(24, FADE * wide)[:, None], np.zeros((len(moves), 1), np.float32)], axis=1).astype(np.float32)
    coarse = np.zeros((len(spots), 4), np.float32)
    for k in range(0, len(spots), 4096):
        d2 = ((spots[k:k + 4096, None] - points[None].astype(np.float32)) ** 2).sum(axis=2)
        w = (d2 + 4) ** -1.5
        coarse[k:k + 4096] = w @ values / w.sum(axis=1, keepdims=True)
        coarse[k:k + 4096, 3] = np.sqrt(d2.min(axis=1))
    coarse = coarse.reshape(len(gy), len(gx), 4)
    at = np.mgrid[:shape[0], :shape[1]].astype(np.float32) / 4
    dx, dy, reach = (ndimage.map_coordinates(coarse[..., c], at, order=1, mode="nearest") for c in range(3))
    free = np.ones(shape, bool)
    free[tuple(np.clip(np.rint(points[:, k]).astype(int), 0, shape[k] - 1) for k in (0, 1))] = False
    far = ndimage.distance_transform_edt(free).astype(np.float32)
    if where.any():   # 狭い囲みの中では、真ん中までで弱めきる
        reach = np.minimum(reach, max(8.0, float(far[where].max())))
    k = np.clip(1 - far / reach, 0, 1)
    fade = k * k * (3 - 2 * k)
    for c, v in enumerate((dx, dy)):
        field[..., c] = ndimage.gaussian_filter(v * fade, 1.0)
    return field


def _calm(path, weight, ring):
    """縁に沿った動きを、線のある所の値を通る一番曲がりの少ない並びにする。線の無い地では値に根拠が無いので、両側の線から続ける。
    点ごとの読みの揺れをそのまま使うと、縁のすぐ外を縁に沿って走る線が波打った"""
    import numpy as np
    from scipy.sparse import diags, lil_matrix
    from scipy.sparse.linalg import spsolve
    n = len(path)
    if n < 12 or weight.max() <= 0:
        return path
    bow = diags([1.0, -2.0, 1.0], [-1, 0, 1], shape=(n, n)).tolil() if not ring else lil_matrix((n, n))
    if ring:
        for i in range(n):
            bow[i, (i - 1) % n], bow[i, i], bow[i, (i + 1) % n] = 1.0, -2.0, 1.0
    else:
        bow[0, :], bow[n - 1, :] = 0, 0
    bow = bow.tocsr()
    w = np.minimum(weight / 12.0, 1.0) ** 2 + 1e-4
    return spsolve((diags(w) + CALM * bow.T @ bow).tocsc(), w * path).astype(np.float32)


def _fields(shape, solid, rims, slides, shares):
    """(外の読み取り先のずれ, 中の読み取り先のずれ)。どちらも縁の反対側へ同じだけ続けてあり、使う側で囲みの外と中に分ける。shares は、点ごとの、食い違いのうち外を動かす割合"""
    import numpy as np
    points, outer, inner = [], [], []
    for (y, x, _ny, _nx, ring), path, share in zip(rims, slides, shares):
        n = len(y)
        s = np.arange(n, dtype=np.float32)
        to, here = np.maximum.accumulate(s + share * path), s + path
        if ring:
            three = np.concatenate([to - n, to, to + n])
            out_at, in_at = (np.interp(s, three, np.concatenate([v - n, v, v + n])) for v in (s, here))
            lap, wrap = np.concatenate([s - n, s, s + n]), 3
        else:
            out_at, in_at, lap, wrap = np.interp(s, to, s), np.interp(s, to, here), s, 1
        points.append(np.stack([y, x], axis=1))
        for box, at in ((outer, out_at), (inner, in_at)):
            box.append(np.stack([np.interp(at, lap, np.tile(v, wrap)) - v for v in (x, y)], axis=1))
    return _spread(shape, ~solid, points, outer), _spread(shape, solid, points, inner)


def _shares(look, depth, rims):
    """縁の点ごとの、外を動かす割合。元の絵で、外から来た線が囲みの中も途切れずに続いていたなら、外は合っているので 0（中を外へ合わせる）。
    囲みの中で消えていたなら、外の続きのほうがずれているので 1（外を中へ合わせる）"""
    import numpy as np
    from scipy import ndimage
    broken = []
    through = max(70, int(2.5 * depth.max()))   # 囲みの真ん中で終わる線も、終わりまで追う
    for c in _crossings(look, depth, False):
        path, end = _through(look, c, through)
        broken.append((c[0], c[1], float(end and look.sides(c[0], c[1], c[2], c[3]) > 0 and not _apart(look, path))))
    out = []
    for y, x, _ny, _nx, ring in rims:
        share = np.zeros(len(y), np.float32)
        if broken:
            far = np.stack([np.hypot(x - u, y - v) for u, v, _w in broken])
            share = np.array([w for _u, _v, w in broken], np.float32)[far.argmin(axis=0)] * (far.min(axis=0) < 40)
        out.append(ndimage.gaussian_filter1d(share, 4, mode="wrap" if ring else "nearest"))
    return out


def _through(look, c, most):
    """囲みの中へ入った境目を追い、(通った点の列, 途中で終わったか) を返す。別の線と交わる所は越え、線の先を回って戻ってきた所は終わりとみる"""
    x, y, dx, dy = c[:4]
    start, path = look.blend(x, y), []
    while len(path) < most:
        got, end = look.follow(x, y, dx, dy, most - len(path))
        turned = next((i for i in range(8, len(got)) if (got[i][0] - got[i - 6][0]) * dx + (got[i][1] - got[i - 6][1]) * dy < 0), None)
        path += got[:turned]
        if turned is not None:
            return path, True
        if not end:
            return path, False
        if len(got) > 12:
            dx, dy = got[-1][0] - got[-12][0], got[-1][1] - got[-12][1]
            n = math.hypot(dx, dy) or 1.0
            dx, dy = dx / n, dy / n
        x, y = got[-1]
        ahead = [(x + dx * s - dy * k, y + dy * s + dx * k) for s in range(5, 14) for k in (0, -1, 1, -2, 2)]
        spot = next((q for q in ahead if look.blend(*q) > 0.7 * start and abs(look.at(look.way, *q)[0] * dx + look.at(look.way, *q)[1] * dy) > 0.9), None)
        if spot is None:
            return path, True
        x, y = spot
    return path, False


def _apart(look, path) -> bool:
    """短い線（斜線の 1 本、しわ）の終わりか。両側の色が同じで、外側も短い線は、途中で終わってよい"""
    x, y = path[0]
    if len(path) < 2:
        return True
    dx, dy = path[0][0] - path[1][0], path[0][1] - path[1][1]
    n = math.hypot(dx, dy) or 1.0
    back, _end = look.follow(x, y, dx / n, dy / n, 60)
    return len(back) < 45


def _drift(rims, slides, shares, rests, a):
    """直した絵の全部が同じだけ動いているときの、その量 (x, y)。線をまたぐ向きの動きだけで合わせる。揃っていなければ None"""
    import numpy as np
    from scipy import ndimage
    rows, want = [], []
    for (y, x, _ny, _nx, ring), path, share, rest in zip(rims, slides, shares, rests):
        n = len(y)
        s = np.arange(n) + np.rint(path).astype(int)
        to = s % n if ring else np.clip(s, 0, n - 1)
        gx, gy = (sum(ndimage.map_coordinates(ndimage.sobel(ndimage.gaussian_filter(a[..., c], 1.0), axis=k), [y, x], order=1) * w for c, w in zip(range(3), (0.3, 0.6, 0.1))) / 8
                  for k in (1, 0))
        size = np.hypot(gx, gy)
        on = (size > 4) & (rest < 40) & (share < 0.5)
        if on.any():
            u, v = gx[on] / size[on], gy[on] / size[on]
            rows.append(np.stack([u, v], axis=1))
            want.append((x[to][on] - x[on]) * u + (y[to][on] - y[on]) * v)
    if not rows or sum(len(w) for w in want) < 12:
        return None
    rows, want = np.concatenate(rows), np.concatenate(want)
    weight = np.ones(len(want))
    for _ in range(8):   # 外れた点の重さを下げながら合わせる
        o = np.linalg.solve((rows * weight[:, None]).T @ rows + np.eye(2) * 0.05 * len(want) / 50, (rows * weight[:, None]).T @ want)
        weight = 1 / np.maximum(np.abs(rows @ o - want), 0.7)
    before, after = np.abs(want), np.abs(rows @ o - want)
    if math.hypot(*o) < 0.7 or np.mean(after < 1.5) < 0.6 or np.mean(before < 1.5) > np.mean(after < 1.5):
        return None
    return float(o[0]), float(o[1])


def _straight(look, depth, rims, slides, box, size, room):
    """外でまっすぐ続く 1 本だけの線は、弱めずに終わりまで動かす（途中で曲げると、まっすぐな物が波打つ）。
    返すのは ([(通る点, 動かす量 x, y, None)], 切り出しの端まで続いたか)"""
    import numpy as np
    h, w = depth.shape
    crossings, out, cut = _crossings(look, depth, False), [], False
    for c in crossings:
        gap, dx, dy = 0.0, 0.0, 0.0
        for (y, x, _ny, _nx, ring), path in zip(rims, slides):
            far = np.hypot(x - c[0], y - c[1])
            k = int(far.argmin())
            if far[k] > 8:
                continue
            to = (k + int(round(path[k]))) % len(y) if ring else min(max(k + int(round(path[k])), 0), len(y) - 1)
            dx, dy = float(x[to] - x[k]), float(y[to] - y[k])
            along = dx * c[2] + dy * c[3]
            dx, dy = dx - along * c[2], dy - along * c[3]
            gap = math.hypot(dx, dy)
        if gap <= SAME:
            continue
        back = _path(look, c[0], c[1], -c[2], -c[3])
        if len(back) < 60 or _bend(back) > STRAIGHT:
            continue
        wide = CORE + max(10.0, 2.0 * gap) + 6
        if any(abs((o[0] - c[0]) * c[3] - (o[1] - c[1]) * c[2]) < wide and math.hypot(o[0] - c[0], o[1] - c[1]) < 2 * wide
               and math.hypot(o[0] - c[0], o[1] - c[1]) > 7 for o in crossings):
            continue   # まわりに別の線があれば、まとめてなだらかに続ける
        u, v = back[-1]
        cut |= (box[0] and u < 4) or (box[1] and v < 4) or (box[2] < size[0] and u > w - 5) or (box[3] < size[1] and v > h - 5)
        out.append((back, dx, dy, None))
    return out, bool(cut) and room < FAR


def _bends(image, solid, inner, outer, rigid=None) -> list:
    """つなぐために線を急に動かした所と、線を大きく曲げた所 [(x, y)]。まっすぐな柱や床の線は、なだらかでも大きく寄せると曲がって見えるので、
    動かす量が MOST を超えたら描き足しに回す。rigid は、線の終わりまで同じだけ動かした所（曲がらない）。中と外の動きは縁で食い違ってよいので、別々に見る。線の向きに進むあいだの、線をまたぐ向きの動きの変わり方で見る"""
    import numpy as np
    from scipy import ndimage
    g = ndimage.gaussian_filter(np.asarray(image.convert("L"), np.float32), 1.0)
    gy, gx = ndimage.sobel(g, axis=0) / 8, ndimage.sobel(g, axis=1) / 8
    size = np.hypot(gx, gy)
    nx, ny = gx / (size + 1e-6), gy / (size + 1e-6)
    slope = np.zeros_like(size)
    for field, side in ((inner, solid), (outer, ~solid)):
        for c, n in ((0, nx), (1, ny)):
            fy, fx = np.gradient(ndimage.gaussian_filter(field[..., c], 1.0))
            slope += side * n * (fx * -ny + fy * nx)
    far = np.where(solid, *(np.abs(f[..., 0] * nx + f[..., 1] * ny) for f in (inner, outer)))
    far = (far > MOST) & ndimage.binary_dilation(solid, iterations=3) & ~ndimage.binary_erosion(solid, iterations=3)
    if rigid is not None:
        far &= ~(rigid & ~solid)
    hit, count = ndimage.label(ndimage.binary_dilation(((np.abs(slope) > np.where(solid, BEND, BEND_OUT)) | far) & (size > 6)))
    return [(int(x), int(y)) for k, (y, x) in enumerate(ndimage.center_of_mass(hit > 0, hit, range(1, count + 1)), 1) if (hit == k).sum() >= 12]


def connect(before, drawn, mask, recolor: bool = False, room: int = AROUND, still: bool = False, whole: bool = False, model=None) -> dict:
    """直した絵 drawn（before と同じ大きさ。囲みの外側の RING 画素まで描いてあるとよい）を、囲みの外の続きとつないで返す。
    {"image": つないだ絵, "area": 変えた所の囲み（L）, "seam": 直した絵と元の絵を切り替えた面（L）, "outside": 囲みの外で変わった画素の数,
     "moved": 縁の上の食い違いの一番大きい物（画素）, "left": つないだあとに残った切れ・段・折れの数（測れない小さい絵では None）, "spots": その所 [(x, y)]}
    recolor は、色を変える指示のとき真にする。still は、囲みの外を 1 画素も変えないとき（背景だけの直しの、外の人物）。
    whole は、drawn が囲みの外も全部描いてある絵のとき（土台から引き直した線画）。切り替える所を、囲みから遠くまで探す。
    model は、drawn の地を直す前の絵に置き替えてあるときの、置き替える前の絵。切れの読みで、置き替えて出来た切れを見逃さない"""
    import numpy as np
    from PIL import Image
    from atelier.ai import mend_joins

    size = before.size
    before = before.convert("RGB")
    hard = np.asarray(mask.convert("L").resize(size)) > 127
    drawn = (drawn if drawn.size == size else drawn.resize(size, Image.LANCZOS)).convert("RGB")
    flat = Image.fromarray((hard * 255).astype(np.uint8), "L")
    same = {"area": flat, "seam": flat, "outside": 0, "moved": 0.0, "left": 0, "spots": []}
    if not hard.any():
        return {**same, "image": before.copy()}
    if hard.mean() > 0.98:   # 絵全体を直したときは、縁が無い
        return {**same, "image": Image.composite(drawn, before, flat)}
    if min(size) < mend_joins.SIDE_LEAST:   # 線 1 本が数画素の小さい絵では、線を追えない
        return {**same, "image": Image.composite(drawn, before, flat), "left": None}
    try:
        from scipy import ndimage
    except ImportError:   # 仕上げの部品を入れていない。測れないので、つながったとは言わない
        return {**same, "image": Image.composite(drawn, before, flat), "left": None}
    ys, xs = np.nonzero(hard)
    box = (max(0, int(xs.min()) - room), max(0, int(ys.min()) - room), min(size[0], int(xs.max()) + room + 1), min(size[1], int(ys.max()) + room + 1))
    cut_b, cut_d = before.crop(box), drawn.crop(box)
    b, d = (np.asarray(im, np.float32) for im in (cut_b, cut_d))
    m = hard[box[1]:box[3], box[0]:box[2]]

    def told(image, solid, other=cut_d, field=None):
        r = mend_joins.measure(cut_b, image, Image.fromarray((solid * 255).astype(np.uint8), "L"), drawn=other if model is None else model.crop(box))
        spots = [((x0 + x1) // 2, (y0 + y1) // 2) for x0, y0, x1, y1 in r["cuts"] + r["steps"]]
        spots += [] if field is None else _bends(image, solid, *field)
        return len(spots), r["rough"], spots

    def painted(solid, around):   # d は、下で動かした物に替わる
        out = _even(np.where(solid[..., None], d, around), b, solid, _depth(solid), recolor)
        out = np.where(solid[..., None], np.clip(np.round(out), 0, 255), np.round(around))
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")

    # 外を 1 つも動かさず、2 枚が同じに見える所で切り替えてつながるなら、それが一番元の絵を変えない
    ring = (_depth(m) > -RING) & ~m
    beyond = bool((np.abs(b - d).max(axis=2) > 2)[ring].mean() > 0.02) if ring.any() else False
    tries = []
    widths = () if still or not beyond else (RING, 60, 120) if whole else (RING,)
    for solid in itertools.chain((m,), (cut(cut_b, cut_d, m, w) for w in widths)):   # 広い所は、狭い所でつながらなかったときだけ探す
        image = painted(solid, b)
        tries.append((told(image, solid), image, solid, 0.0))
        if tries[-1][0][:2] == (0, 0.0):
            break
    if tries[-1][0][:2] != (0, 0.0):
        # 縁の全部で、外の線と中の線のずれを重ね合わせで読む。切り替える縁は、模型の描いた幅の中で一番よく重なる所
        found, at = None, (-4, 0, 4) if beyond else (1, 4, 8)
        for level in (0, -6, -12) if beyond and not still else (0,):
            rims, solid = _rim(m, level)
            got = [_slide(b, d, r, at) for r in rims]
            price = sum(float(rest.sum() + 0.5 * np.abs(path).sum()) for path, rest in got)
            if found is None or price < found[0]:
                found = (price, rims, solid, got)
        _price, rims, solid, got = found
        depth, look = _depth(solid), mend_joins._Look(b)
        slides, rests = [g[0] for g in got], [g[1] for g in got]
        moved = max((float(np.abs(p).max()) for p in slides), default=0.0)
        shares = [np.zeros(len(r[0]), np.float32) for r in rims] if still else _shares(look, depth, rims)
        gy, gx = np.mgrid[:m.shape[0], :m.shape[1]].astype(np.float32)

        def read(img, off):
            return np.stack([ndimage.map_coordinates(img[..., c], [gy + off[..., 1], gx + off[..., 0]], order=1, mode="nearest") for c in range(3)], axis=2)
        drift = _drift(rims, slides, shares, rests, b)
        given = np.zeros((*m.shape, 2), np.float32)
        if drift is not None:   # 描き直しの全部がずれているなら、形はそのままで、ずれの分だけ戻す
            given += np.array(drift, np.float32)
            slides = [_slide(b, read(d, given), r, at)[0] for r in rims]
        moves, short = _straight(look, depth, rims, [p * w for p, w in zip(slides, shares)], box, size, room)
        if short:
            return connect(before, drawn, mask, recolor, FAR, still, whole, model)
        outer, inner = _fields(m.shape, solid, rims, slides, shares)
        rigid = None
        if moves:
            whole, on = -_shift(m.shape, moves), np.zeros(m.shape, np.float32)
            for path, dx, dy, _none in moves:
                line = np.ones(m.shape, bool)
                for x, y in path:
                    i, j = int(round(y + dy)), int(round(x + dx))
                    if 0 <= i < line.shape[0] and 0 <= j < line.shape[1]:
                        line[i, j] = False
                if not line.all():
                    wide = CORE + max(10.0, 2.0 * math.hypot(dx, dy))
                    on = np.maximum(on, np.clip(2 - ndimage.distance_transform_edt(line) / wide, 0, 1).astype(np.float32))
            outer = outer * (1 - on[..., None]) + whole
            rigid = on > 0.9
        drawn_as = d
        for again in range(PASSES):
            near = (np.abs(outer).max(axis=2) > 0.05) & ~solid
            around = np.where(near[..., None], read(b, outer), b)
            d = read(drawn_as, given + inner) if drift is not None or np.abs(inner).max() > 0.05 else drawn_as
            image = painted(solid, around)
            tries.append((told(image, solid, Image.fromarray(np.clip(np.round(d), 0, 255).astype(np.uint8), "RGB"),
                               (inner, outer, rigid)), image, solid, moved))
            if tries[-1][0][:2] == (0, 0.0) or again == PASSES - 1:
                break
            # 残ったずれだけを読み、動かした量に重ねる（絵を 2 度読み直すと線がぼける）
            more = _fields(m.shape, solid, rims, [_slide(around, d, r, at)[0] for r in rims], shares)
            if max(np.abs(v).max() for v in more) < 0.3:
                break
            outer, inner = (v + np.stack([ndimage.map_coordinates(f[..., c], [gy + v[..., 1], gx + v[..., 0]], order=1, mode="nearest") for c in (0, 1)], axis=2)
                            for v, f in zip(more, (outer, inner)))
    (left, _rough, spots), image, solid, moved = min(tries, key=lambda t: t[0][0] * ROUGH + t[0][1])   # 同じなら、外を動かさないほう
    whole_b = np.asarray(before)
    result = whole_b.copy()
    result[box[1]:box[3], box[0]:box[2]] = np.asarray(image)
    changed = (result != whole_b).any(axis=2)
    seam = np.zeros(hard.shape, bool)
    seam[box[1]:box[3], box[0]:box[2]] = solid
    return {"image": Image.fromarray(result, "RGB"), "area": Image.fromarray(((changed | hard) * 255).astype(np.uint8), "L"),
            "seam": Image.fromarray((seam * 255).astype(np.uint8), "L"), "outside": int((changed & ~hard).sum()), "moved": round(moved, 1), "left": left,
            "spots": [(x + box[0], y + box[1]) for x, y in spots]}
