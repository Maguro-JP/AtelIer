"""AtelIer Dev の、広げた絵の上で崩れた手だけを直す形（atelier/dev/hand_mend.py・hand_shape.py・hand_rough.py・clean_enlarge.py）"""
import dataclasses
import functools
import unittest
from unittest import mock

import numpy as np
from scipy import ndimage
from PIL import Image, ImageDraw, ImageFilter

from atelier.dev import clean_enlarge, hand_cuff, hand_fan, hand_inspect, hand_mend as hm, hand_rough, hand_shape

GOOD = {"cover": {f: 0.97 for f in hm.FINGERS}, "fingers": {"count": 4, "rows": [4, 4, 4, 4, 4], "reason": ""}}
FIST = {"cover": {f: 0.95 for f in hm.FINGERS}, "fingers": {"count": None, "rows": [0, 1, 1, 0, 0], "reason": "指が 0 本にしか見えない"}}
BLOB = {"cover": {"index": 1, "middle": 1, "ring": .54, "pinky": .38}, "fingers": {"count": None, "rows": [1, 1, 1, 2, 3], "reason": "指が 1 本にしか見えない"}}
TORN = {"cover": {"index": 1, "middle": .29, "ring": .67, "pinky": 1}, "fingers": {"count": None, "rows": [5, 4, 4, 4, 3], "reason": "切った線ごとに数が揺れる"}}
UNCOUNTED = ["指を数えられない（指が 1 本にしか見えない）"]


def hand(measure, bad, score, box=(60, 60, 140, 140)):
    p = np.full((21, 2), 100.0)
    p[0] = (100, 135)
    for i, x in enumerate((75, 88, 100, 112, 124)):
        for j in range(4):
            p[1 + 4 * i + j] = (x, 110 - 12 * j)
    return hm.Hand(list(box), p, measure, bad, score)


def open_hand():
    p = np.zeros((21, 2))
    p[0] = (100, 165)
    for i, (x, y, turn, long) in enumerate(((82, 140, -50, 44), (84, 112, -16, 50), (95, 108, -5, 55), (106, 109, 5, 52), (116, 114, 20, 42))):
        for j in range(4):
            p[1 + 4 * i + j] = (x + np.sin(np.radians(turn)) * long * j / 3, y - np.cos(np.radians(turn)) * long * j / 3)
    return p


