"""色の工程 1 つを、人の塗り方のストローク（atelier/paint/coats.py）で塗る頼み。

前の筆（human_paint.plan）は、塗る画素を先に決めて、丸を押しながら 1 画素ずつ埋めた。塗りの半分が点になり、なだらかな変化を色の違う
点と帯で継ぐので、工程の途中の絵に段と角ばった塊が見え、仕上げが絵の 8 割を塗り直していた。
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from atelier.paint import carry, coats
from atelier.paint.replay_job import ReplayJob


SEEN = 3      # 進みの見込みで、塗る所とみる差（0〜255）
AGAIN = 3.5   # 進みの見込みで、同じ画素に筆を重ねる回数


class PatchJob(ReplayJob):
    """色の工程 1 つを、1 本に 1 色・太さと濃さは筆圧で変わるストロークで塗る頼み。画面でのたどり方と速さは ReplayJob のまま"""

    def __init__(self, below, goal, existing, way, pace_x=None):
        super().__init__(coats_seen(below, existing), goal, existing, below=below, pace_x=pace_x)
        self.way = way
        self._patch = None
        self._whole = 0        # 塗る画素の数の見込み
        self._fresh = None     # 塗っている途中の Patch の、まだ置いていない画素

    def _plan(self):
        try:
            w, h = self.before.size
            if self.after is None:   # 手本を作る計算は重いので、画面のスレッドでなくここでする
                after = self._make().convert("RGB")
                with self._lock:
                    self.after = after
            self.radius = max(2, round(min(w, h) / 15))
            below, goal = np.asarray(self.below), np.asarray(self.after)

            def stop():
                if self._closed:
                    raise _Closed
            pos = last = None
            differ = np.abs(goal.astype(np.int16) - np.asarray(self.before)).max(2) > SEEN
            self._whole = AGAIN * (w * h if self.way == "cover" else int(differ.sum()))
            for patch in coats.plan(self.way, below, self.existing.copy(), goal, stop):
                for event in carry.strokes(patch, pos, last):
                    with self._room:
                        while not self._closed and len(self._events) - self._at >= self.AHEAD_MAX:
                            self._room.wait(1.0)
                        stop()
                        self._events.append(event)
                pos, last = patch.lines[-1][0][-1, :2], patch
        except _Closed:
            pass
        except Exception as error:   # noqa: BLE001  画面のスレッドの advance で、同じ失敗として出し直す
            self._error = error
        finally:
            self._planned = True

    def _take_color(self, color):
        super()._take_color(color)
        if color[4] is not self._patch:
            self._patch = color[4]
            self._fresh = self._patch.power > 0

    def _put(self, idx):
        """idx の画素に、いまのストロークの 1 色を、その所の濃さで重ねる。同じ所の中で 1 つの画素に 2 度は置かない"""
        p = self._patch
        idx = np.asarray(idx, np.int64)
        ys, xs = np.divmod(idx, self._layer.shape[1])
        y, x = ys - p.top, xs - p.left
        on = self._fresh[y, x]
        self._placed.reshape(-1)[idx] = True
        if not on.any():
            return
        idx, ys, xs, y, x = idx[on], ys[on], xs[on], y[on], x[on]
        self._fresh[y, x] = False
        coats.lay(self._layer.reshape(-1, 4), idx, p.color, p.power[y, x])
        self._laid += len(idx)
        self.dirty = True
        self._shown_value = tuple(int(v) for v in self._value)
        box = (int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1)
        b = self._box
        self._box = box if b is None else (min(b[0], box[0]), max(b[1], box[1]), min(b[2], box[2]), max(b[3], box[3]))

    def progress(self):
        """筆の進み。塗る所の数が決まりきる前に 100% と出さない"""
        if not self._laid or not self._whole:
            return None
        return 1, min(1.0 if self.done else 0.99, self._laid / self._whole)


class _Closed(Exception):
    """止めた工程の、裏の計算を終わらせる印"""


def coats_seen(below, layer):
    return Image.fromarray(np.clip(np.round(coats.seen(np.asarray(below), np.asarray(layer))), 0, 255).astype(np.uint8))
