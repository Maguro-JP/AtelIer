"""線画はペン、清書は Gペンで描くこと（ストローク描画の道具）。

工程の側（phases.TOOL_OF）は線画に "pen"、清書と線の仕上げに "gpen" を渡していたのに、
ストロークを実際に描く stroke_render.BRUSH_OF には鉛筆と色鉛筆しか無く、ペンも Gペンも
鉛筆に化けていた。ここでは、

- brush_for("pen") が細いペン（丸ペン）の筆、brush_for("gpen") が Gペンの筆を返すこと（brush.PRESETS に Gペンがあること）
- 一定の筆圧で引いたペンの線は、太さのばらつきが鉛筆より小さい（均一で硬い線である）こと
- Gペンの線は、筆圧の低い入りと抜きでは細い芯のある線になり、筆圧の高い真ん中では太くなる
  （入り抜きが効く）こと。鉛筆では低い筆圧の所が薄れて消えてしまうので、この形にならない

を、指定した筆圧列で実際に描いて太さを測って確かめる。
太さは、描いた絵の列ごとに「濃さが 160 未満の画素の数」を数えたもの。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from atelier.paint import brush as br  # noqa: E402
from atelier.paint import stroke_render as sr  # noqa: E402

SIZE = (280, 120)
WIDTH = 24.0
CONST = [0.85] * 30                                            # 一定の筆圧
TRI = [0.05 + 0.95 * (1 - abs(i - 14.5) / 14.5) for i in range(30)]   # 入り（弱）→ 強 → 抜き（弱）


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def line(tool, pressures):
    """横一直線のストローク。点は 8 画素おき、筆圧は pressures の並び"""
    pts = [(20 + 8 * i, 60, p) for i, p in enumerate(pressures)]
    return {"tool": tool, "color": (0, 0, 0), "width": WIDTH, "points": pts, "what": "線"}


def heights(img):
    """列ごとの線の太さ（濃さが 160 未満の画素の数）"""
    g = np.asarray(img.convert("L"), dtype=int)
    return (g < 160).sum(axis=0)


def darkest(img):
    """列ごとの一番濃い画素（小さいほど濃い）"""
    return np.asarray(img.convert("L"), dtype=int).min(axis=0)


class PenAndGPen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_pen_and_gpen_resolve_to_their_own_brushes(self):
        # 線画の "pen" は窓の道具と同じ細いペン（丸ペン）の筆（2026-12-20。前は手本だけ「ペン」で描き、窓の細いペンと食い違った）
        self.assertEqual(sr.brush_for("pen").name, "細いペン")
        self.assertEqual(sr.brush_for("gpen").name, "Gペン")
        self.assertIn("Gペン", [b.name for b in br.PRESETS])

    def test_pro_accepted_grid_preserves_centers_and_gpen_material(self):
        from PIL import Image
        from atelier.ai import scene_strokes
        image = Image.new("RGB", (512, 512), "white")
        # Irregular sample intervals and a close separate contour.
        p = [(34, 30), (35, 35), (38, 39), (36, 46), (39, 48), (41, 62), (42, 73)]
        q = [(x + 5, y) for x, y in p]
        paths = [p, q]
        line = scene_strokes.ink(image, paths, "pen", major_count=1)
        previous = scene_strokes.ink(image, paths, "gpen", major_count=1)
        clean = scene_strokes.ink(image, paths, "gpen", major_count=1, accepted_pen_grid=True)
        def xy(mark):
            return [point[:2] for point in mark["points"]]
        self.assertEqual(len(clean), 2)
        self.assertNotEqual(xy(previous[0]), xy(line[0]))
        for old, drawn, accepted in zip(previous, clean, line):
            # 清書の G ペンは線画の道をならして引く（ガタつきを消す）。線画の道からは GPEN_KEEP 画素の内に留まる
            ref = np.asarray(xy(accepted))
            far = max(float(np.hypot(*(ref - np.asarray(q)).T).min()) for q in xy(drawn))
            self.assertLessEqual(far, scene_strokes.GPEN_KEEP + 0.35)
            for key in ("tool", "width", "color", "what"):
                self.assertEqual(drawn[key], old[key])
            self.assertGreater(max(p[2] for p in drawn["points"]), drawn["points"][0][2])
            self.assertEqual(drawn["points"][0][2], drawn["points"][-1][2])
        result = sr.render(clean, image.size)
        for x in (35, 40):
            self.assertLess(np.asarray(result.convert("L"))[36:42, x-1:x+4].min(), 160)

    def test_pen_line_width_varies_less_than_pencil(self):
        pen = heights(sr.render([line("pen", CONST)], SIZE))[30:250]
        pencil = heights(sr.render([line("pencil", CONST)], SIZE))[30:250]
        self.assertEqual(pen.max(), pen.min(), "ペンの線は一定の筆圧では太さが変わらないはず")
        self.assertLess(pen.std(), pencil.std(), "ペンの太さのばらつきは鉛筆より小さいはず")
        self.assertLess(pen.max() - pen.min(), pencil.max() - pencil.min())

    def test_gpen_tapers_in_and_out(self):
        img = sr.render([line("gpen", TRI)], SIZE)
        h, d = heights(img), darkest(img)
        head = h[24:36].mean()      # 入り（筆圧 0.05〜0.2 あたり）
        mid = h[132:148].mean()     # 真ん中（筆圧ほぼ 1）
        tail = h[244:256].mean()    # 抜き（筆圧 0.2〜0.05 あたり）
        self.assertGreaterEqual(mid, 18, "筆圧の高い真ん中は太く描かれるはず")
        self.assertGreaterEqual(head, 1.5, "入りは細くても線として残るはず（鉛筆では薄れて消える）")
        self.assertLessEqual(head, mid / 4, "入りは真ん中よりずっと細いはず")
        self.assertLessEqual(d[24:36].min(), 60, "入りの細い線にも芯（濃い画素）があるはず")
        self.assertGreaterEqual(tail, 1.0, "抜きも線として残るはず")
        self.assertLessEqual(tail, mid / 4, "抜きは真ん中よりずっと細いはず")


if __name__ == "__main__":
    unittest.main()
