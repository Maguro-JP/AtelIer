"""工程の絵 1 枚を、筆の跡（marks.Mark）の並びに分ける計算。画面も絵の模型も使わない。

前の筆は、画素ごとの濃さに行き先を写していた。どんな通り道でも完成の絵が浮き出るので、点と、形に関係の無い太い筆ばかりになった。
ここでは 1 本ごとに、通り道・太さ・1 色・薄さだけを決め、置いたら行き先にどれだけ近づくかを測って、近づく分が筆を運ぶ手間に見合う跡だけを
置く。太い筆から細い筆へ順に進み、合っている所には触れない。

- cover: 紙を覆う絵の具。面ごとに、広い面は縁に沿って並べた列、細い面は形の真ん中の 1 本で塗り、そのあと film と同じ跡を重ねる
- light: 黒と白だけの膜（影・明暗。色みを変えない）。膜のある所の中だけを通る
- film: 色のある跡（細部・ハイライト・描き足し・仕上げ）

どれも置くだけで、消す・戻す・薄くする操作は無い。値はどれも私の推測で、人物・室内・動物の絵で見て決めた。
"""
from __future__ import annotations

import numpy as np

from atelier.dev.pro_flow import marks
from atelier.dev.pro_flow.marks import Mark

W8 = np.array([0.299, 0.587, 0.114], np.float32)
BROAD = 1 / 20     # 一番太い筆の半径（絵の短い辺に対する割合）
THIN = 0.75        # 一番細い筆の半径（human_paint.min_radius に対する割合）
DOWN = 0.5         # 次の細さの筆の、前の筆に対する割合
TURNS = 3          # 同じ太さの筆で重ねる回数の上限
OPACITY = (0.4,)          # 絵の具の薄さ（濃いままと、この中から、1 本ごとに一番合う物を選ぶ）
SOFT = (0.3, 1.0, 2.0)    # 筆の縁のぼけ（同じ）
SEEN = 3.0         # 塗り始める所の、筆の太さでならした違い（0〜255）
WORTH = 1 / 600    # 1 本を置く値打ち: 筆を 1 コマ運ぶごとに減る、外れ（色の差の 2 乗の和）の下限（絵の画素の数に対する割合。
                   # 筆の速さは絵の大きさに合わせて変わるので、値を決め打ちすると、小さい絵ほど粗いまま終わった）
LIFT = 2.0         # 1 本ごとに、筆を上げて次へ運ぶ手間（コマ）
STEEP = 3.0        # 隣との色の変わり方の外れの重さ（段と筋は、同じ大きさの広い違いより目立つ）
HARM, FITS = 3.0, 60.0   # 合っていた画素を行き先から遠ざける外れの重さと、合っているとみる外れの上限
BUSY, CALM = 5.0, 0.35    # 行き先の傾きがこれより小さい所ほど、小さい違いも見えるとみる（倍率の下限）
SPLIT = ((16.0, 20.0, 500), (6.0, 14.0, 40), (0.0, 9.0, 15))   # 筆がこの半径以上のとき、面の縁とみる色の差と、1 つの面とみる広さ（画素）
FACE_TURN = (10.0, 3.0)   # この太さまで進んだら、その細かさの面を 1 つずつ、形に沿った 1 本で塗る
OWN = 0.4          # 筆の通った面のうち、筆の色の向きに、この割合より合う面にだけ置く
COVER_THIN = 2.0   # 紙を覆う工程の一番細い筆の、いつもの一番細い筆に対する割合（線と細い毛束は、次の細部が受け持つ）
FAINT = 8          # これより薄い濃さ（0〜255）は、見えないので置かない
TOUCH = 6          # これより少ない画素にしか色の付かない、触れるだけの筆は置かない（画素）
CRUMB = 12         # 1 本の跡の中で、離れた小さい飛び地とみる広さ（画素）
CORE_OPACITY = (0.6, 0.3, 0.15, 0.08)   # 描き足し: 絵の具の薄さ（まわりの合っている所を動かさないように、薄い方も試す）
CORE_SOFT = (2.0,)  # 描き足し: 筆の縁のぼけ（はっきりした縁の筆では、直した所の形が見えた）
SPILL = 0.08       # 面の縁の外へにじむ割合のうち、置かない分（隣の面に薄い色が付くと、塗り直しが要った）
CORE_REACH = 6     # 描き足し: 違う画素のまわりの、濃さを消していく幅（画素）
FILM_FROM = 0.5    # 影・明暗の膜を置く所とみる、明るさの差（0〜255）
CORE_WORTH = 6.0   # 描き足し: 違う画素の外れの重さ
CORE_SEEN = 14     # 描き足し: まだ違うとみる、画素の色の差（0〜255）
CORE_TURNS = 3     # 描き足し: 同じ太さの筆で重ねる回数の上限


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


