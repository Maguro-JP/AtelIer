"""アタリは図形を当てはめない（利用者の決まり 2026-12-09: 「ラフ画を図形で描こうとするの不快。勿論アタリも不快」）。
ただし頭は、利用者の設計「頭の円と十字」に従って円（楕円）で描く（2026-12-12）。

関節・手・足・主役・床について、式や比から作る図形（楕円・台形・矩形）ではなく、
読み取った領域そのものの輪郭や、点の上に引く印・軸の線で描くことを確かめる。
頭の枠・手足の枠は、領域そのものよりわざと大きく作ってある（当てはめなら枠の大きさの図形になり、
領域の輪郭なら領域の大きさになるので、見分けられる）。
"""
import math
import unittest

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import atari_strokes
from atelier.ai import stroke_shapes as sh

W, Hh = 200, 260

# 領域そのものの形（わざと角のある多角形。当てはめの楕円・台形とは重ならない）
HEAD_POLY = [(88, 18), (112, 18), (116, 40), (108, 58), (104, 66), (92, 66), (86, 44)]
HAND_R = [(50, 112), (64, 108), (70, 120), (62, 130), (50, 126)]
HAND_L = [(136, 110), (150, 112), (152, 124), (142, 130), (134, 122)]
FOOT_R = [(84, 226), (100, 224), (108, 234), (102, 240), (84, 238)]
FOOT_L = [(116, 226), (128, 224), (134, 236), (116, 238)]
HAND_BOX = {"右": (44.0, 102.0, 76.0, 136.0), "左": (128.0, 102.0, 158.0, 136.0)}
FOOT_BOX = {"右": (78.0, 218.0, 124.0, 244.0), "左": (102.0, 218.0, 140.0, 244.0)}


def _mask():
    m = Image.new("1", (W, Hh), 0)
    d = ImageDraw.Draw(m)
    d.polygon(HEAD_POLY, fill=1)
    d.polygon([(84, 68), (116, 68), (122, 140), (78, 140)], fill=1)          # 胴
    d.polygon([(84, 140), (98, 140), (98, 226), (84, 226)], fill=1)          # 右脚
    d.polygon([(108, 140), (122, 140), (122, 226), (108, 226)], fill=1)      # 左脚
    d.line([(86, 76), (64, 100), (56, 118)], fill=1, width=7)                # 右腕（手首まで）
    d.line([(114, 76), (138, 102), (144, 118)], fill=1, width=7)             # 左腕
    d.polygon(HAND_R, fill=1)
    d.polygon(HAND_L, fill=1)
    d.polygon(FOOT_R, fill=1)
    d.polygon(FOOT_L, fill=1)
    return np.asarray(m, bool)


def figure_frame():
    return {"kind": "figure", "size": (W, Hh), "head_box": (78.0, 10.0, 124.0, 74.0), "head_h": 56.0, "head_w": 40.0,
            "eye_y": 40.0, "nose_x": 100.0, "neck": (100.0, 70.0),
            "shoulders": {"右": (86.0, 76.0), "左": (114.0, 76.0)}, "hips": {"右": (88.0, 138.0), "左": (112.0, 138.0)},
            "crotch": (100.0, 146.0),
            "elbows": {"右": (64.0, 100.0), "左": (138.0, 102.0)}, "wrists": {"右": (56.0, 118.0), "左": (144.0, 118.0)},
            "knees": {"右": (91.0, 182.0), "左": (115.0, 182.0)}, "ankles": {"右": (91.0, 224.0), "左": (115.0, 224.0)},
            "hands": dict(HAND_BOX), "feet": dict(FOOT_BOX),
            "subject_box": (44.0, 10.0, 158.0, 244.0), "mask": _mask(), "feet_y": 240.0, "bottom": 240.0,
            "elements": {}, "unread": []}


def bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def poly_bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def on_boundary_share(pts, mask, tol=3):
    """点の列のうち、形の縁（tol 画素の内に形の内と外の両方がある所）に乗っている点の割合"""
    ok = 0
    for p in pts:
        xi, yi = int(round(p[0])), int(round(p[1]))
        win = mask[max(0, yi - tol):yi + tol + 1, max(0, xi - tol):xi + tol + 1]
        if win.size and win.any() and not win.all():
            ok += 1
    return ok / max(1, len(pts))


