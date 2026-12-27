"""新しい Pro（AtelIer Dev）の「トーン」の工程: 線の切れと段差の見分け、面ごとの濃さ、点の並び、窓で貼る・直す・続ける所。"""
import os
import sys
import time
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_dev_pro_flow import picture, setUpModule  # noqa: E402,F401  線を読む網は使わない


def ink_of(draw_lines, size=(240, 240)):
    """4 倍の大きさで描いて縮めた、縁のなめらかな線の RGBA"""
    big = Image.new("L", (size[0] * 4, size[1] * 4))
    draw_lines(ImageDraw.Draw(big))
    a = np.asarray(big.resize(size, Image.BOX))
    out = np.zeros((*a.shape, 4), np.uint8)
    out[..., 3] = a
    return out


def frame(d, gap=None, step=0):
    """閉じた四角。gap は上の線を切る幅、step は上の線の右半分を下げる量（画素）"""
    d.line([(160, 800), (160, 160)], fill=255, width=12)
    d.line([(800, 800), (800, 160)], fill=255, width=12)
    d.line([(154, 800), (806, 800)], fill=255, width=12)
    g = (gap or 0) * 2
    d.line([(154, 160), (480 - g, 160)], fill=255, width=12)
    d.line([(480 + g, 160 + step * 4), (806, 160 + step * 4)], fill=255, width=12)


class Gaps(unittest.TestCase):
    def near(self, rgba, at, reach=10):
        from atelier.dev.pro_flow import tone_gaps
        return [g for g in tone_gaps.find(rgba) if np.hypot(g.at[0] - at[0], g.at[1] - at[1]) <= reach]

    def test_a_cut_leaks_and_a_step_is_seen_but_a_whole_line_is_not(self):
        """切れた輪郭は、面が背景へ漏れることで見つける。段差も見つける。つながった線では鳴らない"""
        from atelier.dev.pro_flow import tone_gaps
        for gap in (4, 7):
            got = self.near(ink_of(lambda d: frame(d, gap)), (120, 40))
            self.assertTrue(got and got[0].leaked, gap)
        got = self.near(ink_of(lambda d: frame(d, step=3)), (120, 41))
        self.assertEqual([g.kind for g in got], ["段差"])
        self.assertEqual(tone_gaps.find(ink_of(frame)), [])

    def test_strands_left_open_on_purpose_are_not_mended(self):
        """先の細る開いた線（髪の先、布のひだの端）は、近くに別の線があっても切れとして数えない"""
        from atelier.dev.pro_flow import tone_gaps

        def hair(d):
            for k in range(6):
                x = 200 + k * 110
                for t in np.linspace(0, 1, 200):   # 下へ行くほど細くなって終わる
                    r = 7 * (1 - t) + 0.3
                    px, py = x + 60 * t * t, 120 + 560 * t
                    d.ellipse((px - r, py - r, px + r, py + r), fill=255)
            d.line([(100, 740), (900, 740)], fill=255, width=12)
        self.assertEqual([(g.kind, g.at) for g in tone_gaps.find(ink_of(hair))], [])


class Shade(unittest.TestCase):
    def test_one_tone_for_a_face_and_white_stays_paper(self):
        """線で囲まれた面は 1 つの濃さにそろい、明るい所は紙のまま、暗い所はベタになる"""
        from atelier.dev.pro_flow import tone_shade
        size, base = (240, 240), np.full((240, 240, 3), 245.0)
        noise = np.random.default_rng(0).normal(0, 6, (240, 240, 1))
        base[42:200, 42:120] = 120
        base[42:200, 120:200] = 12
        ink = ink_of(lambda d: (frame(d), d.line([(480, 160), (480, 800)], fill=255, width=12)))[..., 3] >= 100
        dense, kind = tone_shade.shade(Image.fromarray(np.uint8(np.clip(base + noise, 0, 255))), ink)
        self.assertEqual(dense.shape, size)
        self.assertEqual(len(np.unique(dense[46:194, 46:114])), 1)
        self.assertTrue(0.1 < dense[100, 80] / 255 < 0.65)
        self.assertEqual(int(dense[46:194, 126:194].min()), 255)
        self.assertEqual(int(dense[:30].max()), 0)
        self.assertEqual(int(kind[:30].max()), 0)

    def test_dots_share_one_grid_over_the_whole_picture(self):
        """面の境でも点の並びはずれない。濃さが変わっても点の真ん中は同じ所にあり、濃さの割合だけ紙を覆う"""
        from atelier.paint import tone_layer
        flat = {v: tone_layer.screen(np.full((240, 240), v, np.uint8))[..., 3] for v in (38, 89, 140)}
        both = np.full((240, 240), 38, np.uint8)
        both[60:, 97:] = 140
        got = tone_layer.screen(both)[..., 3]
        np.testing.assert_array_equal(got, np.where(both == 38, flat[38], flat[140]))
        for v, a in flat.items():
            self.assertAlmostEqual(a.mean(), v, delta=4)
        self.assertTrue((flat[140] >= flat[38]).all())   # 濃い点は、薄い点を同じ所で太らせた物


