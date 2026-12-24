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
