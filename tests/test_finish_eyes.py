"""目の囲みを絵の中の目に合わせ、目の光の検品と、光を置く直しが同じ瞳を見る。

アニメの絵では体の点（VitPose）の目が眉の高さにずれる（768×1152 の本物の絵で約 30 画素上）。囲みが前髪と眉に掛かり、
検品は目でない所を読んで「目の光が無い」と言い、直しは瞳らしい塊が無いので何も置かず、崩れが残って未完成で終わった。
合成の顔で本物の形を再現する: 肌の上に前髪（上から下がる尖った束）、細い眉、左目は離れた瞳、右目はまつ毛ごと前髪に埋まった瞳。
体の点が眉の高さにずれるのはアニメの人物の顔の決まりなので、人物の絵（person=True）として読む"""
import unittest

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import phase_tools as pt

SKIN, HAIR, IRIS = (228, 180, 170), (60, 40, 50), (70, 40, 40)
LEFT, RIGHT = (110, 150), (170, 142)   # 瞳の真ん中
EYE_UP = 30                            # 体の点の目が、本物の目より上にずれる画素の数


def face(light_in=()):
    """肌の顔に、前髪・眉・目を描いた絵。light_in の目（"left" "right"）には、瞳の中に白い光を初めから置く"""
    im = Image.new("RGB", (280, 300), SKIN)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 280, 92), fill=HAIR)                                   # 前髪の塊
    d.polygon([(60, 90), (132, 90), (120, 128)], fill=HAIR)                   # 左目の上へ下がる尖った束（目には届かない）
    d.polygon([(140, 90), (215, 90), (182, 134), (160, 132)], fill=HAIR)      # 右目のまつ毛まで届く太い束
    d.rectangle((0, 0, 40, 300), fill=HAIR)                                   # 横の髪
    d.rectangle((240, 0, 280, 300), fill=HAIR)
    d.line((92, 120, 126, 116), fill=HAIR, width=3)                           # 眉（横に細長い）
    for (cx, cy), name in ((LEFT, "left"), (RIGHT, "right")):
        d.arc((cx - 17, cy - 15, cx + 17, cy + 15), 190, 350, fill=(30, 20, 25), width=4)   # 上のまつ毛
        d.ellipse((cx - 8, cy - 10, cx + 8, cy + 10), fill=IRIS)                             # 瞳
        d.chord((cx - 7, cy + 1, cx + 7, cy + 9), 0, 180, fill=(250, 190, 60))               # 瞳の下側の明るい色（白い光ではない）
        if name in light_in:
            d.ellipse((cx - 5, cy - 7, cx - 1, cy - 3), fill=(255, 255, 255))
    d.ellipse((96, 176, 126, 190), fill=(240, 150, 135))                      # 頬の赤み
    d.line((132, 215, 150, 217), fill=(150, 80, 80), width=2)                 # 口
    return im


def points(dx=0, dy=-EYE_UP):
    return {"left_eye": (LEFT[0] + dx, LEFT[1] + dy), "right_eye": (RIGHT[0] + dx, RIGHT[1] + dy)}


def in_iris(xs, ys, centre):
    """瞳（と上のまつ毛の内側）の中か。瞳の楕円を 1 画素だけ広げて見る"""
    cx, cy = centre
    return (((xs - cx) / 9.5) ** 2 + ((ys - cy) / 11.5) ** 2) <= 1.0


def changed(a, b):
    return np.nonzero(np.abs(np.asarray(a, np.int16) - np.asarray(b, np.int16)).max(axis=2) > 0)


