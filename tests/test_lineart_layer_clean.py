"""Pro と Plus の線画のレイヤーに、輪郭と形の線だけが、つながった 1 本ずつの線として載ること。

線画は清書の元になる線で、切れ端・点・縁の 2 本取り（ナメクジ）・元の絵から離れた線（はみ出し、補助線）を描かない。
Plus の線画は、線の絵の細線化をそのままなぞっていたので、本物の絵で線の 4〜5 割が切れ端、10 本を超える点、
4 割前後が 2 本取りになり、1 本の平均は短い辺の 8% だった（糸くず）。ここでは library/samples の本物の絵から、
アプリと同じ関数で線画のレイヤーの線（ペンのストローク）と絵を作り、5 つの数を測って上限と下限で止める。
決まりの数字は担当の推測で、直した後の値（Pro と Plus のどちらも）が収まり、前の Plus の値が収まらない所に置いた。

顔（目・口）と手は、線の絵の中で数画素の塊なので、切れ端の基準で捨てると顔の無い線画・線の無い手になった。
顔と手の範囲（見本ごとに手で決めた枠）の線は、切れ端・点・2 本取りの数から外し、目と口と手の線があることを別に確かめる。"""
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
CRUMB = 0.005     # 顔と手の範囲でも、これより短い線とかたまりは点

# 見本（幅 512 に縮めた絵）の顔と手の枠（x0, y0, x1, y1）。目と口は、絵を拡大して見て決めた
FACE = {"anime-ideal-female": (215, 75, 300, 150), "base-male": (225, 60, 300, 125)}
HANDS = {"anime-ideal-female": [(160, 370, 205, 430), (310, 370, 350, 430)],
         "base-male": [(270, 330, 330, 395), (160, 380, 190, 445)]}
EYES = {"anime-ideal-female": [(234, 98, 254, 116), (266, 98, 292, 118)]}
MOUTH = {"anime-ideal-female": (252, 128, 270, 142)}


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


def inside(points, box):
    x0, y0, x1, y1 = box
    return (points[:, 0] >= x0) & (points[:, 0] <= x1) & (points[:, 1] >= y0) & (points[:, 1] <= y1)


def measure(strokes, layer, reference, details=()):
    from scipy import ndimage

    w, h = reference.size
    u = min(w, h)
    paths = [[(float(x), float(y)) for x, y, *_ in s["points"]] for s in strokes if s["points"]]
    lens = [length(p) for p in paths]
    pts = [np.clip(np.rint(dense(p)).astype(int), 0, [w - 1, h - 1]) for p in paths]
    # 顔と手の範囲に半分以上が入る線は、目・口・指の小さな形の線
    fine = [any(inside(q, box).mean() >= 0.5 for box in details) for q in pts]
    owner = np.full((h, w), -1, int)
    for k, q in enumerate(pts):
        owner[q[:, 1], q[:, 0]] = k
    gap = max(2, round(NEAR * u))
    doubled = 0
    for k, q in enumerate(pts):
        near = [((box >= 0) & (box != k)).any() for box in
                (owner[max(0, y - gap):y + gap + 1, max(0, x - gap):x + gap + 1] for x, y in q)]
        doubled += len(q) >= 3 and not fine[k] and sum(near) >= 0.5 * len(q)
    dist = outline_distance(reference)
    every = np.concatenate(pts) if pts else np.zeros((0, 2), int)
    ink = np.asarray(layer.convert("L")) < 200
    labels, _ = ndimage.label(ink, np.ones((3, 3)))
    blobs = []
    for s in ndimage.find_objects(labels):
        mid = np.array([[(s[1].start + s[1].stop) / 2, (s[0].start + s[0].stop) / 2]])
        blobs.append((max(s[0].stop - s[0].start, s[1].stop - s[1].start), any(inside(mid, b)[0] for b in details)))
    return {"lines": len(paths),
            "short": sum(1 for x, f in zip(lens, fine) if not f and DOT * u <= x < SHORT * u),
            "dots": sum(1 for x, f in zip(lens, fine) if x < (CRUMB if f else DOT) * u)
            + sum(1 for b, f in blobs if b < (CRUMB if f else DOT) * u),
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

    paths, major = figure_ink.paths(raw, raw, folds=False)
    strokes = scene_strokes.ink(raw, paths, "pen", major_count=major)
    return strokes, render(strokes, raw.size)


def plus_layer(raw):
    """Plus の線画（plus_pipeline.trace_progress の「線画」のレイヤー）の輪郭と形の線。
    0.1.236 から線画の影（暗い面の斜線）も線画のレイヤーに描く。斜線は短く、輪郭から離れた面の中に引く物なので、
    輪郭の線の切れ端・はみ出しの数に混ぜない（影を断った頼みと同じ shade=False の線で測る）"""
    from atelier.ai import plus_pipeline

    for frame, ops, layer, _tool in plus_pipeline.trace_progress(raw, portrait=True, shade=False):
        if layer == "線画":
            return ops, frame
    raise AssertionError("Plus が線画のレイヤーを出さない")


class LineArtLayerIsClean(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.got, cls.strokes = {}, {}
        for name in SAMPLES:
            raw = sample(name)
            for mode, make in (("Pro", pro_layer), ("Plus", plus_layer)):
                strokes, layer = make(raw)
                cls.strokes[mode, name] = strokes
                cls.got[mode, name] = measure(strokes, layer, raw, [FACE[name]] + HANDS[name])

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


    def drawn_in(self, key, box):
        """枠の中を通る線の長さ（画素）"""
        total = 0.0
        for s in self.strokes[key]:
            q = dense([(float(x), float(y)) for x, y, *_ in s["points"]]) if len(s["points"]) > 1 else np.zeros((0, 2))
            total += float(inside(q, box).sum())
        return total

    def test_eyes_and_mouth_are_drawn(self):
        """目と口は短い棒に潰さず、線として残る: 目の枠のそれぞれに 20 画素以上、口の枠に 4 画素以上の線
        （直す前は、目が 9〜17 画素の斜めの棒で、口は Pro も Plus も 0 画素だった）"""
        for (mode, name) in self.strokes:
            for box in EYES.get(name, []):
                with self.subTest(mode=mode, name=name, eye=box):
                    self.assertGreaterEqual(self.drawn_in((mode, name), box), 20)
            if name in MOUTH:
                with self.subTest(mode=mode, name=name, mouth=MOUTH[name]):
                    self.assertGreaterEqual(self.drawn_in((mode, name), MOUTH[name]), 4)

    def test_hands_are_drawn(self):
        """手は輪郭の線で描く: 手の枠のそれぞれで、枠の中の線が短い辺の 15% 以上（指の線がある）。
        直す前の anime-ideal-female は、手の枠に腕の輪郭しか無く、62〜72 画素だった"""
        for (mode, name) in self.strokes:
            for box in HANDS[name]:
                with self.subTest(mode=mode, name=name, hand=box):
                    self.assertGreaterEqual(self.drawn_in((mode, name), box), 0.15 * 512)


    def test_no_faint_fold_lines(self):
        """服のしわや陰の縁を、薄く細い補足の線（scene_strokes.ink の「形の補足」）として載せない
        （直す前は、Pro の線画に 15 本と 34 本、Plus の線画に 4 本と 20 本あった）"""
        for key, strokes in self.strokes.items():
            with self.subTest(key=key):
                self.assertEqual(sum(1 for s in strokes if s.get("what") == "形の補足"), 0)


if __name__ == "__main__":
    unittest.main()
