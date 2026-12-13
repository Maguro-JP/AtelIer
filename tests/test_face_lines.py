"""Pro の線画・清書・ラフ画で、顔の目と眉が線になっていること（剣士の設定画の正面と横の人物、元の大きさ）。

前は、線を測る大きさ（長い辺 1024）に縮めてから細線化したので、全身の絵の目（幅 50 画素ほど）が 20 画素の塊になり、
眉は前髪の縁に重なる所で切れて点の線に、目は数本の切れ端の落書きになった。ラフ画は目が対で読めない絵（横顔、小さな顔）に
顔の線を 1 本も置かなかった。Anime の小さな見本では、目尻を横切る道が上まぶたの線と同じ所を走り、目の線が二重になった（0.1.265 から）。

測る物（目と眉の枠の中だけ）:
- 手本の線: 元の大きさの灰色の強い縁（上位 10%、Canny）。描いた墨（灰色 200 より暗い所）が 2 画素の内を通る割合
- 重なり: 枠に掛かるストロークのうち、点の 6 割以上が別のストロークの 2 画素の内を並んで走る物の数（tests/line_layer_measure.doubled）
前と後の値は docs/knowledge/tech/2026-12-13-face-lines.md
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
from PIL import Image  # noqa: E402

from tests import line_layer_measure as lm  # noqa: E402

SHEET = ROOT / "library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg"
FIGURES = {"正面": (120, 200, 720, 2200), "横": (960, 200, 1560, 2200)}   # 設定画の中の人物の枠（元の画素）
FACES = {"正面": (275, 205, 460, 300), "横": (178, 168, 252, 262)}       # 人物の中の目と眉の枠（元の画素）
NEAR = 2


def reference_lines(raw, box):
    from skimage import feature
    g = np.asarray(raw.convert("L").crop(box), np.float32)
    return feature.canny(g, sigma=1.0, low_threshold=0.8, high_threshold=0.9, use_quantiles=True)


def follow(raw, pic, box):
    from scipy import ndimage
    ref = reference_lines(raw, box)
    ink = np.asarray(pic.convert("L").crop(box)) < lm.INK
    near = ndimage.distance_transform_edt(~ink) <= NEAR
    return float(near[ref].mean())


def overlaps(strokes, size, box):
    x0, y0, x1, y1 = box
    inside = [s for s in strokes if any(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in s["points"])]
    return lm.doubled(inside, size)


class FaceLinesOnRealFigure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        from atelier.ai import hair_strokes, rough_strokes, scene_strokes, trace_lines
        from atelier.paint import stroke_render as sr
        sheet = Image.open(SHEET).convert("RGB")
        cls.got = {}
        for name, box in FIGURES.items():
            raw = sheet.crop(box)
            paths, major = trace_lines.paths(raw)
            hair = hair_strokes.mask(raw, raw.size)
            white = Image.new("RGB", raw.size, "white")
            layers = {
                "ラフ画": rough_strokes.pencil_plan(raw)[0],
                "線画": scene_strokes.ink(white, paths, "pencil", major_count=major, hair=hair),
                "清書": scene_strokes.ink(white, list(paths) + trace_lines.missed(raw, paths), "gpen",
                                        major_count=major, accepted_pen_grid=True, hair=hair),
            }
            for layer, strokes in layers.items():
                pic = sr.render(strokes, raw.size)
                cls.got[name, layer] = (follow(raw, pic, FACES[name]), overlaps(strokes, raw.size, FACES[name]))

    def test_eyes_and_brows_are_lines(self):
        # 前（0.1.323 の上）: 線画 正面 0.502・横 0.593、清書 正面 0.715・横 0.871、ラフ画 正面 0.374・横 0.351
        # 直した後: 線画 0.849・0.786、清書 0.932・0.944、ラフ画 0.637・0.761
        least = {"線画": 0.72, "清書": 0.9, "ラフ画": 0.55}
        for (name, layer), (share, _n) in self.got.items():
            self.assertGreaterEqual(share, least[layer], (name, layer, round(share, 3)))

    def test_face_lines_do_not_overlap(self):
        # 線画と清書の目と眉の枠の中で、同じ縁を 2 本で引いた線（ラフ画は探りの重ね線を引くので数えない）。前は線画の正面で 2、後は 0
        for (name, layer), (_share, n) in self.got.items():
            if layer != "ラフ画":
                self.assertLessEqual(n, 1, (name, layer, n))


if __name__ == "__main__":
    unittest.main()
