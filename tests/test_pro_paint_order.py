"""Pro の塗りの工程（下塗り・影）を、本物の Canvas と ToolPlayer で描き、塗り方（筆の運び）を数で確かめる試験。

塗り上がりは手本に近くても、描いている様子が汚いと見えた。直す前（0.1.255）は、1 回目の塗りで塗る所の 2 割ほどが
塗り残り、残りを比べたあとの描き足しが 17 回ほど絵じゅうの色へ戻って細い筆で点を打った。
いまは Plus の塗り（plus_reveal.ColorReplay）と同じ決め方で、色を広い順に 1 つずつ、形に沿って塗り、
1 色を塗り終えたところで、その色の所だけを細い筆で整えてから次の色へ移る（fill_plan、fill_ops.shape_ops、
tool_player の色ごとの整え）。320×240 の下塗りでの数（直す前 → 直したあと、Plus）:
- ストロークの数 8,467 → 1,626（Plus 78）
- 筆を上げて移る道のりの合計（対角線を 1）238.6 → 122.0（Plus 17.0）
- 前に塗り終えた色の所へ戻った回数 126 → 5（Plus 0）
- 筆の跡が 4 回より多く重なった画素の割合 21.5% → 13.1%（Plus 1.8%）
- 1 色の中の筆の向きのそろい 0.115 → 0.177（Plus 0.242）
- 手本と色の合った画素 98.85% → 99.99%（Plus は画素を置くので 100%）
"""
import math
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

W, H = 320, 240
INK = (40, 30, 30)


def line_art():
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.ellipse((125, 20, 195, 90), outline=INK, width=2)
    d.polygon([(120, 90), (200, 90), (220, 200), (100, 200)], outline=INK, width=2)
    d.rectangle((115, 200, 140, 236), outline=INK, width=2)
    d.rectangle((180, 200, 205, 236), outline=INK, width=2)
    d.ellipse((220, 110, 280, 170), outline=INK, width=2)
    return np.asarray(im)


def flat_colors():
    im = Image.new("RGB", (W, H), (206, 214, 226))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 190, W, H), fill=(150, 175, 120))
    d.ellipse((125, 20, 195, 90), fill=(240, 206, 180))
    d.pieslice((115, 10, 205, 80), 180, 360, fill=(92, 60, 44))
    d.polygon([(120, 90), (200, 90), (220, 200), (100, 200)], fill=(176, 42, 58))
    d.rectangle((115, 200, 140, 236), fill=(60, 60, 72))
    d.rectangle((180, 200, 205, 236), fill=(60, 60, 72))
    d.ellipse((220, 110, 280, 170), fill=(250, 220, 60))
    a = np.asarray(im).copy()
    a[line_art()[..., 0] < 128] = INK
    return a


def with_shadow():
    a = flat_colors().astype(np.float32)
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    d.polygon([(170, 90), (200, 90), (220, 200), (175, 200)], fill=255)
    d.ellipse((255, 115, 280, 170), fill=255)
    m = (np.asarray(im) > 0) & (a.sum(-1) > 200)
    a[m] *= 0.7
    return np.clip(a, 0, 255).astype(np.uint8)


def paint(sample, below):
    """本物の Canvas に ToolPlayer で塗り、(実行した操作の列, 最後の近さ) を返す"""
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from atelier.paint.canvas import Canvas
    from atelier.paint.tool_player import ToolJob, ToolPlayer
    c = Canvas()
    c.resize(640, 640)
    c.new_canvas(W, H)
    c.add_layer()
    p = ToolPlayer(c, threaded=False)
    p.rate = 50.0
    done = []
    orig = p._next

    def spy():
        orig()
        if p.op is not None:
            done.append(p.op)
    p._next = spy
    p.start(ToolJob(sample, "fill", "brush", below=below), c.current)
    while p.active():
        p.step(0.05)
    return done, p.scores[-1]


def place(op):
    """操作がどの色の所の筆か（初めの塗りは group、色ごとの整えは touch。どちらも無い全体の描き足しは色）"""
    g = getattr(op, "group", None)
    if g is None:
        g = getattr(op, "touch", None)
    return ("色", g) if g is not None else (op.kind, op.color)


