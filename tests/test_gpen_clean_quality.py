"""清書の G ペンの線の質（入り抜き・縁・線画からのずれ・線の太さの強弱）。

前の清書は線画の道を、線画より太い 1 つの太さで引き直すだけで、内側の細い線まで外の輪郭と同じ太い黒い線になり、
線画のガタつきも太って「線を太くしただけで汚い」清書になった。ここでは scene_strokes.ink の G ペンの線を
アプリの筆（stroke_render）で実際に描いて、

- 離れた端（ほかの線につながらない端）の太さが、真ん中の太さより細い（入り抜き）
- 縁の中間の濃さ（濃さ 0.1〜0.9）の幅が 1.5 画素以下（くっきりした縁）
- ならした道が線画の道から 1.5 画素の内に留まる（清書は線画の線を忠実になぞる）
- 外の輪郭の線が、中の線・細部の線より太い

を測って確かめる。
"""
import math
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.ai import scene_strokes  # noqa: E402
from atelier.paint import stroke_render as sr  # noqa: E402

SIZE = (600, 800)
BIG = (1200, 1600)   # 入り抜きを測る絵（G ペンの太さが 5 画素ほどになる大きさ）


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def ink_of(img):
    return 1.0 - np.asarray(img.convert("L"), np.float32) / 255.0


def width_at(v, p, tangent):
    """点 p で、道に直角な向きに濃さを足した太さ（縁の中間の濃さも割合で数える）"""
    from scipy.ndimage import map_coordinates
    nx, ny = -tangent[1], tangent[0]
    t = np.arange(-10, 10.001, 0.25)
    return float(map_coordinates(v, [p[1] + ny * t, p[0] + nx * t], order=1).sum() * 0.25)


def wavy(x0, y0, length, amp=0.8):
    """1 画素ほどのガタつきのある、ゆるい曲線（線画の画素の道に似せる）"""
    rng = np.random.default_rng(3)
    pts = []
    for k in range(int(length)):
        x = x0 + k
        y = y0 + 20 * math.sin(k / length * math.pi) + rng.uniform(-amp, amp)
        pts.append((float(x), float(y)))
    return pts


def square(cx, cy, r):
    pts = [(cx - r + k, cy - r) for k in range(2 * r)] + [(cx + r, cy - r + k) for k in range(2 * r)]
    pts += [(cx + r - k, cy + r) for k in range(2 * r)] + [(cx - r, cy + r - k) for k in range(2 * r)]
    return pts + [pts[0]]


