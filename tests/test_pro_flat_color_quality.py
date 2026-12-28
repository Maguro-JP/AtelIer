"""Pro の塗り（scene_strokes.flat_color）が、実寸の人物の顔を崩さないかを見る。

前は人物の面を長い辺 640 画素まで縮めて分け、番号を NEAREST で元の大きさへ戻していたので、
縁が縮めた倍率の階段になり、目・口が隣の面に吸われた。手本の顔との違い（どれかの色で差が 30 を
超える画素）は、正面の切り出しで 9.3%、三面図の正面（1940 画素）で 16.3% あった。
人物は初めから細い面で塗る（B-494。広い面では指の肌の色が背景に消えた）ので、違いは 2.5% と 2.2%、筆は 11,112 本と 7,882 本。
値の上限は、その値に少しゆとりを足したもの（私の推測）。
"""
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from atelier.ai import scene_strokes
from atelier.paint import undercoat

ROOT = Path(__file__).resolve().parent.parent
# 絵、顔の囲み、顔の違いの上限、筆の数の上限
CASES = {
    "front": (ROOT / "tests/fixtures/swordswoman-front.png", None, (190, 190, 370, 320), 0.035, 12500),
    "sheet": (ROOT / "library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg",
              (200, 220, 780, 2160), (200, 160, 380, 340), 0.035, 9000),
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
                # 目・口・縁が手本から崩れていない。目の光は下塗りでなくハイライトが描くので、下塗りの行き先と比べ、
                # 行き先と手本の違いは、照りの広さの分だけに収まる
                aim = undercoat.stages(reference)[0]["下塗り"]
                self.assertLess(changed(aim.crop(face), paint.crop(face)), most_changed)
                self.assertLess(changed(reference.crop(face), paint.crop(face)), most_changed + 0.02)
                # 鮮明さは手本に近い。低すぎればぼけ、高すぎれば階段の縁が増えている
                ratio = sharpness(paint.crop(face)) / sharpness(reference.crop(face))
                self.assertGreater(ratio, 0.6)
                self.assertLess(ratio, 1.3)
                # 大きく塗ってから小さく直す。筆の数を増やしすぎない
                self.assertLess(strokes, most_strokes)

    def test_wide_bright_place_is_painted(self):
        """暗い面に入った広い明るい所を、下塗りで塗る（B-502）。前はどの工程も塗らず、明るい背景に暗い塊が残った"""
        full = np.full((608, 416, 3), (213, 198, 179), np.uint8)
        full[100:125, 200:240] = (252, 245, 237)
        out = np.asarray(scene_strokes.flat_color(Image.fromarray(full), (416, 608), stop=lambda: None)[0], int)
        self.assertLessEqual(np.abs(out[112, 220] - (252, 245, 237)).max(), 3)
        self.assertLessEqual(np.abs(out[300, 100] - (213, 198, 179)).max(), 3)

    def test_fingers_against_a_similar_background_keep_the_skin_color(self):
        """背景と明るさの近い、幅 11 画素の指 3 本の色が、最初の下塗りで背景に混ざらない（B-494）"""
        from PIL import ImageDraw, ImageFilter
        skin, wall = (246, 214, 200), (222, 208, 212)
        big = Image.new("RGB", (832 * 2, 1216 * 2), wall)
        d = ImageDraw.Draw(big)
        tips = [((620, 700), (520, 560)), ((640, 690), (590, 520)), ((610, 715), (490, 630))]
        for a, b in tips:
            for width, color in ((26, (150, 110, 105)), (20, skin)):
                d.line([a[0] * 2, a[1] * 2, b[0] * 2, b[1] * 2], fill=color, width=width)
        reference = big.resize((832, 1216), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(0.5))
        paint, _strokes = scene_strokes.flat_color(reference, reference.size, stop=lambda: None, figure=True)
        for a, b in tips:
            for t in (0.3, 0.5, 0.7, 0.9):
                x, y = round(a[0] + t * (b[0] - a[0])), round(a[1] + t * (b[1] - a[1]))
                self.assertLess(np.abs(np.array(paint.getpixel((x, y)), int) - np.array(reference.getpixel((x, y)), int)).max(), 8, (x, y))

    def test_a_gradient_wall_has_no_islands_and_an_edge_has_no_steps(self):
        """なだらかに色の変わる壁が、粒に沿って切れたまだらの島にならない。斜めの縁は手本のとおりに滑らかで、
        同じ布の上の薄い縫い目は、下塗りでなく明暗の工程が描く（下塗りに影の線を残さない。B-853）。前は壁の中の段が 40,981 画素、
        縁の画素の手本との差が平均 18.4 あった（figure=False では 10,374 画素と 47.4。B-540）"""
        from PIL import ImageDraw
        from atelier.ai import light_steps
        w, h = 416, 608
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        wall = np.stack([205 - 0.16 * yy, 150 - 0.10 * yy + 0.05 * xx, 115 - 0.02 * yy + 0.04 * xx], axis=2)
        shape = Image.new("L", (w * 4, h * 4), 0)
        ImageDraw.Draw(shape).polygon([(240 * 4, 90 * 4), (380 * 4, 170 * 4), (330 * 4, 560 * 4), (190 * 4, 500 * 4)], fill=255)
        cover = np.asarray(shape.resize((w, h), Image.Resampling.BOX), np.float32)[..., None] / 255
        cloth = np.full((h, w, 3), (36, 38, 66), np.float32)
        cloth[300:302, 235:320] = (22, 22, 46)   # 薄い縫い目
        full = wall * (1 - cover) + cloth * cover + np.random.default_rng(5).normal(0, 1.5, (h, w, 1))
        reference = Image.fromarray(np.clip(full, 0, 255).round().astype(np.uint8))
        for figure in (True, False):
            with self.subTest(figure=figure):
                paint = np.asarray(scene_strokes.flat_color(reference, reference.size, stop=lambda: None, figure=figure)[0], np.int16)
                flat = paint[:, :180]
                steps = (np.abs(np.diff(flat, axis=0)).max(axis=2) >= 4).sum() + (np.abs(np.diff(flat, axis=1)).max(axis=2) >= 4).sum()
                self.assertLess(steps, 100, "step")
                edge = ((cover > 0.02) & (cover < 0.98))[..., 0]
                self.assertLess(np.abs(paint - np.asarray(reference, np.int16)).max(axis=2)[edge].mean(), 8, "edge")
                now = Image.fromarray(paint.astype(np.uint8))
                for kind in ("影", "明暗"):
                    now, _note = light_steps.from_reference(now, reference, kind, ink=Image.new("RGB", reference.size, "white"))
                done = np.asarray(now, np.int16)
                self.assertGreater(done[290:297, 240:315].mean() - done[300:302, 240:315].mean(), 8, "seam")

    def test_a_coat_like_the_reference_is_not_called_scattered(self):
        """色の数え方は 1〜3 色揺れる。土台のとおりの塗りは散ったとせず、土台に無い色が 2% を超えて混ざれば分かる（B-494）"""
        from atelier.ai import phase_tools as pt
        reference = Image.open(CASES["front"][0]).convert("RGB")
        paint = scene_strokes.flat_color(reference, reference.size, stop=lambda: None, figure=True)[0].convert("RGB")
        self.assertLess(pt.off_base_share(paint, reference), pt.COLOR_KIND_SHARE)
        x0, y0, x1, y1 = CASES["front"][2]
        paint.paste((40, 200, 60), (x0, y1, x1, y1 + 120))
        self.assertGreater(pt.off_base_share(paint, reference), pt.COLOR_KIND_SHARE)


if __name__ == "__main__":
    unittest.main()
