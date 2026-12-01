"""素材を描く道具に繋ぐ試験: 穂先の画像で線の質感が変わること、画像の柄で囲みを塗れること。

- ブラシエンジン（atelier/paint/brush.py）: 穂先の画像を付けたブラシは、丸い点とは違う形の点を打つ。
  穂先が無ければ今まで通り丸い点。
- 道具（atelier/ai/draw_tools.py）: stroke に穂先（tip / material）を渡せる。
  pattern_image_fill は素材の柄の画像をタイル状に敷いて囲みの中を塗る（マスクの外は触らない）。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np   # noqa: E402
from PIL import Image, ImageDraw   # noqa: E402

from atelier.ai import draw_tools as dt   # noqa: E402
from atelier.paint import materials as mt   # noqa: E402


def slit_tip(size=64):
    """真ん中の横帯だけ抜けた穂先（値が濃さ）。この穂先で横線を引くと、線の真ん中に白い筋が残る"""
    tip = Image.new("L", (size, size), 0)
    dr = ImageDraw.Draw(tip)
    dr.rectangle([0, 0, size - 1, size // 3], fill=255)
    dr.rectangle([0, 2 * size // 3, size - 1, size - 1], fill=255)
    return tip


def blank(w=120, h=90):
    return Image.new("RGB", (w, h), (255, 255, 255))


def full_mask(w=120, h=90):
    return Image.new("L", (w, h), 255)


# ---------------------------------------------------------------- ブラシエンジン（Qt）

def _qt_alpha(brush, size=26, w=120, h=60):
    """横線を 1 本引いて、不透明度の並びを返す"""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QImage
    from atelier.paint.brush import Dabs, stamp
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    stamp(img, brush, Dabs(), QPointF(10, 30), QPointF(110, 30), size, QColor(0, 0, 0), 1.0, 0.0)
    buf = np.frombuffer(img.bits(), np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)
    return buf[..., 3].astype(int).copy()   # 前乗算 ARGB のメモリ並びは B, G, R, A


class EngineTipTest(unittest.TestCase):
    def _pen(self, tip=None):
        from atelier.paint.brush import Brush
        b = Brush("試験ペン", hardness=0.95, flow=1.0, spacing=0.08, size_pressure=True)
        b.tip = tip
        return b

    def test_tip_shape_replaces_the_round_dab(self):
        a = _qt_alpha(self._pen(slit_tip()))
        self.assertLess(int(a[30, 60]), 8)          # 線の真ん中は穂先の抜けた帯のまま（塗られない）
        self.assertGreater(int(a[22, 60]), 200)     # 上の帯は塗られる

    def test_no_tip_falls_back_to_round(self):
        a = _qt_alpha(self._pen(None))
        self.assertGreater(int(a[30, 60]), 200)     # 丸い点は真ん中まで塗る

    def test_tip_stroke_measurably_differs_from_round(self):
        round_a = _qt_alpha(self._pen(None))
        tip_a = _qt_alpha(self._pen(slit_tip()))
        self.assertFalse(np.array_equal(round_a, tip_a))
        # しっかり塗られた画素で比べる（穂先の縁のにじみは数えない）
        self.assertLess(int((tip_a > 128).sum()), int((round_a > 128).sum()) * 0.85)   # 抜けた分だけ塗りが減る

    def test_brush_from_material_carries_tip_and_params(self):
        from atelier.paint.brush import brush_from_material
        src = Image.new("RGB", (64, 64), "white")
        ImageDraw.Draw(src).ellipse([16, 16, 48, 48], fill="black")
        with TemporaryDirectory() as d:
            p = mt.save_material(Path(d) / "m", kind="brush", name="丸の筆",
                                 params={"hardness": 0.5, "flow": 0.8},
                                 tip=mt.tip_from_image(src, size=64))
            b = brush_from_material(mt.load_material(p))
        self.assertEqual(b.name, "丸の筆")
        self.assertEqual(b.hardness, 0.5)
        self.assertEqual(b.flow, 0.8)
        self.assertIsNotNone(b.tip)
        a = _qt_alpha(b)
        self.assertGreater(int(a[30, 60]), 100)     # 素材の穂先で実際に線が引ける


# ---------------------------------------------------------------- 道具（PIL）

class ToolTipTest(unittest.TestCase):
    def test_stroke_with_tip_keeps_the_slit_open(self):
        out = dt.stroke(blank(), [(10, 45), (110, 45)], color=(0, 0, 0), width=26, kind="pen", tip=slit_tip())
        a = np.asarray(out.convert("L")).astype(int)
        self.assertGreater(int(a[45, 60]), 200)     # 真ん中の筋は白いまま
        self.assertLess(int(a[36, 60]), 60)         # 上の帯は黒い

    def test_stroke_without_tip_is_the_old_round_stroke(self):
        out = dt.stroke(blank(), [(10, 45), (110, 45)], color=(0, 0, 0), width=26, kind="pen")
        a = np.asarray(out.convert("L")).astype(int)
        self.assertLess(int(a[45, 60]), 60)         # 真ん中まで黒い（従来通り）

    def test_stroke_accepts_a_material_dict(self):
        material = {"kind": "brush", "name": "帯の筆", "params": {}, "tip": slit_tip(), "pattern": None, "grain": None}
        out = dt.stroke(blank(), [(10, 45), (110, 45)], color=(0, 0, 0), width=26, kind="pen", material=material)
        a = np.asarray(out.convert("L")).astype(int)
        self.assertGreater(int(a[45, 60]), 200)


class PatternImageFillTest(unittest.TestCase):
    def _pattern(self):
        a = np.zeros((8, 8, 3), np.uint8)
        for y in range(8):
            for x in range(8):
                a[y, x] = (x * 32, y * 32, 128)
        return Image.fromarray(a)

    def test_tiles_the_pattern_inside_the_mask_only(self):
        mask = Image.new("L", (120, 90), 0)
        ImageDraw.Draw(mask).rectangle([16, 16, 63, 55], fill=255)
        out = dt.pattern_image_fill(blank(), mask, self._pattern())
        a = np.asarray(out)
        self.assertEqual(tuple(a[20, 20]), (128, 128, 128))   # 柄の [20%8, 20%8]
        self.assertEqual(tuple(a[20, 29]), (160, 128, 128))   # 柄の [20%8, 29%8]（タイルが繰り返す）
        self.assertEqual(tuple(a[5, 5]), (255, 255, 255))     # 囲みの外は元のまま

    def test_tileable_pattern_fills_without_a_seam(self):
        photo = Image.fromarray(np.tile(np.linspace(40, 220, 64, dtype=np.uint8), (64, 1))[..., None].repeat(3, axis=2))
        tile = mt.pattern_from_image(photo, size=32)
        out = dt.pattern_image_fill(blank(96, 96), full_mask(96, 96), tile)
        a = np.asarray(out.convert("L")).astype(int)
        seam = float(np.abs(a[:, 31] - a[:, 32]).mean())
        self.assertLess(seam, 24.0)                            # 継ぎ目で段差が出ない
        self.assertEqual(tuple(np.asarray(out)[40, 40]), tuple(np.asarray(tile)[8, 8]))   # 周期通り敷かれている

    def test_accepts_a_material_dict_and_scale(self):
        with TemporaryDirectory() as d:
            p = mt.save_material(Path(d) / "pat", kind="pattern", name="格子", pattern=self._pattern())
            material = mt.load_material(p)
            out = dt.pattern_image_fill(blank(), full_mask(), material=material, scale=16)
        a = np.asarray(out)
        self.assertEqual(tuple(a[4, 4]), tuple(a[20, 20]))     # 16 に広げたタイルの周期
        self.assertNotEqual(tuple(a[4, 4]), tuple(a[12, 12]))

    def test_no_pattern_is_refused(self):
        with self.assertRaises(ValueError):
            dt.pattern_image_fill(blank(), full_mask())
        with self.assertRaises(ValueError):
            dt.pattern_image_fill(blank(), full_mask(), material={"pattern": None})


class RegistryWiringTest(unittest.TestCase):
    def test_new_tool_is_listed_and_appliable(self):
        names = [n for n, _d in dt.tool_list()]
        self.assertIn("pattern_image_fill", names)
        out = dt.apply("pattern_image_fill", blank(), mask=full_mask(),
                       pattern=Image.new("RGB", (4, 4), (10, 20, 30)))
        self.assertEqual(tuple(np.asarray(out)[0, 0]), (10, 20, 30))
        out = dt.apply("stroke", blank(), points=[(10, 45), (110, 45)], color=(0, 0, 0),
                       width=26, kind="pen", tip=slit_tip())
        self.assertGreater(int(np.asarray(out.convert("L"))[45, 60]), 200)


if __name__ == "__main__":
    unittest.main()
