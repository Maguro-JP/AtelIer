"""線画の道が、描かれた線を落とさず、形を変えずになぞるか。

線の位置を先に決めて描いた絵（顔、眉、鼻、口、丸い指先の手、ボタン）で測る。絵から測り直した線を正解にすると、
なぞり方の間違いが正解の側にも入り、鼻と口が消えて指先が尖っていても高い点が出た。"""
import math
import unittest

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

from atelier.ai import trace_lines

BIG = 4
SIZE = (832, 1216)


def arc(cx, cy, rx, ry, a, b):
    return [(cx + rx * math.cos(math.radians(t)), cy + ry * math.sin(math.radians(t))) for t in np.linspace(a, b, 60)]


def finger(x, top, bottom, half=11):
    """根元が開き、先が半円の指"""
    return [(x - half, bottom), (x - half, top)] + arc(x, top, half, half, 180, 360) + [(x + half, top), (x + half, bottom)]


LINES = {
    "顔の輪郭": arc(300, 260, 120, 150, 0, 180),
    "眉（左）": arc(250, 235, 26, 10, 200, 340),
    "眉（右）": arc(350, 235, 26, 10, 200, 340),
    "上まぶた（左）": arc(250, 275, 24, 16, 190, 350),
    "上まぶた（右）": arc(350, 275, 24, 16, 190, 350),
    "鼻": [(300, 312), (296, 322), (302, 325)],
    "口": arc(300, 345, 20, 9, 20, 160),
    "ボタン": arc(300, 640, 7, 7, 0, 360),
    "指 1": finger(560, 420, 520),
    "指 2": finger(590, 400, 520),
    "指 3": finger(620, 405, 520),
    "指 4": finger(650, 430, 520),
}


def picture():
    """肌の色の地に、濃い茶の 2 画素の線で描いた絵と、線ごとの正しい位置"""
    im = Image.new("RGB", (SIZE[0] * BIG, SIZE[1] * BIG), (246, 226, 208))
    pen = ImageDraw.Draw(im)
    for line in LINES.values():
        pen.line([(x * BIG, y * BIG) for x, y in line], fill=(96, 58, 50), width=2 * BIG, joint="curve")
    return im.resize(SIZE, Image.Resampling.LANCZOS)


def dense(line):
    out = []
    for a, b in zip(line, line[1:]):
        n = max(1, int(math.dist(a, b) * 2))
        out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n)]
    return np.asarray(out + [tuple(line[-1])], float)


class DrawnLinesAreKept(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths, _ = trace_lines.paths(picture())
        cls.traced = np.concatenate([dense([p[:2] for p in line]) for line in paths])

    def test_every_drawn_line_is_traced_in_place(self):
        tree = cKDTree(self.traced)
        got = {name: round(float((tree.query(dense(line))[0] <= 2.0).mean()), 2) for name, line in LINES.items()}
        self.assertEqual({k: v for k, v in got.items() if v < 0.9}, {}, "落ちた線か、形の変わった線がある")

    def test_nothing_is_drawn_where_no_line_was(self):
        far = cKDTree(np.concatenate([dense(line) for line in LINES.values()])).query(self.traced)[0]
        self.assertLessEqual(float((far > 3.0).mean()), 0.02)


if __name__ == "__main__":
    unittest.main()
