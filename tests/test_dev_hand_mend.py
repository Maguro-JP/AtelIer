"""AtelIer Dev の、広げた絵の上で崩れた手だけを直す形（atelier/dev/hand_mend.py・hand_shape.py・fine_texture.py）"""
import unittest
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

from atelier.dev import fine_texture, hand_mend as hm, hand_shape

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

    def test_redrawn_hand_must_be_sound_and_not_worse(self):
        was = hand(BLOB, UNCOUNTED, -1.0)
        self.assertEqual(hm.better(was, hand(GOOD, [], 6.0)), "")
        self.assertTrue(hm.better(was, None))
        self.assertTrue(hm.better(was, hand(GOOD, ["ring 0.84（0.85〜1.02）"], 1.7)))
        self.assertTrue(hm.better(was, hand(GOOD, [], 6.0), 0.5))         # 囲みの縁で切れた手は、点が高くても使わない
        self.assertTrue(hm.better(was, hand(FIST, [], -1.0)))             # 指が見えないだけの手は、良くなったと言えない
        self.assertEqual(hm.better(was, hand({**FIST, "bent": list(hm.FINGERS)}, [], -1.0)), "")       # 指摘の消えた、曲げた手。点は正しくても低い
        self.assertTrue(hm.better(was, hand({**FIST, "bent": list(hm.FINGERS)}, [], -3.0)))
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
                mock.patch.object(hm, "held", lambda *_: []):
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


class Texture(unittest.TestCase):
    def test_faint_weave_returns_and_edges_do_not(self):
        rng = np.random.default_rng(1)
        a = np.full((160, 160, 3), 180.0)
        a[:, 80:] = 40
        weave = rng.normal(0, 4, (160, 160))[..., None]
        base = Image.fromarray(np.clip(a + weave, 0, 255).astype(np.uint8))
        flat = Image.fromarray(a.astype(np.uint8)).resize((240, 240))
        done = np.asarray(fine_texture.restore(base, flat), float)
        self.assertGreater(done[60:180, 20:90].std(), 1.0)                     # 平らにされた模様が戻る
        self.assertLess(np.abs(done[:, 118:122] - np.asarray(flat, float)[:, 118:122]).max(), 1.5)   # 線の縁は、整えたまま


if __name__ == "__main__":
    unittest.main()
