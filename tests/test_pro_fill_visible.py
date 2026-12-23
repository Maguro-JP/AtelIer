"""Pro の塗り（下塗り）の工程が、筆の動きとして少しずつ見え、人の筆の PRO_SPEED 倍より速く走らず、線を出さないことを止める試験。

利用者の報告（2026-12-15）: 「Pro 下塗りで超高速で見えない / 線も塗りで出現してる / 筆も見えない」。
- 画素は、筆先が通り過ぎた所までに置く。前は区切り（筆の 1 区切り）の終わりで区切りの丸ごとを置いたので、
  筆先が何コマもかけて進んだ区切りが、終わりのコマで一度に現れた
- 筆は経った秒の分だけ進む。前は画面のコマが 1/60 秒より短いと、コマごとに必ず 1 コマ分進み、速さが倍になった（B-213）
- 塗りの手本（pro.layer_target の塗り）に、模型の絵の線（細い暗い画素）を入れない。前は固有色の絵に線が残り、
  塗りの筆が線を描いた（模型の設定画の人物で、線とみる画素が 10,295 → 372）
- 筆は 1 コマに筆の半径の半分（ReplayJob.STEP_R）までしか進まず、筆先の丸の下にも色を置く（太い筆のまま、筆の跡に沿って色が付いて見える）
筆の絵（brush_tip.TipView）を色の工程で出すことは tests/test_pro_paint_keeps_lines.py が見る。
"""
import math
import os
import sys
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402

SHEET = Path(__file__).resolve().parents[1] / "library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg"
SIDE = (964, 216, 1504, 2168)   # 三面図の横向きの人物（模型が描いた絵、元の画素のまま）


def figure(scale=2):
    im = Image.open(SHEET).convert("RGB").crop(SIDE)
    return im.resize((im.width // scale, im.height // scale), Image.LANCZOS)


def line_pixels(img) -> np.ndarray:
    """細い暗い線の画素: 5×5 の明るさの閉じ（最大→最小）より 40 を超えて暗く、明るさが 110 より暗い画素"""
    lum = img.convert("L")
    a = np.asarray(lum, np.int16)
    c = np.asarray(lum.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5)), np.int16)
    return (c - a > 40) & (a < 110)


def planned(job):
    job.begin()
    end = time.time() + 300
    while not job._planned and time.time() < end:
        time.sleep(0.05)
    return job


class ProFillVisibleTest(unittest.TestCase):
    def test_fill_target_has_no_lines(self):
        """塗りの手本に、模型の絵の線を残さない（線は線画・清書の工程の物）"""
        from atelier.paint import pro_layers as pro
        pic = figure(1)
        target = pro.layer_target("塗り", pic, Image.new("RGB", pic.size, "white"))
        got, base = int(line_pixels(target).sum()), int(line_pixels(pic).sum())
        self.assertGreater(base, 5000, "手本の絵に線が少ない（試せていない）")
        self.assertLess(got, base * 0.05, f"塗りの手本に線が {got} 画素残った（手本の絵の線は {base} 画素）")

    def test_pixels_appear_only_where_the_tip_passed_this_frame(self):
        """どのコマも、そのコマで置いた画素は、前のコマの筆先からこのコマの筆先までの筆の丸の通り道の中"""
        from atelier.paint.replay_job import ReplayJob
        pic = figure(4)
        w, h = pic.size
        job = planned(ReplayJob(Image.new("RGB", pic.size, "white"), pic, np.zeros((h, w, 4), np.uint8), opaque=True))
        yy, xx = np.mgrid[0:h, 0:w]
        prev_mask = job._placed.copy() if hasattr(job, "_placed") else np.zeros((h, w), bool)
        prev_tip, late, frames = None, 0, 0
        while not job.done:
            at0 = job._at
            job.advance(1)
            frames += 1
            new = job._placed & ~prev_mask
            prev_mask = job._placed.copy()
            tip = job.tip
            # このコマに筆先がたどった道: 前のコマの筆先、このコマで通り過ぎた運びの点、このコマの終わりの筆先
            path = [] if prev_tip is None else [prev_tip]
            path += [e[1] for e in job._events[at0:job._at] if e[0] == "move"]
            if tip is not None:
                path.append(tip)
            if new.any():
                self.assertTrue(path, "筆先が無いのに画素が現れた")
                swept = np.zeros((h, w), bool)
                for a, b in zip(path, path[1:] or path):
                    r = max(a[2], b[2]) + 1.5
                    dx, dy = b[0] - a[0], b[1] - a[1]
                    n = dx * dx + dy * dy
                    t = np.clip(((xx - a[0]) * dx + (yy - a[1]) * dy) / n, 0, 1) if n else 0.0
                    swept |= (xx - (a[0] + t * dx)) ** 2 + (yy - (a[1] + t * dy)) ** 2 <= r * r
                late += int((new & ~swept).sum())
            prev_tip = tip if tip is not None else (path[-1] if path else prev_tip)
            self.assertLess(frames, 100000)
        # 前は区切りの終わりで区切りの丸ごとを置き、筆先が前のコマまでに通り過ぎた所が遅れて一度に現れた
        self.assertEqual(0, late, f"このコマに筆先が通っていない所に現れた画素 {late}")

    def test_brush_does_not_run_faster_than_pro_speed_in_real_time(self):
        """画面のコマが 1/60 秒より短くても長くても、筆の進むコマの数は経った秒 × 60 を超えない"""
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from tests.test_editing import app
        from atelier.paint.canvas import Canvas
        from atelier.paint.replay_job import ReplayJob
        from atelier.paint.tool_player import ToolPlayer
        app()
        pic = figure(4)
        w, h = pic.size
        for dt in (0.008, 0.016, 0.025):
            canvas = Canvas()
            canvas.new_canvas(w, h)
            job = planned(ReplayJob(Image.new("RGB", pic.size, "white"), pic, np.zeros((h, w, 4), np.uint8), opaque=True))
            p = ToolPlayer(canvas, threaded=False)
            p.start(job, 0)
            steps = 0
            while p.active() and steps < 200:
                p.step(dt)
                steps += 1
            self.assertLessEqual(job.frames, math.ceil(steps * dt * ToolPlayer.REPLAY_FPS) + 1,
                                 f"画面のコマ {dt} 秒で、{steps * dt:.2f} 秒に筆が {job.frames} コマ進んだ")
            p.stop()