class EyeBoxTest(unittest.TestCase):
    def test_keypoint_boxes_miss_the_eyes(self):
        """直す前の読み方: 体の点から作った囲みは、瞳の真ん中を含まない（前髪と眉に掛かる）"""
        for (x0, y0, x1, y1), (cx, cy) in zip(pt.eye_boxes(points()), (LEFT, RIGHT)):
            self.assertFalse(x0 <= cx < x1 and y0 <= cy < y1)

    def test_boxes_move_onto_the_eyes(self):
        eyes = pt.eyes_on(face(), points(), person=True)
        for (box, found), (cx, cy) in zip(eyes, (LEFT, RIGHT)):
            self.assertTrue(found)
            x0, y0, x1, y1 = box
            self.assertLess(abs((x0 + x1) / 2 - cx), 7, box)   # 囲みの真ん中が瞳の真ん中のそば
            self.assertLess(abs((y0 + y1) / 2 - cy), 7, box)

    def test_shifted_keypoints_39_ways(self):
        """体の点を上下 13 通り・左右 3 通りにずらしても、囲みは目に乗り、光は瞳の中にだけ置かれる"""
        im = face()
        on = put = out = 0
        for dy in range(-40, 12, 4):
            for dx in (-8, 0, 8):
                for k, (box, found) in enumerate(pt.eyes_on(im, points(dx, dy), person=True)):
                    cx, cy = (LEFT, RIGHT)[k]
                    on += bool(found and box[0] <= cx < box[2] and box[1] <= cy < box[3])
                    done, hit = pt.add_catchlights(im, [box], sure=found, person=True)
                    if hit:
                        put += 1
                        ys, xs = changed(im, done)
                        out += not in_iris(xs, ys, (cx, cy)).all()
        self.assertEqual(out, 0, "髪・眉・肌に光の点を置いた")
        self.assertGreaterEqual(on, 74, on)    # 78 通りのうち（端のずれで見つからない組は、体の点の囲みのまま何も置かない）
        self.assertGreaterEqual(put, 74, put)

    def test_real_eye_position_is_kept(self):
        """体の点が目に乗っている顔（ずれていない）でも、囲みは目の上のまま"""
        for (box, found), (cx, cy) in zip(pt.eyes_on(face(), points(0, 0), person=True), (LEFT, RIGHT)):
            self.assertTrue(found)
            self.assertTrue(box[0] <= cx < box[2] and box[1] <= cy < box[3], box)

    def test_no_face_keeps_keypoint_boxes(self):
        """瞳が見つからない絵（一色）では、体の点の囲みのまま返し、見つかったことにしない"""
        im = Image.new("RGB", (280, 300), SKIN)
        self.assertEqual(pt.eyes_on(im, points(), person=True), [(b, False) for b in pt.eye_boxes(points())])
        self.assertEqual(pt.eye_boxes_on(im, points()), pt.eye_boxes(points()))


class CatchlightOnEyeTest(unittest.TestCase):
    def test_check_reads_the_pupil_not_the_skin(self):
        """囲みが目に乗ると、囲みの中には明るい肌（200 以上）が入る。肌や瞳の明るい色を目の光と数えない"""
        im = face()
        cl = pt.catchlights(im, points(), person=True)
        self.assertEqual(cl["found"], [True, True])
        for box in cl["boxes"]:
            self.assertGreaterEqual(int(np.asarray(im.convert("L"))[box[1]:box[3], box[0]:box[2]].max()), 190)
        self.assertTrue(all(v < pt.CATCHLIGHT for v in cl["eye_max"]), cl)

    def test_light_is_put_in_both_pupils_and_the_check_passes(self):
        im = face()
        cl = pt.catchlights(im, points(), person=True)
        out = im
        for box, found in zip(cl["boxes"], cl["found"]):
            out, hit = pt.add_catchlights(out, [box], sure=found, person=True)
            self.assertGreater(hit, 0, box)
        ys, xs = changed(im, out)
        self.assertTrue((in_iris(xs, ys, LEFT) | in_iris(xs, ys, RIGHT)).all(), "瞳の外を変えた")
        self.assertTrue(in_iris(xs, ys, LEFT).any() and in_iris(xs, ys, RIGHT).any())   # 前髪とつながった右目にも置けた
        for (cx, cy) in (LEFT, RIGHT):
            mine = in_iris(xs, ys, (cx, cy))
            self.assertLess(ys[mine].mean(), cy, "光が瞳の下側にある")
            self.assertLess(mine.sum(), 60, "点ではなく瞳を塗り替えた")
        after = pt.catchlights(out, points(), person=True)
        self.assertTrue(all(v >= pt.CATCHLIGHT for v in after["eye_max"]), after)   # 置いた光を、同じ検品が見つける

    def test_eye_that_has_light_is_left_alone(self):
        im = face(light_in=("left", "right"))
        cl = pt.catchlights(im, points(), person=True)
        self.assertTrue(all(v >= pt.CATCHLIGHT for v in cl["eye_max"]), cl)
        out, hit = pt.add_catchlights(im, cl["boxes"], sure=True, person=True)
        self.assertEqual(hit, 0)
        self.assertEqual(out.tobytes(), im.tobytes())

    def test_guess_box_on_bangs_gets_no_dot(self):
        """瞳が見つからなかった当たりの囲み（前髪と眉の上）には、前と同じく何も置かない"""
        im = face()
        out, hit = pt.add_catchlights(im, pt.eye_boxes(points()))
        self.assertEqual(hit, 0)
        self.assertEqual(out.tobytes(), im.tobytes())


