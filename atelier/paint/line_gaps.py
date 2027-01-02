"""清書の線の切れと段差を、線で囲まれた面が漏れる所から見つけ、その 1 本だけを直す線の道を作る。

トーンは線で囲まれた面に貼るので、線が切れていると隣の面まで貼ってしまう。人もここで線の抜けに気づき、ペンで 1 本つないでから貼る。
見るのは清書のレイヤーの線だけで、完成の絵とは比べない（完成の絵にも崩れはあるので、正しい物として扱わない）。

- 切れ: 同じ向きに向かい合う 2 つの線の端で、つなぐと両脇が別の面に分かれる所（面が漏れている所）。
  どちらの端も細らずに終わっていて真っすぐ向かい合う短い切れは、面の中の線でも切れとみる
- 突き当たりの切れ: 細らずに終わった端の先に別の線があり、つなぐと面が分かれる所
- 段差: 1 本の線が、短い間に横へずれている所（つながったままの物も、離れている物も）
- 意図で開いた線: 髪の先・布のひだの端のように、先が細って終わり、向かい合う端の無い線。つないでも面が分かれない線。どちらも直さない

値はどれも私の推測で、わざと切った線・ずらした線と、人物・動物・室内・車の清書で見て決めた。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

INK = 100           # 線とみる濃さ（0〜255）
REACH = 0.025       # 切れとみて探す長さの上限（絵の短い辺に対する割合）
REACH_LEAST = 10.0  # 同じ上限の、小さい絵での値（画素）
BACK = 14           # 線の端の向きと太さを読む、端から戻る長さ（画素）
FACE = 32.0         # 向かい合う端の向きの、つなぐ道からの外れの上限（度）
SIDE_REACH = 0.6    # 突き当たりを探す長さ（REACH に対する割合）
OVERLAP = 6         # つなぐ線を、残っている線に重ねる長さの上限（画素。長く重ねると、そこだけ太く濃く見える）
FORK = 4            # 芯の枝とみる長さ（画素）
BLUNT = 0.8         # 端のすぐ手前の濃さが、奥の濃さのこの割合以上なら、細らずに終わった端とみる
FAINT = 40          # 切れの間に、これより濃い線が続いていれば、薄いだけでつながった線とみる（0〜255。直さず、面だけを分ける）
OPEN_REACH = 7.0    # 先の細った端が、これより離れていればつながない（画素。髪の先や、布のひだの端）
PLAIN = (9.0, 24.0) # 面が漏れなくても切れとみる、隙間の長さ（画素）と向きの外れ（度）の上限
PLAIN_LONG = 14     # 同じく、両側の線の長さの下限（点線・縫い目をつながない）
SIDE_LEAST = 24     # 分かれた面とみる広さの下限（画素）
SIDE_TOUCH = 120    # 同じく、突き当たりの切れで（小さな隙間を閉じるだけの線は足さない）
STEP = 1.5          # 段差とみる、横のずれの下限（画素）
STEP_MOST = 5.5     # 同じく上限（これより離れた線は、並んで走る別の線）
STEP_TURN = 28.0    # 段差の両側の線の向きの差の上限（度）
STEP_JUMP = (0.55, 1.25)   # 段差とみる、1 画素進む間の線の中心の跳び（ずれに対する割合と、画素）。手で引いた波は、もっとゆるく動く
EASE = 8            # 段差をならす、段の両側の長さ（画素）


@dataclass
class Gap:
    """直す 1 か所"""
    kind: str                # 切れ・突き当たり・段差
    at: tuple                # 真ん中 (x, y)
    size: float              # 切れの長さ、または段のずれ（画素）
    path: np.ndarray         # つなぐ線の道 (N, 2)
    width: float             # つなぐ線の太さ（画素）
    color: tuple             # つなぐ線の色
    erase: list = field(default_factory=list)   # 先に消す、間違いの線の道 [(N, 2)]（段差だけ）
    leaked: bool = False     # 面が漏れていたか


NEXT = ((0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1))


def _around(core):
    from scipy import ndimage
    return ndimage.convolve(core.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") * core - core


def _without_forks(core):
    """太い線の四角い端では、芯が 2 つの角へ枝分かれする。その短い枝を外し、端を線の真ん中に 1 つだけ残す"""
    from skimage.morphology import skeletonize
    core = core.copy()
    h, w = core.shape
    around = _around(core)
    for y, x in zip(*np.nonzero(core & (around == 1))):
        way = [(int(y), int(x))]
        while len(way) <= FORK:
            y, x = way[-1]
            near = [(y + dy, x + dx) for dy, dx in NEXT if 0 <= y + dy < h and 0 <= x + dx < w and core[y + dy, x + dx]
                    and (y + dy, x + dx) not in way]
            if not near:
                break   # 枝ではなく、離れた短い線
            if len(near) > 1 or around[near[0]] > 2:
                for at in way:
                    core[at] = False
                break
            way.append(near[0])
    return skeletonize(core)


class _Lines:
    """清書の線の濃さから読んだ、線の芯・端・道"""

    def __init__(self, alpha):
        from scipy import ndimage
        from skimage.morphology import skeletonize
        self.alpha = np.asarray(alpha, np.uint8)
        self.ink = self.alpha >= INK
        self.h, self.w = self.ink.shape
        self.core = _without_forks(skeletonize(self.ink))
        self.around = _around(self.core)
        self.mass = ndimage.uniform_filter(self.alpha.astype(np.float32) / 255.0, 5, mode="constant") * 25.0
        self.tip = ndimage.uniform_filter(self.alpha.astype(np.float32) / 255.0, 3, mode="constant") * 9.0
        self.ends = [e for e in (self._end(int(y), int(x)) for y, x in zip(*np.nonzero(self.core & (self.around == 1)))) if e is not None]

    def walk(self, y, x, most):
        """端 (y, x) から芯をたどった道 [(x, y)]。枝分かれか most まで"""
        out, seen = [(x, y)], {(y, x)}
        while len(out) < most:
            near = [(y + dy, x + dx) for dy, dx in NEXT
                    if 0 <= y + dy < self.h and 0 <= x + dx < self.w and self.core[y + dy, x + dx] and (y + dy, x + dx) not in seen]
            if not near or (len(near) > 1 and len(out) > 2 and self.around[y, x] > 2):
                break
            y, x = near[0]
            seen.update(near)
            out.append((x, y))
        return out

    def _end(self, y, x):
        way = np.array(self.walk(y, x, 3 * BACK), np.float64)
        if len(way) < 5:
            return None   # 点。線の端ではない
        some = way[:BACK]
        far = some[len(some) // 2:].mean(0)
        toward = some[:max(2, len(some) // 3)].mean(0) - far
        toward /= max(np.hypot(*toward), 1e-6)
        mass = self.mass[some[:, 1].astype(int), some[:, 0].astype(int)]
        deep = float(np.median(mass[len(mass) // 2:]))
        tip = self.tip[some[:, 1].astype(int), some[:, 0].astype(int)]
        solid = np.flatnonzero(mass >= 0.85 * deep)
        return {"at": way[0], "toward": toward, "way": way, "blunt": float(tip[1:3].max()) >= BLUNT * float(np.median(tip[len(tip) // 2:])),
                "firm": int(np.clip(solid[0] if len(solid) else 3, 3, OVERLAP)), "width": self.width(some[len(some) // 3:], toward)}

    def width(self, points, toward):
        """道の点での線の太さ（画素）。5 画素四方の濃さの和を、中を通る線の長さで割る"""
        m = self.mass[points[:, 1].astype(int), points[:, 0].astype(int)]
        return float(np.clip(np.percentile(m, 35) * max(abs(toward[0]), abs(toward[1])) / 5.0, 1.0, 8.0))


def find(rgba) -> list:
    """清書のレイヤー（RGBA）から、直す所 [Gap] を描く順（近い物から）に返す"""
    rgba = np.asarray(rgba)
    lines = _Lines(rgba[..., 3])
    if not lines.ink.any():
        return []
    reach = max(REACH_LEAST, REACH * min(lines.h, lines.w))
    steps = _apart_steps(lines) + _joined_steps(lines)
    taken = [s for s in steps]
    some = [g for g in _facing(lines, reach) + _touching(lines, reach * SIDE_REACH)
            if all(np.hypot(g["at"][0] - s["at"][0], g["at"][1] - s["at"][1]) > EASE for s in taken)]
    some = _one_each(some)
    _leaks(lines, some)
    out = steps + [g for g in some if (g["leaked"] or g["plain"]) and not _goes_on(lines, g)]
    for g in out:
        g["color"] = _color(rgba, g["path"])
    return _in_turn([Gap(g["kind"], tuple(float(v) for v in g["at"]), float(g["size"]), g["path"], g["width"], g["color"],
                         g.get("erase", []), bool(g.get("leaked"))) for g in out])


def _goes_on(lines, g):
    """切れとみた所に、薄い線が続いているか"""
    from scipy import ndimage
    s = np.linspace(-0.25, 0.25, 5) * g["size"]   # 両端の線のにじみに掛からない、真ん中の半分だけを見る
    u = np.asarray(g["cross"])
    at = np.asarray(g["at"]) + s[:, None, None] * u + np.array([-1.5, 0, 1.5])[None, :, None] * np.array([-u[1], u[0]])
    a = ndimage.map_coordinates(lines.alpha.astype(np.float32), [at[..., 1], at[..., 0]], order=1)
    return bool(a.max(1).min() >= FAINT)


def _angle(a, b):
    return float(np.degrees(np.arccos(np.clip(a @ b, -1, 1))))


def _bend(p, tp, q, tq, n=None):
    """p を tp の向きに出て、q へ tq の向きに入る、なめらかな道"""
    size = float(np.hypot(*(q - p)))
    t = np.linspace(0, 1, n or max(4, int(size) + 2))[:, None]
    return ((2 * t ** 3 - 3 * t ** 2 + 1) * p + (t ** 3 - 2 * t ** 2 + t) * tp * size
            + (-2 * t ** 3 + 3 * t ** 2) * q + (t ** 3 - t ** 2) * tq * size)


def _facing(lines, reach):
    """向かい合う 2 つの端"""
    from scipy.spatial import cKDTree
    ends = lines.ends
    if len(ends) < 2:
        return []
    out = []
    for i, j in cKDTree([e["at"] for e in ends]).query_pairs(reach):
        a, b = ends[i], ends[j]
        v = b["at"] - a["at"]
        size = float(np.hypot(*v))
        if size < 1.0 or any((b["way"] == a["way"][-1]).all(1)) and len(a["way"]) < 3 * BACK:
            continue   # 1 本の短い線の両端
        u = v / size
        off = max(_angle(a["toward"], u), _angle(b["toward"], -u))
        turn = _angle(a["toward"], -b["toward"])
        if off > FACE + 20 * max(0.0, 1 - size / 6) or turn > 50:   # 近い端どうしは、画素の刻みで向きが揺れる
            continue
        if size > OPEN_REACH and not (a["blunt"] and b["blunt"]):
            continue   # 先の細る線は、そこで終わらせるつもりで引いた線
        p, q = a["way"][min(a["firm"], len(a["way"]) - 1)], b["way"][min(b["firm"], len(b["way"]) - 1)]
        plain = (size <= PLAIN[0] and off <= PLAIN[1] and a["blunt"] and b["blunt"]
                 and min(len(a["way"]), len(b["way"])) >= PLAIN_LONG)
        out.append({"kind": "切れ", "at": (a["at"] + b["at"]) / 2, "size": size, "ends": (i, j), "score": size * (1 + off / 30),
                    "path": np.concatenate([a["way"][min(a["firm"], len(a["way"]) - 1):0:-1], _bend(a["at"], a["toward"], b["at"], -b["toward"]),
                                            b["way"][1:min(b["firm"], len(b["way"]) - 1) + 1]]),
                    "cross": u, "width": (a["width"] + b["width"]) / 2, "plain": plain, "tip": (p, q)})
    return out


def _touching(lines, reach):
    """細らずに終わった端の、先にある別の線"""
    out = []
    for i, e in enumerate(lines.ends):
        if not e["blunt"] or len(e["way"]) < PLAIN_LONG:
            continue
        s = np.arange(2.0, reach + 2)
        pts = np.round(e["at"] + s[:, None] * e["toward"]).astype(int)
        ok = (pts[:, 0] >= 0) & (pts[:, 0] < lines.w) & (pts[:, 1] >= 0) & (pts[:, 1] < lines.h)
        hit = np.zeros(len(s), bool)
        hit[ok] = lines.core[pts[ok, 1], pts[ok, 0]] | lines.ink[pts[ok, 1], pts[ok, 0]]
        clear = np.flatnonzero(~hit)
        if not len(clear):
            continue
        k = np.flatnonzero(hit & (np.arange(len(s)) > clear[0]))
        if not len(k):
            continue
        q = e["at"] + (s[k[0]] + 1.0) * e["toward"]
        size = float(s[k[0]])
        out.append({"kind": "突き当たり", "at": (e["at"] + q) / 2, "size": size, "ends": (i,), "score": size * 1.5,
                    "path": np.concatenate([e["way"][min(e["firm"], len(e["way"]) - 1):0:-1],
                                            e["at"] + np.linspace(0, 1, max(3, int(size)))[:, None] * (q - e["at"])]),
                    "cross": e["toward"], "width": e["width"], "plain": False})
    return out


def _one_each(some):
    """1 つの端は 1 回だけつなぐ。近くて真っすぐな物から"""
    used, out = set(), []
    for g in sorted(some, key=lambda g: g["score"]):
        if not used & set(g["ends"]):
            used |= set(g["ends"])
            out.append(g)
    return out


def _leaks(lines, some):
    """全部をつないだときに両脇が別の面になる所に leaked を付ける"""
    from scipy import ndimage
    if not some:
        return
    wall = lines.ink.copy()
    for g in some:
        draw_on(wall, g["path"], 2.6)
    faces, n = ndimage.label(~wall)
    area = np.bincount(faces.ravel(), minlength=n + 1)
    for g in some:
        x, y = np.asarray(g["at"])
        nx, ny = -g["cross"][1], g["cross"][0]
        sides = []
        for way in (1, -1):
            for s in np.arange(2.0, 9.0, 0.5):
                px, py = int(round(x + way * s * nx)), int(round(y + way * s * ny))
                if not (0 <= px < lines.w and 0 <= py < lines.h):
                    break
                if faces[py, px] and area[faces[py, px]] >= (SIDE_TOUCH if g["kind"] == "突き当たり" else SIDE_LEAST):
                    sides.append(int(faces[py, px]))
                    break
        g["leaked"] = len(sides) == 2 and sides[0] != sides[1]


def draw_on(mask, path, width):
    """bool の mask に、太さ width の道を引く（書き換える）"""
    from PIL import Image, ImageDraw
    x0, y0 = np.floor(path.min(0) - width - 1).astype(int)
    x1, y1 = np.ceil(path.max(0) + width + 2).astype(int)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(mask.shape[1], x1), min(mask.shape[0], y1)
    if x1 <= x0 or y1 <= y0:
        return
    img = Image.new("L", (int(x1 - x0), int(y1 - y0)))
    ImageDraw.Draw(img).line([(float(x - x0), float(y - y0)) for x, y in path], fill=1, width=max(1, int(round(width))), joint="curve")
    mask[y0:y1, x0:x1] |= np.asarray(img) > 0


def _step(lines, a, ta, b, tb, at, width):
    """段の両側の点 a・b（ならし終える所）と進む向きから、直す 1 か所"""
    return {"kind": "段差", "at": at, "path": _bend(a, ta, b, tb, 14), "width": width, "plain": True, "leaked": False}


def _apart_steps(lines):
    """離れた段差: 同じ向きの 2 つの端が、横にずれて並ぶ所"""
    from scipy.spatial import cKDTree
    ends = lines.ends
    if len(ends) < 2:
        return []
    got = []
    for i, j in cKDTree([e["at"] for e in ends]).query_pairs(STEP_MOST + 5):
        a, b = ends[i], ends[j]
        if min(len(a["way"]), len(b["way"])) < PLAIN_LONG or not (a["blunt"] and b["blunt"]):
            continue
        if _angle(a["toward"], -b["toward"]) > STEP_TURN:
            continue
        u = a["toward"] - b["toward"]
        u /= np.hypot(*u)
        v = b["at"] - a["at"]
        along, side = float(v @ u), abs(float(v[0] * u[1] - v[1] * u[0]))
        if not (STEP <= side <= STEP_MOST and -8 <= along <= 5) or side < 0.45 * along:
            continue
        got.append((side + abs(along), i, j, side))
    out, used = [], set()
    for _s, i, j, side in sorted(got):
        if used & {i, j}:
            continue
        used |= {i, j}
        a, b = ends[i], ends[j]
        ka, kb = min(EASE + 2, len(a["way"]) - 1), min(EASE + 2, len(b["way"]) - 1)
        g = _step(lines, a["way"][ka], a["toward"], b["way"][kb], -b["toward"], (a["at"] + b["at"]) / 2, (a["width"] + b["width"]) / 2)
        reach = lambda e, k: np.concatenate([[e["at"] + 1.5 * e["toward"]], e["way"][:k]])   # noqa: E731
        g.update(size=side, ends=(i, j), erase=[reach(a, ka), reach(b, kb)])
        out.append(g)
    return out


def _chains(lines):
    """芯を枝分かれで切った道 [(N, 2)]"""
    from scipy import ndimage
    plain = lines.core & (lines.around <= 2)
    lab, n = ndimage.label(plain, np.ones((3, 3)))
    size = np.bincount(lab.ravel(), minlength=n + 1)
    near = ndimage.convolve(plain.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") - plain
    done = set()
    starts = np.argwhere(plain & (near <= 1))
    rings = np.setdiff1d(np.arange(1, n + 1), lab[starts[:, 0], starts[:, 1]])   # 端の無い輪は、どこか 1 点から一周を読む
    if len(rings):
        flat = lab.ravel()
        order = np.argsort(flat, kind="stable")
        starts = np.concatenate([starts, np.stack(np.unravel_index(order[np.searchsorted(flat[order], rings)], lab.shape), 1)])
    for y, x in starts:
        i = int(lab[y, x])
        if i in done or size[i] < 2 * BACK:
            continue
        done.add(i)
        out, seen, y, x = [(x, y)], {(y, x)}, int(y), int(x)
        while True:
            step = next(((y + dy, x + dx) for dy, dx in NEXT
                         if 0 <= y + dy < lines.h and 0 <= x + dx < lines.w and lab[y + dy, x + dx] == i and (y + dy, x + dx) not in seen), None)
            if step is None:
                break
            y, x = step
            seen.add(step)
            out.append((x, y))
        yield np.array(out, np.float64)


def _joined_steps(lines):
    """つながった段差: 1 本の道が、真っすぐな線の途中で短い間に横へずれる所"""
    from scipy import ndimage
    out = []
    half = 3   # 向きを読む点のかたまりの半分の長さ
    for p in _chains(lines):
        if len(p) < 2 * BACK:
            continue
        c = ndimage.uniform_filter1d(p, 2 * half + 1, axis=0, mode="nearest")
        i = np.arange(BACK, len(p) - BACK)
        if not len(i):
            continue
        a1, a2, b1, b2 = c[i - 11], c[i - 5], c[i + 5], c[i + 11]
        ta, tb = a2 - a1, b2 - b1
        ta /= np.maximum(np.hypot(*ta.T), 1e-6)[:, None]
        tb /= np.maximum(np.hypot(*tb.T), 1e-6)[:, None]
        u = ta + tb
        u /= np.maximum(np.hypot(*u.T), 1e-6)[:, None]
        # 両側の線を段の所まで延ばしたときの、横のずれ
        reach = np.hypot(*(b1 - a2).T)[:, None] / 2
        v = (b1 - reach * tb) - (a2 + reach * ta)
        side = np.abs(v[:, 0] * u[:, 1] - v[:, 1] * u[:, 0])
        # 段なら、ずれのほとんどが真ん中の短い間に入る（ゆるい S の字の線は、長い間でずれる）
        m = c[np.minimum(i + 5, len(p) - 1)] - c[i - 5]
        mid = np.abs(m[:, 0] * u[:, 1] - m[:, 1] * u[:, 0])
        inner = p[np.minimum(i + 2, len(p) - 1)] - p[i - 2]
        jump = np.abs(inner[:, 0] * u[:, 1] - inner[:, 1] * u[:, 0])
        turn = np.degrees(np.arccos(np.clip((ta * tb).sum(1), -1, 1)))
        good = (side >= STEP + 0.2) & (side <= STEP_MOST) & (turn <= STEP_TURN) & (jump >= 0.6 * side) & (mid >= 0.6 * side)
        while good.any():
            k = int(np.argmax(np.where(good, jump - 0.05 * turn, -1)))
            at = i[k]
            good &= np.abs(i - at) > BACK
            if not _jumps(lines, p[at], u[k], float(side[k])):
                continue
            lo, hi = max(0, at - EASE - 2), min(len(p) - 1, at + EASE + 2)
            width = min(lines.width(p[lo:at - 1], u[k]), lines.width(p[at + 2:hi + 1], u[k]))
            g = _step(lines, p[lo], ta[k], p[hi], tb[k], p[at], width)
            g.update(size=float(side[k]), ends=(), erase=[p[lo + 1:hi]])
            out.append(g)
    return out


def _jumps(lines, at, u, side):
    """線の真ん中が、1 画素進む間に跳んでいるか。芯の道は太さの分だけ段をならして見せるので、線の画素そのもので見る"""
    from scipy import ndimage
    n = np.array([-u[1], u[0]])
    s, v = np.arange(-5.0, 5.5), np.arange(-7.0, 7.5, 0.5)
    pts = at[:, None, None] + u[:, None, None] * s[None, :, None] + n[:, None, None] * v[None, None, :]
    a = ndimage.map_coordinates(lines.alpha.astype(np.float32), [pts[1], pts[0]], order=1)
    centers, last = [], 0.0
    for row in a:   # 隣の線を混ぜないよう、前の位置から続く 1 本だけを見る
        on = row >= INK * 0.6
        lab, k = ndimage.label(on)
        if not k:
            centers.append(np.nan)
            continue
        mids = ndimage.center_of_mass(row, lab, np.arange(1, k + 1))
        mids = np.array([m[0] for m in mids]) * 0.5 + v[0]
        last = float(mids[np.argmin(np.abs(mids - last))])
        centers.append(last)
    jump = np.abs(np.diff(centers))
    return bool(np.nanmax(jump) >= max(STEP_JUMP[0] * side, STEP_JUMP[1])) if np.isfinite(jump).any() else False


def _color(rgba, path):
    """道が通る線の、紙の上での見た目の色。薄い線につなぐ所だけが濃く見えないように、線の濃さも合わせる"""
    h, w = rgba.shape[:2]
    some = []
    for x, y in np.round(path).astype(int):
        near = rgba[max(0, y - 1):min(h, y + 2), max(0, x - 1):min(w, x + 2)].reshape(-1, 4)
        if len(near):
            some.append(near[near[:, 3].argmax()])
    some = np.array([v for v in some if v[3] >= INK], np.float64).reshape(-1, 4)
    if not len(some):
        return 24, 22, 26
    r, g, b, a = np.median(some, axis=0)
    return tuple(int(round(v * a / 255 + 255 - a)) for v in (r, g, b))


def _in_turn(gaps):
    """近い所から順に"""
    out, at, left = [], (0.0, 0.0), list(gaps)
    while left:
        g = min(left, key=lambda g: np.hypot(g.at[0] - at[0], g.at[1] - at[1]))
        left.remove(g)
        out.append(g)
        at = g.at
    return out


def with_mends(alpha, gaps):
    """直したあとの線の画素（bool）。トーンの面は、この線で分ける"""
    ink = np.asarray(alpha) >= INK
    for g in gaps:
        draw_on(ink, g.path, max(2.0, g.width))
    return ink


def ops(gap) -> list:
    """直す 1 か所の、道具の操作。段差は、間違いの線の端だけを線の太さの消しゴムで消してから、つなぐ 1 本を引く"""
    from atelier.paint.tool_ops import Op
    out = [Op("eraser", (0, 0, 0), gap.width + 2.0, p, np.ones(len(p)), "erase", lead=20.0) for p in gap.erase if len(p) > 1]
    return out + [Op("gpen", gap.color, gap.width, gap.path, np.ones(len(gap.path)), "line", lead=20.0)]
