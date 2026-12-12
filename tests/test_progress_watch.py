"""描く回を秒で終わらせず、進みが止まってから測って、止まったときだけ終わらせることの試験。

利用者の決まり: 描いている回を時間制限で終わらせない。測るのは動かなくなってからで、動いたら数え直す。
見張りはみな atelier/ai/progress_watch.py の 1 か所を見るので、拡散の 1 歩・工程の知らせ・道具の筆・言葉の模型の
1 トークンのどれが届いても、ほかの見張り（言葉の模型の待ち、メモリの空きの待ち）も数え直す。
"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from atelier.ai import progress_watch  # noqa: E402


class StallClockTest(unittest.TestCase):
    def test_keeps_going_while_moving_far_past_the_limit(self):
        """進み続けている間は、見張りの長さの 100 倍経っても止まったと数えない"""
        now = [0.0]
        steps = [0]
        watch = progress_watch.StallClock(10.0, lambda: steps[0], clock=lambda: now[0])
        for _ in range(1000):   # 1 歩に 1 秒、全部で 1,000 秒（見張りの 10 秒の 100 倍）
            now[0] += 1.0
            steps[0] += 1
            self.assertFalse(watch.stalled(), f"{now[0]:g} 秒目、進んでいるのに止まったと数えた")

    def test_stops_only_after_progress_stops_and_counts_from_there(self):
        """止まった所から測る。始めからの秒では測らない"""
        now = [0.0]
        steps = [0]
        watch = progress_watch.StallClock(10.0, lambda: steps[0], clock=lambda: now[0])
        for _ in range(50):
            now[0] += 1.0
            steps[0] += 1
            watch.stalled()
        now[0] += 9.0
        self.assertFalse(watch.stalled(), "止まってから 9 秒で、10 秒の見張りが切れた")
        now[0] += 1.0
        self.assertTrue(watch.stalled(), "止まってから 10 秒経っても、止まったと数えない")

    def test_a_beat_from_anywhere_resets(self):
        """ほかの所の進み（beat）でも数え直す"""
        now = [0.0]
        watch = progress_watch.StallClock(10.0, clock=lambda: now[0])
        for _ in range(100):
            now[0] += 5.0
            progress_watch.beat()
            self.assertFalse(watch.stalled())
        now[0] += 10.0
        self.assertTrue(watch.stalled())


class WordsWaitTest(unittest.TestCase):
    """言葉の模型を待つ見張り（engine._run_watching）"""

    def test_image_steps_keep_the_wait_alive(self):
        """言葉の模型の中の進みが見えなくても、回のほかの進み（拡散の 1 歩）が届いている間は切らない。
        見張り 0.3 秒に対して 1.5 秒（5 倍）待つ"""
        from atelier.ai import engine
        stop = threading.Event()

        def steps():
            while not stop.is_set():
                progress_watch.beat()
                time.sleep(0.05)
        t = threading.Thread(target=steps, daemon=True)
        t.start()
        try:
            got = engine._run_watching(lambda: (time.sleep(1.5), "ok")[1], lambda: None, 0.3)
        finally:
            stop.set()
            t.join()
        self.assertEqual(got, "ok")

    def test_a_truly_stalled_wait_stops(self):
        """何も進まなければ、止まってから見張りの秒で止める"""
        from atelier.ai import engine
        gate = threading.Event()
        t0 = time.monotonic()
        with self.assertRaises(TimeoutError):
            engine._run_watching(lambda: gate.wait(10), lambda: None, 0.3)
        gate.set()
        self.assertLess(time.monotonic() - t0, 3.0, "止まった回を止めるのが遅い")


class MemoryWaitTest(unittest.TestCase):
    """メモリの空きを待つ見張り（pause_keep.wait_memory）。前は空きが増え続けていても 120 秒で一時停止にした"""

    def test_waits_while_free_memory_keeps_growing(self):
        from atelier.files import pause_keep
        free = [1.0]

        def sleep(_s):
            free[0] += 0.05   # 1 回待つたびに 0.05GB ずつ空く。8GB まで 140 回、700 秒（前の 120 秒の 5 倍以上）
        self.assertTrue(pause_keep.wait_memory(8.0, wait_s=120.0, step_s=5.0, free=lambda: free[0], sleep=sleep))

    def test_gives_up_when_free_memory_stops_growing(self):
        from atelier.files import pause_keep
        waited = [0]

        def sleep(_s):
            waited[0] += 1
        self.assertFalse(pause_keep.wait_memory(8.0, wait_s=120.0, step_s=5.0, free=lambda: 1.0, sleep=sleep))
        self.assertEqual(waited[0], 24, "増えなくなってから 120 秒（5 秒を 24 回）で一時停止にしていない")


class ImageStepsFeedTest(unittest.TestCase):
    def test_every_diffusion_step_is_a_beat(self):
        """絵の模型の 1 歩（callback_on_step_end）が進みの合図になる"""
        from tests.test_drawbugs import LoadPathTest
        from atelier.models.catalog import IMAGES
        repo = next(m.repo for m in IMAGES if m.family == "sdxl")
        before = progress_watch.count()
        LoadPathTest("run_case").run_case(repo, [])
        self.assertGreater(progress_watch.count(), before, "拡散の 1 歩が見張りに届いていない")


if __name__ == "__main__":
    unittest.main()
