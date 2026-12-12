"""ラフ画・アタリ・線画の線が、糸くず（短いかけら・毛羽立ち）やナメクジ（縁の 2 本取り、ぶよぶよした線）にならないこと。

利用者の指摘（2026-12-12）: Pro のラフ画とアタリと線画が、糸くず・ゴミクズ・ナメクジを乗せただけの絵だった。
線画は、模型に描かせた絵の縁を細線化して 3.5 画素からのかけらを全部線にしていたので、縁の毛羽（枝）と陰の縁の
短いかけらが、細いペンの線として並んだ。ここでは library/samples の本物の絵から線を作り、線の本数・短いかけらの割合・
線のうねり（長さあたりの曲がりの合計）・同じ縁を 2 本で取った長さの割合を測る。決まりの数字は担当の推測で、
前の作りの値（短いかけら 65%、2% 未満の屑 96 本、折り返し 6.3、曲がり 40、2 本取り 31%）から、人がペンで引く線（短いかけらが少なく、なめらか）へ寄せる所に置いた。"""
import math
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

SAMPLE = ROOT / "library" / "samples" / "people" / "anime-ideal-female.png"


def length(path):
    return sum(math.dist(a[:2], b[:2]) for a, b in zip(path, path[1:]))


def turning(path):
    """線の曲がりの合計（ラジアン）。点ごとのぎざぎざ（毛羽）が多いほど大きい"""
    p = [q[:2] for q in path]
    p = [a for i, a in enumerate(p) if i == 0 or math.dist(a, p[i - 1]) > 0.5]
    total = 0.0
    for a, b, c in zip(p, p[1:], p[2:]):
        v1, v2 = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        total += abs(math.atan2(v1[0] * v2[1] - v1[1] * v2[0], v1[0] * v2[0] + v1[1] * v2[1]))
    return total


def zigzags(path):
    """向きが左右に折り返す角（どちらも 20 度を超える曲がりが続けて逆向き）の数。毛羽立ちとぎざぎざの数"""
    p = [q[:2] for q in path]
    p = [a for i, a in enumerate(p) if i == 0 or math.dist(a, p[i - 1]) > 0.5]
    angs = []
    for a, b, c in zip(p, p[1:], p[2:]):
        v1, v2 = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        angs.append(math.atan2(v1[0] * v2[1] - v1[1] * v2[0], v1[0] * v2[0] + v1[1] * v2[1]))
    return sum(1 for x, y in zip(angs, angs[1:]) if x * y < 0 and abs(x) > 0.35 and abs(y) > 0.35)


def doubled_share(paths, size, gap):
    """線の長さのうち、別の線が gap 画素の内側を並んで走っている割合（縁の 2 本取り）"""
    w, h = size
    owner = np.full((h, w), -1, int)
    samples = []
    for k, path in enumerate(paths):
        for a, b in zip(path, path[1:]):
            n = max(1, int(math.dist(a[:2], b[:2])))
            for t in range(n):
                x = a[0] + (b[0] - a[0]) * t / n
                y = a[1] + (b[1] - a[1]) * t / n
                xi, yi = min(w - 1, max(0, int(round(x)))), min(h - 1, max(0, int(round(y))))
                owner[yi, xi] = k
                samples.append((k, xi, yi))
    if not samples:
        return 0.0
    near = 0
    for k, x, y in samples:
        x0, x1, y0, y1 = max(0, x - gap), min(w, x + gap + 1), max(0, y - gap), min(h, y + gap + 1)
        box = owner[y0:y1, x0:x1]
        if ((box >= 0) & (box != k)).any():
            near += 1
    return near / len(samples)


def measure(paths, size):
    u = min(size)
    lens = [length(p) for p in paths]
    total = sum(lens) or 1.0
    return {"n": len(paths),
            "short": sum(1 for x in lens if x < 0.04 * u) / max(1, len(paths)),
            "crumbs": sum(1 for x in lens if x < 0.02 * u),
            "turn": sum(turning(p) for p in paths) / (total / u),
            "zigzag": sum(zigzags(p) for p in paths) / (total / u),
            "doubled": doubled_share(paths, size, 2)}


class LineArtIsNotLint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from atelier.ai import figure_ink
        raw = Image.open(SAMPLE).convert("RGB")
        cls.raw = raw.resize((512, round(raw.height * 512 / raw.width)))
        cls.paths, cls.major = figure_ink.paths(cls.raw, cls.raw)
        cls.got = measure(cls.paths, cls.raw.size)

    def test_few_short_pieces(self):
        """短いかけら（絵の短い辺の 4% より短い線）は、線の 2 割まで。2% より短い屑は 1 本も出さない"""
        self.assertLessEqual(self.got["short"], 0.2, self.got)
        self.assertEqual(self.got["crumbs"], 0, self.got)

    def test_smooth_lines(self):
        """線はなめらか: 長さ（短い辺を 1 とする）あたりの、左右に折り返す角が 2.5 まで、曲がりの合計が 18 ラジアンまで
        （毛羽立った縁は 6.3 と 40 あった）"""
        self.assertLessEqual(self.got["zigzag"], 2.5, self.got)
        self.assertLessEqual(self.got["turn"], 18.0, self.got)

    def test_one_line_per_edge(self):
        """同じ縁を 2 本で取らない: 別の線が 2 画素の内側を並ぶ長さは、線の 1 割まで"""
        self.assertLessEqual(self.got["doubled"], 0.10, self.got)

    def test_the_figure_is_still_drawn(self):
        """かけらを捨てても、人物の輪郭は残る: 線の長さの合計が絵の高さの 4 倍以上、長い線（短い辺の 15% 以上）が 8 本以上"""
        u = min(self.raw.size)
        self.assertGreaterEqual(sum(length(p) for p in self.paths), 4 * self.raw.height, self.got)
        self.assertGreaterEqual(sum(1 for p in self.paths if length(p) >= 0.15 * u), 8, self.got)


if __name__ == "__main__":
    unittest.main()