class Picking(unittest.TestCase):
    def test_only_broken_hands_are_picked(self):
        """正しい手を選ばない。点の低い握った手も、検品が指摘していなければ触らない"""
        self.assertTrue(hm.broken(hand(BLOB, UNCOUNTED, -1.0)))
        self.assertTrue(hm.broken(hand(TORN, UNCOUNTED, 4.5)))
        self.assertEqual(hm.broken(hand(GOOD, [], 3.4)), "")
        self.assertEqual(hm.broken(hand(GOOD, ["index 0.79（0.8〜1.0）"], -3.0)), "")
        self.assertEqual(hm.broken(hand(FIST, [], 0.6)), "")
        self.assertEqual(hm.broken(hand(FIST, ["thumb 0.79（0.8〜1.12）"], 1.1)), "")
        self.assertEqual(hm.broken(hand(FIST, ["読めない: 手らしさ 0.17"], -1.0)), "")
        self.assertEqual(hm.broken(hand(BLOB, UNCOUNTED, None)), "")
        lump = {"cover": {}, "fingers": {"count": None, "rows": [], "reason": "曲げた指がある"}}
        self.assertTrue(hm.broken(hand(lump, ["手の形が読めない（指がくっついたか、ぼやけている）"], 1.6)))
        self.assertEqual(hm.broken(hand(lump, [], 0.6)), "")                 # 検品が何も言わない、握った手

    def test_open_hand_with_three_fingers_is_picked_even_with_a_high_score(self):
        """指を全部伸ばして開いた手だけは、数えた本数を信じる。物を持って曲げた手は、3 本に見えても正しい"""
        three = {"cover": {f: 1.0 for f in hm.FINGERS}, "fingers": {"count": 3, "rows": [3] * 5, "reason": ""}}
        fan = open_hand()
        was = hm.Hand([40, 40, 160, 160], fan, three, [], 9.2)
        self.assertEqual(hm.broken(was), hm.MISSING_WHY)
        bent = fan.copy()
        bent[8] = bent[5] + (4, 8)
        self.assertEqual(hm.broken(hm.Hand([40, 40, 160, 160], bent, three, [], 9.2)), "")
        self.assertEqual(hm.better(was, hm.Hand(was.box, fan, GOOD, [], 6.0)), "")      # 前の点は、比べる相手にしない
        self.assertTrue(hm.better(was, hm.Hand(was.box, fan, FIST, [], 6.0)))           # 4 本と数えられなければ使わない

    def test_hidden_fingers_are_not_called_broken_and_doubt_is_not_called_sound(self):
        """髪に触れる手・重ねた手・物を持つ手は、指が隠れるだけ。隠れていない怪しい手は、直す側で見る"""
        im = Image.new("RGB", (200, 200), (120, 130, 150))
        ImageDraw.Draw(im).rounded_rectangle((65, 70, 132, 140), 12, fill=(245, 215, 200))
        one, labels = hand(BLOB, UNCOUNTED, -1.0), np.zeros((200, 200), np.uint8)
        self.assertEqual(hm.covered(im, one, [one], labels), "")
        labels[:, 134:] = 2
        self.assertEqual(hm.covered(im, one, [one], labels), "髪か顔")
        self.assertEqual(hm.covered(im, one, [one], None, [(0, 0, 9, 9)]), "持っている物")
        other = hand(GOOD, [], 6.0, (90, 60, 170, 140))
        other.points = other.points + (35, 0)
        self.assertEqual(hm.covered(im, one, [one, other], None), "もう片方の手")
        self.assertTrue(hm.doubtful(hand(FIST, UNCOUNTED, 2.0)))
        self.assertEqual(hm.doubtful(hand(FIST, [], 0.5)), "")          # 指摘の無い、曲げた手
        self.assertTrue(hm.doubtful(hand(FIST, [], -0.8)))              # 検品が何も言わなくても、潰れた塊のことがある
        self.assertEqual(hm.doubtful(hand(FIST, UNCOUNTED, 6.0)), "")

    def test_hand_read_in_two_ways_is_not_called_broken(self):
        a, b, c = hand(BLOB, UNCOUNTED, -1.0), hand(BLOB, UNCOUNTED, -2.0, (50, 50, 160, 160)), hand(BLOB, UNCOUNTED, -1.0)
        c.points = c.points + 90
        self.assertFalse(hm.steady(a, [a, b]))
        self.assertTrue(hm.steady(a, [a, c]))

    def test_redrawn_hand_must_be_sound_and_not_worse(self):
        was = hand(BLOB, UNCOUNTED, -1.0)
        self.assertEqual(hm.better(was, hand(GOOD, [], 6.0)), "")
        self.assertTrue(hm.better(was, None))
        self.assertTrue(hm.better(was, hand(GOOD, ["ring 0.84（0.85〜1.02）"], 1.7)))
        self.assertTrue(hm.better(was, hand(GOOD, [], 6.0), 0.5))         # 囲みの縁で切れた手は、点が高くても使わない
        self.assertTrue(hm.better(was, hand(FIST, [], -1.0)))             # 指が見えないだけの手は、良くなったと言えない
        self.assertEqual(hm.better(was, hand({**FIST, "bent": list(hm.FINGERS)}, [], 0.5)), "")       # 指摘の消えた、曲げた手。点は正しくても低い
        self.assertTrue(hm.better(was, hand({**FIST, "bent": list(hm.FINGERS)}, [], -0.8)))
        self.assertTrue(hm.better(hand(TORN, UNCOUNTED, 8.0), hand(GOOD, [], 4.0)))
        self.assertTrue(hm.better(was, hand({**GOOD, "fingers": {"count": 5, "rows": [6, 5, 5, 5, 5]}}, [], 6.0)))