def region_share(pts, mask, box):
    """枠で切り取った領域の縁に乗っている点の割合（点は絵全体の座標、mask も絵全体）"""
    x0, y0 = int(round(box[0])), int(round(box[1]))
    crop = mask[y0:int(round(box[3])), x0:int(round(box[2]))]
    return on_boundary_share([(p[0] - x0, p[1] - y0) for p in pts], crop)


class NoShapeFittingTest(unittest.TestCase):
    def setUp(self):
        self.base = Image.new("RGB", (W, Hh), (255, 255, 255))
        self.strokes, self.info = atari_strokes.strokes(self.base, figure_frame())
        self.by_what = {}
        for s in self.strokes:
            self.by_what.setdefault(s["what"], []).append(s)

    def test_ellipse_is_only_the_head_circle(self):
        """楕円は頭の円の 1 つだけ（関節・手・足・主役の当てはめには使わない）"""
        calls = []
        real = sh.ellipse
        sh.ellipse = lambda *a, **k: (calls.append(1), real(*a, **k))[1]
        try:
            atari_strokes.strokes(self.base, figure_frame())
            atari_strokes.strokes(self.base, {"kind": "mass", "size": (W, Hh), "subject": _mask(),
                                              "subject_box": (44.0, 10.0, 158.0, 244.0), "elements": {}, "unread": [],
                                              "feet_y": 240.0})
        finally:
            sh.ellipse = real
        self.assertEqual(calls, [1])   # 骨組みのある回の頭の円。塊の目印の回は使わない

    def test_head_is_a_circle_in_the_measured_head_box(self):
        """頭は、測った頭の枠（てっぺんから顎、髪の端から端）に収まる閉じた円（楕円）。顎の所で平らに切れない"""
        self.assertIn("頭の形", self.by_what)
        pts = self.by_what["頭の形"][0]["points"]
        self.assertLess(math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]), 3.0)   # 閉じた輪
        x0, top, x1, chin = figure_frame()["head_box"]
        for g, w_ in zip(bbox(pts), (x0, top, x1, chin)):
            self.assertAlmostEqual(g, w_, delta=1.5)
        cx, cy, rx, ry = (x0 + x1) / 2, (top + chin) / 2, (x1 - x0) / 2, (chin - top) / 2
        for x, y, *_p in pts:   # どの点も楕円の上（平らな辺が無い）
            self.assertAlmostEqual(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2, 1.0, delta=0.08)

    def test_joints_are_cross_marks_on_the_points(self):
        """関節は丸ではなく、点の上に引いた十字の印（横と縦の短い線）"""
        frame = figure_frame()
        joints = [("肩", frame["shoulders"]), ("肘", frame["elbows"]), ("手首", frame["wrists"]),
                  ("腰", frame["hips"]), ("膝", frame["knees"]), ("足首", frame["ankles"])]
        self.assertFalse([w for w in self.by_what if w.endswith("の丸")], list(self.by_what))
        for name, store in joints:
            for s in ("右", "左"):
                marks = self.by_what.get(f"{s}{name}の印", [])
                self.assertEqual(len(marks), 2, f"{s}{name}")
                c = store[s]
                for st in marks:
                    xs = [p[0] for p in st["points"]]
                    ys = [p[1] for p in st["points"]]
                    self.assertAlmostEqual((max(xs) + min(xs)) / 2, c[0], delta=1.0)
                    self.assertAlmostEqual((max(ys) + min(ys)) / 2, c[1], delta=1.0)

    def test_hands_and_feet_are_region_contours(self):
        """手は楕円、足は比から作る台形ではなく、それぞれ枠の中の領域そのものの輪郭。
        当てはめなら輪の幅は枠の幅に一致する（台形は下辺が枠いっぱい、楕円は枠そのもの）"""
        mask = _mask()
        for what, box in (("右手", HAND_BOX["右"]), ("左手", HAND_BOX["左"]),
                          ("右足", FOOT_BOX["右"]), ("左足", FOOT_BOX["左"])):
            self.assertIn(what, self.by_what)
            pts = self.by_what[what][0]["points"]
            got = bbox(pts)
            self.assertGreaterEqual(got[0], box[0] + 4, (what, got, box))   # 左右は枠より内側（領域の幅）
            self.assertLessEqual(got[2], box[2] - 4, (what, got, box))
            self.assertGreaterEqual(region_share(pts, mask, box), 0.85, what)

    def test_axis_lines_are_drawn(self):
        """軸の線（アタリの本体）は今までどおり引かれている"""
        for need in ("頭身の区切り", "十字・縦", "十字・横", "中心線", "肩の線", "腰の線",
                     "右腕の軸", "左腕の軸", "右脚の軸", "左脚の軸", "地面", "目の高さ"):
            self.assertIn(need, self.by_what, need)

    def test_floor_box_is_not_drawn(self):
        """床の四角（消失点を仮に置いて作る四角）と箱の縦・上は描かない。地面の線は引く"""
        self.assertNotIn("床の四角", self.by_what)
        self.assertNotIn("箱の縦", self.by_what)
        self.assertNotIn("箱の上", self.by_what)
        self.assertNotIn("floor", self.info["perspective"])
        self.assertNotIn("floor", self.info["perspective"]["drawn"])
        self.assertIn("床の四角", self.info["unread"])
        self.assertIn("地面", self.by_what)


