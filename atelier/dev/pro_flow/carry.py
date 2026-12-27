"""筆で塗る 1 つの所（coats.Patch）を、筆の運びにする計算。

広い所は太い筆で形の流れに沿って長く塗り、残りと縁を、その場の幅に合う細い筆で続けて塗り切ってから、次の所へ移る。
人の筆と同じく、1 か所ずつ・1 本に 1 色で、置いた所へは同じ所の中で二度置かない。色の濃さの入り組む所（指・目・しわ）は細い筆にする。

運びは replay_job.ReplayJob が画面でたどる形（("lift",) と ("move", (x, y, 半径), 画素の番号, 区切り, 色)）で出す。
色の 5 番目は Patch で、画素ごとの濃さを引くのに使う（brush.PatchJob）。
"""
from __future__ import annotations

import math

import numpy as np

from atelier.paint import human_paint as hp

LONG = 3.0        # この半径より太い筆だけ、長く塗る（これより細い所は、残りの形の真ん中に沿って塗る）
PLAIN = 60        # この画素の数より狭い所は、太さを選ばず、残りの真ん中に沿って塗る
NEXT = 3.0        # 太い筆の次の列の始まりが、筆の半径のこの倍より近ければ、筆を上げずに折り返す
FIT = 0.05        # 太い筆を、塗る所の割合が筆の丸の中でこれ以上の所から始める（残りを細い筆に回すと、上げ下ろしが増えて長くかかる）
KEEP = 0.05       # 太い筆のストロークを、塗る所の割合がこれを下回るまで伸ばす
SOAK = 3.0        # 筆の丸の外へ、色がにじむ幅（画素）
DOT = 4           # 塗る画素がこの数以下のストロークを、触れるだけの点とみる
DOT_SEEN = 8.0    # 点の筆で塗ってよい、見え方の変わり（0〜255。human_paint.FINISH と同じ、描き終わりに残してよい差）
HOP = 6.0         # 同じ色の次の所が、この距離（画素）より近ければ、筆を上げずに続ける
OTHER = 30.0      # 次の所を選ぶとき、違う色の所をこの距離（画素）だけ遠いとみる（色を替える回数を減らす）


def in_turn(patches, pos=None):
    """Patch を、今の筆の近くから順に塗る並び"""
    if len(patches) < 2:
        return list(patches)
    box = np.array([(p.left, p.top, p.left + p.area.shape[1] - 1, p.top + p.area.shape[0] - 1) for p in patches], np.float32)
    kinds = {}
    color = np.array([kinds.setdefault(p.color, len(kinds)) for p in patches])
    left = np.arange(len(patches))
    out, last = [], -1
    at = pos[:2] if pos is not None else (0.0, 0.0)
    while len(left):
        b = box[left]
        dx = np.maximum(np.maximum(b[:, 0] - at[0], at[0] - b[:, 2]), 0)
        dy = np.maximum(np.maximum(b[:, 1] - at[1], at[1] - b[:, 3]), 0)
        j = int(np.argmin(np.hypot(dx, dy) + OTHER * (color[left] != last)))
        i = int(left[j])
        left = np.delete(left, j)
        out.append(patches[i])
        last = color[i]
        at = (min(max(at[0], box[i, 0]), box[i, 2]), min(max(at[1], box[i, 1]), box[i, 3]))
    return out


