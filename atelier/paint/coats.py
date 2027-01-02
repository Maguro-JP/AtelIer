"""工程の絵 1 枚を、人の塗り方のストロークの並びにする計算。画面も絵の模型も使わない。

前は、塗る画素を先に決めて、丸を押しながら 1 画素ずつ埋めていた。塗りの本数の半分が点になり、影の形は通り道でなく画素ごとの濃さが
作っていた。ここでは通り道を先に決める。1 本のストロークは、1 色と、通り道と、筆圧（太さと濃さ）だけで決まる。

- 面を塗る（_flat）: 面ごとに 1 色を、形の流れに沿った長いストロークを隣の列と少し重ねて並べ、塗り切る。面の縁で切る（隣へはみ出さない）
- 重ねる（_glide）: 薄い絵の具の、縁のぼけた長いストロークを重ねて、なだらかな変化と細い形を作る。通り道は、足りない色のまとまりの
  真ん中を形の向きにたどり、太さはその場のまとまりの幅に合わせる（筆圧）。太い筆から細い筆へ、狭い形ほど細い筆で描く
- 細部・仕上げ・直しは、線のように今の絵と大きく違う形を先に 1 色で引き（plan・_split）、残りの小さな違いに薄い絵の具を重ねる

太さと濃さの変わり方は、今ある筆圧の計算（stroke_pressure と brush.pressure_width）を通す。1 本の中の濃さは、筆圧・筆の縁のぼけ・
面の縁で切ることだけで決まり、筆より細かい模様を画素ごとの濃さで出すことはしない。
どれも置くだけで、消す・戻す・薄くする操作は無い。値はどれも私の推測で、人物・動物・室内の絵で見て決めた。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

W8 = np.array([0.299, 0.587, 0.114], np.float32)
APART = 8.0        # 隣の面と 1 色にまとめない、色の差（0〜255）。これより小さい違いは、上に重ねる薄いストロークが受け持つ
SMALL = 1 / 750    # 1 つの面とみる広さ（絵の広さの割合）。これより狭い面ほど、差が大きくても隣とまとめる
LEAN = 0.3         # 面を塗る筆の半径の上限（その面の差し渡しに対する割合）
LONG = 2.3         # 1 本の長さの下限（半径の倍数）。これより短いと、触れるだけの点になる
THINNEST = 0.7     # 面を塗る一番細い筆の半径（画素）
SHORT = 5.0        # 重ねるストロークの長さの下限（画素）。3 では、4 画素に届かない点が下塗りの 2 割を占めた
SPARK_LONG = 3.1   # 続かない小さな形（瞳の光など）を引く短い線の長さ（画素）。まわりの色まで伸ばさない
SPARK = 10.0       # 続かない小さな形でも描く、足りない色の大きさ（3 色を合わせた大きさ）
EVEN_RANGE, SPARK_EVEN = 6.0, 3.0   # 平らな所（5×5 の中の色の幅がこれ以下）では、小さなずれも目に付くので、この大きさから描く
MASS = 1.0         # 影・明暗のまとまりとみる、ならした明るさの差（0〜255）
THIN = 1.0         # 面として塗らない細さ（この半径の丸が入らない面。画素）
PAPER_SAME = 2     # 紙のまま残す、下の見え方と行き先の差の上限（0〜255）
PAPER_LEAST = 0.0005   # 紙のまま残す所の広さの下限（絵の広さの割合。これより狭い所は、まわりと一緒に塗る）
DRAW_FROM, DRAW_LEAST = 14, 8   # 細部・仕上げ・直しで、先に 1 色で引く形とみる色の差（0〜255）と、広さの下限（画素）
LAST_SEEN = 8     # 仕上げの終わりに引き直す、行き先との差（0〜255。refine_ops.FINISH_TOL と同じ、目で見分けにくい差）
LAST_TONE = 24    # その残りを 1 色で引く、色の幅（0〜255）
RIM = 1            # まだ塗っていない隣の面へはみ出す幅（画素）。隣の面が上から塗る。面の間に紙の筋を残さない


@dataclass
class Patch:
    """同じ 1 色で塗る、1 本か、並べた何本かのストローク。power は画素ごとの濃さ（0 は置かない）。
    lines は 1 本ごとの (点の並び (n, 3) の x・y・半径, 画素の番号, 画素ごとの、筆が着く区切り)。座標は絵の全体"""
    color: tuple           # (R, G, B)
    top: int               # 切り出しの上
    left: int              # 切り出しの左
    power: np.ndarray      # uint8 (h, w)
    lines: list = field(default_factory=list)


def lay(layer, at, color, power):
    """レイヤー（RGBA の uint8、(h*w, 4)）の画素 at に、color を濃さ power（0〜255）で重ねる。人の筆と同じ、普通の重ね方"""
    a = power.astype(np.float32) / 255.0
    old = layer[at].astype(np.float32)
    keep = old[:, 3] / 255.0 * (1.0 - a)
    whole = a + keep
    rgb = (np.asarray(color[:3], np.float32) * a[:, None] + old[:, :3] * keep[:, None]) / np.maximum(whole, 1e-6)[:, None]
    layer[at] = np.concatenate([np.clip(np.round(rgb), 0, 255), np.round(whole * 255.0)[:, None]], axis=1).astype(np.uint8)


def seen(below, layer):
    """below（RGB）に layer（RGBA）を重ねた見え方（float32）"""
    a = layer[..., 3:].astype(np.float32) / 255.0
    return below.astype(np.float32) * (1 - a) + layer[..., :3].astype(np.float32) * a


# ---- 塗る順 ----
BROAD = 1 / 15     # 一番太い筆の半径（絵の短い辺の割合。Plus の筆と同じ）
NEXT_BRUSH = 0.65  # 次に細い筆の、太さの割合
FINE = 1.0         # 一番細い筆の半径（画素。縁のぼけを除いた太さは半分ほど）
FREE = 2.6         # これより細い筆は、面をまたぐ細い形（線・縁）もたどる。太い筆は 1 つの面の中だけを塗る
LEAST = {"cover": 2.6, "light": 3.0, "film": 3.0, "glaze": 4.5}   # 足りない色とみる差（3 色を合わせた大きさ。0〜255）
SEEN = {"cover": 10.0, "light": 1.5, "film": 2.5, "glaze": 2.5}   # 細い筆で直す、1 色の値の違い（0〜255）。見分けられない差まで追うと、本数の半分が一番細い筆になる
CORE = 0.9         # 先に 1 色で引く形の、筆の色を決める画素の選び方（違いの大きい順の上から 1 割の値を基準にする）
GRAIN = 0.6        # 影・明暗で、3×3 にならした違いを SEEN と比べるときに掛ける割合（ならして 2.5 未満の違いは粒とみる）
AGAIN = 4          # 太い筆で、面の中のなだらかな変化を重ねる回数
TIMES = {"cover": 1, "light": 2, "film": 2, "glaze": 2}   # 細い筆で、同じ太さのまま残りを塗る回数（下塗りは広い面が受け持ち。
                   # 5 回重ねると道のりの 7 割を細い筆が使った。残りの細い形は細部が引く）
BLUR = 0.3         # 足りない色をみるときの、ならす広さ（筆の半径に対する割合）
BLUR_FINE = 0.15   # 同じく、細い筆のとき
PAST = 6.0         # 1 本で、行き先から遠ざけてよい幅（0〜255）。まとまりの外の画素に、染みと白い点を残さない
KEEP = 0.35        # 足りない色が、たどってきた所のこの割合まで薄れたら、ストロークを終える
TILE = 192         # 細い筆で、続けて塗る範囲（画素）


class _Paper:
    """塗っている途中の見え方。筆を 1 本置くたびに、置いた所だけを直す"""

    def __init__(self, below, layer, goal):
        self.below, self.layer = np.asarray(below, np.float32), layer
        self.flat = layer.reshape(-1, 4)
        self.goal = np.asarray(goal, np.float32)
        self.free = None   # 筆を置いてよい画素（None なら全部）
        self.now = seen(self.below, layer)
        self.w = layer.shape[1]

    def keep_what_fits(self):
        """もう行き先と同じ所（3×3 より広い所）には、縁のぼけも乗せない。直しの囲みの外を 1 画素も変えず、影の無い所を汚さない"""
        from scipy import ndimage
        same = np.abs(self.goal - self.now).max(2) < 0.5
        self.free = ~ndimage.binary_opening(np.pad(same, 1, constant_values=True), np.ones((3, 3)))[1:-1, 1:-1]

    def put(self, patch):
        y, x = np.nonzero(patch.power)
        where = (y + patch.top) * self.w + x + patch.left
        lay(self.flat, where, patch.color, patch.power[y, x])
        px = self.flat[where].astype(np.float32)
        a = px[:, 3:] / 255.0
        self.now.reshape(-1, 3)[where] = self.below.reshape(-1, 3)[where] * (1 - a) + px[:, :3] * a


def ladder(broad):
    """太い筆から細い筆への、半径の並び"""
    out, r = [], float(broad)
    while r > FINE * 1.25:
        out.append(r)
        r *= NEXT_BRUSH
    return out + [FINE]


def plan(way: str, below, layer, goal, stop=lambda: None):
    """below（下の見え方。uint8 の RGB）の上の layer（RGBA）を、重ねた見え方が goal になるまで塗る Patch を、塗る順に 1 つずつ出す。
    layer は、出した所まで塗った画素に書き換える"""
    paper = _Paper(below, layer, goal)
    if way != "cover":
        paper.keep_what_fits()
    h, w = layer.shape[:2]
    brushes = ladder(max(2.0, round(min(h, w) * BROAD)))
    least = LEAST[way]
    pos = [None]
    if way == "cover" or way == "light":
        need = _uncovered(paper) if way == "cover" else None
        faces = _faces(paper.goal) if way == "cover" else _masses(paper)
        for i, box in _turns(faces):
            stop()
            yield from _face(paper, faces, i, box, way, need, brushes, least, pos, stop)
        brushes = [r for r in brushes if r <= FREE]
    else:
        # 線と濃い細い形は、先に 1 色の絵の具で形の向きに 1 本ずつ引く。薄い絵の具だけで濃い線を作ると、同じ所を何度もなぞる
        need = np.abs(paper.goal - paper.now).max(2) > DRAW_FROM
        faces = np.where(need, _faces(paper.goal, thin=True), -1)
        paper.pieces = _split(faces)
        for i, box in _turns(paper.pieces):
            stop()
            box = np.s_[max(0, box[0].start - RIM):min(h, box[0].stop + RIM), max(0, box[1].start - RIM):min(w, box[1].stop + RIM)]
            patch = _flat(paper, _Face(paper.pieces[box] == i), box, way, need, brushes[0], pos)
            if patch is not None:
                paper.put(patch)
                yield patch
    for top in range(0, h, TILE):
        lefts = list(range(0, w, TILE))
        for left in lefts if (top // TILE) % 2 == 0 else lefts[::-1]:
            pad = 12
            box = np.s_[max(0, top - pad):min(h, top + TILE + pad), max(0, left - pad):min(w, left + TILE + pad)]
            whole = _Face(np.ones((box[0].stop - box[0].start, box[1].stop - box[1].start), bool), True)
            for r in brushes:
                for _ in range(TIMES[way] if r <= FREE else 1):
                    stop()
                    if not (yield from _glide(paper, whole, box, r, way, least, pos)):
                        break
    if way == "glaze":
        for _ in range(3):   # 隣の残りの色がまだ違う所は、1 回では合いきらない
            yield from _last(paper, brushes, pos, stop)


def _split(faces, least=DRAW_LEAST):
    """faces（置かない所は -1）を、つながった切れ端ごとの番号に分ける。least 画素より小さい物は、触れている切れ端に入れる
    （どれにも触れていなければ外す）"""
    from scipy import ndimage
    out, n = np.full(faces.shape, -1, np.int32), 0
    for i, box in enumerate(ndimage.find_objects(faces + 1)):
        if box is None:
            continue
        lab, _k = ndimage.label(faces[box] == i, np.ones((3, 3)))
        big = np.bincount(lab.ravel()) >= least
        big[0] = False
        new = np.cumsum(big) - 1 + n
        on = big[lab]
        out[box][on] = new[lab[on]]
        n += int(big.sum())
    small = (faces >= 0) & (out < 0)
    if n and small.any():
        off, near = ndimage.distance_transform_edt(out < 0, return_indices=True)
        small &= off < 1.5
        out[small] = out[near[0][small], near[1][small]]
    return out


def _masses(paper):
    """影・明暗の膜を置くまとまりの番号（画素ごと。置かない所は -1）。暗くする所と明るくする所は別のまとまりにする"""
    from scipy import ndimage
    d = (paper.goal - paper.now) @ W8
    out, n = np.full(d.shape, -1, np.int32), 0
    for side in (-d, d):
        # 明るい粒と暗い粒が混ざっただけの所は、広めにならすと打ち消し合う。暗い側だけをならすと、影の無い所まで
        # 穴だらけの 1 つのまとまりになり、点のような短い線を何万本も並べる
        lab, k = ndimage.label((ndimage.uniform_filter(np.maximum(side, 0), 3) > MASS) & (ndimage.uniform_filter(side, 5) > MASS))
        big = np.bincount(lab.ravel(), minlength=k + 1) >= DRAW_LEAST   # 点のような物は、上に重ねる細い筆が受け持つ
        big[0] = False
        new = np.cumsum(big) - 1 + n
        on = big[lab]
        out[on] = new[lab[on]]
        n += int(big.sum())
    return out


def _last(paper, brushes, pos, stop):
    """仕上げの終わり: 薄いストロークの入らない、線のすぐ脇の細い残り（見分けられる差のある所）を、行き先の色で引く"""
    need = np.abs(paper.goal - paper.now).max(2) > LAST_SEEN
    if not need.any():
        return
    tone = (paper.goal // LAST_TONE).astype(np.int64) @ np.array([10000, 100, 1])   # 隣り合う白と線の黒を 1 色に混ぜない
    _u, tone = np.unique(tone, return_inverse=True)
    pieces = _split(np.where(need, tone.reshape(need.shape), -1), 1)
    for i, box in _turns(pieces):
        stop()
        box = np.s_[max(0, box[0].start - RIM):box[0].stop + RIM, max(0, box[1].start - RIM):box[1].stop + RIM]
        face = _Face(pieces[box] == i, True)
        patch = _flat(paper, face, box, "glaze", need, brushes[0], pos)
        if patch is not None:
            paper.put(patch)
            yield patch


def _face(paper, faces, i, box, way, need, brushes, least, pos, stop):
    """面 1 つ: 1 色で塗り切ってから、薄いストロークを太い筆から順に重ねる"""
    from scipy import ndimage
    h, w = faces.shape
    box = np.s_[max(0, box[0].start - RIM):min(h, box[0].stop + RIM), max(0, box[1].start - RIM):min(w, box[1].stop + RIM)]
    face = _Face(faces[box] == i)
    room = float(ndimage.distance_transform_edt(np.pad(face.mine, 1)).max())
    patch = _flat(paper, face, box, way, need, brushes[0], pos)
    if patch is not None:
        paper.put(patch)
        yield patch
    for r in brushes:
        for _ in range(AGAIN if FREE < r <= 1.5 * room else 0):
            stop()
            if not (yield from _glide(paper, face, box, r, way, least, pos)):
                break   # 引く物が無ければ、同じ太さをもう一度測っても同じ


class _Face:
    """1 つの面。mine は面の画素、inner はそのうち縁の混ざらない画素、share は筆の色の付く割合。縁の画素は、元の絵で面の色と隣の色の
    混ざっている割合にする（_flat が決める）。縁を画素で切ると、ぎざぎざの段になる"""

    def __init__(self, mine, whole=False):
        from scipy import ndimage
        self.mine = mine
        self.share = mine.astype(np.float32)
        inner = mine if whole else ndimage.binary_erosion(mine, np.ones((3, 3)), border_value=1)
        self.inner = inner if inner.sum() >= 0.2 * mine.sum() else mine


# ---- 薄いストロークを重ねる ----
def _glide(paper, face, box, r, way, least, pos):
    """inside（四角 box の中の bool）の足りない色を、半径 r の筆の薄いストロークで重ねる。返すのは引いた数"""
    from scipy import ndimage
    from atelier.paint import brushwork
    top, left = box[0].start, box[1].start
    inside, inner = face.mine, face.inner
    miss = (paper.goal[box] - paper.now[box]) * inner[..., None]
    if way == "light":
        miss = np.repeat((miss @ W8)[..., None], 3, 2)
    if float((miss * miss).sum(2).max()) <= least * least:   # ならした値は、いちばん大きい違いを超えない
        return 0
    s = (BLUR if r > FREE else BLUR_FINE) * r
    whole = np.maximum(brushwork.blur(inner.astype(np.float32), s), 0.05)
    want = brushwork.blur(miss, s) / whole[..., None] * inside[..., None]
    size = np.sqrt((want * want).sum(2))
    if r <= FREE:   # 細い筆は、見分けられる違いのある所だけに入れる。ほかの所で追うと、値の丸めの粒を塗り重ねるだけになる
        off = np.abs(miss).max(2)
        if way == "light":   # 影・明暗は、画素ごとの明るさの粒を追わない（粒を 1 つずつ拾うと、影の工程が何万本にもなって終わらない）
            off = np.minimum(off, np.abs(ndimage.uniform_filter(miss[..., 0], 3)) * GRAIN)
        size = size * (ndimage.maximum_filter(off, 3) >= SEEN[way])
    ys, xs = np.nonzero(size > least)
    if not len(ys):
        return 0
    cell = max(1.0, 0.8 * r)
    key = (ys // cell).astype(np.int64) * int(inside.shape[1] // cell + 2) + (xs // cell).astype(np.int64)
    order = np.lexsort((-size[ys, xs], key))
    _u, first = np.unique(key[order], return_index=True)
    seeds = np.stack([xs[order[first]], ys[order[first]]], 1)
    way_ = brushwork.grain(want, r, paper.goal[box])
    paths = brushwork.trace(want, way_, seeds, r, inside, KEEP, 0.6 * least)
    some = _apart(paths, r, inside.shape)
    if r == FINE:
        goal = paper.goal[box]
        even = (ndimage.maximum_filter(goal, (5, 5, 1)) - ndimage.minimum_filter(goal, (5, 5, 1))).max(2) <= EVEN_RANGE
        some += _sparks(paths, size, way_, np.where(even, SPARK_EVEN, SPARK))
    drawn = 0
    for line, dark in _near_first(some, r, pos, (left, top)):
        patch = _stroke(paper, line, dark, face, box, way, least)
        if patch is not None:
            paper.put(patch)
            pos[0] = tuple(patch.lines[0][0][-1, :2])
            drawn += 1
            yield patch
    return drawn


def _sparks(paths, size, way, least):
    """まわりに続かない小さな形（瞳の光、飛び出した 1〜2 画素）のうち、はっきり見える物だけを、一番細い筆で短く引く通り道"""
    out = []
    for pts, wide, _power in paths:
        x, y = np.round(pts[len(pts) // 2]).astype(int)
        y, x = min(max(y, 0), size.shape[0] - 1), min(max(x, 0), size.shape[1] - 1)
        if len(pts) < 4 and size[y, x] > least[y, x]:
            out.append((_dash(x, y, way[y, x], THINNEST, SPARK_LONG)[:, :2], np.full(3, THINNEST)))
    return out


def _apart(paths, r, shape):
    """通り道のうち、長くはっきりした物から、同じ所を通らない物だけを残す。途中まで重なる物は、重ならない所だけにする"""
    h, w = shape
    taken = np.zeros((h, w), bool)
    k = max(0, int(0.55 * r))
    out = []
    size = [p[2] * (1 + len(p[0])) for p in paths]
    for i in np.argsort(size)[::-1]:
        pts, wide, _power = paths[i]
        x, y = np.clip(np.round(pts[:, 0]).astype(int), 0, w - 1), np.clip(np.round(pts[:, 1]).astype(int), 0, h - 1)
        free = ~taken[y, x]
        if not free.all():
            cuts = np.flatnonzero(np.diff(np.r_[0, free.astype(np.int8), 0]))
            if not len(cuts):
                continue
            a, b = max(zip(cuts[::2], cuts[1::2]), key=lambda q: q[1] - q[0])
            pts, wide, x, y = pts[a:b], wide[a:b], x[a:b], y[a:b]
        long = float(np.hypot(*np.diff(pts, axis=0).T).sum()) if len(pts) > 1 else 0.0
        if long < max(SHORT, LONG * float(np.median(wide))):   # 丸を押すだけの点になる短い物は、細い筆に任せる
            continue
        for yy, xx in zip(y, x):
            taken[max(0, yy - k):yy + k + 1, max(0, xx - k):xx + k + 1] = True
        out.append((pts, wide))
    return out


def _near_first(some, r, pos, off):
    """通り道を、今の筆の近くから順に、近い端から引く並び"""
    from atelier.paint import brushwork
    if not some:
        return
    ends = np.array([(*p[0], *p[-1]) for p, _w in some])
    left = np.arange(len(some))
    while len(left):
        j, turn = 0, False
        if pos[0] is not None:
            x, y = pos[0][0] - off[0], pos[0][1] - off[1]
            a, b = np.hypot(ends[left, 0] - x, ends[left, 1] - y), np.hypot(ends[left, 2] - x, ends[left, 3] - y)
            j = int(np.argmin(np.minimum(a, b)))
            turn = bool(b[j] < a[j])
        pts, wide = some[int(left[j])]
        left = np.delete(left, j)
        if turn:
            pts, wide = pts[::-1], wide[::-1]
        radii, dark = brushwork.press(pts, np.maximum(wide, 0.6), r)
        line = _closer(np.column_stack([pts + off, radii, dark]))
        yield line[:, :3], line[:, 3]


def _stroke(paper, line, dark, face, box, way, least):
    """通り道 line を引く 1 色と濃さを、置いたあとに一番行き先へ近づく物にする。見えるほど近づかなければ None"""
    from atelier.paint import brushwork
    top, left = box[0].start, box[1].start
    h, w = face.mine.shape
    idx, much, seg = brushwork.mark(line, (top, left, h, w), dark=dark)
    much = much * face.share.reshape(-1)[idx]
    if paper.free is not None:
        much = much * paper.free[box].reshape(-1)[idx]
    ok = much > 0
    idx, much, seg = idx[ok], much[ok], seg[ok]
    if not len(idx):
        return None
    fit = much * face.inner.reshape(-1)[idx]   # 色は、縁の混ざらない画素で決める
    if not fit.any():
        fit = much
    ys, xs = np.divmod(idx, w)
    whole = (ys + top) * paper.w + xs + left
    now = paper.now.reshape(-1, 3)[whole]
    miss = paper.goal.reshape(-1, 3)[whole] - now
    u = fit[:, None]
    ww = float((fit * fit).sum())
    miss = miss * (fit > 0)[:, None]
    if way == "light":
        lum, d = now @ W8, miss @ W8
        black = float((fit * d).sum()) < 0
        color = np.zeros(3) if black else np.full(3, 255.0)
        to = (-lum if black else 255 - lum) * fit
        a = float(np.clip((to * d).sum() / max(1e-6, float((to * to).sum())), 0, 1))
        a *= _held_back(d[:, None], (a * to)[:, None])
        before, after = float((d * d).sum()), float(((d - a * to) ** 2).sum())
        change = a * float(np.abs(to).max())
    else:
        mean, step = (u * u * now).sum(0) / ww, (u * miss).sum(0) / ww
        need = float(np.max(np.where(step > 0, step / np.maximum(255 - mean, 1), -step / np.maximum(mean, 1))))
        off = u * (now - mean)
        a = -float(((miss - u * step) * off).sum()) / max(1e-6, float((off * off).sum()))
        a = float(np.clip(a, min(1.0, max(0.08, 1.05 * need)), 1.0))
        color = np.clip(np.round(mean + step / a), 0, 255)
        a *= _held_back(miss, a * u * (color - now))
        got = miss - a * u * (color - now)
        before, after = float((miss * miss).sum()), float((got * got).sum())
        change = float(np.abs(step).max()) * float(fit.max())
    if change < 0.6 * least or before - after < 0.15 * least * least * ww:
        return None
    power = np.round(np.clip(a * much, 0, 1) * 255).astype(np.uint8)
    on = power > 0
    ys, xs, power, seg = ys[on], xs[on], power[on], seg[on]
    if not len(ys):
        return None
    y0, x0 = int(ys.min()), int(xs.min())
    sheet = np.zeros((int(ys.max()) - y0 + 1, int(xs.max()) - x0 + 1), np.uint8)
    sheet[ys - y0, xs - x0] = power
    return Patch(tuple(int(v) for v in color), y0 + top, x0 + left, sheet, [(line, (ys + top) * paper.w + xs + left, seg)])


def _held_back(miss, add):
    """足りない色 miss に add を置くとき、行き先から PAST より遠ざかる画素が出ないように、絵の具を薄める割合（0〜1）"""
    off = np.abs(miss - add).max(1) - np.abs(miss).max(1)
    worst = off > PAST
    if not worst.any():
        return 1.0
    return float(np.clip((PAST / np.maximum(off[worst], 1e-6)).min(), 0, 1))


# ---- 面を 1 色で塗り切る ----
def _uncovered(paper):
    """まだ絵の具で覆っていない画素のうち、覆う所。下の見え方（紙）と行き先が同じ広い所は、紙のまま残す"""
    from scipy import ndimage
    bare = paper.layer[..., 3] == 0
    blank = bare & (np.abs(paper.goal - paper.below).max(2) <= PAPER_SAME)
    lab, n = ndimage.label(blank)
    wide = np.bincount(lab.ravel(), minlength=n + 1) >= PAPER_LEAST * blank.size
    wide[0] = False
    return bare & ~wide[lab]


def _flat(paper, face, box, way, need, broad, pos):
    """面 mine（四角 box の中の bool）を 1 色で塗り切る Patch。面の縁で切り、縁の画素は隣の面の色と混ぜる"""
    from scipy import ndimage
    w, cut, y0, x0, mine, core = paper.w, box, box[0].start, box[1].start, face.mine, face.inner
    goal, have = paper.goal[cut], paper.now[cut]
    if way == "light":
        lum, d = have @ W8, (goal - have) @ W8
        black = d[core].mean() < 0
        color = np.zeros(3) if black else np.full(3, 255.0)
        to = -lum if black else 255 - lum
        a = float(np.clip((d[core] * to[core]).sum() / max(1e-6, float((to[core] ** 2).sum())), 0, 1))
        if a * float(np.abs(to[core]).mean()) < LEAST["light"]:
            return None
        face.share = np.where(core, 1.0, np.clip(d / np.where(np.abs(a * to) < 1e-3, 1e-3, a * to), 0, 1) * mine).astype(np.float32)
        power = a * face.share * paper.free[cut]
    else:
        blank = paper.layer[cut][..., 3] == 0
        bare = need[cut] & (blank | (way == "glaze"))   # 仕上げの終わりは、もう塗った所の残りも引く
        if not (mine & bare).any():
            return None
        if way != "cover":   # 線の芯の色。縁の混ざった画素の平均では、線が薄くなる
            far = np.abs(goal - have).sum(2) * mine
            # 一番違う画素を基準にすると、広い面の縁にわずかに混ざった隣の色だけで筆の色が決まり、面の全体を違う色で塗る
            core = mine & (far >= 0.7 * np.quantile(far[mine], CORE))
        color = np.clip(np.round(goal[core].mean(0, dtype=np.float64)), 0, 255)   # float32 で足すと、広い面では色が数段ずれる
        area = ndimage.binary_dilation(mine, np.ones((2 * RIM + 1,) * 2))
        d, to = goal - have, color - have
        mixed = np.clip((d * to).sum(2) / np.maximum((to * to).sum(2), 1.0), 0, 1)
        if way != "cover":
            face.share = (np.where(core & (mixed > 0.7), 1.0, mixed) * mine).astype(np.float32)
        else:
            face.share = (np.where(bare | core, 1.0, mixed) * (area & (bare | ~blank))).astype(np.float32)
        power = face.share
    power = np.round(power * 255).astype(np.uint8)
    area = power > 0
    if not area.any():
        return None
    lines = map(_closer, _rows(area, goal, broad, None if pos[0] is None else (pos[0][0] - x0, pos[0][1] - y0)))
    out = []
    left = area.copy()
    hh, ww = area.shape
    from atelier.paint import brushwork
    for line in lines:
        idx, _much, seg = brushwork.mark(line, (0, 0, hh, ww), soft=False)
        ok = left.reshape(-1)[idx]
        idx, seg = idx[ok], seg[ok]
        if not len(idx):
            continue
        left.reshape(-1)[idx] = False
        ys, xs = np.divmod(idx, ww)
        out.append((line + (x0, y0, 0), (ys + y0) * w + xs + x0, seg))
    power[left] = 0
    if not out:
        return None
    pos[0] = tuple(out[-1][0][-1, :2])
    return Patch(tuple(int(v) for v in color), y0, x0, power, out)


def _closer(line):
    """通り道（x・y・半径と、あれば濃さ）の点の間を、筆の半径の 0.8 倍までに詰める。離れた点のままたどると、1 コマに筆の丸より大きな塊が現れる"""
    out = [line[:1]]
    for a, b in zip(line, line[1:]):
        n = int(np.ceil(np.hypot(b[0] - a[0], b[1] - a[1]) / max(0.8 * min(a[2], b[2]), 0.5)))
        out.append(a + (b - a) * (np.arange(1, max(n, 1) + 1) / max(n, 1))[:, None])
    return np.concatenate(out)


def _rows(area, goal, broad, pos):
    """area を塗り切る、並べたストロークの通り道（(n, 3) の x・y・半径）。形の流れに沿い、縁と前の列に寄せて進み、狭い所は細くする。
    列の脇に残る細い端は、通った筆を少し強く押して（太くして）一緒に塗る。端だけを、触れるだけの筆で拾わない"""
    from scipy import ndimage
    from atelier.paint import brushwork
    left = area.copy()
    lines = []
    room = ndimage.distance_transform_edt(np.pad(area, 1))[1:-1, 1:-1]
    r = float(np.clip(room.max() + 0.5, THINNEST, broad))
    way = brushwork.grain(goal, max(1.5, 0.6 * r))
    while True:
        lab, n = ndimage.label(left, np.ones((3, 3)))
        if not n:
            return lines
        boxes = ndimage.find_objects(lab)
        rest = list(range(n))
        fresh = len(lines)
        while rest:
            j = 0
            if pos is not None:
                j = int(np.argmin([math.hypot(max(boxes[i][1].start - pos[0], pos[0] - boxes[i][1].stop, 0),
                                              max(boxes[i][0].start - pos[1], pos[1] - boxes[i][0].stop, 0)) for i in rest]))
            i = rest.pop(j)
            ys, xs = boxes[i]
            cy, cx = slice(max(0, ys.start - 1), ys.stop + 1), slice(max(0, xs.start - 1), xs.stop + 1)
            # 筆の丸と同じくらいの丸い面を 1 度押して済ませず、細い筆で並べて塗る
            mine = float(np.clip(LEAN * math.hypot(ys.stop - ys.start, xs.stop - xs.start), THINNEST, r))
            part = left[cy, cx] & (lab[cy, cx] == i + 1)
            deep = ndimage.distance_transform_edt(np.pad(part, 1))[1:-1, 1:-1]
            while True:
                most = float(deep.max())
                if not most:
                    break
                if most < 0.42 * mine and r > THINNEST:
                    break   # 残りは、強く押すか、細い筆で
                line = _row(left, way, deep, most, mine, (cx.start, cy.start), pos)
                idx, much, _s = brushwork.mark(line, (0, 0, *area.shape), soft=False)
                idx = idx[much > 0.5]
                if not left.reshape(-1)[idx].any():   # 真ん中へ寄せて外れた、1〜2 画素の残り
                    y, x = np.unravel_index(int(np.argmax(deep)), deep.shape)
                    line = _dash(x + cx.start, y + cy.start, way[y + cy.start, x + cx.start], THINNEST)
                    idx = np.array([(y + cy.start) * area.shape[1] + x + cx.start])
                left.reshape(-1)[idx] = False
                _shallower(part, deep, most, idx // area.shape[1] - cy.start, idx % area.shape[1] - cx.start)
                lines.append(line)
                pos = tuple(line[-1, :2])
        if len(lines) > fresh:
            _pressed_wider(left, lines[fresh:], r)
        r = max(THINNEST, r * 0.6)


def _shallower(part, deep, most, ys, xs):
    """part から画素（ys, xs）を抜き、縁までの深さ deep を、変わる所だけ測り直す（どちらも書き換える）。
    深さは most を超えないので、抜いた所から most より遠い画素の深さは変わらない。1 本ごとに面の全体を測ると、
    画面の大半を占める影のまとまりで計算が終わらず、影の工程が止まって見えた"""
    from scipy import ndimage
    h, w = part.shape
    on = (ys >= 0) & (ys < h) & (xs >= 0) & (xs < w)
    ys, xs = ys[on], xs[on]
    if not len(ys):
        return
    part[ys, xs] = False
    k = math.ceil(most) + 1
    y0, y1, x0, x1 = max(0, ys.min() - k), min(h, ys.max() + k + 1), max(0, xs.min() - k), min(w, xs.max() + k + 1)
    Y0, Y1, X0, X1 = max(0, y0 - k), min(h, y1 + k), max(0, x0 - k), min(w, x1 + k)
    # 窓の外は面の外とみない（面の四角の縁では外とみる）。窓の縁の画素は、縁までの距離が足りないので捨てる
    side = ((int(Y0 == 0), int(Y1 == h)), (int(X0 == 0), int(X1 == w)))
    near = part[Y0:Y1, X0:X1]
    if near.all() and not any(map(any, side)):
        return
    fresh = ndimage.distance_transform_edt(np.pad(near, side))
    top, lead = y0 - Y0 + side[0][0], x0 - X0 + side[1][0]
    deep[y0:y1, x0:x1] = fresh[top:top + y1 - y0, lead:lead + x1 - x0]


def _pressed_wider(left, lines, r):
    """left に残った小さな端を、すぐ脇を通った筆の太さを広げて塗る（left と lines を書き換える）"""
    from scipy import ndimage
    from atelier.paint import brushwork
    lab, n = ndimage.label(left, np.ones((3, 3)))
    if not n:
        return
    size = np.bincount(lab.ravel())
    line_of = np.repeat(np.arange(len(lines)), [len(q) for q in lines])
    point_of = np.concatenate([np.arange(len(q)) for q in lines])
    tips = np.concatenate(lines)
    touched = set()
    for i, box in enumerate(ndimage.find_objects(lab), 1):
        if size[i] > 1.5 * r * r + 6:
            continue
        ys, xs = np.nonzero(lab[box] == i)
        ys, xs = ys + box[0].start, xs + box[1].start
        need = np.hypot(tips[:, :1] - xs, tips[:, 1:2] - ys).max(1) + 0.6
        grow = need - tips[:, 2]
        k = int(np.argmin(grow))
        if grow[k] <= 0.35 * tips[k, 2] + 0.8 and need[k] <= 1.35 * r + 0.8:
            line = lines[line_of[k]]
            line[point_of[k], 2] = max(line[point_of[k], 2], need[k])
            touched.add(int(line_of[k]))
    for k in touched:   # 太さはなめらかに変える（急に膨らませない）
        line = lines[k]
        gap = 0.5 * np.hypot(*np.diff(line[:, :2], axis=0).T)
        for j in range(1, len(line)):
            line[j, 2] = max(line[j, 2], line[j - 1, 2] - gap[j - 1])
        for j in range(len(line) - 2, -1, -1):
            line[j, 2] = max(line[j, 2], line[j + 1, 2] - gap[j])
        idx, much, _s = brushwork.mark(line, (0, 0, *left.shape), soft=False)
        left.reshape(-1)[idx[much > 0.5]] = False


def _dash(x, y, f, r, long=0.0):
    """(x, y) を通る、向き f の一番短いストローク"""
    d = 0.5 * max(long, LONG * r)
    return np.array([(x - d * f[0], y - d * f[1], r), (x, y, r), (x + d * f[0], y + d * f[1], r)], np.float64)


def _row(left, way, deep, most, r, off, pos):
    """残り left の中の 1 列。深い所から両側へ、残りの真ん中か、縁と前の列に寄せた所を進む"""
    h, w = left.shape
    ys, xs = np.nonzero(deep >= min(0.8 * most, 0.9 * r))
    j = 0 if pos is None else int(np.argmin((xs + off[0] - pos[0]) ** 2 + (ys + off[1] - pos[1]) ** 2))
    x, y = float(xs[j] + off[0]), float(ys[j] + off[1])
    step = max(0.7, 0.5 * r)
    reach = np.arange(0.0, 2.0 * r + 0.5, 0.5)

    def width(x, y, vx, vy):
        """進む向きの左右に、残りが続く長さ。始めの点が残りの外なら None"""
        out = []
        for sign in (1, -1):
            px, py = np.round(x - vy * reach * sign).astype(int), np.round(y + vx * reach * sign).astype(int)
            on = (px >= 0) & (py >= 0) & (px < w) & (py < h)
            on[on] = left[py[on], px[on]]
            if not on[0]:
                return None
            out.append(float(reach[int(np.argmin(on)) - 1]) if not on.all() else float(reach[-1]))
        return out

    def settle(x, y, vx, vy, most_shift):
        got = width(x, y, vx, vy)
        if got is None:
            return None
        a, b = got
        if a + b <= 2.0 * r:
            shift, wide = (a - b) / 2, (a + b) / 2 + 0.75
        elif a < b:
            shift, wide = a - 0.9 * r, r
        else:
            shift, wide = 0.9 * r - b, r
        if min(a, b) >= 0.9 * r and a + b > 2.0 * r:
            near = min(a, b)
            shift = 0.0 if near >= 1.8 * r else (a - 0.9 * r if a < b else 0.9 * r - b)
        shift = float(np.clip(shift, -most_shift, most_shift))
        return x - vy * shift, y + vx * shift, float(np.clip(wide, 0.6, r))

    f = way[int(y), int(x)]
    start = settle(x, y, float(f[0]), float(f[1]), r) or (x, y, min(r, most + 0.5))
    halves = []
    for sign in (1, -1):
        x, y, _r = start
        vx, vy = sign * float(f[0]), sign * float(f[1])
        pts = []
        for _ in range(400):
            g = way[min(h - 1, max(0, int(round(y)))), min(w - 1, max(0, int(round(x))))]
            gx, gy = float(g[0]), float(g[1])
            if gx * vx + gy * vy < 0:
                gx, gy = -gx, -gy
            vx, vy = 0.6 * vx + 0.4 * gx, 0.6 * vy + 0.4 * gy
            n = math.hypot(vx, vy) or 1.0
            vx, vy = vx / n, vy / n
            got = settle(x + vx * step, y + vy * step, vx, vy, 0.5 * step)
            if got is None:
                break
            nx, ny, wide = got
            mx, my = nx - x, ny - y
            n = math.hypot(mx, my) or 1.0
            vx, vy = 0.5 * vx + 0.5 * mx / n, 0.5 * vy + 0.5 * my / n
            x, y = nx, ny
            pts.append((x, y, wide))
        halves.append(pts)
    line = np.array(halves[1][::-1] + [start] + halves[0])
    long = float(np.hypot(*np.diff(line[:, :2], axis=0).T).sum())
    if long < LONG * float(np.median(line[:, 2])):   # 押すだけの点にせず、短い所は細い筆で引く
        thin = max(THINNEST, long / LONG)
        line[:, 2] = np.minimum(line[:, 2], thin)
        if long < LONG * thin:
            line = _dash(*line[:, :2].mean(0), f, thin)
    if pos is not None and math.dist(pos, line[-1, :2]) < math.dist(pos, line[0, :2]):
        line = line[::-1]
    # 太さはなめらかに変える。先は力を抜く
    for _ in range(2):
        if len(line) > 2:
            line[1:-1, 2] = np.maximum(line[1:-1, 2], 0.25 * line[:-2, 2] + 0.5 * line[1:-1, 2] + 0.25 * line[2:, 2])
    return line


def _faces(goal, thin=False):
    """goal を 1 色で塗る面に分ける。隣との色の差が APART より小さい面と、狭い面を、似ている隣からまとめる"""
    from scipy import ndimage
    from skimage.segmentation import watershed
    from atelier.ai import flat_shapes
    slope = np.sqrt(sum(ndimage.gaussian_gradient_magnitude(goal[..., c], 0.7) ** 2 for c in range(3)))
    seeds, _n = ndimage.label(slope <= ndimage.minimum_filter(slope, 3))
    r = flat_shapes._Regions(goal, watershed(slope, seeds) - 1, np.zeros(goal.shape[:2], bool))
    enough = SMALL * goal.shape[0] * goal.shape[1]

    def loss(r):
        i, j = r.pair[:, 0], r.pair[:, 1]
        return np.abs(r.mean(i) - r.mean(j)).max(1) * np.minimum(1.0, np.sqrt(np.minimum(r.area[i], r.area[j]) / enough))
    for limit in np.geomspace(APART / 8, APART, 7):
        r.merge(loss, limit)
    return r.labels() if thin else _without_thin(r.labels(), slope)


def _without_thin(faces, slope):
    """半径 THIN の丸の入らない細い所（線・毛束・縁の切れ端）を、触れている広い面のうち、色の続いている方に入れる
    （近い方に入れると、髪の先が肌の面に入り、面の色と行き先が大きく離れて、あとの膜で合わせきれない所が残った）。細い所は、面を塗ったあとの膜が形どおりに置く。
    面としても塗ると、細い筆で同じ所を二度たどる"""
    from scipy import ndimage
    from skimage.segmentation import watershed
    wall = np.zeros(faces.shape, bool)
    for a, b in ((np.s_[1:, :], np.s_[:-1, :]), (np.s_[:, 1:], np.s_[:, :-1])):
        apart = faces[a] != faces[b]
        wall[a] |= apart
        wall[b] |= apart
    wide = ndimage.maximum(ndimage.distance_transform_edt(~wall), faces, np.arange(faces.max() + 1)) >= THIN
    if wide.all() or not wide.any():
        return faces
    got = watershed(slope, np.where(wide[faces], faces + 1, 0))
    return np.unique(got, return_inverse=True)[1].reshape(faces.shape)


def _turns(faces):
    """塗る順。広い面から塗り、広さが同じくらいの面の中では近い面へ移る。塗った面に囲まれた小さい面は、その面のすぐ後に塗る"""
    from scipy import ndimage
    size = np.bincount(faces[faces >= 0])
    if not len(size):
        return
    boxes = ndimage.find_objects(faces + 1)
    middle = np.array([[(b[0].start + b[0].stop) / 2, (b[1].start + b[1].stop) / 2] for b in boxes])
    left = set(range(len(size)))
    tier = np.digitize(size, size.sum() * np.array([1 / 200, 1 / 40]))
    pos = None
    while left:
        most = max(tier[i] for i in left)
        some = [i for i in left if tier[i] == most]
        i = max(some, key=lambda i: size[i]) if pos is None else min(some, key=lambda i: np.hypot(*(middle[i] - pos)))
        ys, xs = boxes[i]
        near = [k for k in left if k != i and tier[k] < tier[i] and boxes[k][0].start >= ys.start and boxes[k][0].stop <= ys.stop
                and boxes[k][1].start >= xs.start and boxes[k][1].stop <= xs.stop] if tier[i] < 2 else []
        left.discard(i)
        pos = middle[i]
        yield i, boxes[i]
        while near:
            k = min(near, key=lambda k: np.hypot(*(middle[k] - pos)))
            near.remove(k)
            left.discard(k)
            pos = middle[k]
            yield k, boxes[k]
