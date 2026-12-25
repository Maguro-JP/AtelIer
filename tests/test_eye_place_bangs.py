"""前髪の先を瞳と読まず、左右の瞳の色は測った瞳の中だけでそろえ、触っていない手の検品の揺れを直しの責任にしない（帳簿 B-717）。

本物の仕上げの絵（tests/fixtures/eyes-beside-bangs-tip.png。目の周りだけを切り抜いた物）と、その絵で前の版が前髪の先を
右目の瞳と読んだときの体の点を使う。模型は使わない（瞳の楕円は、その絵で測った値を渡す）。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.qc import picture_flaws as pf  # noqa: E402

RIGHT_EYE, LEFT_EYE = (73, 68), (139, 78)   # 本物の瞳の真ん中（目で見て印を付けた）
RINGS = [(137.7, 78.6, 8.4, 12.8), (75.0, 69.5, 8.4, 12.8)]   # 画面の右の目、左の目（POINTS の順）
POINTS = [{"left_eye": p[:2], "right_eye": p[2:]} for p in (
    (145.8, 68.5, 99.9, 63.5), (145.8, 54.2, 100.2, 56.9), (144.9, 69.3, 101.0, 63.3))]   # 前の版が前髪の先を瞳と読んだ点


def picture():
    return Image.open(ROOT / "tests/fixtures/eyes-beside-bangs-tip.png").convert("RGB")


def away(image, other):
    """変わった画素のうち、どちらの瞳の真ん中からも 20 画素より離れた物の数"""
    moved = np.argwhere((np.asarray(image).astype(int) != np.asarray(other).astype(int)).any(2))
    return sum(1 for y, x in moved if min(np.hypot(x - ex, y - ey) for ex, ey in (RIGHT_EYE, LEFT_EYE)) > 20)


class EyePlaceTest(unittest.TestCase):
    def test_a_tip_of_the_bangs_is_not_read_as_an_eye(self):
        im = picture()
        for points in POINTS:
            for (box, found), want in zip(pt.eyes_on(im, points, person=True), (LEFT_EYE, RIGHT_EYE)):
                self.assertTrue(found, points)
                cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                self.assertLess(np.hypot(cx - want[0], cy - want[1]), 12, (points, box))

    def test_the_light_is_put_only_inside_the_eyes(self):
        im = picture()
        for points in POINTS:
            boxes = [b for b, f in pt.eyes_on(im, points, person=True) if f]
            out, n = pt.add_catchlights(im, boxes, sure=True, person=True)
            self.assertGreater(n, 0)
            self.assertEqual(away(im, out), 0, points)

    def test_the_eye_colors_come_closer_without_touching_the_bangs(self):
        im = picture()
        with mock.patch.object(pt, "irises", lambda image, boxes: RINGS, create=True):
            before = pf.eye_colors(im, POINTS[0], person=True)
            out, n = pt.match_eye_color(im, before["boxes"], "1girl", person=True)
            after = pf.eye_colors(out, POINTS[0], person=True)
        self.assertGreater(n, 0)
        self.assertLess(after["diff"], before["diff"] / 2)
        self.assertEqual(away(im, out), 0)

    def test_eyes_without_a_measured_iris_are_not_repainted(self):
        im = picture()
        boxes = [b for b, _f in pt.eyes_on(im, POINTS[0], person=True)]
        with mock.patch.object(pt, "irises", lambda image, boxes: None, create=True):
            _out, n = pt.match_eye_color(im, boxes, "1girl", person=True)
        self.assertEqual(n, 0)


LIBRARY = ROOT / "library"
# 本物の絵と、体の点の模型（VitPose）がその絵で読んだ両目（left_eye の x, y, right_eye の x, y）と、目で見て印を付けた瞳の真ん中（同じ順）
SEEN = {
    "pockets": ("women/2026-10-18/pockets-20261018229.png", (509.6, 122.5, 465.2, 115.1), (510.5, 143.8), (455.9, 128.7)),
    "aqua": ("eyes/eyes-aqua.jpg", (334.2, 218.7, 164.7, 227.6), (344.2, 220.5), (164.9, 230.0)),
    "office": ("feedback/check/2026-10-18/r6-office/r6-office-s501.jpg", (289.5, 129.4, 246.5, 125.4), (294.5, 132.3), (238.5, 126.2)),
}


def seen(name):
    path, eyes, left, right = SEEN[name]
    return Image.open(LIBRARY / path).convert("RGB"), {"left_eye": eyes[:2], "right_eye": eyes[2:]}, (left, right)


def middle(box):
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def repaint(image, at, radius, tint):
    """瞳の円の中だけを、明るさを変えずに別の色へ塗り替えた絵（白い光はそのまま）"""
    a = np.asarray(image).astype(float)
    yy, xx = np.ogrid[:image.height, :image.width]
    light = a.mean(2, keepdims=True)
    weight = np.clip(radius - np.hypot(xx - at[0], yy - at[1]), 0, 1)[..., None] * (light < 215)
    tint = np.array(tint, float)
    return Image.fromarray((a * (1 - weight) + np.clip(light * tint / tint.mean(), 0, 255) * weight).round().astype(np.uint8))


class SeenEyesTest(unittest.TestCase):
    """体の点の模型が本当に読んだ点で、両目の瞳を見つける。色の明るい瞳・まつ毛とつながった瞳は暗い塊にならないので、
    塊だけで探すと見つからないか、眉と前髪の先を選んだ"""

    def check(self, im, points, truth):
        apart = np.hypot(truth[0][0] - truth[1][0], truth[0][1] - truth[1][1])
        for (box, found), want in zip(pt.eyes_on(im, points, person=True), truth):
            self.assertTrue(found)
            x, y = middle(box)
            self.assertLess(np.hypot(x - want[0], y - want[1]), 0.15 * apart, (box, want))

    def test_both_eyes_are_found_at_the_points_the_model_read(self):
        for name in SEEN:
            with self.subTest(name):
                self.check(*seen(name))

    def test_both_eyes_are_found_when_the_points_lean_to_one_side(self):
        """両目の点が、片目と前髪の間へ寄った絵（点の間が本当の目の 0.64 倍）"""
        self.check(picture(), {"left_eye": (155.2, 59.3), "right_eye": (112.8, 60.9)}, (LEFT_EYE, RIGHT_EYE))

    def test_the_light_is_put_in_the_eyes_and_the_check_sees_it(self):
        for name in SEEN:
            with self.subTest(name):
                im, points, truth = seen(name)
                apart = np.hypot(truth[0][0] - truth[1][0], truth[0][1] - truth[1][1])
                boxes = [b for b, f in pt.eyes_on(im, points, person=True) if f]
                out, _n = pt.add_catchlights(im, boxes, sure=True, person=True)
                moved = np.argwhere((np.asarray(im) != np.asarray(out)).any(2))
                self.assertEqual([tuple(m) for m in moved if min(np.hypot(m[1] - x, m[0] - y) for x, y in truth) > 0.25 * apart], [])
                self.assertTrue(all(v >= pt.CATCHLIGHT for v in pt.catchlights(out, points, person=True)["eye_max"]))

    def test_closed_eyes_get_no_light(self):
        """閉じた目の線（横に長く薄い）を瞳とみて、まぶたに白い点を置かない"""
        im = Image.open(LIBRARY / "eyes/eyes-closed.jpg").convert("RGB")
        eyes = pt.eyes_on(im, {"left_eye": (309.8, 206.6), "right_eye": (199.6, 212.4)}, person=True)
        self.assertEqual([f for _b, f in eyes], [False, False])


class EyeColorTest(unittest.TestCase):
    def test_same_colored_eyes_are_not_a_flaw(self):
        for name in SEEN:
            with self.subTest(name):
                im, points, _truth = seen(name)
                got = pf.eye_colors(im, points, person=True)
                self.assertTrue(got["readable"], got)
                self.assertFalse(got["bad"], got)

    def test_one_eye_painted_another_color_is_found(self):
        for name, radius, tint in (("pockets", 7, (50, 110, 230)), ("aqua", 22, (225, 60, 60)), ("office", 8, (225, 60, 60))):
            with self.subTest(name):
                im, points, truth = seen(name)
                got = pf.eye_colors(repaint(im, truth[1], radius, tint), points, person=True)
                self.assertTrue(got["readable"], got)
                self.assertTrue(got["bad"], got)

    def test_different_colors_at_an_unsure_place_are_not_called_nothing_to_measure(self):
        """瞳と確かめられない両目でも、一番見込みのある所の色が明らかに違えば、「比べる瞳が無い」で通さない"""
        im, points, truth = seen("pockets")
        with mock.patch.object(pt, "eyes_on", lambda *a, **k: [(b, False) for b in pt.eye_boxes(points)]):
            same = pf.eye_colors(im, points, person=True)
            odd = pf.eye_colors(repaint(im, truth[1], 7, (50, 110, 230)), points, person=True)
        self.assertTrue(same.get("absent"), same)
        self.assertFalse(odd["readable"], odd)
        self.assertFalse(odd.get("absent"), odd)

    def test_the_check_does_not_fit_the_iris(self):
        """検品は絵が変わるたびに走る。瞳の縁の当てはめ（1 回 10 秒まで）は、色をそろえる直しのときだけにする"""
        im, points, _truth = seen("pockets")
        with mock.patch.object(pt, "_fit_irises", side_effect=AssertionError("検品で当てはめた")):
            self.assertTrue(pf.eye_colors(im, points, person=True)["readable"])

    def test_the_iris_is_not_measured_again_when_only_the_hand_changed(self):
        im, points, _truth = seen("pockets")
        boxes = [b for b, _f in pt.eyes_on(im, points, person=True)]
        hand = im.copy()
        hand.paste((10, 20, 30), (0, im.height - 20, 20, im.height))
        with mock.patch.dict(pt._IRISES, clear=True), mock.patch.object(pt, "_fit_irises", return_value=None) as fit:
            pt.irises(im, boxes)
            pt.irises(hand, boxes)
        self.assertEqual(fit.call_count, 1)


class UntouchedPartTest(unittest.TestCase):
    """手の枠の中が 1 画素も変わっていなければ、手の重さの揺れを直しの責任にしない。変わっていれば今まで通り責任にする"""

    def setUp(self):
        self.pre = Image.new("RGB", (100, 100), (200, 180, 170))
        self.cur = self.pre.copy()
        self.cur.paste((10, 20, 30), (10, 10, 20, 20))   # 目の所だけを変えた

    @staticmethod
    def read(bad, box=(60, 60, 90, 90)):
        flaws = [bad] if bad else []
        return {"hands": [{"box": box, "bad": flaws}], "bad": [f"左手: {b}" for b in flaws]}

    def test_an_untouched_hand_is_not_blamed(self):
        worse = phases._part_touched_worse("手", self.pre, self.cur, self.read(None), self.read("thumb 1.21（0.8〜1.12）"))
        self.assertFalse(worse)

    def test_a_hand_painted_over_is_still_blamed(self):
        box = (5, 5, 40, 40)
        worse = phases._part_touched_worse("手", self.pre, self.cur, self.read(None, box), self.read("thumb 1.21（0.8〜1.12）", box))
        self.assertTrue(worse)

    def test_a_new_finger_beside_the_painted_place_is_blamed(self):
        """手の読みは枠の外まで切り出すので、枠のすぐ外を塗った直しでも指が増える。指の数は読みの揺れでは変わらない"""
        self.assertTrue(phases._part_touched_worse("手", self.pre, self.cur, self.read(None), self.read("指が 6 本")))

    def test_a_ratio_far_outside_the_range_is_blamed(self):
        self.assertTrue(phases._part_touched_worse("手", self.pre, self.cur, self.read(None), self.read("thumb 1.80（0.8〜1.12）")))

    def test_a_flaw_without_a_place_is_still_blamed(self):
        after = {"hands": [{"box": (60, 60, 90, 90), "bad": []}], "bad": ["手が 3 本ある"]}
        self.assertTrue(phases._part_touched_worse("手", self.pre, self.cur, self.read(None), after))


class HandAfterStreakTest(unittest.TestCase):
    """端の筋の直しのあと、触っていない手に崩れが出た絵を「完成」にしない（崩れは残りに出すか、直しにいく）"""

    def test_a_hand_that_broke_after_a_mend_is_not_finished(self):
        from tempfile import TemporaryDirectory
        from PIL import ImageDraw
        from tests import test_phases as tp
        blue, done = (120, 120, 200), []

        class Checks:
            request = staticmethod(lambda i, p: {"readable": True, "missing": [], "extra": [], "people": [], "body": []})
            body = staticmethod(lambda i, p, tags=None: {"readable": True, "bad": [], "avoid": []})
            pose = staticmethod(lambda i: {"readable": True, "bad": [], "map": i})

            @staticmethod
            def points(i):
                w, h = i.size
                at = {"left_eye": (.45, .15), "right_eye": (.55, .15), "nose": (.5, .18), "left_ear": (.4, .15),
                      "left_shoulder": (.4, .27), "right_shoulder": (.6, .27)}
                return {"readable": True, "points": {k: (w * x, h * y) for k, (x, y) in at.items()}}

            @staticmethod
            def hands(i, p):
                bad = ["指が 6 本"] if i.convert("RGB").getpixel((1, 20)) == blue else []
                return {"readable": True, "bad": [f"手 1: {b}" for b in bad], "hands": [{"box": (40, 60, 60, 90), "bad": bad, "seen": True}]}

        def streaks(img, base=None):
            return {"readable": True, "boxes": [] if done else [(0, 10, 4, 40)], "share": 0.0 if done else 0.05}

        def smooth(img, boxes):
            done.append(1)
            out = img.copy()
            ImageDraw.Draw(out).rectangle([0, 10, 3, 40], fill=blue)
            return out, 1
        with mock.patch.object(pf, "edge_streaks", streaks), mock.patch.object(pt, "smooth_streaks", smooth), TemporaryDirectory() as d:
            got = phases.draw(tp.Painter(), "1girl, red scarf", 7, (64, 96), Path(d) / "k", say=lambda _m: None, checks=Checks)
        self.assertTrue(done)
        self.assertFalse(got["complete"])
        self.assertTrue(got["left"])


if __name__ == "__main__":
    unittest.main()
