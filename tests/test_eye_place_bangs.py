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
from PIL import Image, ImageDraw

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
        """対象の絵の瞳には白い光がもうあるので、瞳の中の白だけを暗くした絵で確かめる"""
        a = np.asarray(picture()).astype(float)
        yy, xx = np.mgrid[:a.shape[0], :a.shape[1]]
        for x, y, rx, ry in RINGS:
            inside = ((xx + 0.5 - x) / rx) ** 2 + ((yy + 0.5 - y) / ry) ** 2 <= 1.0
            a[inside] *= np.minimum(1.0, 170.0 / np.maximum(a.min(2), 1.0))[inside][:, None]
        im = Image.fromarray(a.astype(np.uint8))
        for points in POINTS:
            boxes = [b for b, f in pt.eyes_on(im, points, person=True) if f]
            out, n = pt.add_catchlights(im, boxes, sure=True, person=True)
            self.assertGreater(n, 0)
            self.assertEqual(away(im, out), 0, points)

    def test_an_eye_with_a_light_beside_the_lashes_gets_no_second_light(self):
        """瞳の縁やまつ毛に接した白い光も、もうある光と数える"""
        im = picture()
        boxes = [b for b, f in pt.eyes_on(im, POINTS[0], person=True) if f]
        self.assertEqual(len(boxes), 2)
        self.assertEqual(pt.add_catchlights(im, boxes, sure=True, person=True)[1], 0)

    def test_the_eye_colors_come_closer_without_touching_the_bangs(self):
        im = picture()
        with mock.patch.object(pt, "irises", lambda image, boxes: RINGS, create=True):
            before = pf.eye_colors(im, POINTS[0], person=True)
            out, n = pt.match_eye_color(im, before["boxes"], "1girl", person=True)
            after = pf.eye_colors(out, POINTS[0], person=True)
        self.assertGreater(n, 0)
        self.assertLess(after["diff"], before["diff"] / 2)
        self.assertEqual(away(im, out), 0)

    def test_the_skin_above_the_lashes_is_not_tinted(self):
        """当てはめた楕円が上のまぶたまで掛かっても、色を乗せるのは瞳の画素だけ"""
        im = picture()
        boxes = [b for b, _f in pt.eyes_on(im, POINTS[0], person=True)]
        high = [(x, y - 6, rx * 1.2, ry * 1.2) for x, y, rx, ry in RINGS]
        with mock.patch.object(pt, "irises", lambda image, boxes: high, create=True):
            out, n = pt.match_eye_color(im, boxes, "1girl", person=True)
        self.assertGreater(n, 0)
        a, moved = np.asarray(im).astype(int), np.abs(np.asarray(im).astype(int) - np.asarray(out)).max(2) > 3
        skin = [(x, y) for y, x in np.argwhere(moved & (a.min(2) > 130)) if y < min(RINGS, key=lambda e: abs(e[0] - x))[1] - 8]
        self.assertEqual(skin, [])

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


PEOPLE = {   # 全身の絵（目の間が約 13 画素）と、体の点の模型が読んだ両目、目で見て印を付けた瞳の真ん中（left_eye, right_eye の順）
    "base-female": ((132.2, 38.2, 118.9, 36.4), (135.3, 42.6), (118.3, 44.8)),
    "ears-elf-female": ((133.2, 38.9, 119.7, 37.8), (134.9, 43.0), (118.2, 45.2)),
    "outfit-white-hoodie": ((132.1, 39.8, 119.1, 37.3), (135.5, 42.3), (118.8, 43.9)),
}


def person(name):
    eyes, left, right = PEOPLE[name]
    return Image.open(LIBRARY / f"samples/people/{name}.png").convert("RGB"), {"left_eye": eyes[:2], "right_eye": eyes[2:]}, (left, right)


def lit_places(im, points):
    """目の光の直し（検品が瞳を見つけた目にだけ置く）を掛けて、変わった画素の [(x, y)]"""
    out, _n = pt.add_catchlights(im, [b for b, f in pt.eyes_on(im, points, person=True) if f], sure=True, person=True)
    return [(x, y) for y, x in np.argwhere((np.asarray(im) != np.asarray(out)).any(2))]