class Window(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        from tests.test_brushtools import window
        self.app = QApplication.instance() or QApplication([])
        self.w = window()
        self.w.closing_checked = True
        self.w.PRO_TOOL_THREADED = False
        self.addCleanup(self.w.close)

    def go(self, until=lambda: False, seen=lambda: None):
        queue, end = self.w._pro_tool_queue, time.monotonic() + 200
        while queue.active() and not until() and time.monotonic() < end:
            queue.step(1 / 60)
            seen()
            if queue.wait_reason():
                time.sleep(0.002)
        return queue

    def test_tone_is_rubbed_on_in_one_place_mended_and_hidden_by_the_paint(self):
        """1 コマに 1 か所だけが進み、止めた所から続き、切れた線を直した面まで貼ってから下塗りへ進む。
        下塗りの計算はトーンの間に終わり、完成の絵に点は 1 つも透けない。レイヤーは表示のまま残り、欄で濃さを変えられる"""
        from atelier.dev.pro_flow import brush, stages, tone_gaps, tone_stage
        goal = picture()
        steps = stages.build(goal, person=False)[4:7]   # 清書・トーン・下塗り
        self.assertEqual([s.name for s in steps], ["清書", "トーン", "下塗り"])
        w = self.w
        run = brush.draw(w, steps)
        self.go(lambda: w._pro_tool_queue.current == "トーン" and run.tone["target"] is not None and run.live[tone_stage.LAYER]
                and run._pixels(run.live[tone_stage.LAYER])[..., 3].any())
        layer = run.live[tone_stage.LAYER]
        self.assertEqual(w.canvas.layers.index(layer) + 1, w.canvas.layers.index(run.live["清書"]))   # 清書の線のすぐ下
        spread, last = [], [run._pixels(layer)[..., 3].copy()]

        def look():
            if w._pro_tool_queue.current != "トーン":
                return
            now = run._pixels(layer)[..., 3]
            ys, xs = np.nonzero(now != last[0])
            if len(ys):
                spread.append(max(np.ptp(ys), np.ptp(xs)))
            last[0] = now.copy()
        n = [0]

        def some():
            n[0] += 1
            return n[0] > 40
        self.go(some, look)
        w.stop()
        part = run._pixels(layer)[..., 3].copy()
        self.assertTrue(run.can_go_on())
        self.assertIs(brush.go_on(w), run)
        last[0] = part
        self.go(lambda: "トーン" in run.settled, look)
        whole = run._pixels(layer)[..., 3]
        self.assertTrue(((part == 0) | (whole == part)).all())   # 続きは、貼ったトーンを動かさない
        self.assertLess(np.percentile(spread, 95), 60)
        row = next(r for r in run.report if r["name"] == "トーン")
        self.assertEqual((row["left"], row["gaps"]), (0, row["mended"]))
        self.assertEqual([g for g in tone_gaps.find(run._pixels(run.live["清書"])) if g.leaked and g.kind == "切れ"], [])
        queue = self.go()
        self.assertEqual(queue.failures, [])
        self.assertTrue(layer.visible and layer in w.canvas.layers)
        self.assertLess(w.canvas.layers.index(layer), w.canvas.layers.index(run.live["塗り"]))
        shown = w.canvas.flatten()
        layer.visible = False
        w.canvas.rebuild()
        self.assertEqual(w.canvas.flatten(), shown)
        layer.visible = True
        w.canvas.rebuild()
        i = w.canvas.layers.index(layer)
        self.assertTrue(w.canvas.set_tone(i, amount=50))
        self.assertTrue(0 < run._pixels(layer)[..., 3].mean() < whole.mean())
        self.assertTrue(w.canvas.set_tone(i, amount=100))
        np.testing.assert_array_equal(run._pixels(layer)[..., 3], whole)

    def test_a_black_and_white_picture_ends_with_lines_and_tone(self):
        """白黒の漫画では、線とトーンが完成の絵になる。色の工程には描く物が無い"""
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.dev.pro_flow import brush, stages, tone_stage
        got = stages.build(picture().convert("L").convert("RGB"), person=False)
        self.assertEqual([s.name for s in got], tone_stage.names())
        run = brush.draw(self.w, got[4:])
        queue = self.go()
        self.assertEqual(queue.failures, [])
        self.assertFalse(run.can_go_on())
        end = np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB")).astype(int)
        dots = np.asarray(got[5].image)[..., 3] > 200
        self.assertGreater(int(dots.sum()), 500)
        self.assertLess(end[dots].max(), 90)
        self.assertLess(np.ptp(end, axis=2).max(), 12)


if __name__ == "__main__":
    unittest.main()
