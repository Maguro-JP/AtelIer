"""人物の目の場所は、探し方どうしが同じ所を指すときだけ決め、確かめられない目には 1 画素も描かない（帳簿 B-717）。

FACES は、前の版が、ひげ・まぶた・眉・前髪に光の点を置いた絵、白目を「もうある光」と読んだ絵、見つけていた目を見失った絵。
体の点は、体の点の模型がその絵で読んだ物、瞳の真ん中は目で見て印を付けた物。"""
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

from atelier.ai import eye_judge, eye_witness  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.qc import picture_flaws as pf  # noqa: E402

# 絵（library の中か、tests/fixtures の中の切り抜き）, 体の点, 開いた目の瞳の真ん中（画面の左から）
FACES = {
    "r5-suit-man-s403": ("feedback/check/2026-10-18/r5-suit-man/r5-suit-man-s403.jpg",
        {"left_eye": (272.4, 129.9, 0.97), "right_eye": (232.1, 134.5, 1.0), "left_ear": (307.0, 132.7, 0.99), "right_ear": (205.8, 141.5, 0.98)}, None),
    "r5-suit-man-s404": ("feedback/check/2026-10-18/r5-suit-man/r5-suit-man-s404.jpg",
        {"left_eye": (252.0, 152.7, 0.97), "right_eye": (213.7, 155.4, 0.98), "left_ear": (302.5, 154.2, 0.96), "right_ear": (199.1, 162.0, 0.93)},
        [(216, 160), (260, 157)]),
    "r5-suit-man-s407": ("feedback/check/2026-10-18/r5-suit-man/r5-suit-man-s407.jpg",
        {"left_eye": (274.8, 147.0, 1.03), "right_eye": (234.0, 148.9, 1.02), "left_ear": (306.1, 155.8, 0.98), "right_ear": (205.9, 166.3, 1.01)},
        [(232, 158), (278, 151)]),
    "r5-suit-man-s408": ("feedback/check/2026-10-18/r5-suit-man/r5-suit-man-s408.jpg",
        {"left_eye": (272.2, 123.3, 1.0), "right_eye": (235.7, 124.6, 1.0), "left_ear": (306.7, 135.4, 0.99), "right_ear": (212.6, 133.7, 0.94)},
        [(237, 130), (278, 128)]),
    "r84-back-s84100": ("feedback/body/2026-10-26/r84/r84-back-s84100.jpg",
        {"left_eye": (498.2, 123.4, 1.0), "right_eye": (476.8, 118.7, 0.98), "left_ear": (487.4, 132.3, 0.61), "right_ear": (421.1, 126.8, 0.97)},
        [(468, 129), (501, 143)]),
    "swordswoman-v2-mix-pose-s0": ("feedback/3d/2026-11-15/swordswoman-v2/swordswoman-v2-mix-pose-s0.jpg",
        {"left_eye": (281.1, 96.9, 0.97), "right_eye": (255.3, 98.7, 0.93), "left_ear": (293.9, 98.7, 0.95), "right_ear": (231.1, 98.4, 0.92)},
        [(254, 112), (284, 104)]),
    "r58-front-s58100": ("feedback/body/2026-10-26/r58/r58-front-s58100.jpg",
        {"left_eye": (447.3, 130.0, 1.03), "right_eye": (404.6, 135.2, 0.97), "left_ear": (480.3, 142.1, 1.01), "right_ear": (374.5, 153.6, 0.98)},
        [(396, 145), (447, 137)]),
    "r64-front-real-s64000": ("feedback/body/2026-10-26/r64/r64-front-real-s64000.jpg",
        {"left_eye": (469.3, 118.6, 0.97), "right_eye": (429.4, 113.6, 0.98), "left_ear": (491.8, 138.2, 0.97), "right_ear": (397.1, 122.5, 0.9)},
        [(428, 118), (470, 124)]),
    "r59-side-real-s59000": ("feedback/body/2026-10-26/r59/r59-side-real-s59000.jpg",
        {"left_eye": (450.6, 125.0, 0.98), "right_eye": (411.2, 125.8, 0.93), "left_ear": (486.9, 136.2, 0.97), "right_ear": (388.5, 142.4, 0.96)},
        [(407, 135), (447, 130)]),
    "r70-front-real-s70000": ("feedback/body/2026-10-26/r70/r70-front-real-s70000.jpg",
        {"left_eye": (453.9, 137.0, 1.03), "right_eye": (415.9, 135.4, 0.96), "left_ear": (481.9, 155.5, 1.02), "right_ear": (383.3, 147.4, 0.93)},
        [(410, 143), (454, 143)]),
    "r73-walking-real-s73100": ("feedback/body/2026-10-26/r73/r73-walking-real-s73100.jpg",
        {"left_eye": (427.2, 141.6, 1.0), "right_eye": (387.0, 141.0, 1.02), "left_ear": (453.9, 154.8, 0.99), "right_ear": (355.2, 156.3, 1.01)},
        [(384, 145), (426, 149)]),
    "r89-side-real-s89000": ("feedback/body/2026-10-26/r89/r89-side-real-s89000.jpg",
        {"left_eye": (414.3, 105.5, 0.96), "right_eye": (371.6, 108.4, 0.97), "left_ear": (446.6, 117.7, 0.96), "right_ear": (345.6, 127.2, 0.96)},
        [(374, 117), (417, 115)]),
    "r5-swim-red-s303-glass": ("eye-place-r5-swim-red-s303-glass.png",
        {"left_eye": (93.8, 71.4, 0.9), "right_eye": (67.5, 70.4, 0.9), "left_ear": (114.2, 86.6, 0.9), "right_ear": (51.2, 85.7, 0.9)},
        [(57, 90), (92, 83)]),
    "r5-swim-red-s303-tilt": ("eye-place-r5-swim-red-s303-tilt.png",
        {"left_eye": (93.1, 66.7, 0.9), "right_eye": (68.0, 74.7, 0.9), "left_ear": (117.4, 74.0, 0.9), "right_ear": (58.0, 94.7, 0.9)},
        [(64, 97), (95, 79)]),
    "r5-swim-red-s303-wink": ("eye-place-r5-swim-red-s303-wink.png",
        {"left_eye": (93.8, 71.4, 0.9), "right_eye": (67.5, 70.4, 0.9), "left_ear": (114.2, 86.6, 0.9), "right_ear": (51.2, 85.7, 0.9)},
        [(92, 83)]),
    "r6-casual-s802-shut": ("eye-place-r6-casual-s802-shut.png",
        {"left_eye": (93.6, 71.5, 0.9), "right_eye": (68.3, 69.3, 0.9), "left_ear": (119.2, 86.5, 0.9), "right_ear": (55.0, 79.5, 0.9)},
        []),
    "r6-casual-s802-wink": ("eye-place-r6-casual-s802-wink.png",
        {"left_eye": (93.6, 71.5, 0.9), "right_eye": (68.3, 69.3, 0.9), "left_ear": (119.2, 86.5, 0.9), "right_ear": (55.0, 79.5, 0.9)},
        [(107, 85)]),
    "pockets-229": ("women/2026-10-18/pockets-20261018229.png",
        {"left_eye": (509.6, 122.5, 0.92), "right_eye": (465.2, 115.1, 0.92), "left_ear": (539.3, 148.9, 0.93), "right_ear": (425.2, 130.8, 1.0)},
        [(457, 127), (510, 143)]),
    "pockets-239": ("women/2026-10-18/pockets-20261018239.png",
        {"left_eye": (412.8, 122.8, 0.9), "right_eye": (373.5, 124.8, 0.93), "left_ear": (458.0, 138.6, 0.97), "right_ear": (347.0, 140.5, 0.96)},
        [(379, 158), (434, 144)]),
    "facebox-pockets-s0": ("feedback/finish/2026-11-07/facebox/facebox-pockets-s0.jpg",
        {"left_eye": (506.663, 120.503, 0.94), "right_eye": (462.652, 112.702, 0.93), "left_ear": (537.958, 148.168, 0.91), "right_ear": (424.449, 130.413, 1.0)},
        [(457, 126), (511, 142)]),
    "witch-chibi-color": ("eye-place-witch-chibi-color.jpg",
        {"left_eye": (190.3, 137.6, 0.83), "right_eye": (125.7, 126.2, 0.75), "left_ear": (218.2, 177.5, 0.84), "right_ear": (78.0, 162.0, 0.73)},
        [(108, 171), (183, 177)]),
    "skin-green-female": ("samples/people/skin-green-female.png",
        {"left_eye": (131.7, 38.4, 0.97), "right_eye": (119.0, 36.6, 0.99), "left_ear": (144.2, 43.4, 0.98), "right_ear": (111.0, 41.3, 0.92)},
        [(119, 44), (135, 43)]),
    "skin-blue-female": ("samples/people/skin-blue-female.png",
        {"left_eye": (131.4, 38.1, 0.96), "right_eye": (118.6, 36.2, 0.98), "left_ear": (144.2, 43.3, 0.97), "right_ear": (110.7, 41.4, 0.91)},
        [(119, 44), (135, 43)]),
    "swordswoman-v2-mix-front-s0": ("feedback/3d/2026-11-15/swordswoman-v2/swordswoman-v2-mix-front-s0.jpg",
        {"left_eye": (259.2, 89.7, 0.9), "right_eye": (230.4, 92.1, 0.87), "left_ear": (270.5, 94.2, 0.95), "right_ear": (207.2, 97.4, 0.95)},
        [(222, 108), (255, 108)]),
    "umbrella-5-s45": ("feedback/hands/2026-10-20/umbrella/umbrella-5-s45.jpg",
        {"left_eye": (203.9, 131.5, 0.92), "right_eye": (189.8, 131.3, 0.95), "left_ear": (211.1, 138.7, 0.91), "right_ear": (168.8, 138.7, 1.0)},
        [(180, 134), (202, 142)]),
    "r55-walking-s55000": ("feedback/body/2026-10-25/r55/r55-walking-s55000.jpg",
        {"left_eye": (416.5, 147.9, 0.91), "right_eye": (377.5, 147.4, 0.97), "left_ear": (440.0, 171.6, 0.93), "right_ear": (345.7, 167.5, 1.01)}, None),
    "r40-front-s40000": ("feedback/body/2026-10-25/r40/r40-front-s40000.jpg",
        {"left_eye": (456.9, 143.5, 0.97), "right_eye": (416.1, 140.1, 0.92), "left_ear": (485.8, 166.6, 0.99), "right_ear": (391.0, 156.5, 0.95)}, None),
    "r88-front-s88000": ("feedback/body/2026-10-26/r88/r88-front-s88000.jpg",
        {"left_eye": (443.8, 146.6, 0.98), "right_eye": (402.1, 150.5, 0.96), "left_ear": (477.3, 165.6, 1.01), "right_ear": (378.5, 171.8, 0.96)}, None),
    "sheep-girl-expr-neutral": ("eye-place-sheep-girl-expr-neutral.jpg",
        {"left_eye": (220.7, 145.6, 0.94), "right_eye": (133.0, 137.3, 0.93), "left_ear": (277.9, 167.5, 0.87), "right_ear": (74.4, 159.4, 0.8)}, None),
    "joseki-explorer-7": ("eye-place-joseki-explorer-7.png",
        {"left_eye": (176.05, 116.122, 0.97), "right_eye": (150.279, 115.583, 0.96), "left_ear": (199.245, 119.984, 0.96), "right_ear": (132.437, 119.097, 0.94)}, None),
}


