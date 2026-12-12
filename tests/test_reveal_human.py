"""描く様子の見せ方を、人の筆の動きにするための試験。

基準は 3 つ。
(a) 順番: 色は多い色から・大きい面から・主役（真ん中）から塗り、細かい所は後。線は外形を 1 本でなぞる。
(b) 見せ終わった絵は、渡された絵と 1 画素も違わない（見せ方が絵を変えない）。
(c) 見せている間に、描く側（裏の糸）が待たされない。先に出来た工程の絵は飛ばさずに届いた順に見せ、
    たまったら筆を速めて追い付く。止めたら、見せている筆もすぐ止まる。
"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

BLUE, RED, GREEN, GOLD = (60, 120, 220), (220, 60, 60), (70, 170, 90), (230, 190, 60)


def when(plan, box):
    """box（元の絵の座標）の中の画素が出る時刻の真ん中"""
    x0, y0, x1, y1 = [int(v * plan.scale) for v in box]
    t = plan.t[y0 + 2:y1 - 1, x0 + 2:x1 - 1]
    return float(np.median(t[np.isfinite(t)]))


class OrderTest(unittest.TestCase):
    def test_bigger_face_before_a_nearer_small_one(self):
        """大きい面から塗る。一番大きい面のすぐ隣の小さな面より、離れた中くらいの面が先"""
        from atelier.paint.brush_reveal import Plan
        big, mid, small = (10, 10, 150, 390), (250, 150, 390, 330), (160, 10, 200, 50)
        im = Image.new("RGB", (400, 400), "white")
        d = ImageDraw.Draw(im)
        d.rectangle(big, fill=BLUE)
        d.rectangle(mid, fill=RED)
        d.rectangle(small, fill=GREEN)
        p = Plan(None, im)
        self.assertLess(when(p, big), when(p, mid))
        self.assertLess(when(p, mid), when(p, small), "隣の小さな面が、離れた大きい面より先に塗られた")

    def test_main_subject_before_the_edge(self):
        """主役（絵の真ん中）から塗る。端の面が少し大きくても、真ん中の面が先"""
        from atelier.paint.brush_reveal import Plan
        center, edge = (150, 150, 250, 250), (5, 5, 110, 110)
        im = Image.new("RGB", (400, 400), "white")
        d = ImageDraw.Draw(im)
        d.rectangle(center, fill=RED)
        d.rectangle(edge, fill=BLUE)
        p = Plan(None, im)
        self.assertLess(when(p, center), when(p, edge))

    def test_most_used_color_first(self):
        """多い色から塗る。同じ色の面は続けて塗り切ってから、次の色へ移る"""
        from atelier.paint.brush_reveal import Plan
        left, right, top = (40, 170, 70, 230), (330, 170, 360, 230), (175, 20, 225, 70)
        im = Image.new("RGB", (400, 400), "white")
        d = ImageDraw.Draw(im)
        d.rectangle(left, fill=GOLD)     # 2 か所で合わせて一番多い色
        d.rectangle(right, fill=GOLD)
        d.rectangle(top, fill=BLUE)      # 1 か所の面としては一番大きいが、色としては少ない
        p = Plan(None, im)
        self.assertLess(max(when(p, left), when(p, right)), when(p, top))

    def test_details_come_after_the_big_faces(self):
        from atelier.paint.brush_reveal import Plan
        im = Image.new("RGB", (400, 400), "white")
        d = ImageDraw.Draw(im)
        d.rectangle((100, 100, 300, 300), fill=RED)
        dots = [(20 + i * 45, 30, 28 + i * 45, 38) for i in range(8)]
        for b in dots:
            d.rectangle(b, fill=GOLD)
        p = Plan(None, im)
        first_dot = min(float(np.min(p.t[int(b[1] * p.scale) + 1:int(b[3] * p.scale), int(b[0] * p.scale) + 1:int(b[2] * p.scale)]))
                        for b in dots)
        self.assertLess(when(p, (100, 100, 300, 300)), first_dot)

    def test_outline_is_not_split_along_its_width(self):
        """閉じた外形の太い線は、幅の中で 2 つに割らずに 1 本でなぞる。
        前は線の外側の半分が先に、内側の半分がずっと後に出て、細い線が後から太った"""
        from atelier.paint.brush_reveal import Plan
        im = Image.new("RGB", (400, 400), "white")
        d = ImageDraw.Draw(im)
        d.polygon([(120, 60), (280, 60), (340, 340), (60, 340)], outline="black", width=5)
        d.line((150, 200, 250, 200), fill="black", width=3)   # 外形の内側の線（細部）
        p = Plan(None, im)
        y = int(200 * p.scale)
        row = p.t[y, :int(140 * p.scale)]   # 左の辺を横切る 1 行
        tt = row[np.isfinite(row)] * p.seconds
        self.assertGreater(len(tt), 2)
        self.assertLess(float(tt.max() - tt.min()), 0.5, "線の幅の中で、出る時刻が離れている（線が縦に割れた）")

    def test_face_is_painted_with_a_few_broad_strokes(self):
        """大きな面は、何本かの太い筆で塗る。縁の数画素ごとに筆を出して跳び回らない"""
        from atelier.paint.brush_reveal import Plan
        line = Image.new("RGB", (400, 400), "white")
        d = ImageDraw.Draw(line)
        d.ellipse((80, 80, 320, 320), outline="black", width=5)
        col = line.copy()
        ImageDraw.floodfill(col, (200, 200), RED)
        ImageDraw.floodfill(col, (10, 10), (190, 215, 240))
        p = Plan(line, col)
        fills = [s for s in p.strokes if s[2] == "fill"]
        self.assertLess(len(fills), 40, f"面を {len(fills)} 本の筆で塗っている")
        short = [s for s in fills if (s[1] - s[0]) * p.seconds < 0.03]
        self.assertLess(len(short), 0.3 * len(fills), "一瞬だけの筆が多い")


class PaceTest(unittest.TestCase):
    def setUp(self):
        from atelier.paint.brush_reveal import Plan
        im = Image.new("RGB", (400, 400), "white")
        d = ImageDraw.Draw(im)
        for i, n in enumerate((20, 40, 80, 160, 320)):   # 長さの違う離れた線
            d.line((40, 40 + i * 70, 40 + n, 40 + i * 70), fill="black", width=3)
        for i in range(6):
            d.line((250 + i * 20, 300, 258 + i * 20, 330), fill="black", width=2)
        self.plan = Plan(None, im)

    def test_long_strokes_move_faster(self):
        """筆の速さは一定にしない。長い筆ほど速く運ぶ"""
        p = self.plan
        full = float(np.hypot(*p.full))
        speed = []
        for a0, a1, _k in p.strokes:
            pts = [p.tip(a0 + (a1 - a0) * f) for f in np.linspace(0.02, 0.98, 12)]
            pts = np.array([(q[0], q[1]) for q in pts if q])
            length = float(np.hypot(*np.diff(pts, axis=0).T).sum())
            if length > 0.02 * full:
                speed.append((length, length / ((a1 - a0) * p.seconds)))
        speed.sort()
        self.assertGreaterEqual(len(speed), 4)
        self.assertGreater(speed[-1][1], 1.3 * speed[0][1], "長い筆と短い筆が同じ速さで動いている")

    def test_pauses_between_strokes_vary(self):
        """筆と筆の間に短い間を置き、その長さは毎回同じにしない"""
        p = self.plan
        gaps = [(b[0] - a[1]) * p.seconds for a, b in zip(p.strokes, p.strokes[1:])]
        self.assertGreaterEqual(len(gaps), 5)
        self.assertGreaterEqual(min(gaps), 0.04 - 1e-6)
        self.assertGreater(float(np.std(gaps)), 0.01, "間が全部同じ長さ")
        self.assertLess(max(gaps), 0.6)


def stage_pictures(size):
    """工程が進むごとに描き足した絵（線 → 1 色 → 2 色 → 3 色）"""
    w, h = size
    out = []
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    d.ellipse((w * 0.3, h * 0.2, w * 0.7, h * 0.8), outline="black", width=4)
    out.append(im.copy())
    ImageDraw.floodfill(im, (w // 2, h // 2), RED)
    out.append(im.copy())
    ImageDraw.floodfill(im, (5, 5), (190, 215, 240))
    out.append(im.copy())
    d.rectangle((w * 0.45, h * 0.45, w * 0.55, h * 0.55), fill=GOLD)
    out.append(im.copy())
    return out


class QueueTest(unittest.TestCase):
    """見せている間に次の工程の絵が出来たとき"""

    def _run(self, body):
        from tests.test_uifix import spin
        from tests.test_works import window
        with TemporaryDirectory() as d:
            w = window(d)
            # 筆（brush_reveal.Player）で工程の絵を見せる経路を測る。Pro の既定の道具で描く経路は
            # tests/test_pro_draw_with_tools.py が測る
            w.PRO_TOOL_DRAW = False
            try:
                body(w)
            finally:
                pl = getattr(w, "_phase_player", None)
                if pl is not None:
                    pl.finish()
                w.hide()
                w.deleteLater()
                spin()

    def test_worker_is_not_held_and_every_stage_is_shown_in_order(self):
        from PySide6.QtCore import QObject, Signal

        from atelier.ai.phases import PHASE_TAG
        from atelier.paint import brush_reveal as br
        from tests.test_uifix import app

        class Emitter(QObject):
            made = Signal(object, object)

        def body(w):
            pics = stage_pictures(w.canvas.size_px())
            started, ui_block, ui_wall = [], [], []
            real_start, real_tick, real_plan = br.Player._start, br.Player._tick, br.Plan
            # 機械が混んでいるとき（試験を並べて流す、ほかの処理が CPU を使う）は、この処理が順番を待っている間も
            # 時計が進む。壁の時計で測ると、その待ちまで「画面の糸を止めた」「見せるのが遅い」に数えて、回ごとに別の所で落ちた。
            # 測る物は、この処理が自分で使った時間（糸の CPU 時間）と、機械に待たされた分を除いた見せる長さにする
            plan_cpu, waited_plan, clamped = [0.0], [0.0], [0.0]

            class TimedPlan(real_plan):   # 運びの計算（裏の糸）が自分で使った時間
                def __init__(s, *a, **k):
                    c = time.thread_time()
                    super().__init__(*a, **k)
                    plan_cpu[0] += time.thread_time() - c

                def fill(s):
                    c = time.thread_time()
                    super().fill()
                    plan_cpu[0] += time.thread_time() - c

                def prepare_play(s):
                    c = time.thread_time()
                    super().prepare_play()
                    plan_cpu[0] += time.thread_time() - c

            def spy(self, before, after, keep):
                started.append(np.asarray(after.convert("RGB")).copy())
                self._spy_prev = time.monotonic()
                return real_start(self, before, after, keep)

            def tick(self):
                now = time.monotonic()
                prev = getattr(self, "_spy_prev", None)
                if self.t < 0 and prev is not None:
                    waited_plan[0] += now - prev   # 運びの計算が届くのを待っている（壁の時計）
                elif self.t >= 0 and self._last is not None:
                    clamped[0] += max(0.0, now - self._last - self.MAX_LAG)   # コマが遅れて、筆が進めずに失った時間
                self._spy_prev = now
                return real_tick(self)

            real_show = w.show_phase_work

            def timed(img, tag):
                t0, c0 = time.time(), time.thread_time()
                real_show(img, tag)
                ui_block.append(time.thread_time() - c0)
                ui_wall.append(time.time() - t0)
            em = Emitter()
            em.made.connect(timed)
            waited = []

            def worker():   # 描く側。工程の絵が出来るたびに渡し、見せ終わりを待たずに次の工程へ進む
                t0 = time.time()
                for i, im in enumerate(pics):
                    tag = {"no": i + 1, "need": len(pics), "phase": "試し"}
                    im.info[PHASE_TAG] = tag
                    em.made.emit(im, tag)
                    time.sleep(0.05)   # 次の工程を描く時間の代わり
                waited.append(time.time() - t0 - 0.05 * len(pics))
            br.Player._start, br.Player._tick, br.Plan = spy, tick, TimedPlan
            try:
                th = threading.Thread(target=worker)
                t0 = time.time()
                th.start()
                seconds, plans, fastest = [], [], 1.0
                while time.time() - t0 < 90:
                    app().processEvents()
                    pl = getattr(w, "_phase_player", None)
                    if pl is not None and pl.plan is not None and not any(pl.plan is q for q in plans):
                        plans.append(pl.plan)   # 運びを持ち続ける（捨てると、次の運びが同じ番地に出来て見分けられない）
                        seconds.append(pl.plan.seconds)
                    fastest = max(fastest, getattr(pl, "rate", 1.0) if pl is not None else 1.0)
                    if not th.is_alive() and len(ui_block) == len(pics) and pl is not None and not pl.active():
                        break
                    time.sleep(0.002)
                took = time.time() - t0
                th.join(5)
            finally:
                br.Player._start, br.Player._tick, br.Plan = real_start, real_tick, real_plan
            # 機械に待たされた分: 運びの計算を待った壁の時計のうち、計算そのものに使っていない時間と、遅れたコマで失った時間
            busy = max(0.0, waited_plan[0] - plan_cpu[0]) + clamped[0]
            self.assertTrue(waited and waited[0] < 0.5, f"描く側が {waited} 秒待たされた")
            self.assertLess(max(ui_block), 0.5, f"画面の糸を {max(ui_block):.2f} 秒止めた（壁の時計では {max(ui_wall):.2f} 秒）")
            # 工程の絵は 1 枚も飛ばさず、届いた順に見せる
            self.assertEqual(len(started), len(pics), f"{len(pics)} 枚のうち {len(started)} 枚しか見せていない")
            for got, want in zip(started, pics):
                self.assertTrue(np.array_equal(got, np.asarray(want.convert("RGB"))))
            # たまった分は速めて追い付く
            self.assertGreater(fastest, 1.5, "待ちがたまっても筆が速まっていない")
            self.assertLess(took - busy, sum(seconds) + 2.0,
                            f"{took - busy:.1f} 秒かかった（壁の時計 {took:.1f} 秒から機械に待たされた {busy:.1f} 秒を除いた。"
                            f"等速なら {sum(seconds):.1f} 秒）")
            # (b) 見せ終わった絵は、渡された最後の絵と 1 画素も違わない
            from atelier.app.window.image_convert import qimage_to_pil
            end = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB"))
            self.assertTrue(np.array_equal(end, np.asarray(pics[-1].convert("RGB"))))
            print(f"\n[測った値] 描く側が待った {waited[0]:.3f} 秒 / 画面の糸を止めた最大 {max(ui_block) * 1000:.0f} ミリ秒"
                  f"（壁の時計 {max(ui_wall) * 1000:.0f} ミリ秒） / {len(pics)} 枚を {took:.1f} 秒で見せた"
                  f"（運びの計算 {plan_cpu[0]:.1f} 秒、待った {waited_plan[0]:.1f} 秒、遅れたコマ {clamped[0]:.1f} 秒。"
                  f"等速なら {sum(seconds):.1f} 秒）")
        self._run(body)

    def test_every_queued_picture_ends_exactly_as_given(self):
        """(b) 待ち行列で続けて見せても、1 枚ごとの見せ終わりは渡された絵と 1 画素も違わない"""
        from atelier.paint import brush_reveal as br
        from tests.test_uifix import app

        def body(w):
            pics = stage_pictures((240, 240))
            pl = br.Player(w.canvas)
            ends = []
            show_overlay = pl._overlay

            def record(frame):
                if isinstance(frame, Image.Image):
                    ends.append(frame.convert("RGB").tobytes())
                show_overlay(frame)

            pl._overlay = record
            pl.show(None, pics[0], keep=True)
            for im in pics[1:]:
                pl.show(None, im, keep=True)
            t0 = time.time()
            while pl.active() and time.time() - t0 < 90:
                app().processEvents()
                time.sleep(0.002)
            self.assertEqual(ends[0], Image.new("RGB", pics[0].size, "white").tobytes())
            self.assertEqual(len(ends[1:]), len(pics))
            for frame, want in zip(ends[1:], pics):
                self.assertEqual(frame, want.convert("RGB").tobytes())
            self.assertTrue(np.array_equal(np.asarray(pl.shown.convert("RGB")), np.asarray(pics[-1])))
        self._run(body)

    def test_stop_ends_the_reveal_at_once(self):
        """緊急停止を押したら、見せている筆と待ちの絵もすぐ止まる（止めたあとに古い工程の絵を見せ続けない）"""
        from atelier.paint import brush_reveal as br
        from tests.test_uifix import app

        def body(w):
            pics = stage_pictures(w.canvas.size_px())
            w._phase_player = pl = br.Player(w.canvas)
            for im in pics:
                pl.show(None, im, keep=True)
            for _ in range(20):
                app().processEvents()
                time.sleep(0.01)
            self.assertTrue(pl.active())
            t0, c0 = time.time(), time.thread_time()
            w.stop()
            # 止めるのに使った画面の糸の時間で測る（壁の時計は、機械が混むとこの糸が順番を待つ間も進む）
            self.assertLess(time.thread_time() - c0, 0.5, f"止めるのに {time.time() - t0:.2f} 秒（壁の時計）かかった")
            self.assertFalse(pl.active(), "止めたあとも筆が動いている")
        self._run(body)


class PlanEndTest(unittest.TestCase):
    def test_last_frame_is_the_given_picture(self):
        """(b) 運びの最後のコマは渡された絵そのもの。途中のコマも、前の絵か次の絵の画素だけで出来ている"""
        from atelier.paint.brush_reveal import Plan
        pics = stage_pictures((400, 400))
        for before, after in zip([None] + pics, pics):
            p = Plan(before, after)
            a = np.asarray(after.convert("RGB"))
            b = np.full_like(a, 255) if before is None else np.asarray(before.convert("RGB"))
            self.assertTrue(np.array_equal(np.asarray(p.frame(1.0)), a))
            last = float(p.t[np.isfinite(p.t)].max()) if np.isfinite(p.t).any() else 0.0
            self.assertTrue(np.array_equal(np.asarray(p.frame(last)), a), "筆が通り終えても残った差がある")
            mid = np.asarray(p.frame(0.5))
            self.assertTrue(bool(((mid == a).all(axis=2) | (mid == b).all(axis=2)).all()))


if __name__ == "__main__":
    unittest.main()


class FinishWithPendingTest(unittest.TestCase):
    def test_touch_while_interim_plays_ends_at_last_pending(self):
        """途中の絵を見せている間に出来た絵が待ちに入り、そこで切り上げたら、途中の絵の重ね絵を残さない。
        前は待ちを捨てるだけで、途中の絵が出来た絵の上に残り、描くのが途中で止まったように見えた"""
        from PIL import Image
        from atelier.paint.brush_reveal import Player

        from atelier.paint.canvas import Canvas
        from tests.test_uifix import app
        app()
        c = Canvas()
        c.new_canvas(64, 96)
        pl = Player(c)
        blank, mid, done = (Image.new("RGB", (64, 96), col) for col in ("white", (90, 90, 160), (200, 60, 60)))
        pl.show(blank, mid, keep=True)      # 途中の絵（重ね絵として残す）
        pl.show(mid, done, keep=False)      # 出来た絵（レイヤーに置いてあるので、見せ終えたら重ね絵を外す）
        # 出来た絵は途中の絵の運びの後ろに溜めず、途中の絵の運びを打ち切ってすぐ見せ始める（tests/test_pro_undone_reveal.py）
        self.assertFalse(pl._pending)
        self.assertIs(pl.final, done)
        pl.finish()
        self.assertFalse(c.overlay.isVisible())   # 重ね絵は外れ、置いてある出来た絵が見える
        self.assertFalse(pl._pending)
        pl.show(blank, mid, keep=True)
        pl.show(mid, done, keep=True)       # 待ちの最後も途中の絵なら、その絵を重ね絵として残す
        pl.finish()
        self.assertTrue(c.overlay.isVisible())


class TopDownTest(unittest.TestCase):
    """人は線を上から下へ引く。線を下から上へ引く動きにしない"""

    def test_line_starts_at_upper_or_left_end(self):
        from atelier.paint import brush_reveal as br
        tall = {(y, 5) for y in range(3, 40)}
        self.assertEqual(br._walk(tall, (39, 5))[0], (3, 5))      # 筆が下にあっても、縦の線は上の端から
        wide = {(7, x) for x in range(2, 50)}
        self.assertEqual(br._walk(wide, (7, 49))[0], (7, 2))      # 横の線は左の端から
