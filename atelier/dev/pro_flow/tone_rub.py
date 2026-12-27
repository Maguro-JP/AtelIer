"""トーンを 1 枚ずつ、幅のある道具で長くこすって貼る筆の運び。

1 枚（同じ濃さの、つながった所）を、形の長い向きに沿った少し弧のある道で、行って戻る。点を 1 つずつ打つことも、絵の上から順に
出すこともしない。画面でのたどり方と速さは色の筆（replay_job.ReplayJob）のままで、1 コマに 1 か所だけが進む。
点の並びは絵全体で先に決めてあり（tone_layer.screen）、道具が通った所にその点が出る。だから 1 枚の境や、止めて続けた所で点がずれない。
"""
from __future__ import annotations

import threading

import numpy as np
from PIL import Image

from atelier.paint.replay_job import ReplayJob

WIDE = 1 / 13      # 道具の幅の半分（絵の短い辺に対する割合）
NARROW = 5.0       # 同じく下限（画素）
LANE = 1.7         # 隣の道との間（道具の幅の半分の倍数）
JOIN = 0.6         # この近さ（道具の幅の半分の倍数）の小さい所は、同じ 1 枚として一緒に貼る
LONG = 1.6         # 縦横の比がこれより丸い所は、手首を支点に斜めにこする
SLANT = np.radians(-38)
BOW = 0.10         # 道の弧の深さ（道の長さに対する割合）
OFF = 9            # 前に貼った点があるのに、もう貼らない所の種類（貼ったトーンをはがす）
STEP = 0.5         # 道具を進める区切り（道具の幅の半分の倍数）


def sheets(kind, dense, todo):
    """貼る 1 枚ごとの画素の番号の列を、貼る順に。ベタを先に、あとは近い所へ。kind は濃さの種類（0 は紙）、todo はまだ貼っていない画素"""
    from scipy import ndimage
    h, w = kind.shape
    r = max(NARROW, min(h, w) * WIDE)
    out = []
    for k in np.unique(kind[todo & (kind > 0)]):
        mine = todo & (kind == k)
        near = ndimage.distance_transform_edt(~mine) <= r * JOIN / 2
        lab, n = ndimage.label(near, np.ones((3, 3)))
        ys, xs = np.nonzero(mine)
        who = lab[ys, xs]
        order = np.argsort(who, kind="stable")
        ys, xs, who = ys[order], xs[order], who[order]
        for part in np.split(np.arange(len(ys)), np.nonzero(np.diff(who))[0] + 1):
            solid = float(dense[ys[part[0]], xs[part[0]]]) >= 250
            out.append((solid, ys[part], xs[part]))
    at, turn = np.array([h * 0.3, w * 0.3]), []
    while out:
        first = any(s for s, *_ in out)
        some = [i for i, (s, *_r) in enumerate(out) if s or not first]
        # 近くて広い物から
        i = min(some, key=lambda i: np.hypot(out[i][1].mean() - at[0], out[i][2].mean() - at[1]) - 0.5 * np.sqrt(len(out[i][1])))
        _s, ys, xs = out.pop(i)
        turn.append((ys, xs))
        at = np.array([ys[-1], xs[-1]])
    return turn