def face(name):
    path, points, eyes = FACES[name]
    return Image.open(ROOT / ("library" if "/" in path else "tests/fixtures") / path).convert("RGB"), points, eyes


def reach(points):
    a, b = points["left_eye"][:2], points["right_eye"][:2]
    return 0.25 * max(float(np.hypot(a[0] - b[0], a[1] - b[1])), 20.0)


def changed(image, other):
    return [(x, y) for y, x in np.argwhere((np.asarray(image) != np.asarray(other)).any(2))]


def light(image, points):
    """仕上げと同じ順で光を置く: 確かめられた目だけに置く"""
    got = pt.catchlights(image, points, person=True)
    return pt.add_catchlights(image, [b for b, f in zip(got["boxes"], got["found"]) if f], sure=True, person=True)[0], got


class PlaceTest(unittest.TestCase):
    def test_no_dot_is_put_outside_an_open_eye(self):
        for name in FACES:
            if FACES[name][2] is None:   # 目の場所の印を付けていない絵（光の読みを見る試験で使う）
                continue
            with self.subTest(name):
                image, points, eyes = face(name)
                out, got = light(image, points)
                far = [p for p in changed(image, out) if min((np.hypot(p[0] - x, p[1] - y) for x, y in eyes), default=999) > reach(points)]
                self.assertEqual(far, [])
                for box, found in zip(got["boxes"], got["found"]):
                    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                    if found:
                        self.assertLess(min((np.hypot(x - a, y - b) for a, b in eyes), default=999), reach(points), "目でない所を瞳とした")

    def test_eyes_in_flat_and_small_pictures_get_the_dot_inside_the_iris(self):
        """平らな塗り・小さな顔・色の付いた肌の絵。前の版は、点をまつ毛の線に置くか、見つけていた瞳を見失った"""
        for name, near, least in (("pockets-229", 7, 2), ("facebox-pockets-s0", 7, 2), ("pockets-239", 9, 2), ("witch-chibi-color", 16, 2), ("skin-green-female", 3, 2),
                                  ("skin-blue-female", 3, 1), ("swordswoman-v2-mix-front-s0", 6, 2), ("umbrella-5-s45", 5, 2)):
            with self.subTest(name):
                image, points, eyes = face(name)
                out, got = light(image, points)
                self.assertGreaterEqual(sum(got["found"]), least)
                dots = changed(image, out)
                hit = [min(np.hypot(x - a, y - b) for x, y in dots) < near for a, b in eyes]
                self.assertGreaterEqual(sum(hit), least, "瞳に光が入っていない")
                self.assertEqual([p for p in dots if min(np.hypot(p[0] - a, p[1] - b) for a, b in eyes) > near + 2], [], "瞳の外に描いた")
                after = pt.catchlights(out, points, person=True)
                self.assertEqual(after["found"], got["found"], "光を置いたら、目を見失った")
                self.assertGreaterEqual(min(m for m, f in zip(after["eye_max"], after["found"]) if f), pt.CATCHLIGHT)

    def test_an_eye_with_a_light_gets_no_second_one(self):
        image, points, _eyes = face("sheep-girl-expr-neutral")
        out, got = light(image, points)
        self.assertEqual(got["found"], [True, True])
        self.assertGreaterEqual(min(got["eye_max"]), pt.CATCHLIGHT)
        self.assertEqual(changed(image, out), [])

    def test_open_eyes_that_can_not_be_placed_are_not_passed_as_no_eyes(self):
        """左右で色の違う、開いた両目が見えている絵と、帽子の陰で目を細めた絵を、「瞳が無い」で黙って通した"""
        for name in ("joseki-explorer-7", "r5-suit-man-s403"):
            with self.subTest(name):
                image, points, _eyes = face(name)
                self.assertFalse(pt.catchlights(image, points, person=True)["absent"])
                color = pf.eye_colors(image, points, person=True)
                self.assertFalse(color.get("absent"), color)
                self.assertTrue(color["readable"] or color.get("reason"), color)

    def test_a_small_closed_eye_is_not_replaced_by_the_bangs(self):
        """小さくした絵では顔らしさが下がり、円の組だけで決めた。閉じた目の上の前髪の先に点を置いた"""
        image, points, eyes = face("r5-swim-red-s303-wink")
        image = image.resize((round(image.width * 0.7), round(image.height * 0.7)), Image.LANCZOS)
        points = {k: (v[0] * 0.7, v[1] * 0.7) for k, v in points.items()}
        out, _got = light(image, points)
        self.assertEqual([p for p in changed(image, out) if np.hypot(p[0] - eyes[0][0] * 0.7, p[1] - eyes[0][1] * 0.7) > reach(points)], [])

    def test_eyes_that_were_found_before_are_still_found(self):
        for name in ("r73-walking-real-s73100", "r89-side-real-s89000"):
            with self.subTest(name):
                image, points, _eyes = face(name)
                self.assertEqual([f for _b, f in pt.eyes_on(image, points, person=True)], [True, True])

    def test_the_white_of_the_eye_is_not_read_as_a_light(self):
        for name in ("r58-front-s58100", "r59-side-real-s59000", "r64-front-real-s64000", "r70-front-real-s70000",
                     "r55-walking-s55000", "r40-front-s40000", "r88-front-s88000"):
            with self.subTest(name):
                image, points, _eyes = face(name)
                out, before = light(image, points)
                self.assertEqual(before["found"], [True, True])
                self.assertLess(max(before["eye_max"]), pt.CATCHLIGHT)
                after = pt.catchlights(out, points, person=True)
                self.assertGreaterEqual(min(after["eye_max"]), pt.CATCHLIGHT, "置いた光を検品が見つけない")

    def test_closed_eyes_are_nothing_to_measure_and_not_a_failure_to_read(self):
        image = Image.open(ROOT / "library/eyes/eyes-closed.jpg").convert("RGB")
        eyes = pt.eyes_on(image, {"left_eye": (309.8, 206.6), "right_eye": (199.6, 212.4)}, person=True)
        self.assertEqual([f for _b, f in eyes], [False, False])
        self.assertTrue(eyes.absent)

    def test_short_thick_brows_over_closed_eyes_are_not_eyes(self):
        """目を閉じた顔の、短く太い眉の組。両目と同じ並びなので、暗い塊も円もここを指し、合わせて切り出した読みも乗る"""
        image = Image.open(ROOT / "tests/fixtures/eye-place-closed-thick-brows.png").convert("RGB")
        out, got = light(image, {"left_eye": (133.2, 116.77, 0.85), "right_eye": (98.41, 114.15, 0.88), "left_ear": (148.55, 125.48, 0.91), "right_ear": (82.14, 125.06, 0.9)})
        self.assertEqual(got["found"], [False, False])
        self.assertEqual(changed(image, out), [])

    def test_a_split_answer_is_left_as_unread(self):
        """探し方が割れた目は、合格にも「目が無い」にもしない"""
        image, points, _eyes = face("r58-front-s58100")
        w = image.width
        with mock.patch.dict(eye_judge._SEEN, clear=True), \
                mock.patch.object(eye_witness, "read", return_value=eye_witness.Face(tuple(
                    eye_witness.Eye((x, 300.0), 20.0, 0.05, 0.4, 5.0, ()) for x in (w / 2 - 40, w / 2 + 40)), 15.0)):
            eyes = pt.eyes_on(image, points, person=True)
            color = pf.eye_colors(image, points, person=True)
        self.assertEqual([f for _b, f in eyes], [False, False])
        self.assertFalse(eyes.absent)
        self.assertTrue(eyes.reason)
        self.assertFalse(color["readable"] or color.get("absent"), color)


