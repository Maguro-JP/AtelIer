"""Pro と Plus の線画のレイヤーに、輪郭と形の線だけが、つながった 1 本ずつの線として載ること。

線画は清書の元になる線で、切れ端・点・縁の 2 本取り（ナメクジ）・元の絵から離れた線（はみ出し、補助線）を描かない。
Plus の線画は、線の絵の細線化をそのままなぞっていたので、本物の絵で線の 4〜5 割が切れ端、10 本を超える点、
4 割前後が 2 本取りになり、1 本の平均は短い辺の 8% だった（糸くず）。ここでは library/samples の本物の絵から、
アプリと同じ関数で線画のレイヤーの線（ペンのストローク）と絵を作り、5 つの数を測って上限と下限で止める。
決まりの数字は担当の推測で、直した後の値（Pro と Plus のどちらも）が収まり、前の Plus の値が収まらない所に置いた。"""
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

SAMPLES = ["anime-ideal-female", "base-male"]
SHORT = 0.04      # これより短い線は切れ端（短い辺の割合）
DOT = 0.01        # これより短い線・小さいかたまりは点
NEAR = 0.006      # この内側を別の線が並んで走れば 2 本取り
OFF = 0.02        # 元の絵の輪郭からこれより離れた所は、絵に無い線


def length(path):
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def dense(path):
    out = []
    for a, b in zip(path, path[1:]):
        n = max(1, int(math.dist(a, b)))
        out.extend((a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n) for t in range(n))
    out.append(path[-1])
    return np.asarray(out, float)


def outline_distance(reference):
    """元の絵の輪郭（色の縁と濃い線）までの距離"""
    from scipy.ndimage import distance_transform_edt
    from skimage.feature import canny
    from atelier.ai import phase_tools

    rgb = np.asarray(reference.convert("RGB"), np.float32) / 255
    edges = np.logical_or.reduce([canny(rgb[..., c], sigma=1.5, low_threshold=.04, high_threshold=.09) for c in range(3)])
    dark = np.asarray(phase_tools.lines_from(reference.convert("RGB")).convert("L")) < 150
    return distance_transform_edt(~(edges | dark))


def measure(strokes, layer, reference):
    from scipy import ndimage

    w, h = reference.size
    u = min(w, h)
    paths = [[(float(x), float(y)) for x, y, *_ in s["points"]] for s in strokes if s["points"]]
    lens = [length(p) for p in paths]
    pts = [np.clip(np.rint(dense(p)).astype(int), 0, [w - 1, h - 1]) for p in paths]
    owner = np.full((h, w), -1, int)
    for k, q in enumerate(pts):
        owner[q[:, 1], q[:, 0]] = k
    gap = max(2, round(NEAR * u))
    doubled = 0
    for k, q in enumerate(pts):
        near = [((box >= 0) & (box != k)).any() for box in
                (owner[max(0, y - gap):y + gap + 1, max(0, x - gap):x + gap + 1] for x, y in q)]
        doubled += len(q) >= 3 and sum(near) >= 0.5 * len(q)
    dist = outline_distance(reference)
    every = np.concatenate(pts) if pts else np.zeros((0, 2), int)
    ink = np.asarray(layer.convert("L")) < 200
    labels, _ = ndimage.label(ink, np.ones((3, 3)))
    blobs = [max(s[0].stop - s[0].start, s[1].stop - s[1].start) for s in ndimage.find_objects(labels)]
    return {"lines": len(paths),
            "short": sum(1 for x in lens if DOT * u <= x < SHORT * u),
            "dots": sum(1 for x in lens if x < DOT * u) + sum(1 for b in blobs if b < DOT * u),
            "doubled": int(doubled),
            "off": float((dist[every[:, 1], every[:, 0]] > OFF * u).mean()) if len(every) else 1.0,
            "mean": sum(lens) / max(1, len(lens)) / u,
            "total": sum(lens) / h}


def sample(name):
    raw = Image.open(ROOT / "library" / "samples" / "people" / f"{name}.png").convert("RGB")
    return raw.resize((512, round(raw.height * 512 / raw.width)))


def pro_layer(raw):
    """Pro の線画（phases の ink_figure と同じ: 人物の縁の線を細いペンでなぞる）"""
    from atelier.ai import figure_ink, scene_strokes
    from atelier.paint.stroke_render import render

    paths, major = figure_ink.paths(raw, raw)
    strokes = scene_strokes.ink(raw, paths, "pen", major_count=major)
    return strokes, render(strokes, raw.size)


def plus_layer(raw):
    """Plus の線画（plus_pipeline.trace_progress の「線画」のレイヤー）"""
    from atelier.ai import plus_pipeline

    for frame, ops, layer, _tool in plus_pipeline.trace_progress(raw, portrait=True):
        if layer == "線画":
            return ops, frame
    raise AssertionError("Plus が線画のレイヤーを出さない")


class LineArtLayerIsClean(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.got = {}
        for name in SAMPLES:
            raw = sample(name)
            for mode, make in (("Pro", pro_layer), ("Plus", plus_layer)):
                strokes, layer = make(raw)
                cls.got[mode, name] = measure(strokes, layer, raw)

    def each(self, check):
        for key, got in self.got.items():
            with self.subTest(key=key):
                check(got)

    def test_few_short_pieces(self):
        """短い切れ端（短い辺の 1〜4%）は、線の 15% まで（前の Plus は 48% と 45%）"""
        self.each(lambda got: self.assertLessEqual(got["short"], 0.15 * got["lines"], got))

    def test_no_dots(self):
        """孤立した点（短い辺の 1% より短い線、レイヤーの絵の 1% より小さいかたまり）は 0（前の Plus は 53 と 78）"""
        self.each(lambda got: self.assertEqual(got["dots"], 0, got))

    def test_no_double_lines(self):
        """同じ縁を 2 本で取った線（長さの半分以上で別の線が 0.6% の内側を並ぶ）は、線の 5% まで（前の Plus は 58% と 28%）"""
        self.each(lambda got: self.assertLessEqual(got["doubled"], 0.05 * got["lines"], got))

    def test_lines_stay_on_the_picture(self):
        """元の絵の輪郭から短い辺の 2% より離れた線（はみ出し、補助線、中心線）は、線の長さの 3% まで"""
        self.each(lambda got: self.assertLessEqual(got["off"], 0.03, got))

    def test_connected_lines(self):
        """線は 1 本ずつつながる: 1 本の平均の長さは短い辺の 10% 以上（前の Plus は 8.2% と 7.5%）、
        捨てすぎない: 線の数は 15 本以上 200 本まで、長さの合計は絵の高さの 4 倍以上"""
        def check(got):
            self.assertGreaterEqual(got["mean"], 0.10, got)
            self.assertGreaterEqual(got["lines"], 15, got)
            self.assertLessEqual(got["lines"], 200, got)
            self.assertGreaterEqual(got["total"], 4.0, got)
        self.each(check)


if __name__ == "__main__":
    unittest.main()
