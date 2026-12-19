"""Remote（スマホから頼む）を開いている間も、描いている PC の画面の糸が止まらないこと（#424、#425、#426）。

画面の糸が止まると、筆のコマも進まない。止まった長さは、10 ms ごとに鳴らすタイマーの間隔の一番長い所で測る。
- #424: 描いている最中の絵の写し（PNG）を、画面の糸で書いていた。コマが替わるたびに画面の糸が止まった
- #425: スマホの糸が、共有の鍵を持ったままファイルの有る無しを確かめ、画面の糸がその鍵を待って止まった
"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.app.phone_server import PhoneServer  # noqa: E402

TICK_MS = 10
LIMIT_MS = 150   # 画面の糸が 1 回に止まってよい長さ。筆の 1 コマ（数十 ms）が何コマか遅れる程度まで（私の推測）


def max_gap_ms(app, work, seconds: float) -> float:
    """work を画面の糸で回しながら、10 ms のタイマーの間隔の一番長い所（ms）を返す"""
    from PySide6.QtCore import QElapsedTimer, QTimer
    clock = QElapsedTimer()
    clock.start()
    last = [0]
    worst = [0]

    def tick():
        now = clock.elapsed()
        worst[0] = max(worst[0], now - last[0])
        last[0] = now
    timer = QTimer()
    timer.setInterval(TICK_MS)
    timer.timeout.connect(tick)
    busy = QTimer()
    busy.setInterval(50)
    busy.timeout.connect(work)
    timer.start()
    busy.start()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.001)
    timer.stop()
    busy.stop()
    return float(worst[0])


class FakeWindow:
    """窓の代わり。phone.py の PhoneMixin の、状態を写す口だけを使う"""

    def __init__(self, server):
        from atelier.app.window.phone import PhoneMixin

        class W(PhoneMixin):
            pass
        self.w = W()
        self.w._phone = server
        self.w._phone_info = {"token": "t", "phones": []}
        self.w.phone_save = lambda: None
        self.w.drawing = lambda: True
        self.w.last_text = "海の絵"

        class Rec:
            frames = []
        self.w.recorder = Rec()


def noise(w: int, h: int) -> Image.Image:
    return Image.frombytes("RGB", (w, h), os.urandom(w * h * 3))


class RemoteUiThreadFree(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_now_picture_is_written_off_the_ui_thread(self):
        """#424: 描いている最中の絵が替わり続けても、画面の糸は PNG を書く間止まらない。書いた写しは最後のコマと同じ"""
        server = PhoneServer(lambda _t: None, "t", port=0)
        fw = FakeWindow(server)
        frames = [noise(2160, 3840) for _ in range(3)]
        n = [0]

        def work():
            fw.w.recorder.frames.append(frames[n[0] % len(frames)])   # 前のコマと違う絵が毎回届く
            n[0] += 1
            fw.w._phone_status()
        gap = max_gap_ms(self.app, work, 2.0)
        print(f"#424 画面の糸の一番長い止まり: {gap:.0f} ms（{n[0]} コマ）", file=sys.stderr)
        self.assertLess(gap, LIMIT_MS)
        # 書き終わるのを待つと、スマホに渡す写しは最後のコマと同じ絵になる
        writer = getattr(fw.w, "_phone_now_writer", None)
        if writer is not None:
            writer.wait(10)
        fw.w._phone_status()
        path = server._now_path()
        self.assertIsNotNone(path)
        with Image.open(path) as got:
            self.assertEqual(got.convert("RGB").tobytes(), fw.w.recorder.frames[-1].tobytes())

    def test_slow_file_check_does_not_hold_the_shared_lock(self):
        """#425: スマホの糸のファイルの確かめが遅くても、画面の糸の状態の更新（take_seen、put_status）は待たない"""
        server = PhoneServer(lambda _t: None, "t", port=0)
        pic = Path("/dev/shm") / f"atelier-remote-test-{os.getpid()}.png"
        Image.new("RGB", (8, 8)).save(pic)
        self.addCleanup(lambda: pic.unlink(missing_ok=True))
        server.put_status("", "", True, [str(pic)], now=str(pic))
        real = Path.is_file

        def slow(self_path):
            if threading.current_thread() is not threading.main_thread():
                time.sleep(1.5)   # 遅い置き場（ネットワークのドライブ、ウイルス対策の検査中）の代わり
            return real(self_path)
        stop = threading.Event()

        def phone():
            while not stop.is_set():
                server._image_path(0)
                server._snapshot()
                server._now_path()

        def work():
            server.take_seen()
            server.put_status("", "", True, [str(pic)], now=str(pic))
        with mock.patch.object(Path, "is_file", slow):
            t = threading.Thread(target=phone, daemon=True)
            t.start()
            time.sleep(0.05)
            gap = max_gap_ms(self.app, work, 2.0)
            stop.set()
        t.join(5)
        print(f"#425 画面の糸の一番長い止まり: {gap:.0f} ms", file=sys.stderr)
        self.assertLess(gap, LIMIT_MS)
        # 鍵の外で確かめても、答えは前と同じ
        self.assertEqual(server._image_path(0), pic)
        self.assertEqual(server._now_path(), pic)
        self.assertIsNone(server._image_path(1))

    def test_library_picture_is_written_off_the_ui_thread(self):
        """#426: 描き終えたときにライブラリーの絵をキャンバスの絵へそろえる書き物を、画面の糸でしない。
        書き終えたファイルは、前と同じくキャンバスに見えている絵と画素まで同じ"""
        from tempfile import TemporaryDirectory
        from atelier.app.window.image_convert import qimage_to_pil
        from tests.test_brushtools import window
        d = Path(self.enterContext(TemporaryDirectory(dir="/dev/shm")))
        self.enterContext(mock.patch.dict(os.environ, {"ATELIER_HOME": str(d / "home")}))
        w = window()
        import gc

        def close():
            from PySide6.QtCore import QCoreApplication, QEvent
            w.dirty = False
            w.close()
            w.wait_io()
            w.deleteLater()   # 閉じた窓の後片付けを、次の試験の測る間に持ち越さない
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            self.app.processEvents()
            gc.enable()   # 窓の gc_guard が止めた自動の gc を戻し、次の試験の測る間に溜まった分を片付けさせない
            gc.collect()
        self.addCleanup(close)
        shown_file, target = d / "shown.png", d / "work.png"
        noise(1600, 2400).save(shown_file)
        Image.new("RGB", (1600, 2400), (200, 30, 30)).save(target)   # 模型の描いた絵（キャンバスと違う）
        w.canvas.show_image(str(shown_file))
        w._placed = str(target)
        w._library_follow = (str(target), str(target), False)
        gc.collect(0)   # 窓を作ったときの若い物を先に片付ける（裏の仕事を並べると gc_guard が画面の糸で片付けるので、ここで測らない）
        start = time.perf_counter()
        w.sync_library_picture()
        ui_ms = (time.perf_counter() - start) * 1000
        print(f"#426 ライブラリーの絵をそろえる間の画面の糸: {ui_ms:.0f} ms", file=sys.stderr)
        self.assertLess(ui_ms, LIMIT_MS)
        w.wait_io()
        self.app.processEvents()
        with Image.open(target) as got:
            self.assertEqual(got.convert("RGB").tobytes(),
                             qimage_to_pil(w.canvas.flatten()).convert("RGB").tobytes())


if __name__ == "__main__":
    unittest.main()
