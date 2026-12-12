"""進みが止まってから測る見張り。動いたら数え直す。

描く回を秒で終わらせると、遅い機械で描き続けている回まで途中で切れた（描いているのに時間制限で終わった）。
そこで、回を終わらせてよいのは進みが止まったときだけにし、測るのは「最後に進んだ時から」にする。
進みは、拡散の 1 歩、工程の知らせ、途中の絵、道具の 1 筆、言葉の模型の 1 トークンのどれでもよく、
どれかが届けば見張りは 0 秒から数え直す。

進みの合図はこの 1 か所（beat）に集め、見張り（StallClock）はみなここを見る。
言葉の模型を待つ間に絵の模型が描き進んでいれば、言葉の模型の見張りも数え直す（どれかが動いていれば回は止まっていない）。
"""
from __future__ import annotations

import threading
import time
from typing import Callable

STALL_SECONDS = 180.0   # 何も進まないまま待つ長さ。言葉の模型の見張り（GEN_STALL_SECONDS）と同じ（私の推測の値）

_lock = threading.Lock()
_count = 0                 # 届いた進みの合図の数
_at: float | None = None   # 最後に合図が届いた時刻（time.monotonic）


def beat() -> None:
    """何かが進んだ。見張りはみな、ここから数え直す"""
    global _count, _at
    with _lock:
        _count += 1
        _at = time.monotonic()


def count() -> int:
    return _count


def idle() -> float:
    """最後の合図からの秒。まだ 1 度も無ければ無限"""
    at = _at
    return float("inf") if at is None else max(0.0, time.monotonic() - at)


class StallClock:
    """最後に進んだ時から測る時計。progress() の値か、beat の数が変わるたびに 0 秒へ戻す。
    clock は時刻の読み方（既定は time.monotonic。待った秒を自分で数える呼び手は、その数を渡す）"""

    def __init__(self, stall: float = STALL_SECONDS, progress: Callable[[], object] | None = None,
                 clock: Callable[[], float] | None = None):
        self.stall = float(stall)
        self.progress = progress
        self.clock = clock or (lambda: time.monotonic())   # 試験が time.monotonic を差し替えても効くよう、呼ぶたびに引く
        self._last = self._read()
        self.since = self.clock()

    def _read(self):
        return (self.progress() if self.progress is not None else None, _count)

    def moved(self) -> bool:
        """前に見た時から進んだか。進んでいれば数え直す"""
        now = self._read()
        if now != self._last:
            self._last, self.since = now, self.clock()
            return True
        return False

    def idle(self) -> float:
        return max(0.0, self.clock() - self.since)

    def left(self) -> float:
        return max(0.0, self.stall - self.idle())

    def stalled(self) -> bool:
        """最後に進んだ時から stall 秒、何も進んでいない"""
        self.moved()
        return self.idle() >= self.stall
