"""清書のあとのトーン（atelier/app/window/pro_line_tone.py）: 線の切れと段差の見分け、面ごとの濃さ、点の並び、窓で貼る・直す・塗りで覆う所。"""
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.paint.tone_layer import UNDER_LINES  # noqa: E402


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
        from atelier.paint import line_gaps
        return [g for g in line_gaps.find(rgba) if np.hypot(g.at[0] - at[0], g.at[1] - at[1]) <= reach]

    def test_a_cut_leaks_and_a_step_is_seen_but_a_whole_line_is_not(self):
        """切れた輪郭は、面が背景へ漏れることで見つける。段差も見つける。つながった線では鳴らない"""
        from atelier.paint import line_gaps
        for gap in (4, 7):
            got = self.near(ink_of(lambda d: frame(d, gap)), (120, 40))
            self.assertTrue(got and got[0].leaked, gap)
        got = self.near(ink_of(lambda d: frame(d, step=3)), (120, 41))
        self.assertEqual([g.kind for g in got], ["段差"])
        self.assertEqual(line_gaps.find(ink_of(frame)), [])

    def test_strands_left_open_on_purpose_are_not_mended(self):
        """先の細る開いた線（髪の先、布のひだの端）は、近くに別の線があっても切れとして数えない"""
        from atelier.paint import line_gaps

        def hair(d):
            for k in range(6):
                x = 200 + k * 110
                for t in np.linspace(0, 1, 200):   # 下へ行くほど細くなって終わる
                    r = 7 * (1 - t) + 0.3
                    px, py = x + 60 * t * t, 120 + 560 * t
                    d.ellipse((px - r, py - r, px + r, py + r), fill=255)
            d.line([(100, 740), (900, 740)], fill=255, width=12)
        self.assertEqual([(g.kind, g.at) for g in line_gaps.find(ink_of(hair))], [])


class Shade(unittest.TestCase):
    def test_one_tone_for_a_face_and_white_stays_paper(self):
        """線で囲まれた面は 1 つの濃さにそろい、明るい所は紙のまま、暗い所はベタになる"""
        from atelier.paint import tone_shade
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

    def test_hair_is_one_tone_skin_is_paper_and_a_white_shirt_stays_in_a_dark_coat(self):
        """光で半分が明るい黒い髪は 1 つの濃さ、暗い部屋の肌は紙の白。黒い上着の中の白いシャツは、上着の濃さに塗りつぶさない"""
        from atelier.paint import tone_shade
        base, parts = np.full((300, 240, 3), 235.0), np.zeros((300, 240), np.uint8)
        parts[20:100, 40:200], parts[100:160, 80:160], parts[160:290, 30:210] = 2, 11, 4
        base[20:100, 40:200], base[20:100, 40:90] = 25, 190          # 髪と、左から当たる光
        base[100:160, 80:160] = 140                                  # 影の中の顔
        base[160:290, 30:210], base[170:280, 95:145] = 20, 225       # 上着と、中のシャツ
        ink = np.zeros((300, 240), bool)
        for y0, y1, x0, x1 in ((20, 100, 40, 200), (100, 160, 80, 160), (160, 290, 30, 210)):
            ink[y0 - 2:y0 + 2, x0:x1] = ink[y1 - 2:y1 + 2, x0:x1] = ink[y0:y1, x0 - 2:x0 + 2] = ink[y0:y1, x1 - 2:x1 + 2] = True
        dense, _kind = tone_shade.shade(Image.fromarray(np.uint8(base)), ink, parts)
        self.assertEqual(np.unique(dense[26:94, 46:194]).tolist(), [255])
        self.assertEqual(int(dense[106:154, 86:154].max()), 0)
        self.assertEqual(int(dense[180:270, 105:135].max()), 0)
        self.assertEqual(int(dense[180:270, 40:85].min()), 255)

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


def lines_and_picture():
    """上の線が 1 か所切れた箱と、その色の絵"""
    size = (160, 192)
    lines, picture = Image.new("RGB", size, "white"), Image.new("RGB", size, (236, 232, 226))
    draw = ImageDraw.Draw(picture)
    draw.rectangle((30, 40, 130, 150), fill=(120, 60, 70), outline=(30, 20, 20), width=3)
    pen = ImageDraw.Draw(lines)
    pen.rectangle((30, 40, 130, 150), outline=(20, 20, 20), width=3)
    pen.rectangle((78, 38, 82, 44), fill="white")
    return lines, picture


