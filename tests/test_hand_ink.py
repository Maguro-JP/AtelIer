"""アタリに利用者が描き足した画素の覚え（atelier/paint/hand_ink.py）が、線 1 本ごとに絵の全部を比べ直さず、比べ直したときと同じ物を覚えるかを確かめる。

線を離したあとに確かめを済ませておかないと、次に押した瞬間に絵の全部を比べ、実寸ではペンの描き始めが 50 ミリ秒ほど遅れた。
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtGui import QColor, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.paint import hand_ink  # noqa: E402
from atelier.paint.canvas import Canvas  # noqa: E402


class HandInkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.canvas = Canvas()
        self.addCleanup(self.canvas.deleteLater)
        self.canvas.new_canvas(200, 160)
        self.layer = self.canvas.layers[1]
        hand_ink.start(self.layer)

    def by_brush(self, y):
        """AI の道具の筆で 1 本引く"""
        c = self.canvas
        c.tool_work_begin(1, record=False)
        c.tool_stroke_begin(20, y, "ペン", QColor(40, 120, 210), 5)
        for x in range(30, 181, 10):
            c.tool_stroke_to(x, y)
        c.tool_stroke_end()
        c.tool_work_end()

    def alpha(self):
        return hand_ink._pixels(self.layer.image) >> 24

    def test_only_the_users_strokes_are_remembered(self):
        self.by_brush(40)
        self.assertFalse(hand_ink.own(self.layer).any(), "筆の線を利用者の物と覚えた")
        self.canvas.select(1)
        self.canvas.draw_stroke([(30, 90), (170, 90)], color="#2878d2", size=7)
        self.by_brush(120)
        own = hand_ink.own(self.layer)
        self.assertTrue(own[90, 40:160].all(), "利用者の線を覚えていない")
        self.assertFalse((own[30:50] | own[110:130]).any(), "筆の線を利用者の物と覚えた")
        self.assertEqual(0, int((own & (self.alpha() == 0)).sum()), "描いていない画素を覚えた")

    def test_only_the_added_strokes_are_taken_out_of_a_layer_from_before(self):
        """前からある絵の上に描いた線だけを取り出す。縁のぼけに、下の紙の白や前の絵の色を残さない"""
        c = self.canvas
        for under in ("#ffffff", "#145ac8"):
            with self.subTest(under):
                c.new_canvas(200, 160)
                layer = c.layers[1]
                layer.image.fill(QColor(under))
                hand_ink.start(layer, keep_base=True)
                self.assertFalse(hand_ink.drew_on(layer))
                c.select(1)
                c.draw_stroke([(30, 90), (170, 60)], color="#c80a1e", size=9)
                look = c.flatten()
                self.assertTrue(hand_ink.drew_on(layer))
                got = hand_ink.only_own(layer)
                px = np.frombuffer(got.constBits(), np.uint8).reshape(160, 200, 4).astype(int)   # 青・緑・赤・透明度
                a = px[..., 3]
                self.assertTrue(((a > 0) & (a < 255)).any(), "縁のぼけが無い")
                want = np.rint(np.array([30, 10, 200]) * a[..., None] / 255)
                self.assertLessEqual(np.abs(px[..., :3] - want)[a > 0].max(), 2, "線の色に、下の色が混ざっている")
                layer.image = got   # 同じ下地に重ねると、描いたときの見え方に戻る
                c.layers[0].image.fill(QColor(under))
                again = c.flatten()
                gap = hand_ink._pixels(again).copy().view(np.uint8).astype(int) - hand_ink._pixels(look).copy().view(np.uint8).astype(int)
                self.assertLessEqual(np.abs(gap).max(), 2)

    def rgba(self, img):
        return hand_ink._pixels(img).copy().view(np.uint8).reshape(img.height(), img.width(), 4).astype(int)   # 青・緑・赤・透明度

    def test_moving_or_recoloring_the_picture_from_before_adds_nothing(self):
        """前からあるレイヤーを動かす・反転する・色を替えるだけなら、描き足した物は無い。描いた線は、動いた所に色も合って残る"""
        c = self.canvas

        def move():
            c.tool = "move"
            c.end_drag(QPointF(0, 0), QPointF(0, 25))
        acts = {"動かす": (move, lambda a: np.pad(a, ((25, 0), (0, 0), (0, 0)))[:-25]),
                "反転": (lambda: c.flip_layer(False), lambda a: a[::-1]),
                "色を替える": (lambda: c.recolor_layer(QColor("#145ac8"), QColor("#0ac81e")), lambda a: a)}
        for name, (act, same) in acts.items():
            for line in (False, True):
                with self.subTest(name, line=line):
                    c.new_canvas(200, 160)
                    layer = c.layers[1]
                    q = QPainter(layer.image)
                    q.fillRect(40, 40, 100, 70, QColor("#145ac8"))
                    q.end()
                    hand_ink.start(layer, keep_base=True)
                    c.select(1)
                    if line:
                        c.draw_stroke([(30, 90), (170, 60)], color="#c80a1e", size=9)
                    want = same(self.rgba(hand_ink.only_own(layer)))
                    act()
                    self.assertEqual(hand_ink.drew_on(layer), line)
                    # 線の縁のごく薄い画素は、見えている色が前の絵の色に近い（差が 24 以下）ので、色を替えると一緒に替わる
                    thick = want[..., 3] > (36 if name == "色を替える" else -1)
                    self.assertLessEqual(np.abs(self.rgba(hand_ink.only_own(layer)) - want)[thick].max(initial=0), 2)

    def test_joining_the_layers_from_before_adds_only_the_strokes(self):
        c = self.canvas
        c.new_canvas(200, 160)
        for layer, x in zip(c.layers, (10, 60)):
            q = QPainter(layer.image)
            q.fillRect(x, 40, 60, 70, QColor("#145ac8"))
            q.end()
            hand_ink.start(layer, keep_base=True)
        c.select(1)
        c.draw_stroke([(30, 90), (170, 90)], color="#c80a1e", size=9)
        want = self.rgba(hand_ink.only_own(c.layers[1]))
        c.merge_down()
        self.assertLessEqual(np.abs(self.rgba(hand_ink.only_own(c.layers[0])) - want).max(), 2)

    def test_a_stroke_after_going_back_before_the_start_is_kept(self):
        """描き始めより前の線を元に戻すと、戻った絵を描き始めの絵とみる。そのあとに描いた線だけが描き足しになる"""
        c = self.canvas
        c.new_canvas(200, 160)
        c.select(1)
        c.draw_stroke([(30, 30), (170, 30)], color="#145ac8", size=9)
        c.draw_stroke([(30, 60), (170, 60)], color="#145ac8", size=9)
        hand_ink.start(c.layers[1], keep_base=True)
        c.undo()
        self.assertFalse(hand_ink.drew_on(c.layers[1]), "戻った前の絵を、描き足しと数えた")
        c.draw_stroke([(30, 90), (170, 90)], color="#c80a1e", size=9)
        a = self.rgba(hand_ink.only_own(c.layers[1]))[..., 3]
        self.assertTrue((a[90, 40:160] == 255).all(), "元に戻したあとの線を覚えていない")
        self.assertFalse(a[:80].any(), "前の絵が残った")

    def test_an_erased_part_is_not_taken_out(self):
        """消しゴムで消した所は残さず、薄くした所は同じだけ薄く残す"""
        c = self.canvas
        c.new_canvas(200, 160)
        hand_ink.start(c.layers[0], keep_base=True)
        c.select(0)
        c.draw_stroke([(30, 90), (170, 90)], color="#c80a1e", size=15)
        c.tool, c.size = "eraser", 20
        c.begin_stroke()
        c.stroke(QPointF(100, 60), QPointF(100, 120))
        c.end_stroke()
        got, now = self.rgba(hand_ink.only_own(c.layers[0])), self.rgba(c.layers[0].image)
        self.assertTrue((got[90, 40:80, 3] == 255).all())
        self.assertFalse(got[90, 98:102].any())
        half = (now[90, :, 3] > 0) & (now[90, :, 3] < 255)
        self.assertTrue(half.any())
        self.assertLessEqual(np.abs(got[90, half] - now[90, half]).max(), 1)

    def test_a_resized_layer_keeps_only_the_added_strokes(self):
        """余白を足しても、前からある絵を利用者の物と数えない"""
        c = self.canvas
        c.new_canvas(200, 160)
        for layer in c.layers:
            hand_ink.start(layer, keep_base=True)
        c.select(0)
        c.draw_stroke([(30, 90), (170, 90)], color="#c80a1e", size=9)
        before = int(hand_ink.own(c.layers[0]).sum())
        c.add_margin(10, 20, 30, 0)
        own = hand_ink.own(c.layers[0])
        self.assertEqual((own.shape, int(own.sum())), ((180, 240), before))
        self.assertTrue(own[110, 60:160].all())
        self.assertFalse(hand_ink.drew_on(c.layers[1]))

    def test_the_next_press_does_not_compare_the_whole_picture(self):
        self.canvas.new_canvas(1280, 1280)
        self.layer = self.canvas.layers[1]
        hand_ink.start(self.layer)
        self.by_brush(40)
        self.canvas.select(1)
        self.canvas.draw_stroke([(30, 90), (170, 90)], color="#ff0000", size=7)
        self.by_brush(120)
        sizes, real = [], hand_ink.drew   # 絵の全部を比べる look も、drew に全部の四角を渡す

        def drew(layer, areas, laid=None):
            sizes.extend(r.width() * r.height() for r in areas)
            return real(layer, areas, laid)
        with mock.patch.object(hand_ink, "drew", drew):
            self.canvas.draw_stroke([(30, 60), (60, 60)], color="#ff0000", size=7)
            self.by_brush(140)
        self.assertTrue(sizes, "利用者の線を比べていない")
        self.assertLess(sum(sizes), 1280 * 1280 // 4, "線 1 本で絵の全部を比べた")

    def test_a_stroke_compares_only_where_it_went(self):
        """消しゴムなどじかに変える道具も、斜めの長い線も、通った所だけを比べる"""
        c = self.canvas
        c.new_canvas(1280, 1280)
        hand_ink.start(c.layers[0], keep_base=True)
        c.select(0)
        real = hand_ink.drew
        for tool in ("eraser", "pen", "blur", "smudge"):
            with self.subTest(tool):
                seen = []
                c.tool, c.size = tool, 12
                c.snapshot()
                with mock.patch.object(hand_ink, "drew", lambda layer, areas, laid=None: seen.append(areas) or real(layer, areas, laid)):
                    c.begin_stroke()
                    for k in range(40):
                        c.stroke(QPointF(30 * k + 20, 30 * k + 20), QPointF(30 * k + 50, 30 * k + 50))
                    c.end_stroke()
                self.assertEqual(len(seen), 1)
                self.assertLess(sum(r.width() * r.height() for r in seen[0]), 1280 * 1280 // 3)
                kept = c.layers[0].hand
                self.assertTrue(np.array_equal(hand_ink._pixels(kept.seen), hand_ink._pixels(c.layers[0].image)))

    def test_the_brush_does_not_make_the_whole_picture_copied_again(self):
        """控えがレイヤーの絵と置き場を分けて持つ。同じ置き場を指すと、次の 1 本のたびに絵の全部が写される"""
        self.by_brush(40)
        self.by_brush(60)
        self.assertNotEqual(self.layer.hand.seen.cacheKey(), self.layer.image.cacheKey())
        self.assertTrue(np.array_equal(hand_ink._pixels(self.layer.hand.seen), hand_ink._pixels(self.layer.image)))


if __name__ == "__main__":
    unittest.main()