def strokes(patch, size, pos, last, flow, stop=lambda: None):
    """patch を塗り切る運び。size は絵の (幅, 高さ)、pos は今の筆の位置、last は前に塗った色、flow(半径) は形の流れ (fx, fy)"""
    w, h = size
    ph, pw = patch.area.shape
    # 絵の端でない縁だけを、面の外とみる（絵の端まで続く面は、端の先にも続くとみる）
    pad = ((int(patch.top > 0), int(patch.top + ph < h)), (int(patch.left > 0), int(patch.left + pw < w)))
    area = np.pad(patch.area, pad)
    oy, ox = patch.top - pad[0][0], patch.left - pad[1][0]
    lh, lw = area.shape
    color = (*patch.color, 255, patch)
    broad = max(2.0, round(min(w, h) / 15))
    fine = hp.min_radius(w, h)
    here = None if pos is None else (pos[0] - ox, pos[1] - oy)
    down = last == patch.color and here is not None
    events = _paint(area, np.pad(patch.power, pad), patch.reach, broad, fine, here, down, lambda r: tuple(f[oy:oy + lh, ox:ox + lw] for f in flow(r)), stop)
    for event in _no_dots(events, np.pad(patch.power, pad), patch, pad):
        if event[0] == "lift":
            yield event
            continue
        _m, (x, y, r), idx, caps = event
        ys, xs = np.divmod(idx, lw)
        yield ("move", (x + ox, y + oy, r), (ys + oy) * w + xs + ox,
               [((a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy), q) for a, b, q in caps], color)


def _paint(area, power, reach, broad, fine, pos, down, flow, stop):
    """area を筆の通ってよい面として、power のある画素を残らず塗る運び。座標は切り出しの中。
    太い筆の段ごとに、脇に残った細い端を、そこを通った筆のにじみとして一緒に塗ってから、次の細い筆に渡す"""
    h, w = area.shape
    left = power > 0          # まだ塗っていない画素
    out = []
    room = None
    if int(area.sum()) >= PLAIN:
        room = hp._inside_dist(area, broad)
        if room.max() > LONG:
            # 見え方の変わりの入り組む所ほど細い筆にする。太い筆が、指や目の形を一度に出さない
            room = np.minimum(room, hp._detail_cap(np.repeat((power * reach)[..., None], 3, 2), broad, fine))
        most = float(room.max())
        for r in hp._ladder(broad, fine):   # 段はどの所でも同じにする（形の流れの計算を使い回す）
            if r > most:
                continue
            if r <= LONG:
                break
            stop()
            some = []
            for event in _long(left, r, room, flow(r), pos, not down):
                if event[0] == "move":
                    pos, down = event[1][:2], True
                some.append(event)
            _soak(some, left, w)
            out += some
    ys, xs = np.nonzero(left)
    out += _rest(left, ys, xs, fine, max(fine, hp.MEND * broad), room, pos, down)
    return out


def _soak(events, left, w):
    """left の画素のうち、events の筆が塗った所のすぐ脇の物を、その筆の区切りに足す（events と left を書き換える）。
    筆圧で細った入りと抜きの脇や、列と列の間には 1〜4 画素の端が残る。それを 1 つずつ細い筆で拾うと、触れるだけの点の筆になる。
    本物の筆は穂先の外へ少しにじむので、にじむ幅（SOAK）までは同じ 1 本で塗る"""
    from scipy import ndimage
    if not left.any():
        return
    owner = np.full(left.size, -1, np.int32)
    for i, e in enumerate(events):
        if e[0] == "move" and len(e[2]):
            owner[e[2]] = i
    if owner.max() < 0:
        return
    far, near = ndimage.distance_transform_edt(owner.reshape(left.shape) < 0, return_indices=True)
    ys, xs = np.nonzero(left & (far <= SOAK))
    if not len(ys):
        return
    left[ys, xs] = False
    who = owner[near[0, ys, xs] * w + near[1, ys, xs]]
    order = np.argsort(who, kind="stable")
    who, idx = who[order], (ys * w + xs)[order]
    cuts = np.nonzero(np.diff(who))[0] + 1
    for i, more in zip(who[np.r_[0, cuts]], np.split(idx, cuts)):
        e = events[i]
        events[i] = (*e[:2], np.concatenate([e[2], more]), *e[3:])