class Mending(unittest.TestCase):
    def go(self, before, after):
        base = Image.new("RGB", (200, 200), (190, 180, 170))
        ImageDraw.Draw(base).ellipse((65, 65, 135, 135), fill=(245, 215, 200))
        big = base.resize((300, 300))
        grown = hm.Hand([v * 1.5 for v in after.box], after.points * 1.5, after.measure, after.bad, after.score)
        drawn = []

        def draw(words, seed, image, grid):
            drawn.append((words, seed, float(np.max(grid))))
            done = image.copy()
            done.paste((250, 200, 190), (110, 110, 190, 190))
            return done
        # 元の絵、描き直す前の大きい絵、描き直した後、の順に読まれる
        looks = iter([[before], [hm.Hand([v * 1.5 for v in before.box], before.points * 1.5, before.measure, before.bad, before.score)]] + [[grown]] * 9)
        with mock.patch.object(hm, "look", lambda _im: next(looks)), mock.patch.object(hm, "labels_of", lambda _im: None), \
                mock.patch.object(hm, "held", lambda *_: []), mock.patch.object(hm, "body_of", lambda _im: {}), \
                mock.patch.object(hm, "formed", lambda *_: None):      # 正しい形を計算で描けない向きの手だけが、模型に回る
            done, rows = hm.mend(base, big, "1girl, waving", 7, draw, lambda *_: None)
        return big, done, rows, drawn

    def test_good_hand_is_never_drawn(self):
        big, done, rows, drawn = self.go(hand(GOOD, [], 6.0), hand(GOOD, [], 9.0))
        self.assertEqual((drawn, rows[0]["why"], done.tobytes()), ([], "", big.tobytes()))

    def test_stops_at_the_first_sound_hand_and_leaves_the_rest_alone(self):
        big, done, rows, drawn = self.go(hand(TORN, UNCOUNTED, 4.5), hand(GOOD, [], 6.0))
        self.assertEqual((len(drawn), rows[0]["fixed"]), (1, True))
        a, b = np.asarray(big), np.asarray(done)
        self.assertTrue((a != b).any())
        self.assertTrue((a[:40] == b[:40]).all() and (a[:, :40] == b[:, :40]).all())      # 手の外は 1 画素も変えない

    def test_hand_that_does_not_get_better_stays_as_it_was(self):
        big, done, rows, drawn = self.go(hand(BLOB, UNCOUNTED, -1.0), hand(BLOB, UNCOUNTED, -0.5))
        self.assertEqual((len(drawn), rows[0]["fixed"], done.tobytes()), (len(hm.TRIES), False, big.tobytes()))
        self.assertEqual(len({d[1:] for d in drawn}), len(hm.TRIES))      # 同じ種と強さを繰り返さない


class Shape(unittest.TestCase):
    def test_things_in_the_hand_are_kept_and_furniture_is_not_one(self):
        from atelier.ai import phases
        found = {"readable": True, "things": [("person", (0, 0, 200, 200)), ("cup", (120, 80, 170, 130)), ("couch", (0, 0, 400, 300)), ("book", (0, 0, 20, 20))]}
        with mock.patch.object(phases.Checks, "things", staticmethod(lambda _im: found)):
            self.assertEqual(hm.held(None, hand(GOOD, [], 1)), [(120, 80, 170, 130)])

    def test_clothes_and_things_stay_outside(self):
        im = Image.new("RGB", (200, 200), (120, 130, 150))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((65, 70, 132, 140), 12, fill=(245, 215, 200))
        d.rectangle((50, 145, 150, 199), fill=(40, 50, 90))
        labels = np.zeros((200, 200), np.uint8)
        labels[145:, 50:150] = 4
        mask = hand_shape.soft_mask(im, hand(GOOD, [], 1).points, labels)
        self.assertGreater(float(mask[105, 100]), 0.9)
        self.assertEqual(float(mask[165:, :].max()), 0.0)
        self.assertEqual(float(mask[:20].max()), 0.0)


