"""小さく写った目が、線画で瞳とまぶたの形のまま引かれるか。

全身の絵の目は 30 画素ほどで、太い上まぶた・瞳の輪・瞳孔・下まぶたの間が数画素しか無い。元の大きさでなぞると瞳が切れ端になり、
まぶたの線が落ちた。形を先に決めて描いた目で、決めた輪郭が線画の道に残るかを測る。"""
import math
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

from atelier.ai import trace_lines

BIG = 6
SIZE = (832, 1216)
EYES = {"right_eye": (365.0, 222.0), "left_eye": (434.0, 212.0)}   # 体の点の名前は人物から見た左右


def ring(cx, cy, rx, ry, a=0, b=360):
    return [(cx + rx * math.cos(math.radians(t)), cy + ry * math.sin(math.radians(t))) for t in np.linspace(a, b, 60)]


def face():
    """顔、前髪に触れた太いまぶた、暗い瞳と明るい下半分、口、口の下を横切るマフラーの縁"""
    big = Image.new("RGB", (SIZE[0], 420), (250, 250, 250)).resize((SIZE[0] * BIG, 420 * BIG))
    pen = ImageDraw.Draw(big)

    def at(points):
        return [(x * BIG, y * BIG) for x, y in points]
    pen.polygon(at(ring(400, 215, 78, 82)), fill=(252, 228, 216))
    for x, y in EYES.values():
        pen.polygon(at(ring(x, y + 1, 18, 15)), fill=(255, 255, 255))
        pen.polygon(at(ring(x, y, 11, 13)), fill=(58, 40, 52))
        pen.polygon(at(ring(x, y + 6, 7, 5)), fill=(205, 90, 90))
        pen.line(at(ring(x, y + 1, 19, 16, 195, 345)), fill=(40, 24, 32), width=5 * BIG)
        pen.line(at([(x + 16, y - 8), (x + 24, y - 60)]), fill=(40, 30, 50), width=4 * BIG)
    pen.line(at(ring(402, 252, 14, 6, 15, 165)), fill=(176, 96, 92), width=int(1.4 * BIG))
    pen.rectangle([0, 280 * BIG, SIZE[0] * BIG, 420 * BIG], fill=(214, 40, 48))
    out = Image.new("RGB", SIZE, (250, 250, 250))
    out.paste(big.resize((SIZE[0], 420), Image.LANCZOS), (0, 0))
    return out


def covered(lines, want, near=1.8):
    tree = cKDTree(np.concatenate([np.asarray(trace_lines._dense([q[:2] for q in p])) for p in lines]))
    return float(np.mean(tree.query(np.asarray(want))[0] <= near))


class SmallEyesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.picture = face()
        cls.before, cls.major = trace_lines.paths(cls.picture)
        cls.boxes = trace_lines.closer_boxes(EYES, SIZE)
        cls.after, cls.after_major = trace_lines.closer(cls.picture, cls.before, cls.major, cls.boxes)

    def test_iris_and_lower_lid_are_drawn_for_both_eyes(self):
        """瞳の下半分の輪郭と、白目の下の縁（下まぶた）が、両目とも引かれている。元の大きさのなぞりは下まぶたを落とす"""
        for name, (x, y) in EYES.items():
            # 瞳の縁は太さのある暗い輪で、線はその芯を通る（縁の外側から 3 画素の内）
            self.assertGreaterEqual(covered(self.after, ring(x, y, 11, 13, 20, 160), near=3.0), 0.9, name + " 瞳")
            lid = ring(x, y + 1, 18, 15, 20, 160)
            self.assertLess(covered(self.before, lid), 0.5, name + " 前のなぞり")
            self.assertGreaterEqual(covered(self.after, lid), 0.9, name + " 下まぶた")

    def test_a_small_mouth_keeps_its_other_corner(self):
        """小さく写った口は、端の点だけが濃く真ん中が薄い。片側の短い線 1 本で終わらず、もう片方の端まで引く。
        真ん中に筋の無い絵（肌の色で塗りつぶした絵）では、つながず、点の切れ端も残さない（B-520）"""
        picture = Image.open(Path(__file__).parent / "fixtures" / "eyes-under-bangs.png").convert("RGB")
        box, traced = (82, 92, 138, 126), [(117.6, 101.6), (111.8, 105.4)]

        def mouth(image):
            return [e[0] for e in trace_lines.mouth_lines(image, [[list(traced), False, False]], box, 58.4)]
        got = mouth(picture)
        self.assertEqual(len(got), 1, got)
        self.assertLess(min(x for x, _ in got[0]), 98)      # 左の端は x=96
        self.assertGreater(max(x for x, _ in got[0]), 116)
        flat = picture.copy()
        flat.paste(picture.getpixel((105, 98)), (100, 98, 111, 113))
        self.assertEqual(mouth(flat), [traced])

    def test_lines_that_only_cross_the_mouth_box_are_untouched(self):
        """口の囲みを横切るマフラーの縁は、切れず、細くもならない"""
        edge = [(x, 280.0) for x in range(330, 471)]
        plain = [p for p in self.after if not getattr(p, "fine", False)]
        self.assertGreaterEqual(covered(plain, edge), covered(self.before, edge) - 0.01)
        self.assertGreater(covered(plain, edge), 0.9)

    def test_nothing_changes_outside_the_boxes(self):
        """囲みの外の線は、つなぎ目のほかは消えない"""
        def outside(lines):
            return [q for p in lines for q in trace_lines._dense([t[:2] for t in p])
                    if not any(b[0] - 6 <= q[0] <= b[2] + 6 and b[1] - 6 <= q[1] <= b[3] + 6 for b in self.boxes)]
        self.assertGreaterEqual(covered(self.after, outside(self.before)), 0.98)

    def test_no_points_or_big_face_keeps_the_lines(self):
        """体の点が無い絵と、大きく写った顔では、前と同じ線のまま"""
        self.assertEqual(trace_lines.closer_boxes({}, SIZE), [])
        self.assertEqual(trace_lines.closer_boxes({"left_eye": (600, 300), "right_eye": (300, 300)}, SIZE), [])
        same, major = trace_lines.closer(self.picture, self.before, self.major, [])
        self.assertIs(same, self.before)
        self.assertEqual(major, self.major)

    def test_lines_around_a_small_face_stay_apart(self):
        """全身の絵の小さな顔で、3 画素おきの前髪の線の間に紙の白が残り、開いた口が閉じた輪になる。
        道の点は変えず（画面の筆も同じ道をなぞる）、体の線と、大きく写った顔の線は元の太さのまま（B-544）"""
        from atelier.ai import scene_strokes
        from atelier.paint import stroke_render
        close = trace_lines.close_up(EYES, None, SIZE)
        hair = [[(380.0 + 3 * k, 150.0), (380.0 + 3 * k, 200.0)] for k in range(10)]
        body = [(300.0, 600.0), (300.0, 900.0)]
        before = scene_strokes.ink(Image.new("RGB", SIZE, "white"), hair + [body], "pen", major_count=11)
        after = scene_strokes.fit_close(before, close)
        self.assertEqual([[p[:2] for p in s["points"]] for s in after], [[p[:2] for p in s["points"]] for s in before])
        self.assertEqual(after[-1], before[-1])

        def white(strokes):
            sheet = np.asarray(stroke_render.render(strokes, SIZE).convert("L"))
            return float(np.mean(sheet[165:185, [381 + 3 * k for k in range(9)]] > 200))
        self.assertLess(white(before), 0.1)
        self.assertGreater(white(after), 0.9)
        self.assertIsNone(trace_lines.close_up({"left_eye": (600, 300), "right_eye": (300, 300)}, None, SIZE))

        # 口の中と肌の境は色が近く、なぞりは下の縁を落とす。縁が見えるときだけ閉じる
        picture = Image.new("RGB", (120, 80), (250, 228, 216))
        ImageDraw.Draw(picture).ellipse((40, 30, 70, 50), fill=(236, 150, 150))
        arc = ring(55, 40, 15, 10, 150, 390)
        closed = trace_lines._closed_rings(picture, [[list(arc), False, False]], (30, 20, 80, 60))[0][0]
        self.assertEqual(closed[0], closed[-1])
        self.assertGreater(covered([closed], ring(55, 40, 15, 10)), 0.95)
        plain = trace_lines._closed_rings(Image.new("RGB", (120, 80), (250, 228, 216)), [[list(arc), False, False]], (30, 20, 80, 60))
        self.assertEqual(plain[0][0], list(arc))


if __name__ == "__main__":
    unittest.main()