class GPenCleanQuality(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()
        cls.white = Image.new("RGB", SIZE, "white")

    def stroke_alone(self, st):
        return sr.render([st], SIZE)

    def test_free_ends_taper_and_edges_are_crisp(self):
        path = wavy(100, 300, 300)
        st = scene_strokes.ink(Image.new("RGB", BIG, "white"), [path], "gpen", major_count=1)[0]
        v = ink_of(sr.render([st], BIG))
        pts = np.array([p[:2] for p in st["points"]])
        arc = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
        u = arc / arc[-1]
        tg = np.gradient(pts, axis=0)
        tg /= np.hypot(*tg.T)[:, None]
        w = np.array([width_at(v, p, t) for p, t in zip(pts, tg)])
        start, mid, end = np.median(w[u <= 0.02]), np.median(w[(u >= 0.4) & (u <= 0.6)]), np.median(w[u >= 0.98])
        self.assertGreater(mid, 2.0, "真ん中は線として太さがあるはず")
        self.assertLess(end, mid * 0.35, f"抜きは真ん中より細いはず（抜き {end:.2f}、真ん中 {mid:.2f}）")
        self.assertLess(start, mid * 0.6, f"入りは真ん中より細いはず（入り {start:.2f}、真ん中 {mid:.2f}）")
        # 縁の中間の濃さの幅: 濃さ 0.1〜0.9 の画素の数 ÷ 縁の長さ（濃さ 0.5 の境の画素の数）
        m = v >= 0.5
        edge = m & ~(np.roll(m, 1, 0) & np.roll(m, -1, 0) & np.roll(m, 1, 1) & np.roll(m, -1, 1))
        ramp = float(((v > 0.1) & (v < 0.9)).sum()) / max(1, int(edge.sum()))
        self.assertLessEqual(ramp, 1.5, f"縁はくっきりしているはず（中間の濃さの幅 {ramp:.2f} 画素）")

    def test_smoothed_path_stays_on_the_line_art(self):
        path = wavy(100, 300, 300, amp=1.0)
        st = scene_strokes.ink(self.white, [path], "gpen", major_count=1)[0]
        pen = scene_strokes.ink(self.white, [path], "pen", major_count=1)[0]
        ref = np.array([p[:2] for p in pen["points"]])
        far = max(float(np.hypot(*(ref - p[:2]).T).min()) for p in st["points"])
        self.assertLessEqual(far, 1.5, f"清書の道は線画の道から 1.5 画素の内のはず（{far:.2f}）")
        # ならした道はガタつきが減る（2 画素おきの 2 階差分の中央値）
        def wobble(points):
            q = np.array([p[:2] for p in points])
            arc = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
            s = np.arange(0, arc[-1], 2.0)
            r = np.stack([np.interp(s, arc, q[:, 0]), np.interp(s, arc, q[:, 1])], 1)
            return float(np.median(np.hypot(*np.diff(r, 2, axis=0).T)))
        self.assertLess(wobble(st["points"]), wobble(pen["points"]))

    def test_outer_contour_is_bolder_than_inner_lines(self):
        outer = square(300, 400, 200)
        inner = wavy(180, 380, 240)
        detail = wavy(250, 300, 60)
        sts = scene_strokes.ink(self.white, [outer, inner, detail], "gpen", major_count=2)
        self.assertGreater(sts[0]["width"], sts[1]["width"])
        self.assertGreater(sts[1]["width"], sts[2]["width"])

    def test_fingers_are_not_filled_by_their_outlines(self):
        """幅 10 画素の指を 6 画素あけて並べた手は、指の両側・指先・指の間の線を細く引いて白を残し、広い胴の輪郭は太いままにする。
        指が 1 本の続いた線でも、指ごとに別の線でも同じ（B-522）"""
        import math
        from PIL import Image
        from atelier.ai import scene_strokes
        paper = Image.new("RGB", (832, 1216), "white")

        def finger(x, top):
            tip = [(x - 5 * math.cos(math.pi * t / 12), top + 5 - 5 * math.sin(math.pi * t / 12)) for t in range(13)]
            return [(x - 5, 600), *tip, (x + 5, 600)]

        def dense(line):
            return [(a[0] + (b[0] - a[0]) * k / 20, a[1] + (b[1] - a[1]) * k / 20) for a, b in zip(line, line[1:]) for k in range(20)] + [line[-1]]
        hand = [finger(300, 510), finger(316, 500), finger(332, 510)]
        body = [(337, 600), (520, 600), (520, 1000), (240, 1000), (240, 600), (295, 600)]
        for paths in ([dense(sum(hand, []) + body[1:])], [dense(f) for f in [*hand, body]]):
            strokes = scene_strokes.ink(paper, paths, "gpen", major_count=len(paths))
            spots = [(x, y, p * st["width"]) for st in strokes for x, y, p in st["points"]]
            fingers = [w for x, y, w in spots if y < 580 and 290 < x < 340]
            trunk = [w for x, y, w in spots if 700 < y < 900 and x > 500]
            self.assertLess(max(fingers), 4.0, len(paths))   # 両側の線の内側に 6 画素の白が残る
            self.assertGreater(max(trunk), 4.0, len(paths))

    def test_joined_ends_do_not_thin(self):
        """ほかの線につながる端は細くしない（継ぎ目が欠けて見えないように）。外の輪郭は胴の太さが曲がりと影の側で
        変わるので（_outer_weight）、つながる端はその線の胴より細くならないことを見る。中の線は GPEN_JOINT のまま"""
        a = [(100.0 + k, 300.0) for k in range(200)]
        b = [(299.0 + k, 300.0) for k in range(200)]
        sts = scene_strokes.ink(self.white, [a, b], "gpen", major_count=2)
        for st in sts:
            ps = [p[2] for p in st["points"]]
            body = float(np.median(ps[len(ps) // 3: 2 * len(ps) // 3]))
            self.assertGreaterEqual(max(ps[0], ps[-1]), min(scene_strokes.GPEN_JOINT, body) - 0.01)
            self.assertLessEqual(min(ps[0], ps[-1]), 0.5)

    def test_lines_swell_where_another_line_meets_them(self):
        """重なりの所の太り: ほかの線の端が触れる所は、同じ線の離れた所より筆圧が強い"""
        a = [(100.0 + k, 400.0) for k in range(400)]
        b = [(300.0, 200.0 + k) for k in range(200)]   # a の真ん中に下から触れる
        st = scene_strokes.ink(self.white, [a, b], "gpen", major_count=2)[0]
        p = {round(x): q for x, y, q in st["points"]}
        near = max(q for x, q in p.items() if abs(x - 300) <= 2)
        far = np.median([q for x, q in p.items() if 180 <= x <= 230])
        self.assertGreater(near, far + 0.15, (near, far))

    def test_clean_lines_differ_from_the_line_art(self):
        """清書は線画の細いペンを太くしただけにしない（前は線の胴の太さが外の輪郭で線画の 1.6 倍、中の線で 1.1 倍しかなく、
        線画と同じ線に見えた）: 外の輪郭の胴は線画の線の 1.8 倍より、中の長い線の胴は 1.2 倍より太く、細部の線は外の輪郭の 6 割より細い"""
        outer = square(300, 400, 200)
        inner = wavy(180, 380, 240)
        detail = wavy(250, 300, 60)
        img = Image.new("RGB", (832, 1216), "white")
        pen = scene_strokes.ink(img, [outer, inner, detail], "pen", major_count=2)
        gp = scene_strokes.ink(img, [outer, inner, detail], "gpen", major_count=2)

        def body(st):
            ps = sorted(q for _, _, q in st["points"])
            return st["width"] * ps[len(ps) // 2]
        self.assertGreater(body(gp[0]), 1.8 * body(pen[0]), (body(gp[0]), body(pen[0])))
        self.assertGreater(body(gp[1]), 1.2 * body(pen[1]), (body(gp[1]), body(pen[1])))
        self.assertLess(gp[2]["width"], 0.6 * gp[0]["width"])

if __name__ == "__main__":
    unittest.main()