class Lowered(unittest.TestCase):
    """下ろした手は、正しい形の下描きの上から描く"""

    def setting(self):
        """袖から肌の塊が出ている絵"""
        im = Image.new("RGB", (300, 400), (150, 170, 175))
        d = ImageDraw.Draw(im)
        d.rectangle((110, 0, 190, 130), fill=(35, 45, 80))
        d.rounded_rectangle((122, 125, 178, 230), 14, fill=(245, 215, 200))
        p = np.full((21, 2), 150.0)
        p[:, 1] = np.linspace(140, 220, 21)
        p[0], p[9] = (150, 140), (150, 185)
        for i, x in ((1, 166), (5, 164), (13, 142), (17, 134)):      # 手のひらの幅
            p[i:i + 4, 0] = x
        labels = np.zeros((400, 300), np.uint8)
        labels[:130, 110:191] = 4
        points = {"left_wrist": (150, 140), "left_elbow": (150, 20), "left_shoulder": (110, 0), "right_shoulder": (0, 0)}
        return im, hm.Hand([115, 120, 185, 235], p, BLOB, UNCOUNTED, -1.0), points, labels

    @staticmethod
    @functools.cache
    def outlined():
        """縁を線で描いた手の後ろに、戸の線がある絵を直した物。地を作るのに時間がかかるので、1 度だけ描く"""
        im, broken, points, labels = Lowered().setting()
        a = np.asarray(im).copy()
        skin, ground = (a == (245, 215, 200)).all(2), (a == (150, 170, 175)).all(2)
        a[skin & ~ndimage.binary_erosion(skin, iterations=2)] = (110, 60, 55)
        ground[:188] = ground[192:] = False
        a[ground] = (100, 115, 120)
        im = Image.fromarray(a)
        return hm.rough_of(im, im.resize((450, 600), Image.Resampling.BICUBIC), broken, [broken], points, labels)

    def test_rough_hand_has_four_fingers_and_leaves_the_sleeve(self):
        im, broken, points, labels = self.setting()
        big = im.resize((450, 600), Image.Resampling.BICUBIC)
        got = hm.rough_of(im, big, broken, [broken], points, labels)
        shape = hand_rough.follows(got.image, got.put, got.length, got.whole)
        self.assertEqual((shape["gaps"], shape["lines"]), ([3, 3, 3], 3))
        self.assertEqual(hm.flaws_of(got.image, got, False), [])
        self.assertTrue(hm.flaws_of(big, got, False))      # 元の塊は、手の形と読まない
        a, b = np.asarray(big), np.asarray(got.image)
        self.assertTrue((a[:185] == b[:185]).all())                         # 袖は変えない
        self.assertTrue((a == b)[~got.changed()].all())                     # 描き変えた所の外は 1 画素も変えない

    def test_what_is_left_behind_is_reported(self):
        """消した所の切れ端、途切れた手首の線、腕に合わない大きさは、手の形が正しくても通さない"""
        got = self.outlined()
        self.assertTrue(got.ink.lined)
        self.assertEqual(hm.flaws_of(got.image, got, False), [])
        free = ndimage.distance_transform_edt(got.old & ~got.whole)
        y, x = np.unravel_index(free.argmax(), free.shape)
        spot = got.image.copy()
        ImageDraw.Draw(spot).ellipse((x - 2, y - 2, x + 2, y + 2), fill=(245, 215, 200))
        self.assertIn("切れ端", hm.flaws_of(spot, got, False)[0])
        again = hm.wiped(dataclasses.replace(got, image=spot), False)      # 手は捨てず、残った所だけを消し直す
        self.assertEqual(hm.flaws_of(again.image, again, False), [])
        moved = (np.asarray(again.image) != np.asarray(spot)).any(2)
        self.assertTrue(moved.any() and not (moved & (got.whole | ~again.changed())).any())
        cut = np.asarray(got.image).copy()
        yy = np.mgrid[0:600, 0:450][0]
        gap = (np.abs(got.form.depth) < 4) & (yy > 225) & (yy < 250)      # 手首の両側の線を、肌の色で消す
        cut[gap] = (245, 215, 200)
        self.assertTrue(any("途切れ" in v for v in hm.flaws_of(Image.fromarray(cut), got, False)))
        big = hand_inspect.flaws(got.image, got.whole, got.old, 2.2 * got.cuff.thick, got.ink, got.cuff.down > 2, got.cuff.thick)
        self.assertTrue(any("大きさ" in v for v in big))

    def test_lump_that_no_reader_calls_a_hand_is_found_by_its_skin(self):
        im, broken, points, labels = self.setting()
        labels[130:231, 122:179] = 14
        with mock.patch.object(hm, "looks", lambda *_a: -2.0):
            self.assertEqual(hm.lost(im, points, [broken], labels), [])      # 手と読めている側は、そのままにする
            [got] = hm.lost(im, points, [], labels)
            self.assertEqual((hm.broken(got), hm.words_for(got)), (hm.LOST_WHY, "lowered"))
            self.assertEqual(hm.lost(im, points, [], np.where(labels == 14, 0, labels)), [])      # 肌の見えない、隠れた手
        with mock.patch.object(hm, "looks", lambda *_a: 4.0):
            self.assertEqual(hm.lost(im, points, [], labels), [])

    def test_skin_colored_knit_is_measured_as_a_sleeve(self):
        im, broken, points, labels = self.setting()
        ImageDraw.Draw(im).rectangle((110, 90, 190, 130), fill=(236, 200, 178))
        mine = np.zeros((400, 300), bool)
        mine[131:230, 122:179] = True
        cuff = hand_cuff.measure(im, mine, np.array([0.0, 1.0]), labels > 0)
        self.assertTrue(cuff.alike)
        self.assertLess(abs(float(cuff.down[131, 150])), 4)
        self.assertGreater(cuff.right - cuff.left, 48)

    def test_knit_that_the_reader_takes_for_skin_is_not_the_hand(self):
        """部位分けが肌と読んだ肌色の編み地も、手と一緒に消さない。同じ色の手首のしわの上は、手のまま"""
        im, mine, way = self.setting()[0], np.zeros((400, 300), bool), np.array([0.0, 1.0])
        d = ImageDraw.Draw(im)
        d.rectangle((122, 131, 178, 175), fill=(222, 180, 172))      # 編み地と同じ明るさの、手の陰
        for knit in ((213, 184, 150), (222, 180, 172)):
            d.rectangle((112, 92, 188, 126), fill=knit)
            d.rectangle((112, 127, 188, 129), fill=(110, 60, 55))
            mine[93:230, 122:179] = True
            got = hand_cuff.cloth_in(im, mine, way)
            self.assertEqual((bool(got[95:125, 126:175].all()), bool(got[132:].any())), (knit[2] == 150, False))

    def test_wrist_narrower_than_the_sleeve_is_reported(self):
        """細く測った袖口は崩れ。横へ曲がった古い手が袖口の外にあっただけなら、崩れではない"""
        cuff = self.outlined().cuff
        whole = self.outlined().whole & (cuff.across > cuff.left + 12)
        thin = dataclasses.replace(cuff, left=cuff.left + 12)
        self.assertGreaterEqual(hand_inspect.bare(self.outlined().image, whole, thin), hm.BARE)
        aside = (cuff.down > 0) & (cuff.down < 30) & (cuff.across < cuff.left) & (cuff.across > cuff.left - 30)
        bent = dataclasses.replace(cuff, skin=cuff.skin | aside, earth=(cuff.down < 0) & (cuff.across < cuff.left))
        self.assertLess(hand_inspect.bare(self.outlined().image, self.outlined().whole, bent), hm.BARE)

    def test_old_hand_bent_beside_the_sleeve_is_erased(self):
        """袖口の角から横へ曲がって出た古い手は、袖口の縁の延長より上も消す。袖は変えない"""
        im, broken, points, labels = self.setting()
        d = ImageDraw.Draw(im)
        d.polygon([(178, 131), (191, 100), (215, 118), (222, 160), (178, 190)], fill=(245, 215, 200))
        broken.measure, labels = {"skin": (np.asarray(im) == (245, 215, 200)).all(2)}, labels.copy()
        big = im.resize((450, 600), Image.Resampling.BICUBIC)
        got = hm.rough_of(im, big, broken, [broken], points, labels)
        a, b = np.asarray(big).astype(int), np.asarray(got.image).astype(int)
        self.assertLess(np.abs(b[165:185, 296:325] - (150, 170, 175)).max(), 12)
        self.assertTrue((a[:185, 170:280] == b[:185, 170:280]).all())

    def test_line_behind_the_old_hand_goes_on(self):
        """手の後ろの戸の線は、手を消しても続く"""
        got = self.outlined()
        back = np.asarray(got.back).astype(int)
        self.assertLess(back[285, 190:260].mean(), back[315, 190:260].mean() - 30)
        self.assertLess(np.abs(back[315, 190:260] - (150, 170, 175)).max(), 6)

    def test_palm_is_drawn_more_lightly_than_the_fingers(self):
        one = hand(TORN, UNCOUNTED, 4.5)
        got = hm.spare_palm(np.ones((200, 200), np.float32), one.points, 1.0)
        self.assertLess(got[118, 98], 0.65)
        self.assertGreater(got[80, 100], 0.95)

    def test_missing_finger_is_sketched_between_the_ones_that_stay(self):
        """人差し指と小指はそのまま、間の 1 本を 2 本に置き直す。手の外は変えない"""
        p, skin = open_hand(), (245, 215, 200)
        im = Image.new("RGB", (200, 200), (110, 90, 100))
        pen = ImageDraw.Draw(im)
        pen.polygon([tuple(p[i]) for i in (0, 1, 5, 17)], fill=skin, outline=skin, width=12)
        middle = (p[9] + p[13]) / 2, (p[12] + p[16]) / 2
        for a, b in ((p[1], p[4]), (p[5], p[8]), (p[17], p[20]), middle):
            pen.line((*a, *b), fill=skin, width=9)
        mine = np.asarray(im)[..., 0] > 200
        fan = hand_fan.start(im, p, mine)
        a, was = np.asarray(fan.image), np.asarray(im)

        def fingers(image, share):
            line = p[5] + (p[8] - p[5]) * share, p[17] + (p[20] - p[17]) * share
            x = np.linspace(line[0] - (12, 0), line[1] + (12, 0), 200)
            top = [image[int(v[1] - 14 * np.sin(np.pi * i / 199)), int(v[0]), 0] > 200 for i, v in enumerate(x)]
            return ndimage.label(top)[1]
        self.assertEqual((fingers(was, 0.7), fingers(a, 0.7)), (3, 4))
        self.assertTrue((a == was)[~fan.changed].all())
        self.assertTrue((a == was)[:, :66].all() and (a == was)[150:].all())      # 親指と手首は、元の画素のまま
        self.assertEqual(hm.flaws_of(fan.image, fan, True), [])

    def test_gap_between_fingers_is_not_drawn_as_a_line_when_the_hand_has_no_outline(self):
        """線で縁を描かない絵の、指の細い隙間は地の色のまま。線で描く絵では、薄い線を濃くする"""
        from atelier.dev import hand_finish
        for ink, darker in ((None, False), ((60, 35, 40), True)):
            was = Image.new("RGB", (240, 240), (130, 110, 120))
            ImageDraw.Draw(was).rectangle((70, 60, 170, 200), fill=(245, 215, 200), outline=ink, width=3)
            now = was.copy()
            ImageDraw.Draw(now).rectangle((118, 60, 121, 120), fill=(130, 110, 120))
            now = now.filter(ImageFilter.GaussianBlur(1.2))      # 縁の中間の色が、濃くされてぎざぎざになった
            p = np.zeros((21, 2))
            p[0], p[[5, 9, 13, 17]] = (120, 200), [(90, 130), (110, 130), (130, 130), (150, 130)]
            hand = np.zeros((240, 240), bool)
            hand[60:201, 70:171] = True
            slit = hand.copy()
            slit[60:121, 118:122] = False
            done = np.asarray(hand_finish.tidy(now, was, slit, hand, p)).astype(int)
            self.assertEqual(bool((np.asarray(now).astype(int) - done)[80:110, 115:125].max() > 8), darker)

    def test_raised_arm_gets_no_rough(self):
        im, broken, points, labels = self.setting()
        points["left_elbow"] = (150, 300)
        self.assertIsNone(hm.rough_of(im, im, broken, [broken], points, labels))

    def test_wrist_without_a_hand_is_reported(self):
        _im, broken, points, _labels = self.setting()
        self.assertEqual(hm.unseen(points, [broken]), [])
        self.assertEqual(hm.unseen(points, []), ["left"])
        rows = [{"hand": 0, "why": "形が崩れている", "fixed": True}, {"hand": 1, "why": "手の形が読めない", "fixed": False}, {"hand": 2, "why": "", "fixed": False, "unread": "隠れている"}]
        self.assertEqual(hm.left(rows), ["1 番の手: 手の形が読めない"])
        self.assertEqual([v[:4] for v in hm.unread(rows, ["left"])], ["2 番の", "左腕の先"])      # 隠れた手は、崩れとも正しい手とも数えない


