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
            with self.subTest(name):
                image, points, eyes = face(name)
                out, got = light(image, points)
                far = [p for p in changed(image, out) if min((np.hypot(p[0] - x, p[1] - y) for x, y in eyes), default=999) > reach(points)]
                self.assertEqual(far, [])
                for box, found in zip(got["boxes"], got["found"]):
                    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                    if found:
                        self.assertLess(min((np.hypot(x - a, y - b) for a, b in eyes), default=999), reach(points), "目でない所を瞳とした")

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
        for name in ("r58-front-s58100", "r59-side-real-s59000", "r64-front-real-s64000", "r70-front-real-s70000"):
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