def rub(ys, xs, size, stop=lambda: None):
    """1 枚の画素 (ys, xs) をこする運び [("lift",) か ("move", (x, y, r), 画素の番号, 区切り)]"""
    w, h = size
    most = max(NARROW, min(w, h) * WIDE)
    pts = np.stack([xs, ys], 1).astype(np.float64)
    mid = pts.mean(0)
    q = pts - mid
    val, vec = np.linalg.eigh(np.cov(q.T) + np.eye(2) * 1e-6) if len(q) > 2 else (np.ones(2), np.eye(2))
    u = vec[:, 1]
    if val[1] < LONG ** 2 * val[0]:
        u = np.array([np.cos(SLANT), np.sin(SLANT)])
    if u[0] < 0 or (abs(u[0]) < 0.2 and u[1] < 0):
        u = -u
    n = np.array([-u[1], u[0]])
    along, across = q @ u, q @ n
    span = float(np.ptp(along)) + 1
    across = across + BOW * 4 * (along - along.min() - span / 2) ** 2 / span   # 弧。どの道も同じ形なので、隣の道と重ならない
    lo, wide = float(across.min()), float(np.ptp(across)) + 1
    lanes = max(1, int(np.ceil(wide / (LANE * most))))
    r = max(NARROW, wide / lanes / LANE)
    lane = np.minimum(((across - lo) / wide * lanes).astype(int), lanes - 1)
    index = ys.astype(np.int64) * w + xs
    out, back = [], False
    for k in range(lanes):
        stop()
        on = np.flatnonzero(lane == k)
        if not len(on):
            continue
        t = along[on]
        cut = np.floor((t - t.min()) / (r * STEP)).astype(int)
        order = np.argsort(cut, kind="stable")
        on, cut = on[order], cut[order]
        parts = np.split(on, np.nonzero(np.diff(cut))[0] + 1)
        some = np.unique(cut)
        # 道は、そこに貼る所の幅の真ん中を通る（面の形に沿う）
        tips = np.array([[(pts[p, 0].min() + pts[p, 0].max()) / 2, (pts[p, 1].min() + pts[p, 1].max()) / 2] for p in parts])
        if back:
            parts, tips, some = parts[::-1], tips[::-1], some[::-1]
        back = not back
        prev = None
        for i, p in enumerate(parts):
            if prev is None or abs(some[i] - some[i - 1]) * STEP > 3:   # 離れた所へは、道具を上げて移る
                out.append(("lift",))
                prev = tips[i]
            tip = tuple(tips[i])
            far = float(np.hypot(*(pts[p] - tips[i]).T).max()) + 0.5
            out.append(("move", (*tip, min(max(r, NARROW), max(far, NARROW))), index[p], [(tuple(prev), tip, max(r, far))]))
            prev = tips[i]
    return out


class RubJob(ReplayJob):
    """トーンの頼み。work() は裏のスレッドで呼び、(貼るトーンのレイヤー RGBA、種類の番号、濃さ) を返す。
    after は、運びを全部作り終えたあとに同じスレッドで呼ぶ（次の工程の計算を始める）"""

    def __init__(self, size, existing, work, pace_x=None, after=None):
        paper = Image.new("RGB", size, "white")
        super().__init__(paper, paper, existing, pace_x=pace_x)
        self.work, self.after_plan = work, after
        self.target = None
        self._whole = 0

    def begin(self):
        self._layer = self.existing.copy()
        self._placed = np.zeros(self._layer.shape[:2], bool)
        threading.Thread(target=self._plan, daemon=True).start()

    def _plan(self):
        try:
            target, kind, dense = self.work()
            self.target = target
            color = (*(int(v) for v in target[target[..., 3] > 0][:1, :3].ravel()), 255) if target[..., 3].any() else (0, 0, 0, 255)
            todo = (target[..., 3] != self.existing[..., 3])
            # 点の間の紙も同じ 1 枚。まだ貼っていない所だけを貼る（止めた続き）
            from scipy import ndimage
            kind = np.where((kind == 0) & (self.existing[..., 3] > 0), OFF, kind)
            step = 2 * _gap(self.before.size) + 1
            todo = ndimage.maximum_filter(todo, step) & (kind > 0)
            size = self.before.size

            def stop():
                if self._closed:
                    raise _Closed
            turn = sheets(kind, dense, todo)
            self._whole = sum(len(ys) for ys, _xs in turn)
            for ys, xs in turn:
                for event in rub(ys, xs, size, stop):
                    self._events.append((*event, color) if event[0] == "move" else event)
        except _Closed:
            pass
        except Exception as error:   # noqa: BLE001  画面のスレッドの advance で、同じ失敗として出し直す
            self._error = error
        finally:
            self._planned = True
            if self.after_plan is not None and not self._closed and self._error is None:
                self.after_plan()

    def _put(self, idx):
        """道具が通った所に、そこの点を出す"""
        idx = np.asarray(idx, np.int64)
        idx = idx[~self._placed.reshape(-1)[idx]]
        if not len(idx):
            return
        self._placed.reshape(-1)[idx] = True
        self._layer.reshape(-1, 4)[idx] = self.target.reshape(-1, 4)[idx]
        self._laid += len(idx)
        self.dirty = True
        self._shown_value = tuple(int(v) for v in self._value)
        ys, xs = np.divmod(idx, self._layer.shape[1])
        box = (int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1)
        b = self._box
        self._box = box if b is None else (min(b[0], box[0]), max(b[1], box[1]), min(b[2], box[2]), max(b[3], box[3]))

    def progress(self):
        if not self._laid or not self._whole:
            return None
        return 1, min(1.0 if self.done else 0.99, self._laid / self._whole)


class _Closed(Exception):
    """止めた工程の、裏の計算を終わらせる印"""


def _gap(size):
    from atelier.paint import tone_layer
    return 2 * tone_layer.screen_step(size)
