"""Plus accepted pixels may only appear where a brush passed."""
import unittest
import numpy as np
from PIL import Image, ImageDraw

from atelier.app.window.image_convert import qimage_to_pil
from atelier.paint.plus_reveal import ColorReplay, InkTraceReplay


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


    def test_separate_color_patches_change_only_where_the_brush_is(self):
        """Two distant patches never change together while the tip is elsewhere (issue #165)."""
        before=Image.new("RGB",(240,160),"white")
        after=before.copy()
        pen=ImageDraw.Draw(after)
        pen.rectangle((10,10,60,60),fill=(200,40,40))
        pen.rectangle((170,90,230,150),fill=(40,60,200))
        replay=ColorReplay(before,after)
        # One frame advances one capsule: the changed pixels stay within the
        # dab radius plus one stride of the tip, far less than the 110 px gap.
        self.assert_local_frames(before,after,replay,2*replay.radius)

    def test_recovered_contours_lift_before_leaving_the_previous_line(self):
        before = Image.new("RGB", (240, 160), "white")
        after = before.copy()
        draw = ImageDraw.Draw(after)
        for a, b in [((12,20),(66,20)), ((172,120),(227,120))]:
            draw.line((a,b), fill="black", width=3)
        paths = [{"points": [(12,20,1),(66,20,1)]}]
        trace = InkTraceReplay(before, after, paths, after.size)
        previous = None
        while True:
            try:
                frame, tip = trace.frame()
            except StopIteration:
                break
            if tip is not None and previous is not None:
                self.assertLessEqual(np.hypot(tip[0]-previous[0], tip[1]-previous[1]), 25,
                                     "the pen must be lifted before jumping to another stroke")
            previous = tip
        np.testing.assert_array_equal(np.asarray(qimage_to_pil(frame).convert("RGB")), np.asarray(after))

    def test_fallback_contours_advance_bounded_runs_without_combining_lines(self):
        import math
        before = Image.new("RGB", (247, 113), "white")
        after = before.copy()
        draw = ImageDraw.Draw(after)
        draw.line([(8, 20), (82, 20), (144, 45), (226, 45)], fill="black", width=3)
        draw.line([(8, 91), (113, 91), (226, 74)], fill="black", width=3)
        replay = InkTraceReplay(before, after, [], after.size)
        previous = np.asarray(before)
        last_tip = None
        changed_frames = 0
        for frame, tip in iter(replay.frame, None):
            current = np.asarray(qimage_to_pil(frame).convert("RGB"))
            y, x = np.where(np.any(previous != current, axis=2))
            if tip is None:
                self.assertEqual(len(x), 0, "a pen lift must never paint")
            elif len(x):
                changed_frames += 1
                self.assertTrue(np.all(y < 55) or np.all(y > 65))
                self.assertLessEqual(np.hypot(x - tip[0], y - tip[1]).max(), 13)
                if last_tip is not None:
                    self.assertLessEqual(math.dist(last_tip[:2], tip[:2]), 11)
            previous, last_tip = current, tip
        np.testing.assert_array_equal(previous, np.asarray(after))
        self.assertLess(changed_frames, 95)

    def test_short_budget_never_switches_the_next_curve_to_paper_printing(self):
        before=Image.new("RGB",(240,180),"white")
        after=before.copy()
        paths=[[(15,24),(75,41),(110,63)],[(185,95),(169,132),(131,165)]]
        draw=ImageDraw.Draw(after)
        for path in paths:
            draw.line(path,fill="black",width=3)
        class Proof(InkTraceReplay):
            def _remaining_lines(self,radius):
                self.assert_traced=all(self.remaining.getpixel(path[-1])==0 for path in paths)
                yield from super()._remaining_lines(radius)
        ops=[{"points":[(x,y,1) for x,y in path]} for path in paths]
        replay=Proof(before,after,ops,after.size,frames=3)
        self.assert_local_frames(before,after,replay,30)
        self.assertTrue(replay.assert_traced)

    def test_color_follows_the_subject_before_the_background(self):
        before=Image.new("RGB",(240,180),"white")
        final=Image.new("RGB",(240,180),"#d4d4d4")
        ImageDraw.Draw(final).ellipse((85,55,165,135),fill="#ac1d37")
        replay=ColorReplay(before,final)
        frame,tip=replay.frame()
        self.assertTrue(85<tip[0]<165 and 55<tip[1]<135)
        self.assertEqual(qimage_to_pil(frame).getpixel((1,1)),(255,255,255))
        self.assert_local_frames(before,final,ColorReplay(before,final),replay.radius+max(3,replay.radius//2)+2)

    def test_accepted_local_repair_does_not_reveal_other_parts_again(self):
        base=Image.new("RGB",(240,180),"#d0d4d9")
        ImageDraw.Draw(base).rectangle((40,35,180,140),fill="#477c85")
        fixed=base.copy()
        ImageDraw.Draw(fixed).ellipse((84,70,134,112),fill="#aa2540")
        run=ColorReplay(base,fixed,repaired=True)
        frame,tip=run.frame()
        self.assertTrue(80<tip[0]<140 and 66<tip[1]<116)
        self.assert_local_frames(base,fixed,ColorReplay(base,fixed,repaired=True),run.radius+5)

    def test_each_new_contour_lifts_pen_before_drawing_any_pixel(self):
        before=Image.new("RGB",(200,120),"white")
        after=before.copy()
        drawer=ImageDraw.Draw(after)
        drawer.line((15,20,80,20),fill="black",width=3)
        drawer.line((119,100,185,100),fill="black",width=3)
        trace=[{"points":[(15,20,1),(80,20,1)]},{"points":[(119,100,1),(185,100,1)]}]
        replay=InkTraceReplay(before,after,trace,after.size)
        self.assertEqual(replay.visual_rate,1)
        while True:
            frame,tip=replay.frame()
            if tip is None:
                break
            self.assertEqual(qimage_to_pil(frame).getpixel((119,100))[:3],(255,255,255))
        self.assertEqual(qimage_to_pil(frame).getpixel((80,20))[:3],(0,0,0))

    def test_initial_color_reveals_only_accepted_pixels_through_the_brush_mask(self):
        before = Image.new("RGB", (180, 150), "white")
        pixels = np.full((150, 180, 3), (140, 40, 130), dtype=np.uint8)
        pixels[::2, ::2] = (240, 160, 49)
        replay = ColorReplay(before, Image.fromarray(pixels))
        seen = np.zeros(pixels.shape[:2], dtype=bool)
        for frame, tip in iter(replay.frame, None):
            now = np.asarray(qimage_to_pil(frame).convert("RGB"))
            revealed = np.all(now == pixels, axis=2)
            self.assertTrue(np.all(np.all(now == 255, axis=2) | revealed),
                            "Plus reveals the source raster, never substitute colors")
            self.assertTrue(np.all(~seen | revealed), "an already revealed pixel must not be repainted")
            if tip is None:
                np.testing.assert_array_equal(revealed, seen)
            seen = revealed
        self.assertTrue(seen.all())

    def test_paint_lifts_when_skipped_dabs_leave_the_visible_tip_elsewhere(self):
        import math
        before = Image.new("RGB", (220,170), "white")
        after = before.copy()
        draw = ImageDraw.Draw(after)
        draw.rectangle((20,20,160,110), fill="#af2436")
        draw.ellipse((90,40,216,160), fill="#328192")
        replay = ColorReplay(before, after)
        last = None
        previous = before
        lifts = 0
        for frame, tip in iter(replay.frame, None):
            shown = qimage_to_pil(frame).convert("RGB")
            if tip is None:
                self.assertEqual(shown.tobytes(), previous.tobytes())
                lifts += 1
            elif last is not None:
                self.assertLessEqual(math.dist(last[:2], tip[:2]), replay.radius * 2)
            last, previous = tip, shown
        self.assertGreater(lifts, 0)
        self.assertEqual(previous.tobytes(), after.tobytes())

    def test_ordinary_color_replay_stays_within_frame_budget_without_skipping_lifts(self):
        before = Image.new("RGB", (240, 180), "white")
        yy, xx = np.indices((180, 240))
        accepted = Image.fromarray(np.stack(
            (188 + xx // 4, 90 + yy // 3, 85 + (xx + yy) // 5), axis=-1
        ).astype("uint8"))
        draw = ImageDraw.Draw(accepted)
        draw.ellipse((30, 20, 133, 123), fill="#41788a")
        draw.polygon([(135, 145), (185, 43), (220, 145)], fill="#b65036")
        replay = ColorReplay(before, accepted)

        import math
        frames = lifts = 0
        last = before.tobytes()
        last_tip = None
        for image, tip in iter(replay.frame, None):
            shown = qimage_to_pil(image).convert("RGB").tobytes()
            frames += 1
            if tip is None:
                self.assertEqual(shown, last, "a pen lift must not reveal pixels")
                lifts += 1
            elif last_tip is not None:
                self.assertLessEqual(math.dist(last_tip[:2], tip[:2]), replay.radius * 2)
            last, last_tip = shown, tip

        # The old three-dab minimum took 3756 ticks on this fixture.
        self.assertLessEqual(frames, 3000)
        self.assertGreater(lifts, 0)
        self.assertEqual(last, accepted.tobytes())

    def test_paint_pressure_uses_a_narrower_tip_at_the_ends(self):
        before=Image.new("RGB",(240,160),"white")
        final=Image.new("RGB",before.size,"#66438c")
        replay=ColorReplay(before,final)
        r=replay.radius
        self.assertLess(replay.pressure_radius(r,0), r)
        self.assertLess(replay.pressure_radius(r,1), r)
        self.assertEqual(replay.pressure_radius(r,.5),r)
        widths=set()
        for _ in range(35):
            _img,tip=replay.frame()
            if tip is not None:
                widths.add(tip[2])
        self.assertGreater(len(widths),1)

    def test_paint_does_not_punch_two_disjoint_dabs_in_one_frame(self):
        from scipy.ndimage import label
        before=Image.new("RGB",(220,144),"white")
        after=before.copy()
        ImageDraw.Draw(after).rectangle((40,24,175,119),fill="#af2436")
        replay=ColorReplay(before,after)
        self.assertEqual(replay.visual_rate,1)
        pixels=np.asarray(before)
        first_area=0
        for _ in range(28):
            frame,tip=replay.frame()
            next_pixels=np.asarray(qimage_to_pil(frame).convert("RGB"))
            diff=np.any(next_pixels!=pixels,axis=2)
            painted=np.any(next_pixels!=np.asarray(before),axis=2)
            self.assertLessEqual(label(painted,np.ones((3,3)))[1],1)
            if tip is not None:
                first_area+=int(diff.sum())
            pixels=next_pixels
        self.assertGreater(first_area,500)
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
