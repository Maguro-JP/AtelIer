"""バグ捜し（2026-12-03）の未確定項目のうち、再現した2件の回帰試験。

項目4: _Safe の使い回しは浅いコピーで、入れ子のリスト・辞書がキャッシュと共有されていた。
呼び出し側が返り値の入れ子を書き換えると、同じ絵の次の読みが汚れた（両向きとも再現）。
項目7b: guarded が前の回の後片付けを待つ間、止める旗を count で見分けずに立てば即止めていた。
前の回を止めた押下（この回が作られる前に押された物）が旗に残っていると、新しい回が
待った瞬間に「止めました」になって本体が走らなかった（_clear_later の照合に届く前に死ぬ）。
"""
from __future__ import annotations

import threading
import time
import unittest


class SafeCachePollutionTest(unittest.TestCase):
    """項目4: 使い回しの結果は、呼び出し側の書き換えで汚れてはいけない"""

    def _safe(self):
        from atelier.ai.phases import _Safe

        class Inner:
            def request(self, image, *a, **k):
                return {"readable": True, "bad": ["元の崩れ"], "points": {"head": [1, 2]}}

        return _Safe(Inner())

    def test_caller_mutation_does_not_pollute_the_cached_result(self):
        safe = self._safe()
        img = object()
        first = safe.request(img)
        first["bad"].append("書き換えた")
        first["points"]["head"].append(99)
        second = safe.request(img)
        self.assertEqual(second["bad"], ["元の崩れ"])
        self.assertEqual(second["points"]["head"], [1, 2])

    def test_cached_result_mutation_does_not_pollute_the_next_read(self):
        safe = self._safe()
        img = object()
        safe.request(img)
        second = safe.request(img)
        second["bad"].append("2回目から書き換えた")
        second["points"]["head"].append(99)
        third = safe.request(img)
        self.assertEqual(third["bad"], ["元の崩れ"])
        self.assertEqual(third["points"]["head"], [1, 2])


class _Sig:
    def __init__(self):
        self.msgs = []

    def emit(self, m):
        self.msgs.append(m)


class _Obj:
    def __init__(self):
        self.status, self.failed = _Sig(), _Sig()
        self.studio, self.tid = None, None


class GuardedLeftoverStopTest(unittest.TestCase):
    """項目7b: 前の回への「止める」が旗に残っていても、待ちの間で新しい回を止めない。
    この回が作られたあとの「止める」は、今までどおり待ちの間でも効く"""

    def setUp(self):
        from atelier.ai.engine import STOP
        STOP.clear()

    def tearDown(self):
        from atelier.ai.engine import STOP, WORK
        STOP.clear()
        if WORK.locked():
            WORK.release()

    def test_leftover_stop_flag_does_not_kill_a_waiting_job(self):
        from atelier.ai.engine import STOP, WORK
        from atelier.app.window import jobs
        WORK.acquire()   # 前の回の後片付けが WORK を持っている
        STOP.set()       # 前の回を止めた押下（この回より前の物）
        obj = _Obj()
        jobs.fresh_stop(None, obj)   # WORK が埋まっているので旗は戻らず、押下の数を _stop_seen に取り込む
        ran = []
        t = threading.Thread(target=lambda: jobs.guarded(obj, lambda: ran.append(True)))
        t.start()
        try:
            time.sleep(0.6)
            self.assertTrue(t.is_alive(), "残った旗で待ちの間に止まってしまった")
        finally:
            if WORK.locked():
                WORK.release()
        t.join(timeout=5)
        self.assertEqual(ran, [True])
        self.assertEqual(obj.failed.msgs, [])

    def test_stop_pressed_while_waiting_still_stops_the_job(self):
        from atelier.ai.engine import STOP, WORK
        from atelier.app.window import jobs
        WORK.acquire()
        obj = _Obj()
        jobs.fresh_stop(None, obj)   # 旗は立っていない。押下の数だけ取り込む
        ran = []
        t = threading.Thread(target=lambda: jobs.guarded(obj, lambda: ran.append(True)))
        t.start()
        time.sleep(0.6)
        STOP.set()       # この回が作られたあとの「止める」
        t.join(timeout=5)
        self.assertEqual(ran, [])
        self.assertEqual(obj.failed.msgs, ["止めました"])


if __name__ == "__main__":
    unittest.main()
