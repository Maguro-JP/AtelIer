"""仕上げが、同じ広さを何回も塗り直さずに手本へ合わせ切ることを確かめる試験（B-515）。

仕上げは色を 64 色までしか試さず、実寸の絵では 7 割の画素が合わずに残った。減らないまま同じ広さを 3 回塗り、そのあと値ごとの色の短い筆で
もう一度塗っていた（仕上げで置く画素が、塗る広さの 3 倍を超える）。色の数を増やし、減らない回を続けない。合わせ切る細かさは変えない。"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402


STROKES_MAX = 2800   # まとめる前の仕上げは 5,526 本
GAP_MAX = 2.02       # まとめる前の仕上げは 2.018


class FinishDoesNotRepaintTest(unittest.TestCase):
    def test_finish_lays_each_place_about_once_and_matches(self):
        from atelier.ai import light_steps
        from atelier.paint import human_paint as hp
        src = Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png").convert("RGB")
        w, h = src.size
        goal = src.crop((w // 2 - 130, 40, w // 2 + 130, 300))
        before = light_steps.base_split(goal)["flat"].convert("RGB")   # 固有色だけの見え方から仕上げる
        a, b = np.asarray(before), np.asarray(goal)
        todo = int(hp.todo_of(a.astype(np.int16), b.astype(np.int16), True, smooth=True).sum())
        self.assertGreater(todo, 10000, "塗る所が少なく、試せていない")
        out, put = a.astype(np.float32).reshape(-1, 3).copy(), 0
        for e in hp.plan(a, b, 17, allow_white=True, exact=True):
            if e[0] == "move" and len(e[2]):
                put += len(e[2])
                out[e[2]] = e[4][:3]
        self.assertLessEqual(put, 1.3 * todo, f"仕上げが同じ所を塗り直した（塗る所 {todo} 画素に {put} 画素を置いた、{put / todo:.2f} 倍）")
        self.assertEqual(int((np.abs(out - b.reshape(-1, 3)).max(axis=1) > hp.FINISH).sum()), 0, "仕上げのあとに手本から外れた画素がある")

    def test_neighbouring_pixels_of_one_face_share_a_stroke(self):
        """B-550: 仕上げが、模型の絵の粒で 1 画素ごとに違う膜の色を選び、1 本 1 画素の筆で塗っていた（実寸で 17.9 万本、4 時間）。
        隣り合う画素を 1 本で塗れる広がりにまとめて筆を減らし、手本との差は増やさない。下の数字は、まとめる前の仕上げを同じ絵で測った物"""
        from atelier.ai import light_steps
        from atelier.paint import human_paint as hp
        from atelier.paint.replay_job import ReplayJob
        src = Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png").convert("RGB")
        w, _h = src.size
        goal = src.crop((w // 2 - 80, 40, w // 2 + 80, 200))
        noise = np.random.default_rng(5).normal(0, 2, (160, 160, 3))   # 模型の絵の粒
        goal = Image.fromarray(np.clip(np.asarray(goal, np.float32) + noise, 0, 255).astype(np.uint8))
        before = light_steps.base_split(goal)["flat"].convert("RGB")
        job = ReplayJob(before, goal, np.zeros((160, 160, 4), np.uint8), below=before, allow_white=True, exact=True)
        values, below = job._layer_values(goal).reshape(160, 160, 4), np.asarray(before, np.float32)
        film, strokes = np.zeros((160 * 160, 4), np.float32), 0
        for e in hp.plan(before, goal, 11, allow_white=True, values=values, below=below, exact=True):
            if e[0] == "lift":
                strokes += 1
            elif len(e[2]):
                film[e[2]] = e[4]
        a = film[:, 3:] / 255.0
        gap = np.abs(np.round(below.reshape(-1, 3) * (1 - a) + film[:, :3] * a) - np.asarray(goal, np.float32).reshape(-1, 3)).max(axis=1)
        self.assertLessEqual(strokes, STROKES_MAX, "仕上げの筆が細切れになっている")
        self.assertLessEqual(float(gap.mean()), GAP_MAX, "筆を減らして、手本から離れた")
        self.assertEqual(int((gap > hp.FINISH).sum()), 0, "仕上げのあとに手本から外れた画素がある")

    def test_a_wide_smooth_picture_is_gathered_in_few_turns(self):
        """B-550: 広い平らな面が 1 回に 1 つしか隣を取り込めず、なめらかな絵で広がりをまとめる計算が画素の数だけ延びた
        （600×800 で 1,920 回、描き始めまで 45 秒）。まとめる回は絵の広さによらず少ない（いまは 35 回ほど）"""
        from unittest import mock
        from atelier.paint import human_paint as hp
        yy, xx = np.mgrid[0:400, 0:300]
        goal = np.clip(np.stack([2 * xx + 60, 2 * yy + 40, 0 * xx + 90], axis=2), 0, 255).astype(np.float32).reshape(-1, 3)
        with mock.patch.object(hp, "_film_fit", side_effect=hp._film_fit) as fit:
            hp._film_faces(goal, np.full_like(goal, 255), np.arange(len(goal)), 400, 300, hp.FACE_COST, True, True)
        self.assertLess(fit.call_count, 400, "広がりをまとめる回が多すぎる")

    def test_the_window_hears_how_far_the_finish_is_painted(self):
        """B-550: 仕上げの間、知らせの文が変わらなかった。筆が何割塗ったかが、減らずに進み、塗る所を全部塗った所まで届く"""
        from PySide6.QtWidgets import QApplication
        from atelier.paint.canvas import Canvas, Layer, blank
        from atelier.paint.replay_job import ReplayJob
        from atelier.paint.tool_queue import ToolQueue
        import time
        app = QApplication.instance() or QApplication([])   # 窓の部品を持っている間、残しておく
        self.assertIsNotNone(app)
        below = Image.new("RGB", (64, 64), (200, 190, 180))
        goal = np.asarray(below).copy()
        goal[8:56, 8:56] = np.linspace(60, 160, 48).astype(np.uint8)[None, :, None]
        canvas = Canvas()
        canvas.new_canvas(64, 64)
        job = ReplayJob(below, Image.fromarray(goal), np.zeros((64, 64, 4), np.uint8), below=below, allow_white=True, exact=True)

        def prepare():
            canvas.layers.append(Layer("仕上げ", blank(64, 64)))
            canvas.rebuild()
            return len(canvas.layers) - 1, job
        queue, told = ToolQueue(canvas, threaded=False), []
        queue.on_progress = lambda *got: told.append(got)
        queue.add("仕上げ", prepare)
        limit = time.monotonic() + 60
        while queue.active() and time.monotonic() < limit:
            queue.step(1 / 60)
            if not job._started:
                time.sleep(0.005)
        self.assertFalse(queue.active(), "仕上げが描き終わらない")
        self.assertGreater(len(told), 5, "塗っている間に知らせが変わらない")
        self.assertEqual(told, sorted(told), "進みが戻った")
        self.assertEqual({name for name, _turn, _pct in told}, {"仕上げ"})
        self.assertEqual(told[-1][2], 100, "塗り終えたのに 100% に届かない")


if __name__ == "__main__":
    unittest.main()
