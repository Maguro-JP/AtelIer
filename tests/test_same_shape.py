"""塗りの手が元の絵と同じ形かの見分け（phase_tools.same_shape）を、本物の模型の手で確かめる（B-780）。

同じ形と読んだ手は描き直さずに採るので、指の欠けた手を同じ形と読むと、欠けたまま塗りのレイヤーに残る。"""
import os
import unittest
from pathlib import Path

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
# 囲みの広げ方。2 つ目と 3 つ目は紺の袖が入り、囲みの明暗の幅が広い
BOXES = ((18, 9, 193, 184), (18, 9, 193, 195), (10, 9, 193, 205), (25, 30, 165, 200))
CREAM, WALL, SKIN = (65, 40), (145, 50), (95, 110)   # 背景と肌の色を取る所
SPOILED = {   # 名前: (塗りつぶす形, 色を取る所)
    "親指が無い": ([(43, 75), (61, 75), (77, 92), (73, 110), (60, 106)], (50, 120)),
    "人差し指が無い": ([(79, 35), (97, 35), (97, 70), (93, 78), (77, 84)], CREAM),
    "人差し指の先が無い": ([(79, 35), (97, 35), (95, 55), (81, 55)], CREAM),
    "中指が無い": ([(105, 35), (119, 35), (117, 70), (111, 82), (99, 82), (98, 76)], (133, 40)),
    "薬指が無い": ([(120, 75), (133, 54), (143, 58), (135, 85), (127, 92)], WALL),
    "小指が無い": ([(127, 98), (157, 80), (160, 88), (135, 110)], (145, 105)),
    "人差し指と中指がくっついた": ([(88, 48), (105, 42), (109, 75), (87, 82)], SKIN),
    "薬指と小指がくっついた": ([(137, 62), (155, 82), (133, 100), (121, 92)], SKIN),
}


def picture(name):
    return Image.open(FIXTURES / name).convert("RGB")


def pale(image):
    """肌と背景の色が近い、淡い絵"""
    return Image.fromarray((np.asarray(image, float) * 0.35 + 150).astype(np.uint8))


class SameShapeTest(unittest.TestCase):
    def setUp(self):
        self.hand = picture("raised-hand.png")

    def spoiled(self):
        for name, (outline, at) in SPOILED.items():
            out = self.hand.copy()
            ImageDraw.Draw(out).polygon(outline, fill=self.hand.getpixel(at))
            yield name, out
        finger = self.hand.crop((81, 36, 99, 84)).convert("RGBA").rotate(25, expand=True, resample=Image.BICUBIC)
        out = self.hand.copy()
        out.paste(finger, (53, 45), finger)
        yield "指が 1 本多い", out

    def test_a_hand_with_a_finger_lost_merged_or_added_is_another_shape(self):
        for name, hand in self.spoiled():
            for box in BOXES:
                for tone in (lambda image: image, pale):
                    with self.subTest(name, box=box, tone=tone.__name__):
                        self.assertFalse(pt.same_shape(tone(self.hand), tone(hand), box))

    def test_the_real_underpaint_and_soft_shade_changes_are_the_same_shape(self):
        painted = {"本物の下塗り": picture("raised-hand-underpaint.png"), "淡い陰が消えた": self.hand.filter(ImageFilter.GaussianBlur(1)),
                   "少し暗い": self.hand.point(lambda v: round(v * 0.95))}
        for name, hand in painted.items():
            for box in BOXES:
                with self.subTest(name, box=box):
                    self.assertTrue(pt.same_shape(self.hand, hand, box))


if __name__ == "__main__":
    unittest.main()