class HardEyesTest(unittest.TestCase):
    """前の探し方が外した目: 閉じた目、全身の絵の小さな目、もう光のある目、目でない物"""

    def test_a_wink_gets_light_only_in_the_open_eye(self):
        """閉じた目の線は濃いまつ毛なので、薄い線だけを外す決まりでは瞳とした。組ごと捨てると、開いた目の光も無くなった"""
        im = Image.open(LIBRARY / "eyes/eyes-wink.jpg").convert("RGB")
        left, right = (318.4, 230.3), (196.8, 234.9)
        flipped = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        w = im.width
        for name, image, points, shut in (("元", im, {"left_eye": left, "right_eye": right}, 0),
                                          ("左右反転", flipped, {"left_eye": (w - right[0], right[1]), "right_eye": (w - left[0], left[1])}, 1)):
            with self.subTest(name):
                got = [f for _b, f in pt.eyes_on(image, points, person=True)]
                self.assertEqual(got, [k != shut for k in range(2)])

    def test_small_closed_eyes_get_no_light(self):
        im = Image.open(LIBRARY / "eyes/eyes-closed.jpg").convert("RGB").resize((256, 256), Image.LANCZOS)
        left, right = np.array((154.9, 103.3)), np.array((99.8, 106.2))
        middle_, apart = (left + right) / 2, np.hypot(*(left - right))
        for wide, dx, dy in ((1, 0, 0), (1, 0.05, -0.1), (0.85, 0, -0.05), (1.15, -0.04, 0.06)):   # 体の点の読みの揺れ
            with self.subTest((wide, dx, dy)):
                a, b = (tuple(middle_ + (p - middle_) * wide + np.array((dx, dy)) * apart) for p in (left, right))
                self.assertEqual(lit_places(im, {"left_eye": a, "right_eye": b}), [])

    def test_the_light_is_not_put_on_the_white_of_the_eye(self):
        """横を見る目は、瞳の画素の塊に影の付いた白目が混ざる。光の点は瞳の暗い所に置く"""
        im = Image.new("RGB", (60, 50), (228, 196, 176))
        d = ImageDraw.Draw(im)
        d.ellipse((8, 10, 52, 40), fill=(172, 160, 158))      # 影の付いた白目
        d.ellipse((26, 10, 50, 40), fill=(52, 40, 90))        # 瞳
        a = np.asarray(im, dtype=np.float32).copy()
        blob = np.hypot((np.mgrid[:50, :60][1] - 30) / 22.0, (np.mgrid[:50, :60][0] - 25) / 15.0) <= 1.0
        moved = pt._catch_dot(a, blob, (0, 0, 60, 50), iris=True)
        self.assertGreater(int(moved.sum()), 0)
        self.assertGreaterEqual(int(np.nonzero(moved)[1].min()), 26)

    def test_the_small_eyes_of_a_whole_body_are_found(self):
        for name in PEOPLE:
            with self.subTest(name):
                im, points, truth = person(name)
                apart = np.hypot(truth[0][0] - truth[1][0], truth[0][1] - truth[1][1])
                for (box, found), want in zip(pt.eyes_on(im, points, person=True), truth):
                    self.assertTrue(found)
                    x, y = middle(box)
                    self.assertLess(np.hypot(x - want[0], y - want[1]), 0.15 * apart)

    def test_an_eye_that_already_has_a_light_gets_no_dot_on_the_lid(self):
        """瞳の真ん中に円を当てただけの形は、上のまぶたの肌まで入り、もう光のある目のまぶたに点を置いた"""
        im = Image.open(LIBRARY / "samples/studio/studio-steampunk-mechanic.jpg").convert("RGB")
        right = im.crop((im.width // 2, 0, im.width, im.height))   # 2 人の絵の右の人
        self.assertEqual(lit_places(right, {"left_eye": (275.1, 194.2), "right_eye": (191.9, 208.2)}), [])

    def test_no_light_on_a_flat_icon_without_eyes(self):
        """鉛筆の先と首の横を、両目の瞳と読まない"""
        im = Image.open(LIBRARY / "feedback/icon/2026-11-01/flux2-klein/flux2-klein-14-s14.jpg").convert("RGB")
        self.assertEqual(lit_places(im, {"left_eye": (640.5, 621.7), "right_eye": (408.3, 616.7)}), [])

    def test_the_shadow_of_a_brow_is_not_an_iris(self):
        im = Image.open(LIBRARY / "samples/people/race-dwarf-male.png").convert("RGB")
        points = {"left_eye": (130.7, 32.4), "right_eye": (117.1, 33.0)}
        self.assertEqual(lit_places(im, points), [])
        self.assertTrue(pf.eye_colors(im, points, person=True).get("absent"), "まぶたの影の色の違いを、目の色の違いと言った")


class EyeColorTest(unittest.TestCase):
    def test_one_repainted_eye_does_not_pass_in_a_small_or_narrow_face(self):
        """全身の絵の小さな目と、つばの影の細い目。片目を塗り替えた絵を「比べる瞳が無い」「同じ色」で通さない"""
        faces = [(name, *person(name), 2.4, (50, 110, 230)) for name in PEOPLE]
        check = LIBRARY / "feedback/check/2026-10-18"
        for name, path, eyes, truth, radius in (
                ("suit", "r5-suit-man/r5-suit-man-s405.jpg", (291.5, 110.3, 249.2, 115.4), ((292.5, 111.5), (245.0, 118.5)), 7),
                ("sailor", "r7-sailor/r7-sailor-s906.jpg", (286.2, 93.8, 264.1, 93.1), ((275.5, 104.2), (239.8, 97.8)), 6)):
            faces.append((name, Image.open(check / path).convert("RGB"), {"left_eye": eyes[:2], "right_eye": eyes[2:]}, truth, radius, (50, 110, 230)))
        for name, im, points, truth, radius, tint in faces:
            with self.subTest(name):
                got = pf.eye_colors(repaint(im, truth[0], radius, tint), points, person=True)
                self.assertTrue(got.get("bad") or not (got["readable"] or got.get("absent")), got)

    def test_a_repainted_eye_is_mended_only_inside_the_iris(self):
        """瞳の縁を総当たりで測れない絵でも、明らかに違う色はそろえる。瞳の外は変えない"""
        for name, radius, tint in (("pockets", 7, (50, 110, 230)), ("aqua", 22, (225, 60, 60)), ("office", 8, (225, 60, 60))):
            with self.subTest(name):
                im, points, truth = seen(name)
                apart = np.hypot(truth[0][0] - truth[1][0], truth[0][1] - truth[1][1])
                odd = repaint(im, truth[1], radius, tint)
                boxes = pf.eye_colors(odd, points, person=True)["boxes"]
                with mock.patch.object(pt, "irises", side_effect=AssertionError("時間の掛かる当てはめをした")):
                    out, n = pt.match_eye_color(odd, boxes, "1girl", person=True)
                self.assertGreater(n, 0)
                got = pf.eye_colors(out, points, person=True)
                self.assertTrue(got["readable"] and not got["bad"], got)
                moved = np.argwhere((np.asarray(odd) != np.asarray(out)).any(2))
                self.assertEqual([m for m in moved if min(np.hypot(m[1] - x, m[0] - y) for x, y in truth) > 0.3 * apart], [])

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
