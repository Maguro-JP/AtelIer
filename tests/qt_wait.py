"""裏のスレッドが動いている間に、画面を回しながら待つ。

QTest.qWait は、眠っている間も Python の実行の権利（GIL）を手放さない。裏の描く仕事は毎秒 2,202 万回の計算が 157 万回に落ち、
11 秒のなぞりが 120 秒かかって、進みの見張りが「止まった」と読んだ。アプリの画面は Qt の待ちに入る間に権利を手放すので、
アプリでは起きない遅れだった。描く仕事を待つ試験は、ここを使う。
"""
import time

from PySide6.QtCore import QCoreApplication, QEvent


def wait(ms: int) -> None:
    end = time.monotonic() + ms / 1000
    while True:
        QCoreApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)   # qWait と同じく、消す予約の付いた部品をここで消す
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.005, left))
