"""下塗りの手の形を、指 1 本の大きさで見分け、崩れた縁を 1 回目の塗りの中で直す（B-780、B-784）。

本物の模型が描いた手（library/handqc）を、手本のまま・色だけ変えた物・6 通りに壊した物で見比べる。前は囲み全体の明暗の幅で
割っていたので、紺の袖や赤いマフラーの写る囲みでは、指が 1 本消えても「同じ形」と読んだ。
"""
import math
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import scene_strokes  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import CLEAN_HAND, Clean, Rec  # noqa: E402

LIBRARY = Path(__file__).resolve().parents[1] / "library" / "handqc"
# 絵、手の囲み、指の先と付け根・隣の指の先と付け根（囲みの幅を 320 としたときの点）、指の太さの半分
HANDS = {
    "赤い布の前の手": ("s3.png", (171, 171, 307, 307), ((190, 62), (188, 145), (93, 100), (130, 160))),
    "紺の袖の手": ("s4.png", (389, 359, 473, 443), ((180, 62), (160, 150), (212, 78), (185, 155))),
    "赤い布と紺の袖の手": ("s5.png", (134, 158, 271, 295), ((160, 85), (170, 150), (115, 95), (145, 160))),
    "肌と似た壁の前の手": ("x13.jpg", (505, 151, 654, 299), ((147, 75), (135, 165), (215, 90), (185, 165))),
}


def hand(name):
    file, box, points = HANDS[name]
    scale = (box[2] - box[0]) / 320
    return Image.open(LIBRARY / file).convert("RGB"), box, [(box[0] + x * scale, box[1] + y * scale) for x, y in points], 9 * scale


def between(p, q, t):
    return p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t


def bar(size, p, q, r):
    """点 p から q までの、半径 r の棒"""
    m = Image.new("L", size)
    d = ImageDraw.Draw(m)
    d.line([p, q], fill=255, width=max(1, round(2 * r)))
    for x, y in (p, q):
        d.ellipse((x - r, y - r, x + r, y + r), fill=255)
    return np.asarray(m) > 127


def erased(a, mask):
    """mask の中を、周りの色でなだらかに埋める"""
    near = ndimage.distance_transform_edt(mask, return_distances=False, return_indices=True)
    a = a.copy()
    a[mask] = a[near[0], near[1]][mask]
    for _ in range(60):
        a[mask] = ndimage.uniform_filter(a, (3, 3, 0))[mask]
    return a


def laid(a, b, mask):
    w = ndimage.gaussian_filter(mask.astype(np.float32), 0.7)[..., None]
    return a * (1 - w) + b * w


def turned(a, mask, at, degrees, onto):
    """mask の中を at を中心に回して、onto の上に置く"""
    piece = Image.fromarray(a.astype(np.uint8)).rotate(degrees, Image.Resampling.BICUBIC, center=at)
    where = Image.fromarray((mask * 255).astype(np.uint8)).rotate(degrees, Image.Resampling.BILINEAR, center=at)
    return laid(onto, np.asarray(piece, np.float32), np.asarray(where) > 127)


def broken(image, points, r):
    """手を 6 通りに壊す"""
    tip, root, tip2, root2 = points
    a, size = np.asarray(image, np.float32), image.size
    skin = np.median(a[bar(size, between(tip, root, .5), root, r * .5)], axis=0)
    short = erased(a, bar(size, tip, between(tip, root, .45), r * 1.5))
    angle = math.degrees(math.atan2(tip[1] - root[1], tip[0] - root[0]) - math.atan2(tip2[1] - root2[1], tip2[0] - root2[0]))

    def filled(k):
        m = Image.new("L", size)
        ImageDraw.Draw(m).polygon([between(root, tip, k), root, root2, between(root2, tip2, k)], fill=255)
        return laid(a, skin, np.asarray(m) > 127)
    middle = between(tip, root, .5)
    made = {"指を 1 本消す": erased(a, bar(size, tip, root, r * 1.5)), "指を短くする": short,
            "指を足す": turned(a, bar(size, tip, between(tip, root, .85), r * 1.1), root, ((angle + 180) % 360 - 180) / 2, a),
            "2 本をくっつける": filled(.9), "指の間が根元から埋まる": filled(.4),
            "指を 40 度曲げる": turned(a, bar(size, tip, middle, r * 1.1), middle, 40, short)}
    return {k: Image.fromarray(np.clip(v, 0, 255).astype(np.uint8)) for k, v in made.items()}


