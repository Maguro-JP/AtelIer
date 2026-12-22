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

    def test_color_starts_with_the_broad_ground_before_the_subject(self):
        """塗りは広い面の下地から細かい所へ。広い灰色を塗り終えるまで、小さい赤い丸の色は 1 画素も出ない"""
        before=Image.new("RGB",(240,180),"white")
        final=Image.new("RGB",(240,180),"#d4d4d4")
        ImageDraw.Draw(final).ellipse((85,55,165,135),fill="#ac1d37")
        replay=ColorReplay(before,final)
        replay._ready.wait(120)  # 色のまとめ（裏の糸）を待つ。画面の糸の _paint は待たずに筆を上げたコマを返す（#437）
        frame,tip=replay.frame()
        self.assertEqual(replay.color[:3], (212,212,212))
        self.assertEqual(qimage_to_pil(frame).getpixel((125,95)),(255,255,255))
        # 筆は置いた画素を数歩まとめて 1 コマにする（縁を 1 画素ずつなぞる筆で、画素ごとに 1 コマにしない）。まとめる道のりは
        # 筆の半径の 0.4 倍まで。前の許し（半径 + 半径の半分 + 2）は、太い筆を 1 歩ずつ見せる作りの数字だった
        # 中を埋める筆は縁の画素まで 1.5 画素先に届く（縁を別の筆でなぞらない）ので、その分を足す
        self.assert_local_frames(before,final,ColorReplay(before,final),replay.radius+max(3,replay.radius//2)+3+1.5)

    def test_accepted_local_repair_does_not_reveal_other_parts_again(self):
        base=Image.new("RGB",(240,180),"#d0d4d9")
        ImageDraw.Draw(base).rectangle((40,35,180,140),fill="#477c85")
        fixed=base.copy()
        ImageDraw.Draw(fixed).ellipse((84,70,134,112),fill="#aa2540")
        run=ColorReplay(base,fixed,repaired=True)
        run._ready.wait(120)  # 色のまとめ（裏の糸）を待つ。画面の糸の _paint は待たずに筆を上げたコマを返す（#437）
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
            # 色のまとめを裏の糸で待つコマの数は、機械の速さで変わる（遅い CI で 2,500 コマ増えた）。筆の道のりではないので
            # 上限には数えず、画素が動かないことだけを下で見る
            frames += not replay.waiting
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

    def test_brush_width_follows_the_width_of_the_shape(self):
        """前は入りと抜きで筆を細くする（筆圧）ことを確かめていた。筆の太さは形の幅に合わせる作りに変えたので（細い所は
        細い筆、広い所は上限の太さまで。入り抜きで細くすると縁に細かい塗り残しが出た）、細い所と広い所で太さが変わることを見る"""
        before=Image.new("RGB",(240,160),"white")
        final=before.copy()
        draw=ImageDraw.Draw(final)
        draw.rectangle((20,20,120,140),fill="#66438c")    # 広い所
        draw.rectangle((120,76,220,81),fill="#66438c")    # 幅 6 画素の細い所
        replay=ColorReplay(before,final)
        r=replay.radius
        thin, wide = [], []
        for _img,tip in iter(replay.frame,None):
            if tip is None:
                continue
            (thin if tip[0] > 130 else wide).append(tip[2])
        self.assertLessEqual(max(thin), 3)
        self.assertEqual(max(wide), r)

    def test_paint_does_not_punch_two_disjoint_dabs_in_one_frame(self):
        from scipy.ndimage import label
        before=Image.new("RGB",(220,144),"white")
        after=before.copy()
        ImageDraw.Draw(after).rectangle((40,24,175,119),fill="#af2436")
        replay=ColorReplay(before,after)
        self.assertEqual(replay.visual_rate,1)
        # 色のまとめは裏の糸で作り、終わるまで筆は上げたまま待つ。待つコマを数えると、機械が混んだときに初めの 28 コマが全部待ちになって
        # 塗り進みを見られない（試験の機械の速さで結果が変わった）。まとめ終えてから塗りのコマを見る
        self.assertTrue(replay._ready.wait(120))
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
        # 筆は形の縁の画素を、収まる太さ（縁では画素 1 つ）でなぞってから中を太い筆で埋める。初めの 28 コマは縁をなぞる
        # 細い筆なので、前の「太い筆で 500 画素より多く」は、形からはみ出す太い筆を前提にした数字だった。塗り進むことだけを見る
        self.assertGreater(first_area,50)
    def test_partial_curve_is_one_contiguous_line_from_origin_to_tip(self):
        from scipy.ndimage import label
        before = Image.new("RGB", (240,160), "white")
        after = before.copy()
        points = [(16,31), (62,41), (100,74), (141,96), (203,101)]
        ImageDraw.Draw(after).line(points, fill="black", width=5, joint="curve")
        ops = [{"points": [(x,y,.8) for x,y in points]}]
        replay = InkTraceReplay(before,after,ops,after.size)
        for i in range(45):
            try:
                qimg,tip = replay.frame()
            except StopIteration:
                break   # 描き終えたら終わる（#460）
            drawn = np.asarray(qimage_to_pil(qimg).convert("L")) < 128
            if i in (2,12,22):
                self.assertTrue(drawn[31,16], "origin remains visible")
                self.assertFalse(drawn[101,203], "end remains unvisited")
                self.assertEqual(label(drawn,np.ones((3,3)))[1], 1)
                tx,ty,_ = tip
                self.assertTrue(drawn[ty,tx], "tip stays at the end of the trace")
        np.testing.assert_array_equal(drawn,np.asarray(after.convert("L"))<128)


def _two_tone_fixture():
    """広い下地、2 色の服、肌の階調、小さな点。色の違う所が筆の幅より近くに並ぶ（筆が境をまたぐ）"""
    before = Image.new("RGB", (240, 180), "white")
    yy, xx = np.indices((180, 240))
    art = np.zeros((180, 240, 3), np.uint8)
    art[...] = (214, 222, 230)
    art[40:150, 40:120] = (176, 42, 58)
    art[40:150, 120:200] = (40, 66, 150)
    skin = (yy - 30) ** 2 + (xx - 120) ** 2 < 22 ** 2
    art[skin] = np.stack([238 - xx[skin] // 12, 200 - xx[skin] // 12, 180 - xx[skin] // 12], -1)
    art[100:104, 60:64] = (250, 220, 60)
    art[120:123, 170:173] = (250, 220, 60)
    return before, Image.fromarray(art)


def _ellipse_fixture():
    art = Image.new("RGB", (240, 180), "white")
    ImageDraw.Draw(art).ellipse((40, 20, 200, 160), fill="#3d7a5c")
    return art


def _underpaint_fixture():
    from tests.test_underpaint_strokes import underpaint
    return underpaint()


def _play(replay):
    """コマごとに (新しく置いた画素の位置と色, 筆先, いまの色, 筆の役目) を返す"""
    previous = np.asarray(replay.before).copy()
    for qimg, tip in iter(replay.frame, None):
        now = np.asarray(qimage_to_pil(qimg).convert("RGB"))
        changed = np.any(previous != now, axis=2)
        yield changed, now[changed], tip, replay.color, replay.stage
        previous = now


class PlusOneColorPaintTest(unittest.TestCase):
    """Plus の塗りは、仕上がった絵を筆の跡で透かさず、人の塗り方で 1 色ずつ塗る"""

    def test_one_stroke_places_a_single_color(self):
        from atelier.paint.stroke_marks import TOL_MEASURED
        before, after = _two_tone_fixture()
        replay = ColorReplay(before, after)
        painted = 0
        for changed, colors, tip, color, _stage in _play(replay):
            if not len(colors):
                continue
            painted += 1
            self.assertIsNotNone(tip)
            # 1 回の筆が置く画素は、その筆の 1 色の幅の中だけ（筆が赤と青の境をまたいでも、もう一方の色は出ない）。
            # 色の境目の細い筋（_thin_strips、幅 4 画素まで）は、隣の色の筆が採用した絵の色のまま一緒に置く（0.1.266。
            # 筋をその色の番まで待たせると、塗った面と面の間に前の絵のままの線が残った）ので、筋の画素は数えない
            strips = replay._grouped["value"][3]
            colors = np.asarray(replay.current)[changed & ~strips]
            if not len(colors):
                continue
            gap = np.abs(colors.astype(int) - np.asarray(color, int)).max()
            self.assertLessEqual(gap, TOL_MEASURED, f"筆の色 {color} から {gap} 離れた色を置いた")
            self.assertLessEqual(int(np.ptp(colors.astype(int), axis=0).max()), 2 * TOL_MEASURED)
        self.assertGreater(painted, 50)
        np.testing.assert_array_equal(np.asarray(replay.current), np.asarray(after))

    def test_each_color_is_finished_before_the_next(self):
        before, after = _two_tone_fixture()
        replay = ColorReplay(before, after)
        sequence = []
        for _changed, colors, _tip, color, _stage in _play(replay):
            if len(colors) and color is not None and (not sequence or sequence[-1] != color):
                sequence.append(color)
        key, seeds, order, _strips = replay._grouped["value"]
        # 細い筋（_thin_strips）だけの色にも、その色の番が来る（隣の色の筆は別の色を置かない。#436）
        # 色の切り替わりは色の数と同じ（1 色を塗り終えてから次へ進み、前の色に戻らない）
        self.assertEqual(len(sequence), len(order))
        self.assertEqual(len(set(sequence)), len(sequence))
        # 広い面の下地（一番多い色）から始め、細かい所（小さな黄色い点）で終える
        self.assertEqual(sequence[0], tuple(int(v) for v in seeds[order[0]]))
        self.assertLess(abs(sequence[0][0] - 214) + abs(sequence[0][2] - 230), 16)
        self.assertEqual(sequence[-1], tuple(int(v) for v in seeds[order[-1]]))

    def test_color_step_never_shows_an_outline_drawn_for_the_fill(self):
        """塗るための枠線は見せない。形の縁だけを先に一周する筆（edge）は 1 画素も置かず、どのコマでも、塗った縁の画素の
        そばには塗った中の画素がある（枠線だけが見えるコマが無い）。最後のコマは採用した絵と同じ。
        前は形ごとに縁を細い筆で一周してから中を塗り、この楕円で最大 600 画素の枠線だけが見えていた"""
        from scipy.ndimage import distance_transform_edt
        from atelier.paint.stroke_marks import dilate
        before = Image.new("RGB", (240, 180), "white")
        # 枠線を引く時間も掛けない。見せるコマの数は、前（楕円 244、下塗り 1,225）より少ない（いま 139 と 1,027。0.1.255 は 908
        # だったが、0.1.266 で境目の筋を隣の色の筆で置き、残りを最後の筆で埋めるようにして 119 コマ増えた）
        for after, most in ((_ellipse_fixture(), 160), (_underpaint_fixture(), 1100)):
            replay = ColorReplay(before, after)
            replay._ready.wait(120)  # 色のまとめ（裏の糸）を待つ。画面の糸の _paint は待たずに筆を上げたコマを返す（#437）
            depth = None
            edge_pixels = fill_pixels = peak = frames = 0
            for changed, colors, tip, _color, stage in _play(replay):
                frames += 1
                if depth is None:
                    key = replay._grouped["value"][0]
                    depth = np.zeros(key.shape)
                    for g in np.unique(key[key >= 0]):
                        m = key == g
                        depth[m] = distance_transform_edt(np.pad(m, 1))[1:-1, 1:-1][m]
                if not len(colors):
                    continue
                if stage == "edge":
                    edge_pixels += int(changed.sum())
                else:
                    fill_pixels += int(changed.sum())
                painted = np.any(np.asarray(replay.current) != np.asarray(before), axis=2)
                lone = 0
                # 縁の画素（形の外まで 1.5 より近い）を塗ったのに、そばの同じ色の中（2.5 より深い）がまだ塗られていなければ
                # 枠線だけが見えている。中の無い細い所は数えない
                for g in np.unique(key[changed & (depth < 1.5)]):
                    mine = key == g
                    reach = replay.radius + 2
                    rim = painted & mine & (depth < 1.5) & dilate(mine & (depth >= 2.5), reach)
                    lone += int((rim & ~dilate(painted & mine & (depth >= 2.5), reach)).sum())
                peak = max(peak, lone)
            # 前は楕円で 600 画素の枠線だけが見えた。いまは筆の丸の縁の数画素だけ（楕円で 0、下塗りで 4）
            self.assertLessEqual(peak, 12, f"枠線だけが {peak} 画素見えた")
            self.assertEqual(edge_pixels, 0)
            self.assertGreater(fill_pixels, 0)
            self.assertLessEqual(frames, most)
            # 塗りの結果は変えない（見せ方だけを変えた。最後のコマは採用した絵と 1 画素も違わない）
            np.testing.assert_array_equal(np.asarray(replay.current), np.asarray(after))

    def test_no_stroke_places_a_pixel_outside_its_color_shape(self):
        """1 本の筆が置く画素は、その色の形（同じ 1 色にまとめた画素）の中だけ。形の外へはみ出す画素は 0"""
        before, after = _two_tone_fixture()
        replay = ColorReplay(before, after)
        checked = 0
        for changed, colors, tip, color, _stage in _play(replay):
            if not len(colors):
                continue
            key, seeds, _order, strips = replay._grouped["value"]
            if color is None:
                continue   # どの色の筆でも残った画素を最後に埋める筆（_sweep の None）。採用した絵の色のまま置く
            group = [g for g, seed in enumerate(seeds) if tuple(int(v) for v in seed) == color]
            self.assertEqual(len(group), 1)
            # 色の境目の細い筋は、隣の色の筆が一緒に置く（0.1.266）。筋でない別の色の画素は 1 つも置かない
            outside = int((changed & (key != group[0]) & ~strips).sum())
            self.assertEqual(outside, 0, f"色 {color} の筆が形の外に {outside} 画素を置いた")
            checked += 1
        self.assertGreater(checked, 50)

    def test_brush_is_never_wider_than_the_shape(self):
        """筆の太さ（直径）は、筆先の所での形の内接円の直径を超えない（形の外の一番近い画素の真ん中までの距離の 2 倍）。
        形は、その色の画素に、間に散った別の色の細い点（ColorReplay._solid。太い筆で少ない道のりで塗るため）を足した物"""
        from scipy.ndimage import distance_transform_edt
        before, after = _two_tone_fixture()
        replay = ColorReplay(before, after)
        room = {}
        checked = 0
        for changed, colors, tip, color, _stage in _play(replay):
            if tip is None or not len(colors):
                continue
            key, seeds, _order, _strips = replay._grouped["value"]
            g = next(i for i, seed in enumerate(seeds) if tuple(int(v) for v in seed) == color)
            if g not in room:
                solid = replay._solid(key, g, (0, key.shape[0], 0, key.shape[1]))
                room[g] = distance_transform_edt(np.pad(solid, 1))[1:-1, 1:-1]
            x, y, radius = tip
            self.assertLessEqual(2 * radius, 2 * room[g][y, x], f"筆先 {(x, y)} の太さ {2 * radius}")
            checked += 1
        self.assertGreater(checked, 50)