def _no_dots(events, power, patch, pad):
    """触れるだけの点の筆（DOT 画素以下のストローク）を減らした運び。脇を塗った筆があれば、その筆のにじみに入れる。
    離れた点で、見え方が DOT_SEEN も変わらない物は出さず、patch.power からも外す（次の膜は、塗っていない物として見る）。
    はっきり見える点（瞳の光・石の目地の切れ端）と、残らず塗る所（patch.keep）の点は残す"""
    starts = [0] + [i for i, e in enumerate(events) if e[0] == "lift" and i] + [len(events)]
    some = [slice(a, b) for a, b in zip(starts, starts[1:]) if b > a]
    dots = [g for g in some if sum(len(e[2]) for e in events[g] if e[0] == "move") <= DOT]
    if not dots:
        return events
    was, left = {}, np.zeros(power.shape, bool)
    for g in dots:   # 点の筆の画素をいったん外し、脇の筆に入る物を入れてから、残りを戻す
        was[g.start] = events[g]
        for i, e in enumerate(events[g], g.start):
            if e[0] == "move":
                left.reshape(-1)[e[2]] = True
                events[i] = (*e[:2], e[2][:0], e[3])
    _soak(events, left, power.shape[1])
    flat, out = left.reshape(-1), []
    for g in some:
        if g.start not in was:
            out += events[g]
            continue
        back = [e if e[0] == "lift" else (*e[:2], e[2][flat[e[2]]], e[3]) for e in was[g.start]]
        idx = np.concatenate([e[2] for e in back if e[0] == "move"] or [np.zeros(0, np.int64)])
        if not len(idx):
            continue
        if patch.keep or power.reshape(-1)[idx].max() * patch.reach >= DOT_SEEN:
            out += back
            continue
        ys, xs = np.divmod(idx, power.shape[1])
        patch.power[ys - pad[0][0], xs - pad[1][0]] = 0
    return out


