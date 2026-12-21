"""目の黄色い動物の絵で、目を探す所（eyes_on）が鼻・口・毛を目として返さない（B-453）。

人物の目を探す決まり（下へ目の距離の 0.8 倍まで広い窓、一番下の塊を採る、白い所から決める暗さの境）は、アニメの人物の顔で
体の点が眉の高さにずれ、瞳そのものが暗いことに合わせた物。狼の絵にそのまま使うと、両目の間の下（白い口元、明るさ 213）を
肌とみて青い毛（明るさ 114 前後）まで暗い所にし、目は毛と一つながりで瞳と読めず、目より下の鼻・口・毛の塊を「見つかった」として返した
（832×1216 で囲みの真ん中が目から 409 画素と 289 画素離れ、目の光の直しは口の横の毛に点を置いた）。
人物でない絵は、体の点の上下に同じ幅の窓で、窓の中ほどの明るさから暗さの境を決め、体の点に一番近く、体の点を囲みに収める塊を採る"""
import os
import unittest

import numpy as np
from PIL import Image

from atelier.ai import phase_tools as pt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EYES = os.path.join(ROOT, "library", "eyes")
WOLF = ((113, 209), (338, 254))   # 512×512 の狼の絵の両目（瞳の真ん中）
NEAR = 0.1                        # 囲みの真ん中が目から、目の距離のこの割合より離れたら外れ（直した版は 832×1216 で 0.02 倍）


def wolf_832():
    """アプリの既定の大きさ 832×1216 の紙の真ん中に、狼の絵を 832×832 に広げて置いた絵と、両目の点"""
    src = Image.open(os.path.join(EYES, "eyes-wolf.jpg")).convert("RGB")
    im = Image.new("RGB", (832, 1216), (240, 240, 240))
    im.paste(src.resize((832, 832), Image.LANCZOS), (0, 192))
    return im, {"left_eye": (184, 532), "right_eye": (550, 604)}


def wolf_at(size):
    src = Image.open(os.path.join(EYES, "eyes-wolf.jpg")).convert("RGB")
    k = size / 512
    im = src if size == 512 else src.resize((size, size), Image.LANCZOS)
    return im, {"left_eye": (WOLF[0][0] * k, WOLF[0][1] * k), "right_eye": (WOLF[1][0] * k, WOLF[1][1] * k)}


class WolfEyeBoxTest(unittest.TestCase):
    def assert_on_eyes(self, im, pts, tag):
        (lx, ly), (rx, ry) = pts["left_eye"], pts["right_eye"]
        d = float(np.hypot(lx - rx, ly - ry))
        eyes = pt.eyes_on(im, pts)
        for (box, found), (px, py) in zip(eyes, ((lx, ly), (rx, ry))):
            cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
            self.assertTrue(found, (tag, box))
            self.assertLess(float(np.hypot(cx - px, cy - py)), NEAR * d, (tag, box, (px, py)))
        return eyes

    def test_832x1216_boxes_are_on_the_eyes(self):
        """直す前は、囲みが鼻と口（220, 812, 428, 1020）と口の横の毛（568, 762, 776, 970）に置かれた"""
        im, pts = wolf_832()
        self.assert_on_eyes(im, pts, "832x1216")

    def test_other_sizes_boxes_are_on_the_eyes(self):
        """直す前は 512×512 でも右の目の囲みが口の横（346, 348, 480, 482）に置かれ、256 では両目とも目の下だった"""
        for size in (256, 384, 512):
            im, pts = wolf_at(size)
            self.assert_on_eyes(im, pts, size)

    def test_catchlight_is_read_inside_the_eyes(self):
        """目の光の検品は、目の中の光を読む。直す前は鼻の光（324, 912）と毛（688, 895、白さ 151）を読み、
        「目の光が無い」として口の横の毛に光の点を置いた"""
        im, pts = wolf_832()
        cl = pt.catchlights(im, pts)
        self.assertEqual(cl["found"], [True, True])
        self.assertTrue(all(v >= pt.CATCHLIGHT for v in cl["eye_max"]), cl)
        done, hit = pt.add_catchlights(im, cl["boxes"], sure=True)
        self.assertEqual(hit, 0)   # 狼の目には光がもうあるので、何も置かない
        self.assertEqual(done.tobytes(), im.tobytes())

    def test_found_box_keeps_the_point(self):
        """人物でない絵で「見つかった」囲みは、体の点の目を必ず含む（猫の絵で、目の下の涙の筋を目として返した。狐では鼻）"""
        for name, pts in (("cat", ((188, 304), (288, 380))), ("fox", ((252, 304), (402, 292)))):
            im = Image.open(os.path.join(EYES, f"eyes-{name}.jpg")).convert("RGB")
            for (box, found), (px, py) in zip(pt.eyes_on(im, {"left_eye": pts[0], "right_eye": pts[1]}), pts):
                if found:
                    self.assertTrue(box[0] <= px < box[2] and box[1] <= py < box[3], (name, box, (px, py)))


if __name__ == "__main__":
    unittest.main()