class Enlarging(unittest.TestCase):
    def test_ribs_and_weave_stay_as_drawn_and_outlines_are_cleaned(self):
        """拡大の模型が細い線に変えた畝は使わず、ぎざぎざの輪郭だけを整えた絵にする"""
        yy, xx = np.mgrid[0:200, 0:200].astype(float)
        a = np.full((200, 200), 200.0)
        a[:, 100:] = 180 + 14 * np.sin(xx[:, 100:] * 2 * np.pi / 7)       # 編み目の畝
        jag = 40 + 2 * (yy.astype(int) % 2)                                 # 段の付いた縁
        a[xx < jag] = 40
        base = Image.fromarray(np.uint8(a)).convert("RGB")
        net = np.asarray(base.resize((300, 300), Image.Resampling.BICUBIC), float).copy()
        net[:, 150:] = np.where(np.arange(150) % 10 < 2, 90, 200)[None, :, None]     # 畝を、細い硬い線にした絵
        net[:, :90] = np.where(np.arange(90) < 61, 40, 200)[None, :, None]           # 縁は、まっすぐに整えた絵
        done = np.asarray(clean_enlarge.blend(base, Image.fromarray(np.uint8(net))), float)[..., 0]
        soft = np.asarray(base.resize((300, 300), Image.Resampling.BICUBIC), float)[..., 0]
        self.assertLess(np.abs(done[20:280, 170:280] - soft[20:280, 170:280]).max(), 1.5)
        self.assertLess(done[20:280, 61].std(), 0.5 * soft[20:280, 61].std())


if __name__ == "__main__":
    unittest.main()