class Window(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        from tests.test_brushtools import window
        self.app = QApplication.instance() or QApplication([])
        self.w = window()
        self.w.closing_checked = True
        self.w.PRO_TOOL_THREADED = False
        self.addCleanup(self.w.close)

    def give(self, img, phase, layer, tool):
        img = img.copy()
        img.info[phases.PHASE_TAG] = {"phase": phase, "layer": layer, "tool": tool, "draw_on_layer": True, "no": 1, "need": 9, "total": 1}
        self.w.show_phase_work(img, img.info[phases.PHASE_TAG])

    def go(self, seen=lambda: None):
        queue, end = self.w._tool_queue(), time.monotonic() + 200
        while queue.active() and time.monotonic() < end:
            queue.step(1 / 60)
            seen()
            if queue.wait_reason():
                time.sleep(0.002)
        self.assertEqual(queue.failures, [])

    def alpha(self, layer):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        return np.asarray(qimage_to_pil_rgba(layer.image))[..., 3]

    def test_tone_goes_under_the_ink_mends_a_cut_line_and_the_paint_covers_it(self):
        """トーンは清書のすぐ下に 1 か所ずつ貼られ、切れた線がつながる。下塗りのあとは点が 1 つも透けず、レイヤーは表示のまま残る"""
        from atelier.paint import line_gaps
        lines, picture = lines_and_picture()
        w = self.w
        self.give(lines, "清書", "清書", "gpen")
        self.go()
        self.assertTrue(line_gaps.find(w._seen_lines(w._pro_live())), "切れを作れていない")
        self.give(picture, "トーン", UNDER_LINES, "brush")
        spread, last = [], [None]

        def look():
            layer = w._pro_live().get(UNDER_LINES)
            if layer is None:
                return
            now = self.alpha(layer)
            if last[0] is not None:
                ys, xs = np.nonzero(now != last[0])
                if len(ys):
                    spread.append(max(np.ptp(ys), np.ptp(xs)))
            last[0] = now.copy()
        self.go(look)
        live = w._pro_live()
        tone, ink = live[UNDER_LINES], live["清書"]
        at = w.canvas.layers.index
        self.assertEqual(at(tone) + 1, at(ink))
        whole = self.alpha(tone)
        self.assertGreater(whole[60:130, 50:110].mean(), 20)
        self.assertEqual(int(whole[:20].max()), 0)   # 明るい壁は紙のまま
        self.assertLess(np.percentile(spread, 95), 80)
        self.assertEqual([g for g in line_gaps.find(w._seen_lines(live)) if g.leaked], [])
        self.give(picture, "下塗り", "塗り", "brush")
        self.go()
        self.assertTrue(tone.visible and tone in w.canvas.layers)
        self.assertLess(at(tone), at(w._pro_live()["塗り"]))
        shown = w.canvas.flatten()
        tone.visible = False
        w.canvas.rebuild()
        self.assertEqual(w.canvas.flatten(), shown)
        tone.visible = True
        w.canvas.rebuild()
        self.assertTrue(w.canvas.set_tone(at(tone), amount=50))
        self.assertTrue(0 < self.alpha(tone).mean() < whole.mean())
        self.assertTrue(w.canvas.set_tone(at(tone), amount=100))
        np.testing.assert_array_equal(self.alpha(tone), whole)
        self.give(picture, "トーン", UNDER_LINES, "brush")   # 塗ったあとに届いた物は貼らない
        self.assertFalse(w._tool_queue().active())


class Order(unittest.TestCase):
    def test_tone_comes_between_the_ink_and_the_paint(self):
        from tempfile import TemporaryDirectory
        from tests import test_front_back_together as together
        with TemporaryDirectory() as d:
            got = together.run(d)
        layers = [tag["layer"] for tag, _img in got["front"].tags if tag.get("held") is None]   # 直しの間に先に貼る回は数えない
        self.assertEqual(layers.count(UNDER_LINES), 1)
        at = layers.index(UNDER_LINES)
        self.assertLess(max(i for i, x in enumerate(layers) if x == "清書"), at)
        self.assertLess(at, layers.index("塗り"))


if __name__ == "__main__":
    unittest.main()
