"""工程の絵 1 枚を、筆の置く色と所（Patch）の並びに分ける計算。画面も絵の模型も使わない。

前の筆は、1 本の中のどの画素にも同じ濃さで色を置いた。元の絵のなだらかな変化も縁のにじみも、色の違う点と帯を継いで真似るので、
仕上げだけで 13 万本を超え、色の数が半分になり、手と髪が粗く見えた。
ここでは本物の筆と同じく、1 本に 1 色のまま、置く濃さ（筆圧・穂先のにじみ）だけを場所で変える。今の見え方と行き先の間を通る色を 1 つ選べば、
細い線の縁も、頬の赤みのぼけも、濃さの違いだけで出せる。

- cover: 紙と下の絵を覆う絵の具。面ごとに 1 色で塗ってから、面の中の変化を、薄い色を重ねてぼかす
- light: 黒と白だけの膜（影・明暗。色みを変えない）
- glaze: 絵全体の小さな違いを合わせる薄い色（仕上げと、下塗りのぼかし）。色みを 2 つの向きに分けて順に重ね、明るさは最後に黒と白で合わせる
- film: 下を透かす色で、限られた所を塗る（細部・ハイライト・描き足し）。要る濃さが一番薄くて済む、端の色を使う

どれも置くだけで、消す・戻す・薄くする操作は無い。値はどれも私の推測で、人物と室内の絵で見て決めた。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

W8 = np.array([0.299, 0.587, 0.114], np.float32)
APART = 12.0       # cover: 隣の面と 1 色にまとめない、色の差（0〜255）。これより小さい違いは、上に重ねるぼかしが受け持つ
SMALL = 1 / 1500   # cover: 1 つの面とみる広さ（絵の広さの割合）。これより狭い面ほど、差が大きくても隣とまとめる
RIM = 3            # cover: まだ塗っていない隣の面へはみ出す幅（画素）。隣の面が上から塗る。面の間に紙の筋を残さない
LEAST = 2.0        # 塗る所: ならした違いがこれを超える所（0〜255。これより小さい違いは目に見えない）
GRAIN = 6.0        # 塗る所: 1 画素の違いがこれを超える所（絵の粒はこれより小さい）
SPECK = 12         # 塗る所が、つながってこの画素の数より小さく、違いも SPECK_SEEN より小さければ塗らない（粒を点の筆で拾わない）
SPECK_SEEN = 24.0
TONES = 24         # film: 1 回の重ねで使う色の向きの数の上限（暗くする色と明るくする色のそれぞれ）
NEAR_COLOR = 6.0   # film: 1 つの色で塗ってよい、残る違い（3 つの色の差の 2 乗の和の根。目に見えない大きさ）
WORTH = 0.5        # film: 塗ったあとに残る違いが、塗る前のこの割合より大きい色は使わない（塗っても合わない色で済ませない）
BIT = 20           # film: 同じ色の広がりがこの画素の数より小さければ、触れている隣の色で塗る
SPARE = 2.2        # film: そのとき許す、残る違いの倍率
JOIN = 2           # 塗る所の間の、この幅のすき間は、筆を上げずに通る（濃さ 0 で、何も置かない）
COATS = {"cover": 0, "glaze": 1, "light": 1, "film": 2}   # film と light を重ねる回数の上限（cover と glaze は、薄い色を重ねたあとの回数）
WASH = 1.0         # glaze: 塗る所のまわりで、ならした違いがこれを超える所まで続けて塗る（濃さが 0 へ消えるまで塗り、縁に段を作らない）
WASH_FROM = 3.0    # glaze: 塗り始める所の、ならした違い
WASH_POINT = 9.0   # glaze: 塗り始める所の、1 画素の違い
BLUR = 0.5         # cover: 面の間をぼかすときの、塗る所とみる違いの倍率（なだらかな壁では、面の色の差が 3 しか無くても輪の形の段に見えた）
WASH_REACH = 10    # glaze: 塗る所のまわりで、濃さを 0 へ消していく幅（画素。切れ目を見せない）
PIGMENT = 180.0    # glaze: 灰色から色みの向きへ離れた、薄く重ねる絵の具の色

AIMS = 8           # glaze: 目指す色を求める試しの回数
AIM_STEP = 0.7     # glaze: 1 回の試しで、残った違いのうち目指す色へ足す割合
AIM_OFF = 60.0     # glaze: 目指す色を行き先から離してよい幅


@dataclass
class Patch:
    """筆で一続きに塗る 1 つの所。color は 1 色、power は画素ごとの濃さ（0 は置かない）、area は筆を運ぶ面（power の形をつないだ物）"""
    color: tuple           # (R, G, B)
    top: int               # 切り出しの上
    left: int              # 切り出しの左
    power: np.ndarray      # uint8 (h, w)
    area: np.ndarray       # bool (h, w)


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


def way_of(image) -> str:
    """工程の絵（RGBA）の塗り方。黒と白だけの膜は light、絵を残らず覆う色は cover、ほかは film"""
    px = np.asarray(image)
    on = px[..., 3] > 0
    if not on.any():
        return "film"
    c = px[..., :3][on]
    if ((c == 0).all(1) | (c == 255).all(1)).all() and (px[..., 3][on] < 255).any():
        return "light"
    return "cover" if (px[..., 3] == 255).all() else "film"


def plan(way: str, below, layer, goal, stop=lambda: None, coats=None, least=1.0):
    """below（下の見え方。uint8 の RGB）の上の layer（RGBA）を、重ねた見え方が goal になるまで塗る Patch の組を順に出す。
    組の中の Patch は重ならないので、どの順に塗ってもよい。layer は、塗ったあとの画素に書き換える。
    least は塗る所とみる違いの倍率（描き足しは大きくする）"""
    goal = np.asarray(goal, np.float32)
    flat = layer.reshape(-1, 4)
    if way == "cover" and layer[..., 3].min() < 255:   # 途中で止めた続きなら、まだ覆っていない所を含む面だけ
        for patch in _flat(layer, goal, stop):
            yield [patch]
    if way in ("cover", "glaze"):
        fine = BLUR if way == "cover" else least
        tints = _tints(goal - seen(below, layer))
        aim = _aim(seen(below, layer), goal, tints)
        for tint in tints + [None]:
            stop()
            now = seen(below, layer)
            got = _light(now, goal, fine) if tint is None else _tinted(now, aim, tint, fine)
            _put(flat, layer.shape[1], got)
            if got:
                yield got
    for k in range(COATS[way] if coats is None else coats):
        stop()
        now = seen(below, layer)
        got = _light(now, goal, least) if way == "light" else _film(now, goal, least * (2.0 if k or way == "glaze" else 1.0), stop)
        if not got:
            break
        _put(flat, layer.shape[1], got)
        yield got


def _put(flat, width, patches):
    for p in patches:
        y, x = np.nonzero(p.power)
        lay(flat, (y + p.top) * width + x + p.left, p.color, p.power[y, x])


# ---- 面を 1 色ずつ塗る ----
def _flat(layer, goal, stop):
    faces = _faces(goal)
    stop()
    from scipy import ndimage
    h, w = faces.shape
    n = int(faces.max()) + 1
    size = np.bincount(faces.ravel(), minlength=n)
    # 面の色は、縁の混ざった画素を除いた平均
    inner = ndimage.minimum_filter(faces, 3) == ndimage.maximum_filter(faces, 3)
    weight = np.where(inner, 1.0, 0.02).ravel()
    total = np.bincount(faces.ravel(), weight, n)
    color = np.stack([np.bincount(faces.ravel(), weight * goal[..., c].ravel(), n) for c in range(3)], 1) / total[:, None]
    boxes = ndimage.find_objects(faces + 1)
    middle = np.array([[(b[0].start + b[0].stop) / 2, (b[1].start + b[1].stop) / 2] for b in boxes])
    flat = layer.reshape(-1, 4)
    again = layer[..., 3].any()
    disk = np.hypot(*np.mgrid[-RIM:RIM + 1, -RIM:RIM + 1]) <= RIM + 0.3
    for i in _turns(size, middle, boxes):
        stop()
        ys, xs = boxes[i]
        y0, y1, x0, x1 = max(0, ys.start - RIM), min(h, ys.stop + RIM), max(0, xs.start - RIM), min(w, xs.stop + RIM)
        cut = np.s_[y0:y1, x0:x1]
        mine = faces[cut] == i
        area = ndimage.binary_dilation(mine, disk)
        bare = layer[cut][..., 3] == 0
        c = np.clip(np.round(color[i]), 0, 255)
        have = layer[cut][..., :3].astype(np.float32)
        if again and not (mine & bare).any():
            continue
        d, way = goal[cut] - have, c.astype(np.float32) - have
        share = np.clip((d * way).sum(2) / np.maximum((way * way).sum(2), 1.0), 0, 1)
        # 自分の面は覆う。縁の画素だけは、下に塗ってある隣の面の色と混ぜる（縁をぎざぎざにしない）
        edge = mine & ~ndimage.binary_erosion(mine, iterations=1, border_value=1)
        power = np.where(bare | (mine & ~edge), 1.0, np.where(area, share, 0.0)) * area
        patch = Patch(tuple(int(v) for v in c), y0, x0, np.round(power * 255).astype(np.uint8), area)
        y, x = np.nonzero(patch.power)
        lay(flat, (y + y0) * w + x + x0, patch.color, patch.power[y, x])
        yield patch


def _faces(goal):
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
    return r.labels()


def _turns(size, middle, boxes):
    """塗る順。広い面から塗り、広さが同じくらいの面の中では近い面へ移る。塗った面に囲まれた小さい面は、その面のすぐ後に塗る"""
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
        yield i
        while near:
            k = min(near, key=lambda k: np.hypot(*(middle[k] - pos)))
            near.remove(k)
            left.discard(k)
            pos = middle[k]
            yield k


# ---- 薄い色を重ねる ----
def _needed(d, least):
    """塗る所（bool）。d は行き先と今の見え方の差"""
    from scipy import ndimage
    soft = np.abs(ndimage.uniform_filter(d, (3, 3, 0))).max(2)
    big = np.abs(d).max(2)
    need = (soft > LEAST * least) | (big > GRAIN * least)
    lab, n = ndimage.label(need, np.ones((3, 3)))
    if n:
        size = np.bincount(lab.ravel(), minlength=n + 1)
        most = ndimage.maximum(big, lab, np.arange(n + 1))
        drop = (size < SPECK) & (most < SPECK_SEEN)
        drop[0] = True
        need = ~drop[lab]
    return need


def _washed(v, least):
    """続けて塗る所の割合（0〜1）。v は片側の違い（0 以上）。はっきり違う所は 1 で、そのまわりは離れるほど 0 へ消える"""
    from scipy import ndimage
    soft = ndimage.uniform_filter(v, 3)
    core = (soft > WASH_FROM * least) | (v > WASH_POINT * least)
    lab, n = ndimage.label(core, np.ones((3, 3)))
    if not n:
        return core.astype(np.float32)
    few = (np.bincount(lab.ravel(), minlength=n + 1) < SPECK / least ** 3) & (ndimage.maximum(v, lab, np.arange(n + 1)) < SPECK_SEEN)
    few[0] = True
    core = ~few[lab]
    far = ndimage.distance_transform_edt(~core)
    return np.where(soft > WASH * least, np.clip(1 - far / (WASH_REACH + 1), 0, 1), core).astype(np.float32) * (v > 0)


def _tints(d):
    """違い d の色み（明るさを除いた向き）を分ける 2 つの向き。違いの一番多い向きと、それに直角の向き"""
    c = (d - d.mean(2, keepdims=True)).reshape(-1, 3)
    c = c[np.abs(c).max(1) > LEAST]
    if len(c) < 100:
        return []
    _size, ways = np.linalg.eigh(c.T @ c)
    return [ways[:, 2].astype(np.float32), ways[:, 1].astype(np.float32)]


def _pigment(way):
    return np.clip(np.round(128 + way * PIGMENT), 0, 255).astype(np.float32)


def _strength(now, goal, way):
    """way の向きの色みを合わせる濃さ（0〜1）と、その向きの違い（0 以上）"""
    d = goal - now
    v = np.maximum((d - d.mean(2, keepdims=True)) @ way, 0)
    to = _pigment(way) - now
    return np.clip(v / np.maximum((to - to.mean(2, keepdims=True)) @ way, 30.0), 0, 1), v


def _aim(now, goal, tints):
    """色みの 2 回が目指す色。終わりに黒と白を重ねると鮮やかさが縮むので、縮んだあとで goal になる色を、重ねる順のとおりに試して求める
    （goal をそのまま目指すと、赤い布が元の絵より鈍くなった）"""
    aim = best = goal.copy()
    low = np.full(goal.shape[:2], np.inf, np.float32)
    for _ in range(AIMS if tints else 0):
        x = now
        for tint in tints:
            for way in (tint, -tint):
                x = x + _strength(x, aim, way)[0][..., None] * (_pigment(way) - x)
        have, want = x @ W8, goal @ W8
        x = np.where((want < have)[..., None], x * (want / np.maximum(have, 1))[..., None],
                     x + ((want - have) / np.maximum(255 - have, 1))[..., None] * (255 - x))
        miss = np.abs(goal - x).max(2)   # 濃さが頭打ちの所では行き過ぎて戻らないので、画素ごとに一番近かった回を使う
        best = np.where((miss < low)[..., None], aim, best)
        low = np.minimum(miss, low)
        aim = np.clip(aim + AIM_STEP * (goal - x), goal - AIM_OFF, goal + AIM_OFF)
    return best.astype(np.float32)


def _tinted(now, goal, tint, least):
    """色みを tint の向きだけ合わせる薄い色。明るさのずれは、最後の黒と白が合わせる。
    向きの両側で濃さが 0 へ消えるので、色の境に段ができない（画素ごとに一番近い色を選ぶと、なだらかな壁に色の斑が残った）"""
    out = []
    for way in (tint, -tint):
        share, v = _strength(now, goal, way)
        power = np.round(_washed(v, least) * share * 255).astype(np.uint8)
        out += _pieces(np.where(power > 0, 0, -1), [tuple(int(q) for q in _pigment(way))], power)
    return out


def _light(now, goal, least):
    """黒と白の膜。暗くする所は黒、明るくする所は白で、濃さだけを明るさに合わせる"""
    have, want = now @ W8, goal @ W8
    out = []
    for dark in (True, False):
        part = _washed(np.maximum(have - want if dark else want - have, 0), least)
        share = 1 - want / np.maximum(have, 1) if dark else (want - have) / np.maximum(255 - have, 1)
        power = np.round(np.clip(share, 0, 1) * part * 255)
        out += _pieces(np.zeros(power.shape, np.int32) - (power == 0), [(0, 0, 0) if dark else (255, 255, 255)], power.astype(np.uint8))
    return out


def _film(now, goal, least, stop):
    """薄い色。暗くする所と明るくする所を分け、それぞれ色の向きを TONES までにまとめ、隣どうしは同じ色を使う。
    濃さは、今の見え方から色へ向かう道の上で、行き先に一番近い所まで"""
    d = goal - now
    need = _needed(d, least)
    if not need.any():
        return []
    h, w = need.shape
    from scipy import ndimage
    lum = ndimage.uniform_filter(d @ W8, 5)   # 明暗は、まわりとならして分ける（色みだけが違う布で、1 画素ごとに明と暗へ割れて粒になるのを防ぐ）
    out = []
    rng = np.random.default_rng(5)
    for dark in (True, False):
        stop()
        side = need & ((lum < 0) if dark else (lum >= 0))
        if not side.any():
            continue
        v = d[side]
        long = np.sqrt((v * v).sum(1))
        u = v / np.maximum(long, 1e-6)[:, None]
        ways = _ways(u, long, rng)
        full = (d * d).sum(2)
        miss = np.stack([full - np.maximum(d @ way, 0) ** 2 for way in ways])   # その色で塗っても残る違い（2 乗）
        miss[:, ~side] = np.inf
        stop()
        pick = _shared(miss, side, np.minimum((NEAR_COLOR * least) ** 2, np.maximum(full * WORTH ** 2, LEAST ** 2)))
        stop()
        label = np.where(side, pick, -1)
        colors, power = [], np.zeros((h, w), np.float32)
        for k, way in enumerate(ways):
            m = label == k
            if not m.any():
                colors.append((0, 0, 0))
                continue
            c = _end_color(now[m], way, d[m])
            colors.append(tuple(int(q) for q in c))
            to = c - now[m]
            power[m] = np.clip((d[m] * to).sum(1) / np.maximum((to * to).sum(1), 1.0), 0, 1)
        power = np.round(power * 255).astype(np.uint8)
        out += _pieces(label, colors, power)
    return out


def _shared(miss, side, fine):
    """画素ごとの色の番号。1 つの色で、残る違い（2 乗）が fine（画素ごと）までで塗れる所が一番広い色から順に取る。余った狭いかけらは、触れている隣の色に入れる
    （画素ごとに一番近い色を選ぶと、縁に沿って色が数画素ごとに替わり、短い筆が何万本も出た）"""
    from scipy import ndimage
    pick = np.full(side.shape, -1, np.int32)
    fits = miss <= fine
    left = side.copy()
    weight = np.minimum(np.where(side, miss.max(0, where=np.isfinite(miss), initial=0), 0), 40.0 ** 2) + 1
    for _ in range(len(miss)):
        gain = [(weight * (f & left)).sum() for f in fits]
        k = int(np.argmax(gain))
        if gain[k] <= 0:
            break
        take = fits[k] & left
        pick[take] = k
        left &= ~take
    rest = left
    pick[rest] = np.argmin(miss[:, rest], 0)
    for _ in range(2):
        small = np.zeros(side.shape, bool)
        for k in range(len(miss)):
            lab, n = ndimage.label(pick == k, np.ones((3, 3)))
            if n:
                few = np.bincount(lab.ravel(), minlength=n + 1) < BIT
                few[0] = False
                small |= few[lab]
        if not small.any():
            break
        best = np.where(small, np.take_along_axis(miss, np.maximum(pick, 0)[None], 0)[0], 0)
        limit = np.maximum(SPARE ** 2 * fine, best)
        new, low = pick.copy(), np.full(side.shape, np.inf)
        keep = (pick >= 0) & ~small
        for k in range(len(miss)):
            beside = ndimage.binary_dilation((pick == k) & keep, np.ones((3, 3)), 2) & small & (miss[k] <= limit) & (miss[k] < low)
            new[beside], low[beside] = k, miss[k][beside]
        pick = new
    return pick


def _ways(u, long, rng):
    """塗る所の色の向き（単位の向き）を TONES までにまとめる。違いの大きい所の向きほど重くみる"""
    some = rng.choice(len(u), min(len(u), 30000), replace=False, p=None)
    x, weight = u[some], np.minimum(long[some], 80.0) ** 2
    centers = [x[np.argmax(weight)]]
    far = ((x - centers[0]) ** 2).sum(1)
    for _ in range(TONES - 1):
        p = far * weight
        if p.sum() <= 0 or np.sqrt((p.sum() / weight.sum())) < 0.03:
            break
        centers.append(x[rng.choice(len(x), p=p / p.sum())])
        far = np.minimum(far, ((x - centers[-1]) ** 2).sum(1))
    c = np.array(centers)
    for _ in range(10):
        near = np.argmax(x @ c.T, 1)
        for k in range(len(c)):
            m = near == k
            if m.any():
                v = (x[m] * weight[m, None]).sum(0)
                c[k] = v / max(1e-6, np.linalg.norm(v))
    return c.astype(np.float32)


def _end_color(now, way, d):
    """今の見え方の真ん中から way の向きへ進んだ、0〜255 の端の色。端の色ほど薄く置けて、下が透ける"""
    middle = np.average(now, axis=0, weights=(d * d).sum(1) + 1e-3)
    room = np.where(way > 1e-4, (255 - middle) / np.maximum(way, 1e-4), np.where(way < -1e-4, -middle / np.minimum(way, -1e-4), np.inf))
    reach = max(float(room.min()), float(np.percentile(np.sqrt((d * d).sum(1)), 99)))   # 端が近くても、一番違う所へ届く色にする
    return np.clip(np.round(middle + way * reach), 0, 255).astype(np.float32)


def _pieces(label, colors, power):
    """色の番号 label（-1 は塗らない）を、JOIN までのすき間をつないだ広がりごとの Patch にする"""
    from scipy import ndimage
    out = []
    h, w = label.shape
    box = np.ones((3, 3), bool)
    for k, color in enumerate(colors):
        m = (label == k) & (power > 0)
        if not m.any():
            continue
        area = np.pad(m, JOIN + 1)
        area = ndimage.binary_erosion(ndimage.binary_dilation(area, box, JOIN), box, JOIN)[JOIN + 1:-JOIN - 1, JOIN + 1:-JOIN - 1] | m
        lab, _n = ndimage.label(area, box)
        for i, cut in enumerate(ndimage.find_objects(lab), 1):
            mine = lab[cut] == i
            out.append(Patch(color, cut[0].start, cut[1].start, np.where(mine & m[cut], power[cut], 0).astype(np.uint8), mine))
    return out
