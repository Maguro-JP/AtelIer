"""Pro の仕上げ（human_paint.plan の exact）が運びを数百万作り、窓の色の工程（replay_job.ReplayJob）がそれを全部持ったまま
メモリを使い切った不具合を止める試験（hires-bench が 832×1216 の絵を 1200×1600 のキャンバスで描いて 165 分で落ちた）。

- 値ごとの色で合わせ切る回は、初めに合ったかを見る値（なめらかな所は粒をならした値）を置く。前は 1 画素の値を置いて
  ならした値で見たので、なめらかな所は毎回外れたまま残り、同じ画素を同じ色で塗り直す筆が続いた
- 裏の計算が先に作る運びは AHEAD_MAX までにし、筆がたどり終えた運びは手放す（運びは捨てず、置く画素は同じ）
"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402


def grain_gradient(w, h):
    """なめらかな色の変化に、模型の絵の粒（±5）を乗せた手本と、面の色で塗った今の見え方"""
    yy, xx = np.mgrid[0:h, 0:w]
    base = np.stack([150 + 60 * xx / w, 120 + 50 * yy / h, 170 - 40 * xx / w], -1)
    goal = np.clip(base + np.random.default_rng(3).integers(-5, 6, (h, w, 1)), 0, 255).astype(np.uint8)
    before = Image.fromarray(goal).filter(ImageFilter.GaussianBlur(2)).quantize(12).convert("RGB")
    return before, Image.fromarray(goal)


class ProFinishMemoryTest(unittest.TestCase):
    def test_finish_does_not_repaint_same_color(self):
        """仕上げの運びで、前に置いた色と同じ色をもう一度置いた画素の数。前は 160×200 で 6,613（運びの 8%）、今は 0。
        描き終わりに手本の段は残さない（段 0）"""
        from atelier.paint import human_paint as hp
        w, h = 160, 200
        before, goal = grain_gradient(w, h)
        col = np.full((w * h, 4), -1, np.int32)
        out = np.asarray(before, np.float32).reshape(-1, 3).copy()
        again = 0
        for e in hp.plan(before, goal, max(2, round(min(w, h) / 15)), allow_white=True, exact=True, smooth=True):
            if e[0] != "move" or not len(e[2]):
                continue
            c = np.array(e[4], np.int32)
            idx = np.unique(e[2])
            again += int((col[idx] == c).all(axis=1).sum())
            col[idx] = c
            a = c[3] / 255.0
            out[idx] = out[idx] * (1 - a) + c[:3] * a
        self.assertEqual(again, 0, "同じ画素に同じ色を置き直す筆がある（見え方の変わらない筆）")
        g = np.asarray(goal, np.float32).reshape(-1, 3)
        lum = np.array([0.299, 0.587, 0.114], np.float32)
        self.assertEqual(len(hp._step_pixels(out @ lum, g @ lum, h, w)), 0, "描き終わりに手本に無い段が残った")
        self.assertEqual(int((np.abs(out - g).max(axis=1) > hp.FINISH).sum()), 0, "手本と FINISH より違う画素が残った")

    def test_replay_keeps_bounded_events_and_same_layer(self):
        """先に作る運びの上限と手放しを小さくして仕上げを流し、上限を超えて運びを持たないことと、
        置いた画素が上限の無いときと同じであることを見る"""
        from atelier.paint.replay_job import ReplayJob
        before, goal = grain_gradient(96, 128)
        w, h = goal.size

        def run(ahead, trim):
            job = ReplayJob(before, goal, np.zeros((h, w, 4), np.uint8), allow_white=True, exact=True)
            job.AHEAD_MAX, job.TRIM_AT = ahead, trim
            job.speed = 1e9   # 道のりで待たない（置く画素と順は同じ）
            job.begin()
            most = 0
            end = time.time() + 300
            while not job.done and time.time() < end:
                with job._lock:
                    most = max(most, len(job._events) - job._at)
                job.advance(50)
            self.assertTrue(job.done, "描き終わらない")
            return job, most

        free, _ = run(10 ** 9, 10 ** 9)
        tight, most = run(500, 1000)
        self.assertLessEqual(most, 500 + 1, "先に作った運びが上限を超えた")
        self.assertGreater(tight.trimmed, 0, "たどり終えた運びを手放していない")
        self.assertTrue(np.array_equal(free.layer_rgba(), tight.layer_rgba()), "上限で置いた画素が変わった")

    def test_close_ends_waiting_planner(self):
        """止めた工程（close）は、上限で待っている裏の計算を終わらせる（絵と運びを持ったままの糸を残さない）"""
        from atelier.paint.replay_job import ReplayJob
        before, goal = grain_gradient(96, 128)
        w, h = goal.size
        job = ReplayJob(before, goal, np.zeros((h, w, 4), np.uint8), allow_white=True, exact=True)
        job.AHEAD_MAX = 50
        n0 = threading.active_count()
        job.begin()
        end = time.time() + 120
        while len(job._events) < 50 and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(len(job._events), 50, "上限で待っていない")
        job.close()
        end = time.time() + 10
        while not job._planned and time.time() < end:
            time.sleep(0.02)
        self.assertTrue(job._planned, "close のあとも裏の計算が終わらない")
        self.assertLessEqual(threading.active_count(), n0)


if __name__ == "__main__":
    unittest.main()
