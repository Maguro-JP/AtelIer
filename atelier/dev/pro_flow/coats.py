"""工程の絵 1 枚を、筆の置く色と所（Patch）の並びに分ける計算。画面も絵の模型も使わない。

前の筆は、1 本の中のどの画素にも同じ濃さで色を置いた。元の絵のなだらかな変化も縁のにじみも、色の違う点と帯を継いで真似るので、
仕上げだけで 13 万本を超え、色の数が半分になり、手と髪が粗く見えた。
ここでは本物の筆と同じく、1 本に 1 色のまま、置く濃さ（筆圧・穂先のにじみ）だけを場所で変える。今の見え方と行き先の間を通る色を 1 つ選べば、
細い線の縁も、頬の赤みのぼけも、濃さの違いだけで出せる。

- cover: 紙と下の絵を覆う絵の具。面ごとに 1 色で塗ってから、面の中の変化を、薄い膜を 1 回重ねてぼかす
- light: 黒と白だけの膜（影・明暗。色みを変えない）
- film: 色のある薄い膜（細部・ハイライト・描き足し）。絵の具は、その場所の違いに合う物を選ぶ
- glaze: 仕上げ。film と同じ膜を、絵全体の小さな違いを合わせるのに使う

どれも置くだけで、消す・戻す・薄くする操作は無い。値はどれも私の推測で、人物と室内の絵で見て決めた。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

W8 = np.array([0.299, 0.587, 0.114], np.float32)
APART = 12.0       # cover: 隣の面と 1 色にまとめない、色の差（0〜255）。これより小さい違いは、上に重ねるぼかしが受け持つ
SMALL = 1 / 1500   # cover: 1 つの面とみる広さ（絵の広さの割合）。これより狭い面ほど、差が大きくても隣とまとめる
RIM = 1            # cover: まだ塗っていない隣の面へはみ出す幅（画素）。隣の面が上から塗る。面の間に紙の筋を残さない
SPECK = 12         # 塗る所が、つながってこの画素の数より小さく、違いも SPECK_SEEN より小さければ塗らない（粒を点の筆で拾わない）
SPECK_SEEN = 24.0
SEEN = 1.0         # 膜: 見え方の変わりがこれより小さい画素には置かない（0〜255）
LAST_SEEN = 0.5    # 仕上げの膜の SEEN（1 の段が続くと、なめらかな壁に輪の形の筋が見えた）
POINT_SEEN = 12.0  # 1 色の広がりが SPECK より小さく、見え方の変わりもこれより小さければ置かない
COATS = {"cover": 1, "light": 1, "film": 2, "glaze": 2}   # 膜を重ねる回数の上限（cover は、面を塗ったあとの回数）
AGAIN = 1.5        # 膜の 2 回目で塗る所とみる違いの倍率（1 回目で合った所へ、もう一度筆を出さない）
WASH = 1.0         # 塗る所のまわりで、ならした違いがこれを超える所まで続けて塗る（濃さが 0 へ消えるまで塗り、縁に段を作らない）
WASH_FROM = 3.0    # 塗り始める所の、ならした違い（0〜255）
WASH_POINT = 9.0   # 塗り始める所の、1 画素の違い
WIDE = 4.0         # 広く続く違いをみる、ならす広さ（画素）
WIDE_SEEN = 1.0    # 広く続く違いがこれを超えれば、小さくても塗る（0〜255）
SMOOTH = 4.0       # 行き先の傾き（1 画素の色の変わり。0〜255）のならしがこれより小さい所ほど、小さい違いも塗る
SMOOTH_LEAST = 0.4 # なめらかな所で、塗る所とみる違いに掛ける倍率
GRAIN = 1.0        # film: 1 画素ごとの揺れとみる違い（0〜255）
WASH_REACH = 10    # 塗る所のまわりで、濃さを 0 へ消していく幅（画素。切れ目を見せない）
BLUR = 0.5         # cover: 面の間をぼかすときの、塗る所とみる違いの倍率（なだらかな壁では、面の色の差が 3 しか無くても輪の形の段に見えた）
PIGMENTS = (0, 64, 128, 191, 255)   # film: 絵の具を選ぶ、色の立方体の目盛り
ALIKE = 6.0        # film: 絵の具を選ぶとき、外れをならす広さ（画素）
OWN = 0.1          # film: そのとき、その画素だけの外れを足す割合
HEAVY = 8.0        # film: 絵の具を選ぶとき、違いがこれより大きい画素も、この大きさの違いとして数える（0〜255）
SKIP = 4           # film: 使う絵の具を選ぶとき、測る画素の間
TONES = 40         # film: 1 回の膜で使う絵の具の数の上限（暗くする色と明るくする色のそれぞれ）
TONE_WORTH = 0.0005 # film: 足しても外れがこの割合しか減らない絵の具は使わない
MIX = 400          # film: 絵の具を混ぜ直す、続く所の広さの下限（画素）
BROAD = 14         # film と light: 筆の通る面を、塗る所のまわりへ広げる幅（画素）
MELT = 6.0         # film: 絵の具の替わり目で、濃さを入れ替える広さ（画素）
MELT_LEAST = 0.15  # film: 受け持ちの割合がこれより小さい絵の具は置かない（同じ画素に、何色も重ねない）
FITS = 8           # film: 替わり目で、画素に合う絵の具を選ぶ強さ


@dataclass
class Patch:
    """筆で一続きに塗る 1 つの所。color は 1 色、power は画素ごとの濃さ（0 は置かない）、area は筆を運ぶ面（power の形をつないだ物）"""
    color: tuple           # (R, G, B)
    top: int               # 切り出しの上
    left: int              # 切り出しの左
    power: np.ndarray      # uint8 (h, w)
    area: np.ndarray       # bool (h, w)
    reach: float = 1.0     # 濃さ 1 段（1/255）で画面の色が変わる大きさ（0〜1）。薄い膜は太い筆で置ける
    keep: bool = False     # 小さい所も残らず塗るか（下を覆う面と描き足し。ほかの膜では、見えない点を筆で拾わない）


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


def plan(way: str, below, layer, goal, stop=lambda: None, least=1.0, core=None):
    """below（下の見え方。uint8 の RGB）の上の layer（RGBA）を、重ねた見え方が goal になるまで塗る Patch の組を順に出す。
    組の中の Patch は、色の替わり目で少し重なる。受け取った側は、塗る順に組を並べ替えてよい（layer は、次の組を求めるときに、その順で
    塗ったあとの画素に書き換える）。
    least は塗る所とみる違いの倍率。core（bool）を渡せば、その画素を真ん中にして膜を 1 回だけ重ねる（描き足し）"""
    goal = np.asarray(goal, np.float32)
    flat = layer.reshape(-1, 4)
    if way == "cover" and layer[..., 3].min() < 255:   # 途中で止めた続きなら、まだ覆っていない所を含む面だけ
        for patch in _flat(layer, goal, stop):
            yield [patch]
    fine = BLUR if way == "cover" else least
    for k in range(COATS[way] if core is None else 1):
        stop()
        now = seen(below, layer)
        got = _light(now, goal, fine, core) if way == "light" else _veil(now, goal, fine * (AGAIN if k else 1.0), stop, core)
        if core is not None:   # 違う画素に掛からない小さな端切れは、点の筆で拾わない
            got = [p for p in got if (p.power > 0).sum() >= SPECK or core[p.top:p.top + p.power.shape[0], p.left:p.left + p.power.shape[1]][p.power > 0].any()]
        if not got:
            break
        yield got
        _put(flat, layer.shape[1], got)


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
        patch = Patch(tuple(int(v) for v in c), y0, x0, np.round(power * 255).astype(np.uint8), area, keep=True)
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
def _calm(d, ease):
    """違い d（h, w, 3）から、1 画素ごとの細かい揺れ（GRAIN まで。なめらかな所は ease 倍）を除いた物。揺れまで合わせると、塗る所が 1〜4 画素の島に
    何万個も割れて、見えない点を筆で拾うことになる。はっきりした細部（GRAIN の 2 倍より大きい揺れ）と、もう合っている画素（違い 0）は
    そのまま残す"""
    from scipy import ndimage
    base = ndimage.gaussian_filter(d, (1.5, 1.5, 0))
    fine = d - base
    calm = base + fine * np.clip(np.abs(fine).max(2, keepdims=True) / (GRAIN * ease) - 1, 0, 1)
    return np.where(np.abs(d).max(2, keepdims=True) < 0.5, 0, calm)


def _washed(v, least, core=None, wide=None, ease=1.0):
    """続けて塗る所の割合（0〜1）。v は違いの大きさ（0 以上）。はっきり違う所は 1 で、そのまわりは離れるほど 0 へ消える。
    core を渡せば、その画素を塗り始める所にする（描き足し）。wide は、小さくても広く続く違いのある所で、ここも塗り始める所にする
    （残すと、塗った所との境がなめらかな壁にしみや筋になって見える）。ease は、塗る所とみる違いに掛ける、画素ごとの倍率"""
    from scipy import ndimage
    soft = ndimage.uniform_filter(v, 3)
    if core is None:
        core = (soft > WASH_FROM * least * ease) | (v > WASH_POINT * least * ease)
        lab, n = ndimage.label(core, np.ones((3, 3)))
        few = (np.bincount(lab.ravel(), minlength=n + 1) < SPECK / least) & (ndimage.maximum(v, lab, np.arange(n + 1)) < SPECK_SEEN)
        few[0] = True
        core = ~few[lab]
        if wide is not None:
            core |= wide
    if not core.any():
        return core.astype(np.float32)
    far = ndimage.distance_transform_edt(~core)
    return np.where(soft > WASH * min(least, 1.0), np.clip(1 - far / (WASH_REACH + 1), 0, 1), core).astype(np.float32) * (v > 0)


def _light(now, goal, least, core=None):
    """黒と白の膜。暗くする所は黒、明るくする所は白で、濃さだけを明るさに合わせる"""
    have, want = now @ W8, goal @ W8
    out = []
    for dark in (True, False):
        part = _washed(np.maximum(have - want if dark else want - have, 0), least, core)
        share = 1 - want / np.maximum(have, 1) if dark else (want - have) / np.maximum(255 - have, 1)
        power = np.round(np.clip(share, 0, 1) * part * 255)
        out += _pieces((0, 0, 0) if dark else (255, 255, 255), power, np.abs(have - want) * part, points=core is not None)
    return out


def _pigments():
    """選べる絵の具。0〜255 の色の立方体の、面の上に並べた色。今の見え方から遠い色ほど薄く置けて、下が透ける"""
    grid = np.stack(np.meshgrid(*[PIGMENTS] * 3, indexing="ij"), -1).reshape(-1, 3)
    return grid[((grid == 0) | (grid == 255)).any(1)].astype(np.float32)


def _veil(now, goal, least, stop, core=None):
    """色のある薄い膜。1 つの画素には 1 色だけを、行き先に一番近くなる濃さで置く。
    絵の具は、まわりとならした外れが一番小さい物を場所ごとに選ぶので、色の替わる所が細切れにならない。替わり目では、両側の色の濃さを
    だんだんに入れ替える（段を見せない）。色みを絵全体で 2 つの向きに分けて順に重ねると、赤い布のような隅の色が合わずに鈍った"""
    from scipy import ndimage
    d = goal - now
    wide, ease = None, 1.0
    if core is None:
        # なめらかな所では、込み入った所なら見えない 3〜4 の違いも、面の継ぎ目の細い筋になって見える
        slope = np.sqrt(sum(ndimage.gaussian_gradient_magnitude(goal[..., c], 1.0) ** 2 for c in range(3)))
        ease = np.clip(ndimage.gaussian_filter(slope, 3) / SMOOTH, SMOOTH_LEAST, 1).astype(np.float32)
        d = _calm(d, ease[..., None])
        wide = np.abs(ndimage.gaussian_filter(d, (WIDE, WIDE, 0))).max(2) > WIDE_SEEN * max(least, 1.0)
    wash = _washed(np.abs(d).max(2), least, core, wide, ease)
    if not wash.any():
        return []
    d *= wash[..., None]
    lum = d @ W8   # 画素ごとに分ける（まわりとならして分けると、面の継ぎ目の画素が逆の向きになって塗れず、細い筋が残った）
    out = []
    for dark in (True, False):
        side = (wash > 0) & ((lum < 0) if dark else (lum >= 0))
        if not side.any():
            continue
        rows, cols = np.nonzero(side.any(1))[0], np.nonzero(side.any(0))[0]
        cut = np.s_[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
        out += _one_side(now[cut], d[cut], side[cut], (rows[0], cols[0]), stop, core is not None, LAST_SEEN if least == 1.0 and core is None else SEEN)
    return out


def _one_side(now, d, side, at, stop, points, faint):
    from scipy import ndimage
    colors, pick = _mixed(*_palette(now, d, side, stop), now, d, stop)
    # 色ごとの受け持ちを、にじんだ境で分ける。にじむ先でも、その画素に合わない色は置かない（物の縁に、隣の物の色がにじんで出る）
    full = np.maximum((d * d).sum(2), 1e-6)
    whole, some = np.full(side.shape, 1e-6, np.float32), []
    r = int(np.ceil(2 * MELT))
    for k, box in enumerate(ndimage.find_objects(pick + 1)):
        if box is None:
            continue
        cut = tuple(slice(max(0, b.start - r), min(n, b.stop + r)) for b, n in zip(box, side.shape))
        to = colors[k] - now[cut]
        got, long = (d[cut] * to).sum(2), np.maximum((to * to).sum(2), 1.0)
        a = np.clip(got / long, 0, 1)
        fit = np.clip((2 * a * got - a * a * long) / full[cut], 0, 1)   # 塗ると減る違いの割合（1 なら、ぴったり合う）
        part = (ndimage.gaussian_filter((pick[cut] == k).astype(np.float32), MELT, truncate=2.0) * fit ** FITS * side[cut]).astype(np.float32)
        whole[cut] += part
        some.append((k, cut, part, a.astype(np.float32), np.abs(to).max(2)))
    # 1 つの画素に置くのは、受け持ちの大きい 2 色まで。残りで分け直す
    first, second = np.zeros(side.shape, np.float32), np.zeros(side.shape, np.float32)
    for _k, cut, part, _a, _far in some:
        second[cut] = np.maximum(second[cut], np.minimum(first[cut], part))
        first[cut] = np.maximum(first[cut], part)
    left = np.full(side.shape, 1e-6, np.float32)
    for _k, cut, part, _a, _far in some:
        part[(part < MELT_LEAST * whole[cut]) | (part < second[cut])] = 0
        left[cut] += part
    out = []
    for k, cut, part, a, far in some:
        stop()
        a = a * part / left[cut]
        out += _pieces(colors[k], np.round(a * 255).astype(np.uint8), far * a, (cut[0].start + at[0], cut[1].start + at[1]), points, faint)
    return out


def _palette(now, d, side, stop):
    """使う絵の具と、画素ごとの絵の具の番号（塗らない画素は -1）。絵の具は、外れが一番減る物から順に、減りが小さくなるまで選ぶ"""
    colors = _pigments()
    k = SKIP if side[::SKIP, ::SKIP].any() else 1
    some = np.s_[::k, ::k]   # 使う絵の具を選ぶのは、とびとびの画素で足りる
    miss, most = _misses(colors, now[some], d[some], side[some], ALIKE / k, stop)
    use, best = [], np.full(miss.shape[1], np.inf, np.float32)
    for _ in range(min(TONES, len(colors))):
        total = np.minimum(miss, best).sum(1)
        k = int(np.argmin(total))
        if use and best.sum() - total[k] < TONE_WORTH * most:
            break
        use.append(k)
        best = np.minimum(best, miss[k])
    pick = np.full(side.shape, -1, np.int32)
    pick[side] = np.argmin(_misses(colors[use], now, d, side, ALIKE, stop)[0], 0)
    return colors[use], pick


def _mixed(colors, pick, now, d, stop):
    """広く続く所ごとに、絵の具をその場所の違いの向きに合わせて混ぜ直す（目盛りの色のままだと、鮮やかな赤のように色の立方体の面に
    近い所で向きがずれ、色が鈍る）。合わせても外れが減らない所は、選んだ絵の具のまま"""
    from scipy import ndimage
    pick, colors = pick.copy(), list(colors)
    for k in range(len(colors)):
        stop()
        lab, n = ndimage.label(pick == k)
        size = np.bincount(lab.ravel(), minlength=n + 1)
        for i, cut in enumerate(ndimage.find_objects(lab), 1):
            if size[i] < MIX:
                continue
            m = lab[cut] == i
            x, e = now[cut][m], d[cut][m]
            mean = (e * np.sqrt((e * e).sum(1, keepdims=True))).mean(0)
            mean /= max(1e-6, float(np.sqrt((mean * mean).sum())))
            middle = x.mean(0)
            room = np.where(mean > 1e-4, (255 - middle) / np.maximum(mean, 1e-4), np.where(mean < -1e-4, -middle / np.minimum(mean, -1e-4), np.inf))
            c = np.round(np.clip(middle + mean * max(float(room.min()), 1.3 * float(np.percentile(np.abs(e @ mean), 99))), 0, 255)).astype(np.float32)
            if _off(c, x, e).sum() < _off(colors[k], x, e).sum():
                pick[cut][m] = len(colors)
                colors.append(c)
    return np.array(colors, np.float32), pick


def _off(c, now, d):
    """c を一番合う濃さで置いたあとに残る違い（2 乗）"""
    to = c - now
    got, long = (d * to).sum(-1), np.maximum((to * to).sum(-1), 1.0)
    a = np.clip(got / long, 0, 1)
    return np.maximum((d * d).sum(-1) - 2 * a * got + a * a * long, 0)


def _misses(colors, now, d, side, alike, stop):
    """絵の具ごと・画素ごと（side の中）の外れと、何も塗らないときの外れの和。外れは、まわりとならした物に、その画素だけの物を少し足す。
    違いの大きい縁の画素だけで絵の具が決まると、小さい違いの続く壁や手のひらの色みが漏れるので、ならす外れは HEAVY で頭打ちにする"""
    from scipy import ndimage
    full = (d * d).sum(2)
    weight = np.minimum(1.0, HEAVY ** 2 / np.maximum(full, 1e-6)) * side
    out = np.empty((len(colors), int(side.sum())), np.float32)
    for k, c in enumerate(colors):
        stop()
        off = _off(c, now, d)
        out[k] = (ndimage.gaussian_filter((off * weight).astype(np.float32), alike, truncate=2.5) + OWN * off)[side]
    return out, max(1e-6, float((full * weight).sum() + OWN * full[side].sum()))


def _pieces(color, power, change, at=(0, 0), points=False, faint=SEEN):
    """薄い膜 1 色を、つながった広がりごとの Patch にする。change は見え方の変わる大きさ（画素ごと。0〜255）。
    筆の通る面は、塗る所のまわりへ BROAD だけ広げる（濃さ 0 の所には何も置かないので、薄い膜を太い筆で一続きに置ける）。
    points なら、小さい所も置く（描き足し）"""
    from scipy import ndimage
    power = np.where(change < faint, 0, power)
    if not power.any():
        return []
    out = []
    lab, _n = ndimage.label(ndimage.distance_transform_edt(power == 0) <= BROAD, np.ones((3, 3)))
    for i, cut in enumerate(ndimage.find_objects(lab), 1):
        area = lab[cut] == i
        mine = np.where(area, power[cut], 0).astype(np.uint8)
        view = float((change[cut] * area).max())
        if not points and (mine > 0).sum() < SPECK and view < POINT_SEEN:
            continue   # 目に見えない違いを、点の筆で拾わない
        out.append(Patch(tuple(int(q) for q in color), cut[0].start + at[0], cut[1].start + at[1], mine, area, view / max(1, int(mine.max())), points))
    return out