def returns(ops):
    """前に塗り終えて離れた色の所へ、あとで戻った回数"""
    seen, prev, n = set(), None, 0
    for op in ops:
        k = place(op)
        if k != prev and k in seen:
            n += 1
        seen.add(k)
        prev = k
    return n


def travel(ops):
    diag = math.hypot(W, H)
    return sum(math.dist(a.points[-1], b.points[0]) for a, b in zip(ops, ops[1:])) / diag


def overpaint(ops, times=3):
    """筆の跡（穂先の丸の通る所）が times 回より多く重なった画素の、跡のある画素に対する割合"""
    cnt = np.zeros((H, W), np.int32)
    for op in ops:
        m = Image.new("L", (W, H))
        d = ImageDraw.Draw(m)
        r = max(0.5, op.size / 2)
        seq = [tuple(p) for p in op.points]
        if len(seq) > 1:
            d.line(seq, fill=255, width=max(1, int(round(2 * r))))
        for x, y in (seq[0], seq[-1]):
            d.ellipse([x - r, y - r, x + r, y + r], fill=255)
        cnt += np.asarray(m) > 0
    return float((cnt > times).sum()) / max(1, int((cnt > 0).sum()))


def coherence(ops):
    """1 色の中のストロークの向きのそろい（向きの軸の平均の長さ。0〜1。重みは道のり）"""
    by: dict = {}
    for op in ops:
        if op.length <= 0:
            continue
        v = np.diff(op.points, axis=0)
        by.setdefault(place(op), []).append((np.arctan2(v[:, 1], v[:, 0]), np.hypot(v[:, 0], v[:, 1])))
    tot = wsum = 0.0
    for segs in by.values():
        ang = np.concatenate([a for a, _ in segs])
        ln = np.concatenate([b for _, b in segs])
        tot += float(np.abs(np.sum(ln * np.exp(2j * ang))))
        wsum += float(ln.sum())
    return tot / wsum if wsum else 0.0


class ProPaintOrderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ops, cls.score = paint(flat_colors(), line_art())

    def test_colors_one_at_a_time_largest_first(self):
        """初めの塗りは、色の順（広い順）に 1 色ずつ進み、前の色へ戻らない"""
        seq = [op.group for op in self.ops if op.group is not None]
        self.assertTrue(seq)
        self.assertEqual(seq, sorted(seq))

    def test_no_returns_to_finished_colors(self):
        """色を塗り終えてから、その色の所へ戻らない（直す前は 126 回。全体の描き足しで戻る分だけ残る）"""
        regions = len({place(op) for op in self.ops})
        self.assertLessEqual(returns(self.ops), max(3, int(1.5 * regions)), regions)

    def test_pen_does_not_jump_around(self):
        """筆を上げて移る道のりの合計（直す前 238.6）"""
        self.assertLessEqual(travel(self.ops), 150.0)

    def test_same_place_is_not_scrubbed(self):
        """同じ所を何度もこすらない（4 回より多く重なった画素の割合。直す前 21.5%）"""
        self.assertLessEqual(overpaint(self.ops), 0.18)
        self.assertLessEqual(len(self.ops), 4500)   # 直す前 8,467 本

    def test_strokes_follow_the_form(self):
        """1 色の中の筆の向きがそろう（直す前 0.115）"""
        self.assertGreaterEqual(coherence(self.ops), 0.14)

    def test_result_stays_close_to_the_sample(self):
        """塗り方を変えても、塗り上がりは手本から離れない（直す前の色の合った画素 98.85%）"""
        self.assertGreaterEqual(self.score["close"], 0.9885, self.score)
        self.assertLessEqual(self.score["outside"], 0.002, self.score)


class ProShadowOrderTest(unittest.TestCase):
    def test_shadow_is_painted_shape_by_shape(self):
        """影の工程も、影の所ごとに塗り終えて次へ移り、塗り上がりは手本に近い（直す前: 戻った回数 102、
        4 回より多く重なった画素 42.4%、色の合った画素 99.72%）"""
        ops, score = paint(with_shadow(), flat_colors())
        self.assertLessEqual(returns(ops), 10)
        self.assertLessEqual(overpaint(ops), 0.40)
        self.assertGreaterEqual(score["close"], 0.997, score)


if __name__ == "__main__":
    unittest.main()
