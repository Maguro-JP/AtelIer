"""Pro の下塗りの手本（pro_layers.layer_target の「塗り」）が、元の絵の物の形のままであることを確かめる試験（B-620〜B-625）。

前は、細い暗い画素を「線」として面から外し、線の際の画素の色を近くの面から 1 画素ずつ選んでいた。髪の暗い房が線とみなされて
面から外れ、髪が肌色と背景の色の塊になり、物の縁がぎざぎざに欠け、なだらかな壁が段の帯に割れた。
数え方は atelier/bench/undercoat_bench と同じ。"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from atelier.bench.undercoat_bench import shape_defects  # noqa: E402

W, H, UP = 320, 360, 4
HAIR, SHINE, SKIN, COAT, INK = (48, 34, 46), (196, 172, 148), (243, 200, 186), (36, 38, 66), (20, 20, 20)


def _smooth(draw) -> Image.Image:
    """4 倍で描いて縮めた絵（縁が 1〜2 画素にじむ。模型の絵の縁と同じ）"""
    im = Image.new("RGB", (W * UP, H * UP))
    draw(ImageDraw.Draw(im), im)
    return im.resize((W, H), Image.Resampling.BOX).filter(ImageFilter.GaussianBlur(0.6))


def bob():
    """(工程の絵, 清書)。右上から光の当たるなだらかな壁の前に、左側が明るく光る黒い髪の人物。髪は暗い房と明るい筋が交互に並び、
    外の房は頭から離れて壁の前を通る"""
    def picture(d, im):
        y, x = np.mgrid[:H * UP, :W * UP].astype(np.float32) / UP
        glow = np.clip(1 - np.hypot(x - W, y) / 420, 0, 1)[..., None]
        im.paste(Image.fromarray((np.array((196, 158, 132)) + glow * np.array((52, 66, 72))).astype(np.uint8)))
        d.pieslice([c * UP for c in (30, 230, 290, 560)], 180, 360, fill=COAT)
        d.ellipse([c * UP for c in (90, 40, 230, 230)], fill=HAIR)
        for k in range(5):   # 左側の光の筋（間に 3 画素の暗い房が残る）
            d.arc([c * UP for c in (96 + 9 * k, 50, 250, 226)], 160, 250, fill=SHINE, width=6 * UP)
        d.ellipse([c * UP for c in (125, 100, 215, 220)], fill=SKIN)
        d.arc([c * UP for c in (76, 60, 200, 236)], 100, 250, fill=HAIR, width=3 * UP)   # 外の房

    def lines(d, im):
        im.paste((255, 255, 255), (0, 0, W * UP, H * UP))
        for box, a, b in (((30, 230, 290, 560), 180, 360), ((90, 40, 230, 230), 0, 360), ((125, 100, 215, 220), 0, 360), ((76, 60, 200, 236), 100, 250)):
            d.arc([c * UP for c in box], a, b, fill=INK, width=3 * UP)
    return _smooth(picture), _smooth(lines)


class UndercoatShapeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from atelier.paint import pro_layers as pro
        cls.picture, ink = bob()
        cls.under = pro.layer_target("塗り", cls.picture, ink).convert("RGB")
        cls.got = shape_defects(cls.picture, cls.under)
        print("undercoat", cls.got)

    def test_outer_strand_of_hair_stays(self):
        """頭から離れて壁の前を通る細い房が、背景の色で埋まらない（B-620）"""
        a, o = (np.asarray(im.convert("L"), np.int16) for im in (self.picture, self.under))
        strand = np.zeros((H, W), bool)
        strand[80:200, 74:88] = True
        strand &= a < 80
        self.assertGreater(int(strand.sum()), 60)
        self.assertGreaterEqual(float((o[strand] < 110).mean()), 0.9, "外の房が背景の色になった")

    def test_dark_hair_is_not_a_bright_patch(self):
        self.assertLessEqual(self.got["hole_px"], 60, "黒い髪・黒い上着の中に、明るい塊がある（B-620）")

    def test_edges_follow_the_picture(self):
        self.assertLessEqual(self.got["edge_off_px"], 0.6, "下塗りの色の境目が、元の絵の輪郭からずれた（B-621）")

    def test_smooth_wall_has_no_bands(self):
        self.assertLessEqual(self.got["false_edge_px"], 20, "元の絵に無い色の境目がある（B-622）")
        wall = np.asarray(self.under, np.int16)[4:36]
        self.assertLessEqual(int(max(np.abs(np.diff(wall, axis=k)).max() for k in (0, 1))), 4, "なだらかな壁に段がある")


class UndercoatKeepsApartTest(unittest.TestCase):
    def test_pale_skin_on_paper_has_no_white_patches(self):
        """紙の色に近い白い肌の顔は、紙ではないので、全部塗る（紙とみると、顔に塗り残しの白い斑が出る）"""
        from atelier.paint import pro_layers as pro
        im = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(im)
        d.ellipse((80, 80, 240, 280), fill=(252, 238, 231), outline=(60, 40, 40), width=3)
        d.ellipse((130, 150, 170, 180), fill=(254, 236, 230))
        ink = Image.new("RGB", (W, H), "white")
        ImageDraw.Draw(ink).ellipse((80, 80, 240, 280), outline=INK, width=3)
        got = np.asarray(pro.layer_target("塗り", im, ink).convert("RGB"), np.int16)[110:250, 120:200]
        self.assertEqual(int((got.min(axis=2) >= 245).sum()), 0, "白い肌の中に、紙の白が残った")

    def test_boxes_of_one_hue_stay_apart_without_drawn_lines(self):
        """線の筋の無い絵の、同じ茶色で明るさの違う箱と棚は、影ではなく別の物なので、1 色にまとめない"""
        from atelier.ai import light_steps
        shelf, box = (168, 120, 88), (112, 78, 56)
        im = Image.new("RGB", (W, H), (222, 216, 226))
        ink = Image.new("L", (W, H), 255)
        for g, on in ((ImageDraw.Draw(im), True), (ImageDraw.Draw(ink), False)):
            for r, c in (((60, 60, 260, 200), shelf), ((90, 200, 230, 300), box)):
                g.rectangle(r, **({"fill": c} if on else {"outline": 0, "width": 3}))
        got = np.asarray(light_steps.base_colors(im, ink=np.asarray(ink) < 128), np.int16)
        for (x, y), want in (((160, 130), shelf), ((160, 250), box)):
            self.assertLessEqual(int(np.abs(got[y, x] - want).max()), 8, f"{(x, y)} の色 {tuple(got[y, x])} が、物の色 {want} と違う")

    def test_outline_on_paper_is_not_painted(self):
        """紙の上の人物で、淡い帽子の外の輪郭の線を下塗りに残さない（線は清書の物）。隣の黒い髪は残す（B-624）"""
        from atelier.paint import pro_layers as pro
        hat = (222, 212, 210)

        def picture(d, im):
            im.paste((255, 255, 255), (0, 0, W * UP, H * UP))
            d.ellipse([c * UP for c in (80, 60, 240, 300)], fill=hat, outline=(60, 44, 48), width=4 * UP)
            d.rectangle([c * UP for c in (0, 180, 320, 360)], fill="white")
            d.rectangle([c * UP for c in (84, 180, 236, 330)], fill=(250, 232, 222))
            d.rectangle([c * UP for c in (84, 180, 104, 330)], fill=(30, 30, 44))

        def lines(d, im):
            im.paste((255, 255, 255), (0, 0, W * UP, H * UP))
            d.arc([c * UP for c in (81, 61, 239, 299)], 180, 360, fill=INK, width=2 * UP)
        im = _smooth(picture)
        got = np.asarray(pro.layer_target("塗り", im, _smooth(lines)).convert("L"), np.int16)
        self.assertLessEqual(int((got[40:170] < 150).sum()), 20, "帽子の外の輪郭が、暗い線として下塗りに残った")
        self.assertGreater(float((got[200:320, 88:100] < 80).mean()), 0.95, "黒い髪が消えた")

    def test_eye_and_lock_stay_in_a_thickly_outlined_sheet(self):
        """太い主線の設定画（紙の上）で、目と、後ろへ伸びる髪の束を、線と一緒に消さない（B-625）"""
        from atelier.paint import pro_layers as pro
        from tests.test_pro_fill_visible import figure
        im = figure(1)
        a = np.asarray(im.convert("L"), np.int16)
        got = np.asarray(pro.layer_target("塗り", im, Image.new("RGB", im.size, "white")).convert("L"), np.int16)
        for name, (x0, y0, x1, y1), most in (("目", (205, 185, 240, 225), 50), ("髪の束", (485, 350, 506, 430), 80)):
            dark = a[y0:y1, x0:x1] < most
            self.assertGreater(int(dark.sum()), 100, f"{name}が手本の絵に無い（試せていない）")
            self.assertGreaterEqual(float((got[y0:y1, x0:x1][dark] < 110).mean()), 0.7, f"{name}が下塗りから消えた")


if __name__ == "__main__":
    unittest.main()