class MissingPartTest(unittest.TestCase):
    def test_nothing_is_painted_without_the_part(self):
        """確かめる部品が無いときに、1 つの探し方だけで描く形へ戻さない。見ていないことを伝える"""
        with mock.patch.dict(eye_judge._SEEN, clear=True), mock.patch.object(eye_witness, "read", side_effect=eye_witness.Missing(eye_witness.MISSING)):
            for name in FACES:
                with self.subTest(name):
                    image, points, _eyes = face(name)
                    out, got = light(image, points)
                    self.assertEqual(changed(image, out), [])
                    self.assertFalse(any(got["found"]) or got["absent"])
                    self.assertEqual(got["reason"], eye_witness.MISSING)
                    color = pf.eye_colors(image, points, person=True)
                    self.assertFalse(color["readable"] or color.get("absent"), color)

    def test_the_shipped_model_is_the_known_file(self):
        import hashlib
        self.assertEqual(hashlib.sha256(eye_witness.MODEL.read_bytes()).hexdigest(), eye_witness.SHA256)
        self.assertTrue(eye_witness.available(), "模型を動かす部品（ai-edge-litert）が入っていないので、目の試験が本物を通っていません")


class AnimalTest(unittest.TestCase):
    def test_the_color_mend_of_an_animal_is_not_weakened(self):
        """人物でない絵の色の直しを、人物の直しと一緒に変えない（変えた版では、この絵の直した後の差が 15.7 から 47.4 へ増えた）"""
        image, points = Image.open(ROOT / "library/eyes/eyes-wolf.jpg").convert("RGB"), {"left_eye": (340.0, 250.0), "right_eye": (170.0, 250.0)}
        boxes = pt.catchlights(image, points, person=False)["boxes"]
        out, hit = pt.match_eye_color(image, boxes, "")
        self.assertGreater(hit, 0)
        self.assertLess(pf.eye_colors(out, points, person=False)["diff"], 16)


class CostTest(unittest.TestCase):
    def test_the_same_picture_is_not_searched_twice(self):
        """光の検品と色の検品は同じ絵の目を探す。前は直しの時間が 20 倍になった"""
        image, points, _eyes = face("r58-front-s58100")
        with mock.patch.dict(eye_judge._SEEN, clear=True), mock.patch.dict(eye_witness._SEEN, clear=True), \
                mock.patch.object(eye_witness, "_once", wraps=eye_witness._once) as once:
            pt.catchlights(image, points, person=True)
            first = once.call_count
            pf.eye_colors(image, points, person=True)
        self.assertLessEqual(first, 15)
        self.assertEqual(once.call_count, first)


if __name__ == "__main__":
    unittest.main()
