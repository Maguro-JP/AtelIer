"""前の回が落ちたかを、残った処理の番号から確かめる"""
from __future__ import annotations

import os
import sys


def pid_alive(pid: int) -> bool:
    """その番号のプロセスがまだ動いているか。Windows の os.kill は相手を止めてしまうので使わない"""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259   # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def crashed_before(store) -> bool:
    """前の起動が正しく閉じずに終わったか。印には起動したプロセスの番号を残す。

    前は印が 0/1 だけで、固まって止められると 1 が残り、正しく 1 回閉じるまで起動のたびに落ちた扱いになった。
    番号が今も動いている（2 つ目の起動）なら落ちた扱いにしない。昔の印の 1 は落ちた扱い
    """
    try:
        prev = int(store.value("running", 0) or 0)
    except (TypeError, ValueError):
        return True
    if prev == 0:
        return False
    return prev == 1 or prev != os.getpid() and not pid_alive(prev)


def _mark(store) -> int | None:
    try:
        return int(store.value("running", 0) or 0)
    except (TypeError, ValueError):
        return None


def mark_running(store) -> None:
    """起動中の印に自分の番号を書く。ほかの起動が動いていて印を持っているときは書き換えない。

    印は 1 つしかない。動いている起動の番号を上書きすると、こちらを閉じたあとに向こうが落ちても、
    次の起動が落ちたことに気づけず、自動保存を戻すかを聞けなかった。読む前に置き場を読み直し、ほかの起動の書いた印を見る
    """
    store.sync()
    prev = _mark(store)
    if prev and prev not in (1, os.getpid()) and pid_alive(prev):
        return
    store.setValue("running", os.getpid())


def clear_running(store) -> None:
    """正しく閉じた印（0）を書く。印が自分の番号のときだけで、ほかの起動の印は残す。

    前は番号を見ずに 0 を書き、2 つ目の起動（--open で開いた起動を含む）を閉じると、動いている 1 つ目の印が消えた。
    そのあと 1 つ目が落ちても、次の起動で戻すかを聞かず、落ちた記録も知らせなかった
    """
    store.sync()
    if _mark(store) == os.getpid():
        store.setValue("running", 0)