class ProFillLooksPaintedTest(unittest.TestCase):
    """太い筆のまま、筆が紙の上を動き、筆の跡に沿って色が付いて見えること。
    前は 1 コマに筆が半径の 1.7 倍進み（筆を上げて運ぶ所は 4.2 倍飛んだ）、筆先から半径の 5 倍離れた所にも色が現れ、
    筆先の丸の前の半分は筆が過ぎてから色が付いた（270×976 の模型の設定画の人物）"""

    def test_brush_moves_by_its_footprint_and_paints_under_it(self):
        from atelier.paint.replay_job import ReplayJob
        pic = figure(4)
        w, h = pic.size
        job = planned(ReplayJob(Image.new("RGB", pic.size, "white"), pic, np.zeros((h, w, 4), np.uint8), opaque=True))
        prev_mask = job._placed.copy()
        prev, prev_up = None, None
        fast = far = gap = frames = 0
        while not job.done:
            at, cut = job._at, job.trimmed
            job.advance(1)
            # このコマに通った区切りに、置く画素の無い区切り（塗り終えた所を通ってつなぐ所）があったか
            # 先に作った運びは TRIM_AT ごとに前を捨てて番号を詰める（replay_job._release）。詰めたコマは、詰めた数だけ戻して読む。
            # 戻せない（このコマに通った運びを捨てた）コマは、通った区切りが読めないので、置く画素の無い区切りを通ったとみなす
            at -= job.trimmed - cut
            passed = job._events[max(at, 0):job._at + 1] + ([("move", (0, 0, 0), [], [], None)] if at < 0 else [])
            glided = any(e[0] == "move" and not len(e[2]) for e in passed)
            frames += 1
            tip = job.tip
            new = job._placed & ~prev_mask
            prev_mask = job._placed.copy()
            if tip is None:
                prev = None
                continue
            r = tip[2]
            if prev is not None:
                step = math.dist(prev[:2], tip[:2])
                # 筆を上げて運ぶ所と、置く画素の無い区切りは、画面が変わらないので、筆の太さで刻まず塗る速さの TRAVEL_X 倍で運ぶ
                # （B-374。半径で刻むと、細い筆の運びの間ずっと画面が止まって見えた）。画素を置く所は今までどおり半径の STEP_R 倍まで
                # 細い筆は人の筆の FINE_FLOOR 倍までは進む（細い所を人の 10 分の 1 の速さでなぞらない）
                # 上げて運ぶ所は、筆の印も画素も出ないので、離れた所へも LIFT_FRAMES コマまでで運ぶ（B-513）
                limit = (math.hypot(w, h) if (prev_up or not job.touching) else job.speed * ReplayJob.TRAVEL_X if glided
                         else max(ReplayJob.STEP_R * max([r, prev[2]] + [e[1][2] for e in passed if e[0] == "move"]),
                                  ReplayJob.FINE_FLOOR * job.speed))
                # 筆圧で区切りごとに半径が変わる（0.1.466）ので、そのコマで通った区切りのいちばん太い筆の半径で見る
                fast += step > limit + 1e-6
            if new.any():
                ys, xs = np.nonzero(new)
                # 色が現れてよいのは、このコマに筆先が通った所の丸の中（細い筆は人の筆の FINE_FLOOR 倍まで進むので、その道のりの分も）
                # 塗り終えて筆を上げ、同じコマのうちに次の所へ運んだとき（B-513）は、最後に塗った所から測る。細い筆がすぐ近く
                # （job.near の内）の続きを塗ったコマは、その近さの分も（塗って進む分と合わせる）
                (ax, ay) = job.dabs[-1][1] if job.dabs else tip[:2]
                far += float(np.sqrt((xs - ax) ** 2 + (ys - ay) ** 2).max()) > max(2.3 * r, ReplayJob.FINE_FLOOR * job.speed + job.near + 1.3 * r)
            part = job._part
            if job.touching and part is not None and part[0] == job._at:
                sidx = part[1]
                yy, xx = np.divmod(sidx.astype(np.int64), w)
                under = (xx - tip[0]) ** 2 + (yy - tip[1]) ** 2 <= r * r
                gap += int((under & ~job._placed.reshape(-1)[sidx]).sum())
            prev, prev_up = tip, not job.touching
            self.assertLess(frames, 200000)
        self.assertGreater(frames, 100, "塗ったコマが少ない（試せていない）")
        self.assertEqual(0, fast, f"筆が 1 コマに筆の半径の {ReplayJob.STEP_R} 倍より進んだコマ {fast}")
        self.assertEqual(0, far, f"筆先から筆の半径の 2.3 倍より離れた所に色が現れたコマ {far}")
        self.assertEqual(0, gap, f"筆先の丸の下で、色が付いていない画素 {gap}")


if __name__ == "__main__":
    unittest.main()
