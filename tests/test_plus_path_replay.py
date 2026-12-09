"""Plus accepted pixels may only appear where a brush passed."""
import unittest
import numpy as np
from PIL import Image, ImageDraw

from atelier.app.window.image_convert import qimage_to_pil
from atelier.paint.plus_reveal import InkTraceReplay


class PlusPathReplayTest(unittest.TestCase):
    def assert_local_frames(self, before, after, replay, limit):
        previous = np.asarray(before)
        transitions = 0
        while True:
            try:
                qimg, tip = replay.frame()
            except StopIteration:
                break
            current = np.asarray(qimage_to_pil(qimg).convert("RGB"))
            y,x = np.where(np.any(previous != current, axis=2))
            if len(x):
                self.assertIsNotNone(tip)
                tx, ty, _ = tip
                self.assertLessEqual(np.hypot(x-tx,y-ty).max(), limit)
                transitions += 1
            previous = current
        self.assertGreater(transitions, 5)
        np.testing.assert_array_equal(previous,np.asarray(after))

    def test_untraced_line_waits_until_the_tip_passes_there(self):
        before=Image.new("RGB",(240,160),"white")
        after=before.copy()
        pen=ImageDraw.Draw(after)
        for y in (20,139):
            pen.line((8,y,55,y),fill="black",width=3)
        trace=[{"points":[(x,20,1) for x in range(8,56)]}]
        self.assert_local_frames(before,after,InkTraceReplay(before,after,trace,after.size),30)


    def test_partial_curve_is_one_contiguous_line_from_origin_to_tip(self):
        from scipy.ndimage import label
        before = Image.new("RGB", (240,160), "white")
        after = before.copy()
        points = [(16,31), (62,41), (100,74), (141,96), (203,101)]
        ImageDraw.Draw(after).line(points, fill="black", width=5, joint="curve")
        ops = [{"points": [(x,y,.8) for x,y in points]}]
        replay = InkTraceReplay(before,after,ops,after.size)
        for i in range(45):
            qimg,tip = replay.frame()
            drawn = np.asarray(qimage_to_pil(qimg).convert("L")) < 128
            if i in (2,12,22):
                self.assertTrue(drawn[31,16], "origin remains visible")
                self.assertFalse(drawn[101,203], "end remains unvisited")
                self.assertEqual(label(drawn,np.ones((3,3)))[1], 1)
                tx,ty,_ = tip
                self.assertTrue(drawn[ty,tx], "tip stays at the end of the trace")
        np.testing.assert_array_equal(drawn,np.asarray(after.convert("L"))<128)
