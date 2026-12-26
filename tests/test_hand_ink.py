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
from PySide6.QtGui import QColor  # noqa: E402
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
                self.assertLessEqual(np.abs(gap).max(), hand_ink.EDGE_FIT)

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
        self.by_brush(40)
        self.canvas.select(1)
        self.canvas.draw_stroke([(30, 90), (170, 90)], color="#ff0000", size=7)
        self.by_brush(120)
        sizes, real = [], hand_ink._pixels
        with mock.patch.object(hand_ink, "_pixels", lambda img: sizes.append(img.width() * img.height()) or real(img)):
            self.canvas.draw_stroke([(30, 60), (60, 60)], color="#ff0000", size=7)
            self.by_brush(140)
        self.assertTrue(sizes, "利用者の線を比べていない")
        self.assertLess(max(sizes), 200 * 160 // 4, "線 1 本で絵の全部を比べた")

    def test_the_brush_does_not_make_the_whole_picture_copied_again(self):
        """控えがレイヤーの絵と置き場を分けて持つ。同じ置き場を指すと、次の 1 本のたびに絵の全部が写される"""
        self.by_brush(40)
        self.by_brush(60)
        self.assertNotEqual(self.layer.hand.seen.cacheKey(), self.layer.image.cacheKey())
        self.assertTrue(np.array_equal(hand_ink._pixels(self.layer.hand.seen), hand_ink._pixels(self.layer.image)))


if __name__ == "__main__":
    unittest.main()