def _long(left, r, room, flow, pos, lift):
    """半径 r の筆が収まる所を、形の流れに沿って長く塗る運び。lift は、始めに筆を上げて運ぶか。
    隣の列へは筆を上げずに折り返す（列ごとに上げ下ろしすると、塗る時間の 4 分の 1 が上げ下ろしになった）"""
    h, w = left.shape
    fits = room >= r
    fit = hp._blur(left.astype(np.float32), max(1, int(round(r * 0.7))))
    ys, xs = np.nonzero(left & fits & (fit >= FIT))
    if not len(ys):
        return
    cell = max(1, int(round(r)))
    key = (ys // cell) * (w // cell + 2) + xs // cell
    order = np.lexsort((-fit[ys, xs], key))
    _u, first = np.unique(key[order], return_index=True)
    cx, cy = xs[order[first]], ys[order[first]]
    rest = np.arange(len(cx))
    none = np.zeros((h, w), bool)
    ink = (0, 0, 0)
    while len(rest):
        j = int(rest[np.argmin((cx[rest] - pos[0]) ** 2 + (cy[rest] - pos[1]) ** 2)]) if pos is not None else int(rest[0])
        rest = rest[rest != j]
        if not left[cy[j], cx[j]]:
            continue
        # 流れの両方へ伸ばす（片方だけだと、後ろ半分へ戻る短い筆が要る）
        fx, fy = flow
        one = hp._face_path(int(cx[j]), int(cy[j]), r, fits, fx, fy, w, h, fit, KEEP, none)
        two = hp._face_path(int(cx[j]), int(cy[j]), r, fits, -fx, -fy, w, h, fit, KEEP, none)
        pts = two[:0:-1] + one
        if pos is not None and math.dist(pos, pts[-1]) < math.dist(pos, pts[0]):
            pts.reverse()
        events = [e[:4] for e in hp._lay(pts, r, ink, left, w, h, radii=hp._pressed(pts, r))]
        while len(events) > 1 and not len(events[-1][2]):
            events.pop()
        if not any(len(e[2]) for e in events):
            continue
        if pos is None or lift or math.dist(pos, events[0][1][:2]) > NEXT * r:
            if pos is not None:
                yield ("lift",)
            lift = False
        yield from events
        pos = events[-1][1][:2]


def _nearest_first(xs, ys, start):
    """点を、start から、まだ通っていない一番近い点へ順にたどる並び"""
    left = np.stack([xs, ys], 1).astype(np.int64)
    at = left[0] if start is None else np.array(start)
    while len(left):
        j = int(np.argmin(((left - at) ** 2).sum(1)))
        at = left[j].copy()
        left[j] = left[-1]
        left = left[:-1]
        yield int(at[0]), int(at[1])


def _rest(left, ys, xs, fine, thick, room, pos, down):
    """left の残りを、残りの形の真ん中に沿って塗り切る運び。つながった残りごとに塗り切ってから、近い次の残りへ移る。
    筆の太さは、その場の残りの幅に合わせる"""
    from scipy import ndimage
    if not len(ys):
        return
    h, w = left.shape
    was = fine
    lab, n = ndimage.label(left, np.ones((3, 3)))
    cuts = ndimage.find_objects(lab)
    box = np.array([(c[1].start, c[0].start, c[1].stop - 1, c[0].stop - 1) for c in cuts], np.float32)
    todo = list(range(n))
    while todo:
        j = 0
        if pos is not None and len(todo) > 1:
            b = box[todo]
            j = int(np.argmin(np.hypot(np.maximum(np.maximum(b[:, 0] - pos[0], pos[0] - b[:, 2]), 0),
                                       np.maximum(np.maximum(b[:, 1] - pos[1], pos[1] - b[:, 3]), 0))))
        i = todo.pop(j)
        cy, cx = cuts[i]
        # 絵の端は面の端とみない（切り出しの端が絵の端の所だけ。_inside_dist が端を外とみない）
        pad = ((int(cy.start > 0), int(cy.stop < h)), (int(cx.start > 0), int(cx.stop < w)))
        mine = np.pad(lab[cy, cx] == i + 1, pad)
        oy, ox = cy.start - pad[0][0], cx.start - pad[1][0]
        while True:
            a, b = np.nonzero(mine)
            keep = left[a + oy, b + ox]
            mine[a[~keep], b[~keep]] = False
            a, b = a[keep], b[keep]
            if not len(a):
                break
            d = hp._inside_dist(mine, thick)
            near = d[a, b] >= ndimage.maximum_filter(d, 3)[a, b]
            pa, pb, pd = a[near], b[near], d[a[near], b[near]]
            size = np.minimum(1.5 * pd, pd + 0.5)
            if room is not None:
                size = np.maximum(size, room[pa + oy, pb + ox])   # 脇は塗り終えた同じ色なので、面に収まる太さで通ってよい
            size = np.clip(size, fine, thick)
            step = np.maximum(1, np.floor(size)).astype(np.int64)
            cell = (pa // step) * (mine.shape[1] + 1) + pb // step + step * (mine.shape[0] + 2) * (mine.shape[1] + 2)
            order = np.lexsort((-pd, cell))
            _u, first = np.unique(cell[order], return_index=True)
            pts = order[first]
            radii = dict(zip(zip((pb[pts] + ox).tolist(), (pa[pts] + oy).tolist()), size[pts].tolist()))
            for x, y in _nearest_first(pb[pts] + ox, pa[pts] + oy, pos):
                r = radii[(x, y)]
                if pos is None or not down or math.dist(pos, (x, y)) > max(HOP, thick * hp.REACH * 0.5):
                    if pos is not None:
                        yield ("lift",)
                    idx = hp._seg(left, (x, y), (x, y), r, w, h)
                    yield ("move", (float(x), float(y), float(r)), idx, [((x, y), (x, y), float(r))] if len(idx) else [])
                    pos, down, was = (float(x), float(y)), True, r
                    continue
                gap = math.dist(pos, (x, y))
                k = max(1, int(math.ceil(gap / (0.9 * min(r, max(was, fine))))))
                (sx, sy), sr = pos, was
                for q in range(1, k + 1):
                    px, py, pr = sx + (x - sx) * q / k, sy + (y - sy) * q / k, sr + (r - sr) * q / k
                    rs = 0.5 * (was + pr)
                    idx = hp._seg(left, pos, (px, py), rs, w, h)
                    yield ("move", (px, py, float(pr)), idx, [(pos, (px, py), float(rs))] if len(idx) else [])
                    pos, was = (px, py), pr
