"""Pro の塗り（scene_strokes.flat_color）が、実寸の人物の顔を崩さないかを見る。

前は人物の面を長い辺 640 画素まで縮めて分け、番号を NEAREST で元の大きさへ戻していたので、
縁が縮めた倍率の階段になり、目・口が隣の面に吸われた。手本の顔との違い（どれかの色で差が 30 を
超える画素）は、正面の切り出しで 9.3%、三面図の正面（1940 画素）で 16.3% あった。
値の上限は、直した後の値（4.6%、7.7%）に少しゆとりを足したもの（私の推測）。
"""
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from atelier.ai import scene_strokes

ROOT = Path(__file__).resolve().parent.parent
# 絵、顔の囲み、顔の違いの上限、筆の数の上限
CASES = {
    "front": (ROOT / "tests/fixtures/swordswoman-front.png", None, (190, 190, 370, 320), 0.06, 4200),
    "sheet": (ROOT / "library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg",
              (200, 220, 780, 2160), (200, 160, 380, 340), 0.10, 3000),
}


def sharpness(image):
    """ラプラシアンの分散。顔の鮮明さとして手本と比べる"""
    g = np.asarray(image.convert("L"), np.float32)
    lap = g[1:-1, :-2] + g[1:-1, 2:] + g[:-2, 1:-1] + g[2:, 1:-1] - 4 * g[1:-1, 1:-1]
    return float(lap.var())


def changed(a, b):
    return float((np.abs(np.asarray(a, np.int16) - np.asarray(b, np.int16)).max(axis=2) > 30).mean())


class FlatColorFaceTest(unittest.TestCase):
    def test_real_size_face_keeps_detail_and_smooth_edges(self):
        for name, (path, crop, face, most_changed, most_strokes) in CASES.items():
            with self.subTest(name=name):
                reference = Image.open(path).convert("RGB")
                if crop:
                    reference = reference.crop(crop)
                paint, strokes = scene_strokes.flat_color(reference, reference.size, stop=lambda: None, figure=True)
                self.assertEqual(paint.size, reference.size)
                # 目・口・縁が手本から崩れていない
                self.assertLess(changed(reference.crop(face), paint.crop(face)), most_changed)
                # 鮮明さは手本に近い。低すぎればぼけ、高すぎれば階段の縁が増えている
                ratio = sharpness(paint.crop(face)) / sharpness(reference.crop(face))
                self.assertGreater(ratio, 0.6)
                self.assertLess(ratio, 1.3)
                # 大きく塗ってから小さく直す。筆の数を増やしすぎない
                self.assertLess(strokes, most_strokes)


if __name__ == "__main__":
    unittest.main()
