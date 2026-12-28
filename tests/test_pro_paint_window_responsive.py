"""Pro の色の工程を実寸（1024×1536）で描く間、画面のスレッドが 0.5 秒より長く止まらないこと（B-204、Windows の「応答なし」）。

本物の窓（offscreen の Window）で、清書の線と塗りを置いたあとに、確かめのあとの直しの絵が来た形（「塗り（直し）」）を、
工程の用意（_tool_prepare）から ToolPlayer の本物のタイマーで塗り始めるまで流す。画面のスレッドに 50 ミリ秒ごとの時計を置き、
時計の間が空いた一番長い秒を測る。前は直した囲み（_mend_box。絵全体のならしを 3 回）を画面のスレッドで求め、
工程の移り目に 1.0〜1.6 秒止まった。
"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from tests import test_pro_draw_with_tools as T  # noqa: E402

W, H = 1024, 1536
MOST = 0.5     # 画面のスレッドが止まってよい一番長い秒
BEAT_MS = 50   # 画面のスレッドの時計の間


def _picture(seed, face=(240, 200, 170)):
    """模型の塗りの絵に近い手本（ぼかしと粒 ±5）"""
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse((80, 60, 600, 700), fill=face)
    g.rectangle((200, 700, 800, 1400), fill=(80, 90, 200))
    a = np.asarray(im.filter(ImageFilter.GaussianBlur(1)), np.float32)
    a += np.random.default_rng(seed).integers(-5, 6, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


class ProPaintWindowResponsiveTest(unittest.TestCase):
    setUp = T.ProWindowDrawsWithToolsTest.setUp
    _close = T.ProWindowDrawsWithToolsTest._close

    def test_mend_phase_does_not_stall_the_window(self):
        from PySide6.QtCore import QEventLoop, QTimer
        from atelier.app.window.image_convert import qimage_from_pil
        from atelier.paint.tool_player import ToolPlayer
        w = self.w
        w.canvas.new_canvas(W, H)
        line = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(line).ellipse((80, 60, 600, 700), outline=(0, 0, 0, 255), width=4)
        w._tool_prepare(line.convert("RGB"), "清書", "gpen")
        w._run_layers()["清書"].image = qimage_from_pil(line)
        first = _picture(1)
        w._tool_prepare(first, "塗り", "brush")
        w._run_layers()["塗り"].image = qimage_from_pil(first.convert("RGBA"))
        w.canvas.rebuild()
        self.qapp.processEvents()

        gaps, last = [], [time.monotonic()]

        def beat():
            now = time.monotonic()
            gaps.append(now - last[0])
            last[0] = now
        player = ToolPlayer(w.canvas, threaded=True)
        player.rate = 8.0
        got = {}

        # 直しの手本は先に作る。アプリでは模型の裏のスレッドが渡す絵で、画面のスレッドでは作らない。begin の中で作ると、試験の
        # 手本作り（1024×1536 のぼかしと粒で 0.14 秒）まで画面の止まりに数え、アプリの止まりと見分けられなかった
        second = _picture(2, (230, 180, 150))

        # 線の芯の計算も、手本と同じく裏のスレッドで行う（工程の用意の CPU 時間の半分だった。B-552）
        from unittest import mock
        from atelier.paint import pro_layers as pro
        cores, real = [], pro.ink_core
        watch = mock.patch.object(pro, "ink_core",
                                  lambda *a: (cores.append(threading.current_thread() is threading.main_thread()), real(*a))[1])
        watch.start()
        self.addCleanup(watch.stop)

        def begin():
            index, job = w._tool_prepare(second, "塗り", "brush", previous=first)
            got["name"], got["job"] = w.canvas.layers[index].name, job
            player.start(job, index)
        loop = QEventLoop()
        end = time.monotonic() + 120
        seen = {}

        def check():
            job = got.get("job")
            if job is not None and job._started:
                seen.setdefault("frames", job.frames)
                if job.frames - seen["frames"] > 60 or not player.active():
                    loop.quit()   # 塗り始めてから 60 コマ（1 秒ほど）見た
            if time.monotonic() > end:
                loop.quit()
        hb, chk = QTimer(), QTimer()
        hb.setInterval(BEAT_MS)
        hb.timeout.connect(beat)
        chk.setInterval(100)
        chk.timeout.connect(check)
        hb.start()
        chk.start()
        QTimer.singleShot(200, begin)
        loop.exec()
        hb.stop()
        chk.stop()
        player.stop()
        self.assertEqual("塗り（直し）", got.get("name"))
        self.assertTrue(got["job"]._started, "120 秒で塗り始めなかった")
        self.assertIsNone(player.error)
        self.assertNotIn(True, cores, "線の芯を画面のスレッドで求めた")   # 塗りの行き先は線を除いた絵なので、芯を求めない回もある
        worst = max(gaps)
        print(f"\n画面のスレッドが止まった一番長い秒: {worst:.2f}（時計 {len(gaps)} 回）", file=sys.stderr)
        self.assertLessEqual(worst, MOST, f"画面のスレッドが {worst:.2f} 秒止まった（Windows では「応答なし」になる）")

    def test_ink_parts_are_measured_off_the_window_thread(self):
        """清書の道具ごとの受け持ち（印の線を全部描いて決める。実寸で 1.5 秒）を、画面のスレッドで求めない（B-552）"""
        from unittest import mock
        from atelier.paint import pro_layers as pro
        from atelier.paint.stroke_render import render
        w = self.w
        w.canvas.new_canvas(400, 600)
        w.PRO_TOOL_THREADED = True   # 窓と同じく、道具の計算を別のスレッドで行う（setUp は step で進める試験のために切っている）
        w._pro_tool_queue = None
        strokes = [{"tool": t, "width": wide, "color": (20, 20, 20), "points": [(40.0 + k, y, 1.0) for k in range(0, 300, 3)]}
                   for t, wide, y in (("gpen", 5.0, 100.0), ("pen", 2.0, 200.0), ("gpen", 5.0, 300.0))]
        img = render(strokes, (400, 600))
        tag = {"layer": "清書", "phase": "清書", "tool": "gpen", "strokes": strokes}
        asked = []
        real = pro.tool_parts
        with mock.patch.object(pro, "tool_parts",
                               lambda *a: (asked.append(threading.current_thread() is threading.main_thread()), real(*a))[1]):
            w.tool_draw_phase(img, tag)
            queue = w._tool_queue()
            end = time.monotonic() + 60
            while queue.player.ops_given == 0 and time.monotonic() < end:   # 初めの線が届くまで（受け持ちはその前に決まる）
                self.qapp.processEvents()
                time.sleep(0.005)
            given = queue.player.ops_given
            queue.finish()
        self.assertEqual(len(strokes), given, "清書を引き始めなかった")
        self.assertEqual([], w._tool_queue().failures)
        self.assertEqual([False], asked, "道具の受け持ちを、画面のスレッドで求めた（または 1 回でない）")
        self.assertEqual(["gpen", "pen"], [t for t, _ in real(tag, img.size, (400, 600))])


if __name__ == "__main__":
    unittest.main()