def plan(way, below, layer, goal, speed, stop=lambda: None, core=None, pos=(0, 0)):
    """below（下の見え方。uint8 の RGB）の上の layer（RGBA）を、重ねた見え方が goal になるまで塗る筆の跡を、描く順に出す。
    speed は 1 コマに筆を運ぶ道のり（画素）。core（bool）を渡せば、そこだけを合わせる（描き足し）"""
    work = _Work(below, layer, np.asarray(goal, np.float32), speed, stop, pos)
    if way == "cover":
        work.thin *= COVER_THIN
    if way == "cover" and layer[..., 3].min() < 255:   # 途中で止めた続きなら、まだ覆っていない所を含む面だけ
        yield from work.cover()
    if way == "light":
        apart = (work.goal - work.now) @ W8   # 黒と白を同じ所に重ねない（行き過ぎた黒を、白で戻さない）
        for sign in (-1, 1):
            if (apart * sign > FILM_FROM).any():
                yield from work.close_in(sign, apart * sign > FILM_FROM)
    else:
        if core is not None:
            work.only(core)
        yield from work.close_in(core=core)


class _Work:
    def __init__(self, below, layer, goal, speed, stop, pos):
        from scipy import ndimage
        from atelier.paint import human_paint
        self.below, self.layer, self.goal, self.speed, self.stop, self.pos = below.astype(np.float32), layer, goal, speed, stop, pos
        self.h, self.w = goal.shape[:2]
        self.worth = WORTH * self.w * self.h
        self.thin = THIN * human_paint.min_radius(self.w, self.h)
        self.broad = max(2.0, BROAD * min(self.w, self.h))
        self.now = seen(below, layer)
        slope = np.sqrt(sum(ndimage.gaussian_gradient_magnitude(goal[..., c], 1.0) ** 2 for c in range(3)))
        self.ease = np.clip(ndimage.gaussian_filter(slope, 3) / BUSY, CALM, 1).astype(np.float32)
        self.weight = 1 / self.ease ** 2
        self.softs, self.thins = SOFT, OPACITY
        self.by_face = True   # 面の縁で筆を切るか
        self.faces = _Faces(goal, stop)

    def put(self, mark):
        ys, xs = np.nonzero(mark.power)
        at = (ys + mark.top) * self.w + xs + mark.left
        flat = self.layer.reshape(-1, 4)
        lay(flat, at, mark.color, mark.power[ys, xs])
        a = flat[at, 3:].astype(np.float32) / 255
        self.now.reshape(-1, 3)[at] = self.below.reshape(-1, 3)[at] * (1 - a) + flat[at, :3] * a
        self.pos = mark.points[-1, :2]
        return mark

    def cost(self, path):
        """path を塗るのに掛かるコマの数（replay_job.ReplayJob の速さ）"""
        from atelier.paint.replay_job import ReplayJob
        pace = np.clip(ReplayJob.STEP_R * path[:, 2], ReplayJob.FINE_FLOOR * self.speed, self.speed)
        return marks.length(path) / max(0.1, float(pace.mean()))

    # ---- 紙を覆う ----
    def cover(self):
        """紙の見える所を残らず覆う。面ごとに塗り切ってから、近い次の面へ移る"""
        from scipy import ndimage
        labels = self.faces.at(self.broad)
        boxes = ndimage.find_objects(labels + 1)
        paths = {}
        for i, path in marks.spines(labels, self.thin, self.broad, self.stop):
            paths.setdefault(i, []).append(path)
        middle = np.array([[(b[1].start + b[1].stop) / 2, (b[0].start + b[0].stop) / 2] for b in boxes])
        size = np.bincount(labels.ravel())
        wide = [i for i in range(len(boxes)) if i not in paths]
        order = sorted(wide, key=lambda i: -size[i]) + [k for k in paths]
        first = len(wide)
        turn = order[:first] + [order[first + j] for j in marks.in_turn(middle[order[first:]], self.pos)] if paths else order
        for i in turn:
            self.stop()
            if not (self.layer[boxes[i]][..., 3][labels[boxes[i]] == i] == 0).any():
                continue
            yield from self._face(labels, i, boxes[i], paths.get(i))

    def _face(self, labels, i, box, paths):
        from scipy import ndimage
        y, x = box[0].start, box[1].start
        mine = labels[box] == i
        if paths is None:
            pad = [(int(box[0].start > 0), int(box[0].stop < self.h)), (int(box[1].start > 0), int(box[1].stop < self.w))]
            room = np.pad(mine, pad)
            paths = [q + np.array([x - pad[1][0], y - pad[0][0], 0], np.float32) for q in marks.rows(room, self.broad, self.thin)]
        done = []
        for path in paths:
            self.stop()
            mark = self._opaque(path, labels, i)
            if mark is not None:
                done.append(mark)
        # 列と列の間・角に残った所は、残りの形の真ん中を通る筆で塗る
        for _ in range(3):
            left = mine & self._bare(box, done)
            if not left.any():
                break
            lab, n = ndimage.label(left, np.ones((3, 3)))
            lab[np.isin(lab, np.nonzero(np.bincount(lab.ravel()) < 12)[0])] = 0
            more = [self._opaque(q + np.float32([x, y, 1.5]), labels, i)
                    for _k, q in marks.spines(lab.astype(int) - 1, self.thin)] if lab.any() else []
            more = [m for m in more if m is not None]
            done += more
            if not more:
                break
        if not done:   # 筆を運ぶ長さも無い小さな面
            ys, xs = np.nonzero(mine)
            k = int(np.argmin((ys - ys.mean()) ** 2 + (xs - xs.mean()) ** 2))
            a, b, r = xs[k] + x, ys[k] + y, max(self.thin, 0.5 * np.sqrt(mine.sum()))
            done = [self._opaque(np.float32([[a - 1.1 * r, b, r], [a + 1.1 * r, b, r]]), labels, i)]
        self._soak(done, mine, box)
        for j in marks.in_turn([m.points[0, :2] for m in done], self.pos):
            yield self.put(self._mixed(done[j], labels, i))

    def _bare(self, box, done):
        """box の中で、まだどの筆も通っていない画素"""
        whole = np.zeros((self.h, self.w), bool)
        for m in done:
            whole[m.top:m.top + m.power.shape[0], m.left:m.left + m.power.shape[1]] |= m.power > 0
        return ~whole[box]

    def _opaque(self, path, labels, i):
        """面 i の中を通る、下を覆う 1 本。色は、筆の下の行き先の平均"""
        path = marks.shortened(path, self.thin)
        if path is None:
            return None
        points = marks.press(path, self.thin)
        got = marks.raster(points, self.h, self.w)
        if got is None:
            return None
        top, left, dist, wide, owner = got
        cut = np.s_[top:top + dist.shape[0], left:left + dist.shape[1]]
        on = (dist <= wide + 0.5) & (labels[cut] == i)
        if not on.any():
            return None
        color = np.clip(np.rint(self.goal[cut][on].mean(0)), 0, 255)
        return Mark(tuple(int(v) for v in color), points, top, left, on.astype(np.uint8) * 255, owner)

    def _soak(self, done, mine, box):
        """筆の脇に残った 1〜3 画素の端を、一番近い跡の穂先のにじみに入れる（1 つずつ拾うと点の筆になる）"""
        from scipy import ndimage
        left = mine & self._bare(box, done)
        if not left.any() or not done:
            return
        y, x = box[0].start, box[1].start
        who = np.full(mine.shape, -1, np.int32)
        for k, m in enumerate(done):
            ys, xs = np.nonzero(m.power)
            ys, xs = ys + m.top - y, xs + m.left - x
            ok = (ys >= 0) & (xs >= 0) & (ys < who.shape[0]) & (xs < who.shape[1])
            who[ys[ok], xs[ok]] = k
        near = ndimage.distance_transform_edt(who < 0, return_distances=False, return_indices=True)
        ys, xs = np.nonzero(left)
        ny, nx = near[:, ys, xs]
        for k in np.unique(who[ny, nx]):
            m, some = done[k], who[ny, nx] == k
            a, b = ys[some] + y, xs[some] + x
            t, l = min(m.top, a.min()), min(m.left, b.min())
            bh, bw = max(m.top + m.power.shape[0], a.max() + 1) - t, max(m.left + m.power.shape[1], b.max() + 1) - l
            for name, empty in (("power", 0), ("owner", -1)):
                old = getattr(m, name)
                new = np.full((bh, bw), empty, old.dtype)
                new[m.top - t:m.top - t + old.shape[0], m.left - l:m.left - l + old.shape[1]] = old
                setattr(m, name, new)
            m.top, m.left = t, l
            m.owner[a - t, b - l] = m.owner[ny[some] + y - t, nx[some] + x - l]
            m.power[a - t, b - l] = 255

    def _mixed(self, mark, labels, i):
        """塗った絵の具の上では、筆の縁と面の縁をなじませる。紙の上は残らず覆う"""
        top, left = mark.top, mark.left
        got = marks.raster(mark.points, self.h, self.w)
        t, l, dist, wide, owner = got
        cut = np.s_[t:t + dist.shape[0], l:l + dist.shape[1]]
        soft = np.rint(255 * marks.tip(dist, wide, 1.0) * self.faces.matte(labels[cut] == i, cut)).astype(np.uint8)
        soft[self.layer[cut][..., 3] == 0] = 0
        bh, bw = max(top + mark.power.shape[0], t + dist.shape[0]) - min(top, t), max(left + mark.power.shape[1], l + dist.shape[1]) - min(left, l)
        y, x = min(top, t), min(left, l)
        power, own = np.zeros((bh, bw), np.uint8), np.full((bh, bw), -1, np.int16)
        a = np.s_[t - y:t - y + dist.shape[0], l - x:l - x + dist.shape[1]]
        power[a], own[a] = soft, owner
        b = np.s_[top - y:top - y + mark.power.shape[0], left - x:left - x + mark.power.shape[1]]
        bare = (mark.power > 0) & (self.layer[top:top + mark.power.shape[0], left:left + mark.power.shape[1], 3] == 0)
        power[b][bare], own[b][bare] = 255, mark.owner[bare]
        mark.top, mark.left, mark.power, mark.owner = y, x, power, own
        return mark

    # ---- 行き先へ近づける ----
    def ladder(self, core=None):
        """太い筆から細い筆への (半径, 面を 1 つずつ塗る回か)。描き足しは、違う所の幅に合う筆から"""
        r, faces = self.broad, list(FACE_TURN)
        if core is not None:
            from scipy import ndimage
            r, faces = min(r, max(CORE_REACH, 1.5 * float(ndimage.distance_transform_edt(core).max()))), []
        while True:
            while faces and r < faces[0]:
                yield faces.pop(0), True
            if r <= self.thin * 1.2:
                break
            yield r, False
            r *= DOWN
        yield self.thin, False

    def only(self, core):
        """描き足し: 行き先を、違う所 core だけにする。まわりへ向けて、濃さを消していく（四角く切ると、直した所の形が見えた）"""
        from scipy import ndimage
        fade = np.clip(1 - (ndimage.distance_transform_edt(~core) - 1) / CORE_REACH, 0, 1).astype(np.float32)
        self.goal = self.now + (self.goal - self.now) * fade[..., None]
        self.softs, self.thins = CORE_SOFT, CORE_OPACITY
        self.by_face = False   # 残るのは面の境の画素が多く、面の縁で切ると、そこに色が付かない
        self.weight = np.where(core, CORE_WORTH, 1).astype(np.float32) * self.weight

    def close_in(self, sign=0, where=None, core=None):
        """見え方が goal に近づく跡を、太い筆から順に。sign は明るさだけの膜の向き（-1 は黒、1 は白、0 は色）で、膜は where の中だけに置く"""
        from scipy import ndimage
        for r, by_face in self.ladder(core):
            for _turn in range(1 if by_face else TURNS if core is None else CORE_TURNS):
                self.stop()
                d = self.goal - self.now
                if sign:
                    d = np.maximum(d @ W8 * sign, 0)[..., None] * sign
                if where is not None:
                    d = d * where[..., None]
                if by_face:
                    most = 0.12 * min(self.h, self.w)
                    paths = [q for _i, q in marks.spines(self.faces.at(r), self.thin, most, self.stop)]
                else:
                    field = ndimage.gaussian_filter(d, (0.4 * r, 0.4 * r, 0))
                    seeds = self._seeds(field, r, core)
                    if not len(seeds):
                        break
                    paths = marks.trace(field, seeds, r, self.thin)
                    paths = [q for q in paths if len(q) > 1 and self._hope(field, q) > 0.7 * self.worth * (self.cost(q) + LIFT)]
                if where is not None:
                    paths = [q for q in (_within(q, where) for q in paths) if q is not None]
                n = 0
                for i in marks.in_turn(np.array([q[len(q) // 2, :2] for q in paths]).reshape(-1, 2), self.pos):
                    self.stop()
                    mark = self._fit(paths[i], r, sign, where)
                    if mark is not None:
                        n += 1
                        yield self.put(mark)
                if n < 0.05 * len(paths):
                    break

    def _seeds(self, field, r, core=None):
        """筆の太さの升ごとに、違いの一番大きい所 (x, y)。描き足しは、違う所 core のうち、まだ目に見えて違う所だけ"""
        size = np.abs(field).max(2) / self.ease if core is None else (np.abs(self.goal - self.now).max(2) > CORE_SEEN) * core * 255
        cell = max(2, int(round(1.1 * r)))
        rows, cols = -(-self.h // cell), -(-self.w // cell)
        grid = np.pad(size, ((0, rows * cell - self.h), (0, cols * cell - self.w))).reshape(rows, cell, cols, cell)
        grid = grid.transpose(0, 2, 1, 3).reshape(rows, cols, -1)
        y, x = np.nonzero(grid.max(2) > SEEN)
        best = grid.argmax(2)[y, x]
        return np.stack([x * cell + best % cell, y * cell + best // cell], 1)

    def _hope(self, field, path):
        """path を塗ると減る外れの見込み"""
        x = np.clip(np.rint(path[:, 0]), 0, self.w - 1).astype(int)
        y = np.clip(np.rint(path[:, 1]), 0, self.h - 1).astype(int)
        return float(((field[y, x] ** 2).sum(1) * self.weight[y, x] * 2.5 * path[:, 2]).mean()) * marks.length(path)

    def _fit(self, path, r, sign, where):
        """path を通る 1 本の、色・薄さ・縁のぼけを選ぶ。行き先に近づかない端は塗らない。見合わなければ None"""
        from scipy import ndimage
        path = marks.off_page(path, self.h, self.w)
        for again in (True, False):
            path = marks.shortened(path, self.thin)
            if path is None:
                return None
            points = marks.press(path, self.thin)
            got = marks.raster(points, self.h, self.w)
            if got is None:
                return None
            top, left, dist, wide, owner = got
            cut = np.s_[top:top + dist.shape[0], left:left + dist.shape[1]]
            weight, clip = self.weight[cut], None
            if not sign:
                now, d = self.now[cut], self.goal[cut] - self.now[cut]
                clip = self._inside(r, cut, dist, wide, d) if self.by_face else None
                if clip is False:
                    return None
            else:
                now = (self.now[cut] @ W8)[..., None]
                d = (self.goal[cut] @ W8)[..., None] - now
                clip = where[cut]
            before = _bad(d, weight)
            best = None
            for soft, opacity in [(soft, 1.0) for soft in self.softs] + ([] if sign else [(None, a) for a in self.thins]):
                if soft is not None:
                    shape = marks.tip(dist, wide, soft)
                    shape = (shape if clip is None else shape * clip)[..., None]
                elif best is None:
                    break
                else:   # 薄い絵の具は、一番合った縁のぼけでだけ比べる
                    shape = best[4]
                if float((shape * shape).sum()) < 0.5:
                    continue
                a, color = self._paint(shape, opacity, now, d, sign)
                after = _bad(d - a * (color - now), weight)
                gain = float(_better(before, after, weight).sum())
                if best is None or gain > best[0]:
                    best = gain, color, a[..., 0], after, shape
            if best is None or best[0] <= 0:
                return None
            gain, color, a, after, _shape = best
            n = len(path) - 1
            on = owner >= 0
            each = np.bincount(owner[on], _better(before, after, weight)[on], n) - self.worth * self.cost(path) / n
            first, last = _best_run(each)
            if not again or (first, last) == (0, n):
                break
            path = path[first:last + 1]
        if gain < self.worth * (self.cost(path) + LIFT):
            return None
        power = np.rint(a * 255).astype(np.uint8)
        power[power < FAINT] = 0
        lab, parts = ndimage.label(power > 0, np.ones((3, 3)))
        if parts > 1:   # 面の縁で切れて離れた、小さい飛び地には置かない（離れた点のごみになる）
            size = np.bincount(lab.ravel())
            size[0] = 0
            power[(size <= CRUMB)[lab] & (lab != size.argmax())] = 0
        if (power > 0).sum() < TOUCH:
            return None
        return Mark(tuple(int(v) for v in np.broadcast_to(color, 3)), points, top, left, power, owner)

    @staticmethod
    def _paint(shape, opacity, now, d, sign):
        """筆の形 shape で置く (濃さ, 色)。色は、外れが一番減る 1 色"""
        if sign:
            color = 0.0 if sign < 0 else 255.0
            to = shape * (color - now)
            return shape * float(np.clip((to * d).sum() / max(float((to * to).sum()), 1e-3), 0, 1)), color
        a = shape * opacity
        return a, np.clip(np.rint((a * (d + a * now)).sum((0, 1)) / float((a * a).sum())), 0, 255)

    def _inside(self, r, cut, dist, wide, d):
        """筆の通った面だけに色を置くための、面の縁で切る割合。切らなくてよければ None、置ける面が無ければ False"""
        faces = self.faces.at(r)[cut]
        reach = faces[dist < marks.REACH * wide]
        if not len(reach):
            return False
        if (reach == reach[0]).all():
            return None
        core = dist < wide
        some, which = np.unique(faces[core], return_inverse=True)
        if len(some) > 1:
            ds = d[core]
            near = (dist < 0.5 * wide)[core]
            mean = ds[near].mean(0) if near.any() else ds.mean(0)
            passed = np.bincount(which, (dist < 0.4 * wide)[core]) > 0
            some = some[passed & (np.bincount(which, ds @ mean) > OWN * np.bincount(which) * float(mean @ mean))]
        if not len(some):
            return False
        mine = np.isin(faces, some)
        return None if mine[dist < marks.REACH * wide].all() else self.faces.matte(mine, cut)


def _bad(d, weight):
    """画素ごとの外れ。色の違いと、隣との色の変わり方の違い"""
    out = (d * d).sum(-1)
    for axis in (0, 1):
        e = np.diff(d, axis=axis)
        e = (e * e).sum(-1) * (STEEP / 2)
        if axis == 0:
            out[1:] += e
            out[:-1] += e
        else:
            out[:, 1:] += e
            out[:, :-1] += e
    return out * weight


def _better(before, after, weight):
    """画素ごとの、外れの減り。合っていた所が外れるときは重く数える（そこに付いた色は、しみに見える）"""
    got = before - after
    return np.where((got < 0) & (before < FITS * weight), HARM * got, got)


def _within(path, where):
    """通り道のうち、where（bool）の中を続けて通る一番長い所。影の無い所の上を、影の筆が通らないように"""
    x = np.clip(np.rint(path[:, 0]), 0, where.shape[1] - 1).astype(int)
    y = np.clip(np.rint(path[:, 1]), 0, where.shape[0] - 1).astype(int)
    first, last = _best_run(np.where(where[y, x], 1.0, -len(path)))
    return path[first:last] if last - first > 1 else None


def _best_run(each):
    """和が一番大きい、続いた所の (始め, 終わり)"""
    total, most, start, run = 0.0, -np.inf, 0, (0, len(each))
    for i, v in enumerate(each):
        if total <= 0:
            total, start = 0.0, i
        total += v
        if total > most:
            most, run = total, (start, i + 1)
    return run


class _Faces:
    """行き先を、はっきりした縁で分けた面。筆の太さに合わせて 3 通りの細かさを持つ。面の縁は、行き先の色の混ざり方に合わせて切る
    （色つきの guided filter。画素の境で切ると、縁がぎざぎざになった）"""

    def __init__(self, goal, stop, reach=2, noise=20.0):
        from scipy.ndimage import uniform_filter
        self.goal, self.stop = goal, stop
        k = 2 * reach + 1
        self.box = lambda x: uniform_filter(x, (k, k) + (0,) * (x.ndim - 2), mode="nearest")
        self.mean = self.box(goal)
        spread = self.box(goal[..., :, None] * goal[..., None, :]) - self.mean[..., :, None] * self.mean[..., None, :]
        self.inverse = np.linalg.inv(spread + noise * np.eye(3, dtype=np.float32)).astype(np.float32)
        self.known = {}

    def at(self, r):
        level = next(k for k, (least, _apart, _small) in enumerate(SPLIT) if r >= least)
        if level not in self.known:
            self.stop()
            self.known[level] = _split(self.goal, *SPLIT[level][1:])
        return self.known[level]

    def matte(self, mask, cut):
        goal, mean = self.goal[cut], self.mean[cut]
        p = mask.astype(np.float32)
        middle = self.box(p)
        share = np.einsum("...ij,...j->...i", self.inverse[cut], self.box(goal * p[..., None]) - mean * middle[..., None])
        soft = (goal * self.box(share)).sum(-1) + self.box(middle - (mean * share).sum(-1))
        return np.clip((soft - SPILL) / (1 - 2 * SPILL), 0, 1)


def _split(goal, apart, small):
    """goal を面に分けた番号（0 から）。隣との色の差が apart より小さい面と、small 画素より狭い面を、似ている隣からまとめる"""
    from scipy import ndimage
    from skimage.segmentation import watershed
    from atelier.ai import flat_shapes
    slope = np.sqrt(sum(ndimage.gaussian_gradient_magnitude(goal[..., c], 0.7) ** 2 for c in range(3)))
    seeds, _n = ndimage.label(slope <= ndimage.minimum_filter(slope, 3))
    r = flat_shapes._Regions(goal, watershed(slope, seeds) - 1, np.zeros(goal.shape[:2], bool))

    def loss(r):
        i, j = r.pair[:, 0], r.pair[:, 1]
        return np.abs(r.mean(i) - r.mean(j)).max(1) * np.minimum(1.0, np.sqrt(np.minimum(r.area[i], r.area[j]) / small))
    for limit in np.geomspace(apart / 8, apart, 7):
        r.merge(loss, limit)
    return r.labels()