class MassSubjectTest(unittest.TestCase):
    def test_subject_is_its_own_contour_not_a_box(self):
        """主役は矩形の箱ではなく、塊そのものの輪郭。L 字の塊で確かめる（箱なら縁の上にしか点が無く、
        塊の輪郭なら内側の角を通る）"""
        m = np.zeros((180, 160), bool)
        m[20:160, 20:60] = True     # 縦の棒
        m[120:160, 20:120] = True   # 下の横棒（内側の角は (60, 120)）
        base = Image.new("RGB", (160, 180), (255, 255, 255))
        frame = {"kind": "mass", "size": (160, 180), "subject": m, "subject_box": (20.0, 20.0, 120.0, 160.0),
                 "elements": {}, "unread": [], "feet_y": 158.0}
        strokes, info = atari_strokes.strokes(base, frame)
        whats = {s["what"] for s in strokes}
        self.assertNotIn("主役の箱", whats)
        self.assertIn("主役の形", whats)
        pts = [s for s in strokes if s["what"] == "主役の形"][0]["points"]
        near = min(math.hypot(x - 60, y - 120) for x, y, _p in pts)
        self.assertLessEqual(near, 10.0)   # 内側の角を通る（矩形の箱なら一番近くても 40 画素先の縁になる）
        self.assertGreaterEqual(on_boundary_share(pts, m), 0.85)


class PartsFigureTest(unittest.TestCase):
    def test_parts_head_and_feet_are_region_contours(self):
        """部位分けの経路でも、足は台形にせず塊そのものの輪郭にする。頭は頭の塊の枠に収まる円"""
        lab_img = Image.new("L", (W, Hh), 0)
        d = ImageDraw.Draw(lab_img)
        d.rectangle([86, 18, 116, 66], fill=2)      # 頭（髪）
        d.rectangle([86, 18, 94, 29], fill=0)       # 頭の塊の欠け（楕円なら欠けを無視して滑らかになる）
        d.rectangle([92, 30, 109, 59], fill=11)     # 顔
        d.rectangle([78, 68, 122, 139], fill=4)     # 胴（上着）
        d.rectangle([84, 140, 98, 225], fill=12)    # 右脚
        d.rectangle([108, 140, 122, 225], fill=13)  # 左脚
        d.polygon(FOOT_R, fill=9)
        d.polygon(FOOT_L, fill=10)
        lab = np.asarray(lab_img).astype(np.int32)
        base = Image.new("RGB", (W, Hh), (255, 255, 255))
        frame = {"kind": "mass", "size": (W, Hh), "subject": None, "subject_box": (44.0, 10.0, 158.0, 244.0),
                 "elements": {}, "unread": ["体の点（肩・腰・目）"], "feet_y": 240.0}
        strokes, info = atari_strokes.strokes(base, frame, labels=lab)
        by_what = {}
        for s in strokes:
            by_what.setdefault(s["what"], []).append(s)
        self.assertIn("頭の形", by_what)
        self.assertNotIn("主役の箱", by_what)
        self.assertNotIn("主役の形", by_what)
        head_mask = (lab == 2) | (lab == 11)
        pts = by_what["頭の形"][0]["points"]
        ys, xs = np.nonzero(head_mask)   # 頭の円は頭の塊の枠に収まる
        for g, w_ in zip(bbox(pts), (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)):
            self.assertAlmostEqual(g, float(w_), delta=1.5)
        for what, poly in (("右足", FOOT_R), ("左足", FOOT_L)):
            self.assertIn(what, by_what)
            got, want = bbox(by_what[what][0]["points"]), poly_bbox(poly)
            for g, w_ in zip(got, want):
                self.assertAlmostEqual(g, w_, delta=3.5, msg=(what, got, want))


if __name__ == "__main__":
    unittest.main()