class HandShapeTest(unittest.TestCase):
    def test_one_changed_finger_is_another_shape(self):
        for name in HANDS:
            image, box, points, r = hand(name)
            for how, other in broken(image, points, r).items():
                with self.subTest(name, how=how):
                    self.assertFalse(pt.same_shape(image, other, box), "指の崩れを見逃した")

    def test_a_hand_with_only_its_colors_changed_is_the_same_shape(self):
        for name in HANDS:
            image, box, _points, _r = hand(name)
            a = np.asarray(image, np.float32)
            shade = 1 - .22 * np.clip((np.mgrid[:a.shape[0], :a.shape[1]][1] - box[0]) / (box[2] - box[0]), 0, 1)
            for how, other in {"そのまま": a, "色合い": a * (.95, 1, 1.05) + 4, "陰": a * shade[..., None]}.items():
                with self.subTest(name, how=how):
                    self.assertTrue(pt.same_shape(image, Image.fromarray(np.clip(other, 0, 255).astype(np.uint8)), box))


class FirstPaintTest(unittest.TestCase):
    """平らに塗る前と後で、手の縁が残っているか"""

    def test_fingers_lost_by_the_flat_paint_are_painted_back_without_the_model(self):
        from atelier.ai import part_shape
        for name, room in (("肌と似た壁の前の手", 35), ("赤い布と紺の袖の手", 35)):
            image, box, _points, _r = hand(name)
            image = image.crop((box[0] - room, box[1] - room, box[2] + room, box[3] + room))
            box = (room, room, room + box[2] - box[0], room + box[3] - box[1])
            flat = scene_strokes.flat_color(image, image.size, stop=lambda: None)[0].convert("RGB")
            got, pixels, left = part_shape.hold(flat, image, [box])
            with self.subTest(name):
                self.assertFalse(pt.same_shape(image, flat, box), "平らな塗りで手が崩れず、確かめになっていない")
                self.assertTrue(pt.same_shape(image, got, box))
                self.assertEqual([], left)
                a, b, source = (np.asarray(v).astype(int) for v in (flat, got, image))
                changed = (a != b).any(axis=2)
                self.assertEqual(pixels, int(changed.sum()))
                inside = np.zeros(changed.shape, bool)
                inside[box[1]:box[3] + 1, box[0]:box[2] + 1] = True
                self.assertFalse(changed[~inside].any(), "手の囲みの外を塗り替えた")
                self.assertLess(len(np.unique(b[changed], axis=0)), .6 * len(np.unique(source[changed], axis=0)), "面で塗らず、手本の画素を写している")

    def test_pro_paints_the_hand_right_the_first_time(self):
        """下塗りが指を 1 本塗り落としても、検品と模型の描き直しへ回さず、同じ塗りの中で直す"""
        size, box = (200, 300), [120, 40, 196, 130]
        skin, wall, xs = (250, 232, 215), (215, 195, 178), (142, 152, 162, 172)

        def picture():
            im = Image.new("RGB", size, wall)
            d = ImageDraw.Draw(im)
            d.ellipse((50, 30, 110, 100), fill=skin, outline=(60, 40, 40), width=2)
            d.rectangle((50, 100, 115, 290), fill=(40, 50, 75))
            d.rectangle((138, 85, 178, 112), fill=skin)
            d.rectangle((136, 112, 180, 140), fill=(40, 50, 75))
            for x in xs:
                d.rectangle((x - 3, 50, x + 3, 86), fill=skin)
            return im

        def fingers(im):
            a = np.asarray(im.convert("RGB").resize(size), np.float32)
            return sum(np.abs(a[60:80, x - 1:x + 2] - skin).mean() < np.abs(a[60:80, x - 1:x + 2] - wall).mean() for x in xs)

        class Painter(Rec):
            def paint(self, *args, **kw):
                super().paint(*args, **kw)
                return picture()

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                bad = [] if pt.line_like(image) or fingers(image) == 4 else ["指が足りない"]
                return {**CLEAN_HAND, "readable": True, "bad": [f"手 1: {b}" for b in bad], "hands": [{"box": box, "seen": True, "bad": bad}]}

        real, painted, said, painter = scene_strokes.flat_color, [], [], Painter()

        def flat(reference, at, **kw):
            color, regions = real(reference, at, **kw)
            color = color.convert("RGB").copy()
            ImageDraw.Draw(color).rectangle((138, 46, 146, 85), fill=wall)   # 薄い色の指が、壁の色の面に入った
            painted.append(fingers(color))
            return color, regions

        def say(message):
            said.append(message)
            if message.startswith("「下塗り」の検品") or "下塗りを採らず" in message:
                painter.stop = True   # 見たいのは 1 回目の下塗りの検品まで

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), patch.object(scene_strokes, "flat_color", flat):
            pro_stop.draw(painter, "1girl, waving, red scarf", 7, size, Path(d) / "s", checks=Checks, prefer_quality=True, say=say)
        told = [s for s in said if s.startswith(("下塗り", "「下塗り")) and "工程" not in s]
        self.assertEqual([3], painted, told)
        self.assertTrue([s for s in told if "縁を、元の絵の形に合わせて塗り直しました" in s], told)
        self.assertIn("「下塗り」の検品: 崩れは見つかりませんでした", told)
        self.assertFalse([s for s in said if "下塗りを採らず" in s], told)


if __name__ == "__main__":
    unittest.main()