if __name__ == "__main__":
    unittest.main()


def scaled_points(scale, dy=-EYE_UP):
    """体の点の目の幅が、本物の目の幅の scale 倍にずれた点（両目の真ん中は同じ）"""
    mx, my = (LEFT[0] + RIGHT[0]) / 2, (LEFT[1] + RIGHT[1]) / 2
    return {"left_eye": (mx + (LEFT[0] - mx) * scale, my + (LEFT[1] - my) * scale + dy),
            "right_eye": (mx + (RIGHT[0] - mx) * scale, my + (RIGHT[1] - my) * scale + dy)}


class EyeWidthTest(unittest.TestCase):
    """体の点の目の幅が本物の目より狭い・広い絵。本物の絵で片目を見失い、見失った目の囲みの中の肌（明るさ 234）を
    目の光と読んで通し、もう片目は 6 回直しても光が置けずに残った（precise-real 0.1.76）"""

    def test_narrow_and_wide_points_find_both_eyes(self):
        im = face()
        for scale in (0.6, 0.75, 1.0, 1.3):
            for dy in (-EYE_UP, -15, 0):
                eyes = pt.eyes_on(im, scaled_points(scale, dy), person=True)
                for (box, found), (cx, cy) in zip(eyes, (LEFT, RIGHT)):
                    self.assertTrue(found, (scale, dy))
                    self.assertTrue(box[0] <= cx < box[2] and box[1] <= cy < box[3], (scale, dy, box))

    def test_light_is_put_in_both_eyes(self):
        im = face()
        pts = scaled_points(0.6)
        boxes = [b for b, _f in pt.eyes_on(im, pts, person=True)]
        done, hit = pt.add_catchlights(im, boxes, sure=True, person=True)
        self.assertGreater(hit, 0)
        self.assertTrue(all(v >= pt.CATCHLIGHT for v in pt.catchlights(done, pts, person=True)["eye_max"]))

    def test_unfound_eye_is_not_read_as_light(self):
        """瞳の無い肌だけの所では、目は見つからない。見つからない目を、肌の明るさで「光がある」にしない"""
        im = Image.new("RGB", (280, 300), (240, 225, 215))
        cl = pt.catchlights(im, points(), person=True)
        self.assertEqual(cl["found"], [False, False])


class EyeColorPointsTest(unittest.TestCase):
    def test_eye_color_reads_the_found_pupils(self):
        """目の色の検品も、体の点が眉の高さにずれた絵で、見つけた瞳の色を読む（前は肌に乗って読めなかった）"""
        from atelier.qc import picture_flaws as pf
        ec = pf.eye_colors(face(), points(), person=True)
        self.assertTrue(ec["readable"], ec)
        self.assertFalse(ec["bad"], ec)


class MeasuredIrisTest(unittest.TestCase):
    def test_light_goes_into_the_measured_iris_not_the_bangs(self):
        """体の点が前髪の上に外れた絵でも、測った瞳があれば、検品はその中の光だけを見て、直しはその中にだけ光を置く（B-901。
        前は前髪の黒い所を瞳と読み、光の点を前髪に置いた）"""
        from pathlib import Path
        from atelier.person import eye_fit
        im = Image.open(Path(__file__).parent / "fixtures" / "eyes-under-bangs.png").convert("RGB")
        irises = [e["iris"] for e in eye_fit.measure(im, {"left_eye": (134.5, 57.5), "right_eye": (66.5, 72)})]
        a = np.asarray(im).copy()
        ys, xs = np.mgrid[0:im.height, 0:im.width]
        inside = np.zeros(a.shape[:2], bool)
        for cx, cy, rx, ry in irises:
            inside |= ((xs - cx) / rx) ** 2 + ((ys - cy) / ry) ** 2 <= 1
        a[inside & (a.min(axis=2) > 140)] = IRIS   # 瞳の光を消した絵
        dark, off = Image.fromarray(a), {"left_eye": (140, 25), "right_eye": (95, 25)}
        seen = pt.catchlights(dark, off, person=True, irises=irises)
        self.assertTrue(all(v < pt.CATCHLIGHT for v in seen["eye_max"]), seen)
        out, changed = pt.add_catchlights(dark, seen["boxes"], sure=True, person=True, irises=irises)
        moved = (np.asarray(out) != a).any(axis=2)
        self.assertGreater(changed, 0)
        self.assertFalse((moved & ~inside).any(), "瞳の外へ光を置いた")
        self.assertTrue(all(v >= pt.CATCHLIGHT for v in pt.catchlights(out, off, person=True, irises=irises)["eye_max"]))
